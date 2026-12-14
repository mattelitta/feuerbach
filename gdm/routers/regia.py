import json
from datetime import datetime
from urllib.parse import quote

from fastapi import APIRouter, Depends, Form, HTTPException, Request
from fastapi.responses import HTMLResponse, RedirectResponse
from fastapi.templating import Jinja2Templates
from sqlalchemy.orm import Session

from gdm import auth, collegamenti
from gdm import firma
from gdm.database import get_db
from gdm import formato
from gdm.models import VISTE_PUBBLICHE, Competition, Display
from gdm.paths import TEMPLATES_DIR

def _solo_locale(request: Request):
    """Regia solo sul computer server: lo garantisce già il middleware di accesso (main.access_gate); questo
    secondo controllo, su ogni percorso, resta valido anche se quel middleware cambiasse (come per l'Admin)."""
    if not auth.is_local(request):
        raise HTTPException(status_code=403, detail="Regia accessibile solo in locale")


router = APIRouter(dependencies=[Depends(_solo_locale)])
templates = Jinja2Templates(directory=TEMPLATES_DIR)
formato.registra(templates)

SCALA_MAX = 7  # scala del testo dei display: 1 (30+ squadre) … 7 (poche squadre)
VIEWS = ["test", "ranking", "team_list", "problem_values", "competition_status", "matrix", "final_ranking", "message"]
MESSAGGIO_TITOLO_MAX, MESSAGGIO_TESTO_MAX = 120, 600


@router.get("/", response_class=HTMLResponse)
async def regia_home(request: Request, db: Session = Depends(get_db)):
    # come per inseritori e display, le gare archiviate non compaiono
    comps = [c for c in db.query(Competition).order_by(Competition.created_at.desc()) if not c.is_archived()]
    return templates.TemplateResponse(request, "regia/home.html", {
        "request": request, "comps": comps, "firma": firma.elenco(db), "firma_url": "/admin/api/firma",
    })


@router.get("/{comp_id}", response_class=HTMLResponse)
async def regia_main(request: Request, comp_id: int, db: Session = Depends(get_db)):
    from gdm import account
    comp = db.get(Competition, comp_id)
    if not comp:
        raise HTTPException(status_code=404)
    if not comp.is_archived():
        account.assicura_pubblico(db, comp)  # gare create prima degli account
    displays = sorted(comp.displays, key=lambda d: d.name)
    return templates.TemplateResponse(request, "regia/main.html", {
        "request": request,
        "comp": comp,
        "displays": displays,
        "views": VIEWS,
        "viste_pubbliche": VISTE_PUBBLICHE,
        "scala_max": SCALA_MAX,
        "rotazione_secondi": ROTAZIONE_SECONDI,
        "messaggio_max": (MESSAGGIO_TITOLO_MAX, MESSAGGIO_TESTO_MAX),
        # display chiusi (solo la riga del nome): scelti in questo browser, in un cookie così la pagina,
        # che si ricarica da sola, li disegna già chiusi
        "chiusi": {int(x) for x in request.cookies.get(f"gdm_regia_{comp_id}", "").split(".") if formato.solo_cifre(x)},
        # dispositivi che mostrano ogni display adesso (anche più di uno sullo stesso display)
        "collegati": {d.id: collegamenti.collegati(d.id) for d in displays},
        "local_ip": auth.get_local_ip(),
        "https_port": getattr(request.app.state, "https_port", None) or 8443,
        "firma": firma.gara(comp, regia=True), "firma_url": f"/admin/api/gara/{comp_id}/firma?regia=1",
    })


@router.post("/{comp_id}/display/aggiungi")
async def regia_aggiungi_display(
    request: Request, comp_id: int, name: str = Form(""), db: Session = Depends(get_db)
):
    comp = db.get(Competition, comp_id)
    if not comp:
        raise HTTPException(status_code=404)
    db.add(Display(competition_id=comp_id, name=name, current_view="test"))
    db.commit()
    return RedirectResponse(f"/regia/{comp_id}", status_code=303)


@router.post("/{comp_id}/display/{display_id}/rinomina")
async def regia_rinomina_display(
    request: Request, comp_id: int, display_id: int, name: str = Form(""), db: Session = Depends(get_db)
):
    """Nuovo nome del display (anche il pubblico: resta il display pubblico, cambia solo il nome)."""
    disp = db.get(Display, display_id)
    if not disp or disp.competition_id != comp_id:
        raise HTTPException(status_code=404)
    nome = " ".join(name.split())[:100]
    if not nome:
        return RedirectResponse(f"/regia/{comp_id}?errore={quote('Il nome del display non può essere vuoto.')}", status_code=303)
    disp.name = nome
    db.commit()
    return RedirectResponse(f"/regia/{comp_id}", status_code=303)


