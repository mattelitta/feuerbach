"""Accessi di una gara (pagina Admin, solo sul computer server): account del display pubblico e account delle
squadre, con le password leggibili, la creazione di un account per squadra e la stampa delle credenziali.
La logica degli account sta in gdm/account.py, i controlli di accesso in gdm/auth.py."""
from urllib.parse import quote

from fastapi import APIRouter, Depends, Form, HTTPException, Request
from fastapi.responses import HTMLResponse, RedirectResponse
from fastapi.templating import Jinja2Templates
from sqlalchemy import func
from sqlalchemy.orm import Session

from gdm import account, auth, formato
from gdm.database import get_db
from gdm.models import AccessSession, Account, Competition
from gdm.paths import TEMPLATES_DIR

router = APIRouter()
templates = Jinja2Templates(directory=TEMPLATES_DIR)
formato.registra(templates)


def _solo_locale(request: Request):
    if not auth.is_local(request):
        raise HTTPException(status_code=403, detail="Admin accessibile solo in locale")


def _comp(db: Session, comp_id: int) -> Competition:
    comp = db.get(Competition, comp_id)
    if not comp:
        raise HTTPException(status_code=404)
    return comp


def _account(db: Session, comp_id: int, acc_id: int) -> Account:
    a = db.get(Account, acc_id)
    if a is None or a.competition_id != comp_id:
        raise HTTPException(status_code=404)
    return a


def _torna(comp_id: int, esito: str | None = None, errore: str | None = None) -> RedirectResponse:
    query = f"?esito={quote(esito)}" if esito else (f"?errore={quote(errore)}" if errore else "")
    return RedirectResponse(f"/admin/gara/{comp_id}/accessi{query}", status_code=303)


def _squadre_scelte(comp: Competition, squadre: list[str]) -> list[int]:
    validi = {t.id for t in comp.teams}
    return sorted({int(s) for s in squadre if formato.solo_cifre(s) and int(s) in validi})


def _indirizzo(request: Request) -> str:
    return f"https://{auth.get_local_ip()}:{getattr(request.app.state, 'https_port', None) or 8443}"


def _dati(request: Request, db: Session, comp: Competition) -> dict:
    ids = [a.id for a in comp.accounts]
    collegati = dict(db.query(AccessSession.account_id, func.count(AccessSession.id))
                     .filter(AccessSession.account_id.in_(ids)).group_by(AccessSession.account_id).all()) if ids else {}
    squadre_per_id = {t.id: t for t in comp.teams}
    di_squadre = [a for a in comp.accounts if a.kind == auth.KIND_SQUADRE]

    def ordine(a):
        numeri = [squadre_per_id[t].number for t in a.team_ids if t in squadre_per_id]
        return (min(numeri) if numeri else 10 ** 6, a.username)

    coperte = account.squadre_coperte(comp)
    return {
        "request": request, "comp": comp, "archiviata": comp.is_archived(),
        "pubblico": next((a for a in comp.accounts if a.kind == auth.KIND_PUBBLICO), None),
        "account_squadre": sorted(di_squadre, key=ordine),
        "squadre": sorted(comp.teams, key=lambda t: t.number), "squadre_per_id": squadre_per_id,
        "scoperte": [t for t in sorted(comp.teams, key=lambda t: t.number) if t.id not in coperte],
        "collegati": collegati, "indirizzo": _indirizzo(request),
    }


@router.get("/gara/{comp_id}/accessi", response_class=HTMLResponse)
async def accessi(request: Request, comp_id: int, db: Session = Depends(get_db)):
    _solo_locale(request)
    comp = _comp(db, comp_id)
    if not comp.is_archived():
        account.assicura_pubblico(db, comp)
    return templates.TemplateResponse(request, "admin/accessi.html", _dati(request, db, comp))


@router.get("/gara/{comp_id}/accessi/stampa", response_class=HTMLResponse)
async def stampa(request: Request, comp_id: int, db: Session = Depends(get_db)):
    """Credenziali da stampare e ritagliare: una scheda per account."""
    _solo_locale(request)
    comp = _comp(db, comp_id)
    return templates.TemplateResponse(request, "admin/accessi_stampa.html", _dati(request, db, comp))


def _modificabile(comp: Competition) -> str | None:
    return ("La gara è archiviata: gli account non funzionano finché non viene de-archiviata."
            if comp.is_archived() else None)


