"""Pagina Backup dell'Admin: elenco dei backup, esportazione, importazione (con i conflitti) e ripristino.
Solo sul computer server, come il resto dell'Admin. La logica sta in gdm/backup.py.

Le operazioni sui file (esportare, controllare, analizzare e importare un file anche di centinaia di MB) girano in
un thread (asyncio.to_thread): nel ciclo del server fermerebbero per secondi display e inserimenti di tutti."""
import asyncio
import logging
import os
import secrets
import tempfile
from datetime import datetime
from pathlib import Path
from urllib.parse import quote

from fastapi import APIRouter, Depends, File, HTTPException, Request, UploadFile
from fastapi.responses import FileResponse, HTMLResponse, RedirectResponse
from fastapi.templating import Jinja2Templates
from sqlalchemy.orm import Session
from starlette.background import BackgroundTask

from gdm import auth, backup, formato
from gdm.cache import state_cache
from gdm.database import get_db
from gdm.models import Competition
from gdm.paths import TEMPLATES_DIR

log = logging.getLogger(__name__)
router = APIRouter()
templates = Jinja2Templates(directory=TEMPLATES_DIR)
formato.registra(templates)

MAX_CARICAMENTO = 500 * 1024 * 1024  # un backup di molte gare resta comunque sotto pochi MB


def _solo_locale(request: Request):
    if not auth.is_local(request):
        raise HTTPException(status_code=403, detail="Admin accessibile solo in locale")


def _torna(esito: str | None = None, errore: str | None = None) -> RedirectResponse:
    query = f"?esito={quote(esito)}" if esito else (f"?errore={quote(errore)}" if errore else "")
    return RedirectResponse(f"/admin/backup{query}", status_code=303)


async def _scarica_temporaneo(crea, nome: str) -> FileResponse:
    """Crea un file temporaneo (in un thread), lo manda al browser e poi lo cancella."""
    fd, tmp = tempfile.mkstemp(suffix=".db")
    os.close(fd)
    percorso = Path(tmp)
    await asyncio.to_thread(crea, percorso)
    return FileResponse(percorso, filename=nome, media_type="application/octet-stream",
                        background=BackgroundTask(percorso.unlink, missing_ok=True))


@router.get("", response_class=HTMLResponse)
async def pagina(request: Request, db: Session = Depends(get_db)):
    _solo_locale(request)
    gare = db.query(Competition).order_by(Competition.created_at.desc()).all()
    return templates.TemplateResponse(request, "admin/backup.html", {
        "request": request, "elenco": backup.elenco(), "gare": gare, "cartella": backup.BACKUP_DIR,
        "recenti": backup.RECENTI, "quarto": backup.QUARTO_D_ORA,
    })


@router.get("/esporta-tutto")
async def esporta_tutto(request: Request):
    _solo_locale(request)
    nome = f"Feuerbach - tutte le gare {datetime.now():%Y-%m-%d}.db"
    return await _scarica_temporaneo(lambda p: backup.esporta(p, None, tipo="tutte le gare"), nome)


@router.get("/esporta")
async def esporta_scelta(request: Request, gara: int, db: Session = Depends(get_db)):
    """Esportazione della gara scelta nell'elenco della pagina Backup."""
    return await esporta_gara(request, gara, db)


@router.get("/esporta/{comp_id}")
async def esporta_gara(request: Request, comp_id: int, db: Session = Depends(get_db)):
    _solo_locale(request)
    comp = db.get(Competition, comp_id)
    if not comp:
        raise HTTPException(status_code=404)
    return await _scarica_temporaneo(lambda p: backup.esporta(p, [comp_id]), f"{backup.nome_gara(comp)}.db")


@router.get("/scarica")
async def scarica(request: Request, f: str):
    _solo_locale(request)
    try:
        percorso = backup.risolvi(f)
    except backup.ErroreImportazione as e:
        return _torna(errore=str(e))
    return FileResponse(percorso, filename=percorso.name, media_type="application/octet-stream")


@router.post("/importa")
async def importa_file(request: Request, file: UploadFile = File(...)):
    """Primo passo dell'importazione: il file caricato viene controllato e messo in attesa delle scelte."""
    _solo_locale(request)
    backup.STAGING.mkdir(parents=True, exist_ok=True)
    tmp = backup.STAGING / f"caricamento-{secrets.token_hex(6)}.tmp"
    try:
        letti = 0
        with open(tmp, "wb") as out:
            while blocco := await file.read(1024 * 1024):
                letti += len(blocco)
                if letti > MAX_CARICAMENTO:
                    return _torna(errore="Il file è troppo grande per essere un backup di Feuerbach.")
                await asyncio.to_thread(out.write, blocco)
        if letti == 0:
            return _torna(errore="Scegliere un file da importare.")
        codice = await asyncio.to_thread(backup.prepara, tmp)
    except backup.ErroreImportazione as e:
        return _torna(errore=str(e))
    finally:
        tmp.unlink(missing_ok=True)
    return RedirectResponse(f"/admin/backup/importa/{codice}", status_code=303)


@router.post("/ripristina")
async def ripristina(request: Request):
    """Ripristinare un backup è importarlo: si passa alla stessa pagina delle scelte."""
    _solo_locale(request)
    form = await request.form()
    try:
        codice = await asyncio.to_thread(backup.prepara, backup.risolvi(str(form.get("f", ""))))
    except backup.ErroreImportazione as e:
        return _torna(errore=str(e))
    return RedirectResponse(f"/admin/backup/importa/{codice}", status_code=303)


@router.get("/importa/{codice}", response_class=HTMLResponse)
async def scelte(request: Request, codice: str, db: Session = Depends(get_db)):
    _solo_locale(request)
    try:
        gare, meta = await asyncio.to_thread(backup.analizza, backup.file_in_attesa(codice), db)
    except backup.ErroreImportazione as e:
        return _torna(errore=str(e))
    return templates.TemplateResponse(request, "admin/importa.html", {
        "request": request, "codice": codice, "gare": gare, "meta": meta,
        "creato": _ora_locale(meta.get("creato_utc")),
    })


def _ora_locale(iso_utc: str | None) -> str:
    if not iso_utc:
        return ""
    try:
        d = datetime.fromisoformat(iso_utc)
    except ValueError:
        return ""
    from datetime import timezone
    return d.replace(tzinfo=timezone.utc).astimezone().strftime("%d/%m/%Y %H:%M")


@router.post("/importa/{codice}")
async def conferma(request: Request, codice: str, db: Session = Depends(get_db)):
    _solo_locale(request)
    form = await request.form()
    scelte = {}
    for chiave, valore in form.items():
        if chiave.startswith("gara-") and formato.solo_cifre(chiave[5:]):
            scelte[int(chiave[5:])] = str(valore)
    try:
        esito = await asyncio.to_thread(backup.importa, codice, scelte, db)
    except backup.ErroreImportazione as e:
        return RedirectResponse(f"/admin/backup/importa/{codice}?errore={quote(str(e))}", status_code=303)
    for comp_id in esito.id_toccati:
        state_cache.invalidate(comp_id)
    auth.svuota_cache()  # account sostituiti: i loro dispositivi rifanno l'accesso
    return _torna(esito=esito.messaggio() or "Nessuna gara importata.")


@router.post("/importa/{codice}/annulla")
async def annulla(request: Request, codice: str):
    _solo_locale(request)
    try:
        backup.file_in_attesa(codice).unlink(missing_ok=True)
    except backup.ErroreImportazione:
        pass
    return _torna(esito="Importazione annullata.")