@router.post("/{comp_id}/display/{display_id}/vista")
async def regia_set_vista(
    request: Request,
    comp_id: int,
    display_id: int,
    view: str = Form(""),
    db: Session = Depends(get_db),
):
    comp = db.get(Competition, comp_id)
    if not comp:
        raise HTTPException(status_code=404)
    disp = db.get(Display, display_id)
    if not disp or disp.competition_id != comp_id:
        raise HTTPException(status_code=404)
    if view not in VIEWS:
        raise HTTPException(status_code=400)
    disp.current_view = view
    db.commit()
    return RedirectResponse(f"/regia/{comp_id}", status_code=303)


@router.post("/{comp_id}/display/{display_id}/elimina")
async def regia_elimina_display(
    request: Request, comp_id: int, display_id: int, db: Session = Depends(get_db)
):
    comp = db.get(Competition, comp_id)
    if not comp:
        raise HTTPException(status_code=404)
    disp = db.get(Display, display_id)
    if not disp or disp.competition_id != comp_id:
        raise HTTPException(status_code=404)
    if disp.is_public:
        return RedirectResponse(f"/regia/{comp_id}?errore={quote('Il display pubblico non si può eliminare: lo usano l’account del display pubblico e le squadre.')}",
                                status_code=303)
    db.delete(disp)
    db.commit()
    collegamenti.dimentica(display_id)
    return RedirectResponse(f"/regia/{comp_id}", status_code=303)


@router.post("/{comp_id}/display/{display_id}/scala")
async def regia_set_scala(
    request: Request,
    comp_id: int,
    display_id: int,
    scale: int = Form(...),
    db: Session = Depends(get_db),
):
    comp = db.get(Competition, comp_id)
    if not comp:
        raise HTTPException(status_code=404)
    disp = db.get(Display, display_id)
    if not disp or disp.competition_id != comp_id:
        raise HTTPException(status_code=404)
    disp.text_scale = max(1, min(SCALA_MAX, scale))
    db.commit()
    return RedirectResponse(f"/regia/{comp_id}", status_code=303)


@router.post("/{comp_id}/display/{display_id}/interno")
async def regia_set_interno(
    request: Request,
    comp_id: int,
    display_id: int,
    interno: str = Form(""),
    db: Session = Depends(get_db),
):
    """Schermo interno: ignora l'oscuramento (classifica e punteggi sempre visibili)."""
    comp = db.get(Competition, comp_id)
    if not comp:
        raise HTTPException(status_code=404)
    disp = db.get(Display, display_id)
    if not disp or disp.competition_id != comp_id:
        raise HTTPException(status_code=404)
    if disp.is_public and interno:
        return RedirectResponse(f"/regia/{comp_id}?errore={quote('Il display pubblico non può essere interno: lo vedono anche le squadre.')}",
                                status_code=303)
    disp.internal = bool(interno)
    db.commit()
    return RedirectResponse(f"/regia/{comp_id}", status_code=303)


ROTAZIONE_SECONDI = (3, 3600)


@router.post("/{comp_id}/display/{display_id}/schermate")
async def regia_schermate_pubbliche(request: Request, comp_id: int, display_id: int, db: Session = Depends(get_db)):
    """Display pubblico: schermate tra cui sceglie chi lo apre (anche nessuna: allora vede solo il messaggio)."""
    disp = db.get(Display, display_id)
    if not disp or disp.competition_id != comp_id:
        raise HTTPException(status_code=404)
    if not disp.is_public:
        raise HTTPException(status_code=400, detail="Solo il display pubblico ha le schermate a scelta")
    scelte = (await request.form()).getlist("viste")
    disp.public_views_json = json.dumps([v for v in VISTE_PUBBLICHE if v in scelte])
    db.commit()
    return RedirectResponse(f"/regia/{comp_id}", status_code=303)


