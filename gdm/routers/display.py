from datetime import datetime

from fastapi import APIRouter, Depends, Form, HTTPException, Request
from fastapi.responses import HTMLResponse, RedirectResponse, Response
from fastapi.templating import Jinja2Templates
from sqlalchemy.orm import Session

from gdm import auth, collegamenti
from gdm import formato
from gdm.cache import state_cache
from gdm.database import get_db, load_comp_full
from gdm.engine import compute_state, rank_teams
from gdm.models import Competition, Display
from gdm.paths import TEMPLATES_DIR

router = APIRouter()
templates = Jinja2Templates(directory=TEMPLATES_DIR)
formato.registra(templates)


def get_client_ip(request: Request) -> str:
    return auth.client_ip(request) or "unknown"


def _vai_al_pubblico(request: Request) -> RedirectResponse | None:
    """Un account di gara apre solo il display pubblico della sua gara: ci va dritto."""
    acc = auth.accesso(request)
    if acc.completo:
        return None
    return RedirectResponse(auth.home_for(request.state.session) if acc.kind == auth.KIND_PUBBLICO
                            else f"/display/{acc.competition_id}/schermo/{acc.public_display_id}"
                            if acc.public_display_id else f"/inserimento/{acc.competition_id}", status_code=303)


def _controlla_display(request: Request, disp: Display):
    if not auth.accesso(request).display(disp):
        raise HTTPException(status_code=403, detail="Questo account può aprire solo il display pubblico della sua gara, "
                                                    "e solo se è abilitato nei parametri della gara")


def scelta_pubblica(disp: Display, vista: str | None, scala: str | None) -> tuple[str, int]:
    """Display pubblico: schermata e scala le sceglie ogni dispositivo (parametri ?vista=&scala= dell'API), ma la
    schermata solo tra quelle permesse dalla Regia (altrimenti la prima); la scala tra 1 e 7 (altrimenti 3).
    Senza schermate permesse, il messaggio (nome e data della gara se non ce n'è uno)."""
    permesse = disp.public_views
    view = vista if vista in permesse else (permesse[0] if permesse else "message")
    try:
        text_scale = min(SCALA_MASSIMA, max(1, int(scala)))
    except (TypeError, ValueError):
        text_scale = 3
    return view, text_scale


SCALA_MASSIMA = 7


def _segna_schermo(request: Request, disp: Display, db: Session):
    """Ultimo contatto e dispositivi collegati al display, mostrati dalla Regia. Non per gli account delle squadre:
    i loro telefoni guardano il display pubblico ma non sono lo schermo in sala, e la Regia li scambierebbe per
    il PC del proiettore (che potrebbe essere spento)."""
    if auth.accesso(request).kind == auth.KIND_SQUADRE:
        return
    disp.last_seen = datetime.utcnow()
    disp.ip_address = get_client_ip(request)  # ultimo dispositivo visto (per "ultimo contatto")
    collegamenti.segna(disp.id, disp.ip_address)
    db.commit()


@router.get("/", response_class=HTMLResponse)
async def display_home(request: Request, db: Session = Depends(get_db)):
    if (vai := _vai_al_pubblico(request)) is not None:
        return vai
    comps = [c for c in db.query(Competition).order_by(Competition.created_at.desc()) if not c.is_archived()]
    return templates.TemplateResponse(request, "display/home.html", {"request": request, "comps": comps})


@router.get("/{comp_id}", response_class=HTMLResponse)
async def display_select(request: Request, comp_id: int, db: Session = Depends(get_db)):
    """Display selection: choose which named display this screen is."""
    if (vai := _vai_al_pubblico(request)) is not None:
        return vai
    comp = db.get(Competition, comp_id)
    if not comp:
        raise HTTPException(status_code=404)
    displays = sorted(comp.displays, key=lambda d: d.name)
    return templates.TemplateResponse(request, "display/select.html", {
        "request": request,
        "comp": comp,
        "displays": displays,
        "client_ip": get_client_ip(request),
    })


@router.get("/logo/{comp_id}")
async def display_logo(request: Request, comp_id: int, db: Session = Depends(get_db)):
    """Logo personalizzato della gara. L'indirizzo contiene l'impronta del logo: si può tenere in memoria a
    lungo. Gli SVG non possono eseguire nulla (Content-Security-Policy che vieta tutto, sandbox)."""
    auth.accesso(request).gara(comp_id)
    from gdm.logo import TIPI
    comp = db.get(Competition, comp_id)
    if not comp or comp.logo_type not in TIPI or not comp.logo:  # mai un tipo diverso da un'immagine (es. HTML)
        raise HTTPException(status_code=404)
    return Response(comp.logo, media_type=comp.logo_type, headers={
        "Cache-Control": "public, max-age=31536000, immutable",
        "Content-Security-Policy": "default-src 'none'; style-src 'unsafe-inline'; frame-ancestors 'none'; sandbox",
    })