@router.post("/gara/{comp_id}/accessi/nuovo")
async def nuovo(request: Request, comp_id: int, username: str = Form(""), squadre: list[str] = Form([]),
                db: Session = Depends(get_db)):
    _solo_locale(request)
    comp = _comp(db, comp_id)
    if errore := _modificabile(comp):
        return _torna(comp_id, errore=errore)
    scelte = _squadre_scelte(comp, squadre)
    if not scelte:
        return _torna(comp_id, errore="Scegliere almeno una squadra per il nuovo account.")
    if username.strip():
        nome = account.nome_valido(username)
        if nome is None:
            return _torna(comp_id, errore="Nome utente non valido: da 2 a 40 caratteri tra lettere minuscole, cifre, "
                                          "punto, trattino e trattino basso.")
        if db.query(Account).filter(Account.username == nome).first():
            return _torna(comp_id, errore=f"Il nome utente «{nome}» è già usato da un altro account.")
    else:
        prima = next(t for t in comp.teams if t.id == scelte[0])
        nome = account.nome_libero(db, prima.name, prima.number) if len(scelte) == 1 else account.nome_libero(db, "squadre")
    a = Account(username=nome, kind=auth.KIND_SQUADRE, password_plain=account.nuova_password())
    a.team_ids = scelte
    comp.accounts.append(a)
    db.commit()
    return _torna(comp_id, esito=f"Account «{nome}» creato.")


@router.post("/gara/{comp_id}/accessi/per-squadra")
async def per_squadra(request: Request, comp_id: int, db: Session = Depends(get_db)):
    _solo_locale(request)
    comp = _comp(db, comp_id)
    if errore := _modificabile(comp):
        return _torna(comp_id, errore=errore)
    n = account.per_ogni_squadra(db, comp)
    return _torna(comp_id, esito=f"{n} account creati, uno per squadra." if n > 1 else
                  "1 account creato." if n == 1 else "Tutte le squadre hanno già un account.")


@router.post("/gara/{comp_id}/accessi/elimina-squadre")
async def elimina_squadre(request: Request, comp_id: int, db: Session = Depends(get_db)):
    _solo_locale(request)
    comp = _comp(db, comp_id)
    da_eliminare = [a for a in comp.accounts if a.kind == auth.KIND_SQUADRE]
    for a in da_eliminare:
        auth.revoke_account(db, a.id)
        db.delete(a)
    db.commit()
    return _torna(comp_id, esito=f"Eliminati {len(da_eliminare)} account delle squadre.")


@router.post("/gara/{comp_id}/accessi/{acc_id}/squadre")
async def cambia_squadre(request: Request, comp_id: int, acc_id: int, squadre: list[str] = Form([]),
                         db: Session = Depends(get_db)):
    _solo_locale(request)
    comp = _comp(db, comp_id)
    a = _account(db, comp_id, acc_id)
    if a.kind != auth.KIND_SQUADRE:
        raise HTTPException(status_code=400)
    scelte = _squadre_scelte(comp, squadre)
    if not scelte:
        return _torna(comp_id, errore="Un account delle squadre deve avere almeno una squadra (per toglierle tutte, "
                                      "eliminarlo).")
    a.team_ids = scelte
    db.commit()
    auth.svuota_cache()  # le nuove squadre valgono subito per i dispositivi già collegati
    return _torna(comp_id, esito=f"Squadre dell'account «{a.username}» aggiornate.")


@router.post("/gara/{comp_id}/accessi/{acc_id}/password")
async def rigenera(request: Request, comp_id: int, acc_id: int, db: Session = Depends(get_db)):
    _solo_locale(request)
    comp = _comp(db, comp_id)
    if errore := _modificabile(comp):
        return _torna(comp_id, errore=errore)
    a = _account(db, comp_id, acc_id)
    a.password_plain = account.nuova_password()
    n = auth.revoke_account(db, a.id)
    db.commit()
    return _torna(comp_id, esito=f"Nuova password per «{a.username}»" + (f": {n} dispositivi scollegati." if n else "."))


@router.post("/gara/{comp_id}/accessi/{acc_id}/scollega")
async def scollega(request: Request, comp_id: int, acc_id: int, db: Session = Depends(get_db)):
    _solo_locale(request)
    a = _account(db, comp_id, acc_id)
    n = auth.revoke_account(db, a.id)
    db.commit()
    return _torna(comp_id, esito=f"«{a.username}»: {n} dispositivi scollegati.")


@router.post("/gara/{comp_id}/accessi/{acc_id}/elimina")
async def elimina(request: Request, comp_id: int, acc_id: int, db: Session = Depends(get_db)):
    _solo_locale(request)
    a = _account(db, comp_id, acc_id)
    if a.kind == auth.KIND_PUBBLICO:
        return _torna(comp_id, errore="L'account del display pubblico non si elimina (si può cambiarne la password).")
    auth.revoke_account(db, a.id)
    nome = a.username
    db.delete(a)
    db.commit()
    return _torna(comp_id, esito=f"Account «{nome}» eliminato.")