@router.post("/{comp_id}/messaggio")
async def regia_messaggio(
    request: Request,
    comp_id: int,
    titolo: str = Form(""),
    testo: str = Form(""),
    mostra: str = Form(""),
    db: Session = Depends(get_db),
):
    """Testo della vista "Messaggio" (uguale per tutti i display della gara). Con mostra=pubblici la vista
    Messaggio va su tutti i display non interni, anche quelli con le viste alternate (l'alternanza si
    ferma); gli schermi interni (es. sala dello staff) restano come sono."""
    comp = db.get(Competition, comp_id)
    if not comp:
        raise HTTPException(status_code=404)
    titolo = " ".join(titolo.split())[:MESSAGGIO_TITOLO_MAX]
    righe = [r.rstrip() for r in testo.replace("\r\n", "\n").split("\n")]
    testo = "\n".join(righe).strip()[:MESSAGGIO_TESTO_MAX]
    comp.message_title = titolo or None
    comp.message_text = testo or None
    if mostra == "pubblici":
        for disp in comp.displays:
            if disp.internal:
                continue
            disp.current_view = "message"
            disp.rotation_enabled = False
    db.commit()
    return RedirectResponse(f"/regia/{comp_id}#messaggio", status_code=303)


@router.post("/{comp_id}/display/{display_id}/rotazione")
async def regia_set_rotazione(
    request: Request,
    comp_id: int,
    display_id: int,
    rotazione: str = Form(""),
    viste: list[str] = Form([]),
    secondi: str = Form(""),
    db: Session = Depends(get_db),
):
    """Più viste che si alternano ogni tot secondi (rotazione vuota = una sola vista, come prima)."""
    comp = db.get(Competition, comp_id)
    if not comp:
        raise HTTPException(status_code=404)
    disp = db.get(Display, display_id)
    if not disp or disp.competition_id != comp_id:
        raise HTTPException(status_code=404)
    if not rotazione:
        disp.rotation_enabled = False
    else:
        scelte = [v for v in VIEWS if v in viste and v != "test"]  # nell'ordine delle viste
        try:
            sec = int(secondi)
        except ValueError:
            sec = 0
        if len(scelte) < 2:
            return RedirectResponse(f"/regia/{comp_id}?errore={quote('Per alternare le viste sceglierne almeno due.')}",
                                    status_code=303)
        if not ROTAZIONE_SECONDI[0] <= sec <= ROTAZIONE_SECONDI[1]:
            return RedirectResponse(f"/regia/{comp_id}?errore={quote(f'Indicare ogni quanti secondi cambiare vista (da {ROTAZIONE_SECONDI[0]} a {ROTAZIONE_SECONDI[1]}).')}",
                                    status_code=303)
        disp.rotation_enabled = True
        disp.rotation_views_json = json.dumps(scelte)
        disp.rotation_seconds = sec
    db.commit()
    return RedirectResponse(f"/regia/{comp_id}", status_code=303)


@router.post("/{comp_id}/rivela")
async def regia_rivela(request: Request, comp_id: int, db: Session = Depends(get_db)):
    comp = db.get(Competition, comp_id)
    if not comp:
        raise HTTPException(status_code=404)
    num_teams = len([t for t in comp.final_ranking or [] if not t["is_guest"]])
    insieme = comp.rivelate_insieme(num_teams)
    if comp.revealed_positions < insieme:  # le posizioni basse compaiono tutte insieme
        comp.revealed_positions = insieme
    elif comp.revealed_positions < num_teams:  # le prime una alla volta
        comp.revealed_positions += 1
    db.commit()
    return RedirectResponse(f"/regia/{comp_id}", status_code=303)


@router.post("/{comp_id}/rivela-indietro")
async def regia_rivela_indietro(request: Request, comp_id: int, db: Session = Depends(get_db)):
    """Annulla l'ultimo "Rivela": nasconde di nuovo l'ultima posizione, oppure tutte quelle scoperte insieme."""
    comp = db.get(Competition, comp_id)
    if not comp:
        raise HTTPException(status_code=404)
    num_teams = len([t for t in comp.final_ranking or [] if not t["is_guest"]])
    if comp.revealed_positions > comp.rivelate_insieme(num_teams):
        comp.revealed_positions -= 1
    else:
        comp.revealed_positions = 0
    db.commit()
    return RedirectResponse(f"/regia/{comp_id}", status_code=303)


@router.post("/{comp_id}/rivela-reset")
async def regia_rivela_reset(request: Request, comp_id: int, db: Session = Depends(get_db)):
    comp = db.get(Competition, comp_id)
    if not comp:
        raise HTTPException(status_code=404)
    comp.revealed_positions = 0
    db.commit()
    return RedirectResponse(f"/regia/{comp_id}", status_code=303)