@router.get("/{comp_id}/schermo/{display_id}", response_class=HTMLResponse)
async def display_view(
    request: Request, comp_id: int, display_id: int, db: Session = Depends(get_db)
):
    comp = db.get(Competition, comp_id)
    if not comp:
        raise HTTPException(status_code=404)
    disp = db.get(Display, display_id)
    if not disp or disp.competition_id != comp_id:
        raise HTTPException(status_code=404)
    _controlla_display(request, disp)
    _segna_schermo(request, disp, db)

    return templates.TemplateResponse(request, "display/viewer.html", {
        "request": request,
        "comp": comp,
        "titolo": disp.name,
        "api_url": f"/display/api/{comp_id}/schermo/{display_id}/stato",
        # display pubblico: barra per scegliere schermata e scala (ognuno per sé)
        "scelta_pubblica": disp.public_views if disp.is_public else None,
        # account di una squadra: tasto per tornare all'inserimento (il display non ha la barra delle pagine)
        "torna_inserimento": f"/inserimento/{comp_id}" if auth.accesso(request).kind == auth.KIND_SQUADRE else None,
    })


def _final_svelata(comp: Competition) -> list[dict]:
    """Classifica finale come la vedono i display: le squadre non ancora svelate sono solo segnaposto
    (posizione occupata, senza nome né punti); le ospiti compaiono dalla prima posizione svelata."""
    teams = comp.final_ranking or []
    in_gara = [t for t in teams if not t.get("is_guest")]
    svelate = max(0, min(comp.revealed_positions or 0, len(in_gara)))
    da = len(in_gara) - svelate
    out = [t if i >= da else {"is_guest": False, "hidden": True} for i, t in enumerate(in_gara)]
    if svelate:
        out += [t for t in teams if t.get("is_guest")]
    return out


@router.get("/api/{comp_id}/schermo/{display_id}/stato")
async def display_api_stato(request: Request, comp_id: int, display_id: int, db: Session = Depends(get_db)):
    """JSON endpoint polled by display viewer to get current view and data."""

    # Carica display e metadati gara (query leggera, senza relazioni pesanti)
    comp = db.get(Competition, comp_id)
    if not comp:
        raise HTTPException(status_code=404)

    disp = db.get(Display, display_id)
    if not disp or disp.competition_id != comp_id:
        raise HTTPException(status_code=404)
    _controlla_display(request, disp)
    _segna_schermo(request, disp, db)
    if disp.is_public:
        # il display pubblico non è mai interno (lo vedono anche le squadre); schermata e scala le sceglie chi lo
        # guarda, tra quelle permesse dalla Regia, e riceve solo i dati di quella schermata
        view, text_scale = scelta_pubblica(disp, request.query_params.get("vista"), request.query_params.get("scala"))
        stato = stato_viewer(comp, db, view=view, internal=False, text_scale=text_scale, solo_vista=True)
        stato["viste_permesse"] = disp.public_views
    else:
        stato = stato_viewer(comp, db, view=disp.view_now(), internal=disp.internal,
                             text_scale=disp.text_scale or 3)
    stato["schermo"] = info_schermo(request, disp)
    return stato


def info_schermo(request: Request, disp: Display) -> dict:
    """Per la vista di prova: chi è questo schermo e con che accesso è collegato."""
    if getattr(request.state, "is_local", False):
        accesso, ruolo = "Computer server (accesso completo)", "server"
    else:
        sessione = getattr(request.state, "session", None)
        ruolo = sessione.kind if sessione else ""
        accesso = auth.KIND_LABELS.get(ruolo, ruolo or "sconosciuto")
    # "Completo (inserimento e display)" -> in grande "Completo", sotto "inserimento e display"
    nome, _, dettaglio = accesso.partition(" (")
    sessione = getattr(request.state, "session", None)
    return {"nome": disp.name, "ip": get_client_ip(request), "interno": bool(disp.internal) and not disp.is_public,
            "accesso": nome, "accesso_dettaglio": dettaglio.rstrip(")"), "ruolo": ruolo,
            "utente": sessione.username if sessione else ""}


# Display pubblico: viste che mostrano le squadre con i punti totali, quelle con il risultato su ogni problema
# e quelle con i valori dei problemi
VISTE_DETTAGLIO = ("competition_status", "matrix")
VISTE_SQUADRE = ("ranking", "team_list") + VISTE_DETTAGLIO
VISTE_PROBLEMI = ("problem_values",) + VISTE_DETTAGLIO  # problemi con il loro valore


def stato_viewer(comp: Competition, db: Session, view: str, internal: bool, text_scale: int,
                 solo_vista: bool = False) -> dict:
    """Dati per il viewer: display della regia oppure finestre dell'Admin (sempre interne).
    Uno schermo interno ignora l'oscuramento e vede sempre i jolly.
    solo_vista (il display pubblico, l'unico che aprono gli account di gara): solo i dati che la vista mostra.
    Le squadre possono leggere i dati che arrivano al loro browser, anche quelli che lo schermo non disegna
    (es. il dettaglio per problema mentre il display mostra un messaggio o la sola classifica)."""
    comp_id = comp.id
    elapsed = comp.elapsed_seconds()
    remaining = max(0, comp.duration_minutes * 60 - elapsed)
    # Da lì classifica, elenco squadre e stato gara restano nascosti; la classifica si vede solo
    # con la rivelazione della classifica finale dalla regia.
    # Gli schermi interni (scelti dalla regia) ignorano l'oscuramento.
    blackout_ignored = comp.blackout_active() and internal
    blackout_active = comp.blackout_active() and not internal

    # Controlla cache — se presente evita di ricaricare tutto dal DB
    # Con i jolly nascosti fino alla chiusura, i display li ignorano del tutto (anche il raddoppio
    # dei punti, che altrimenti li rivelerebbe).
    jolly_public = comp.jolly_public() or internal  # gli schermi interni vedono sempre i jolly
    variant = "full" if jolly_public else "public"
    cached = state_cache.get(comp_id, variant)
    if cached is None:
        comp_full = load_comp_full(comp_id, db)
        prob_states, team_scores = compute_state(comp_full, include_jolly=jolly_public)
        state_cache.set(comp_id, (prob_states, team_scores), variant)
    else:
        prob_states, team_scores = cached

    squadre = not blackout_active and (not solo_vista or view in VISTE_SQUADRE)
    dettaglio = not blackout_active and (not solo_vista or view in VISTE_DETTAGLIO)
    ranked = rank_teams(team_scores, comp) if squadre else []

    # Serialize team scores (con l'oscuramento nessuna: le viste che le usano sono oscurate)
    teams_data = []
    for i, ts in enumerate(ranked):
        t = {
            "rank": i + 1,
            "team_id": ts.team_id,
            "number": ts.number,
            "name": ts.name,
            "city": ts.city,
            "is_guest": ts.is_guest,
            "total": ts.total,
        }
        if dettaglio:  # griglia e stato gara: risultato di ogni squadra su ogni problema
            t.update({
                "jolly_problem_id": ts.jolly_problem_id,
                "problem_contributions": {str(k): round(v, 2) for k, v in ts.problem_contributions.items()},
                "problem_errors": ts.problem_errors,
                "problem_solved": ts.problem_solved,
                "full_bonus_earned": ts.full_bonus_earned,
                "penalty_total": ts.penalty_total,
            })
        teams_data.append(t)

    problems_data = [
        {
            "id": ps.problem_id,
            "number": ps.number,
            "name": ps.name,
            "value": ps.value,
            "num_solvers": len(ps.solvers) if dettaglio else None,
        }
        for ps in sorted(prob_states.values(), key=lambda x: x.number)
        if not solo_vista or view in VISTE_PROBLEMI  # i valori dicono anche quando un problema è stato risolto
    ]

    return {
        "view": view,  # per i display della regia, con le viste alternate cambia ogni rotation_seconds
        "text_scale": text_scale,
        "display_theme": comp.display_theme or 'dark',
        "comp_name": comp.name,
        "comp_date": comp.date,
        "logo_url": comp.logo_url or "",  # logo personalizzato della gara ("" = quello del programma)
        "message_title": comp.message_title or "",  # vista "Messaggio"
        "message_text": comp.message_text or "",
        "status": comp.status,
        "elapsed_seconds": elapsed,
        "remaining_seconds": remaining,
        "duration_seconds": comp.duration_minutes * 60,
        "blackout_active": blackout_active,
        "internal": internal,
        "blackout_ignored": blackout_ignored,  # per l'avviso "schermo interno" nell'intestazione
        "jolly_time_seconds": comp.jolly_time_minutes * 60,
        "jolly_public": jolly_public,
        "n": comp.n,
        "num_qualified": comp.num_qualified,
        "revealed_positions": comp.revealed_positions,
        "final_ready": comp.final_ranking_json is not None,
        "final_ranking": _final_svelata(comp),  # fotografia calcolata dall'Admin, solo la parte svelata
        "teams": teams_data,
        "problems": problems_data,
    }
