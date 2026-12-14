import asyncio
import ipaddress
import logging
import re
import socket
import time
from contextlib import asynccontextmanager
from urllib.parse import quote, urlsplit

from fastapi import Depends, FastAPI, Form, Request
from fastapi.responses import FileResponse, HTMLResponse, JSONResponse, PlainTextResponse, RedirectResponse
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates
from sqlalchemy.orm import Session

from gdm import auth
from gdm import backup
from gdm import formato
from gdm import tempo
from gdm.database import get_db, init_db, SessionLocal
from gdm.paths import STATIC_DIR, TEMPLATES_DIR
from gdm.routers import admin, inserimento, regia, display
from gdm.routers import accessi as accessi_router
from gdm.routers import backup as backup_router

log = logging.getLogger(__name__)


@asynccontextmanager
async def lifespan(app: FastAPI):
    init_db()
    # Prima del ciclo (che riscrive il battito): le gare rimaste in corso riprendono dal minuto raggiunto.
    db = SessionLocal()
    try:
        recovered = tempo.recover_after_restart(db)
        if recovered:
            log.warning("Riprese %s gare rimaste in corso alla chiusura del programma", recovered)
        auth.pulizia_inattivita(db)  # programma rimasto spento a lungo: prima che qualcuno possa collegarsi
    finally:
        db.close()
    asyncio.create_task(broadcast_loop())
    asyncio.create_task(backup_loop())
    yield


# Niente pagine automatiche di FastAPI (/docs, /redoc, /openapi.json): nessuno le usa e sarebbero percorsi in più
# senza controlli propri (con BadHost, sotto, si aprivano dalla rete senza password).
app = FastAPI(lifespan=lifespan, docs_url=None, redoc_url=None, openapi_url=None)
app.mount("/static", StaticFiles(directory=STATIC_DIR), name="static")
templates = Jinja2Templates(directory=TEMPLATES_DIR)
formato.registra(templates)

app.include_router(backup_router.router, prefix="/admin/backup")
app.include_router(accessi_router.router, prefix="/admin")
app.include_router(admin.router, prefix="/admin")
app.include_router(inserimento.router, prefix="/inserimento")
app.include_router(regia.router, prefix="/regia")
app.include_router(display.router, prefix="/display")


PAGINA_BLOCCATO = (
    '<!doctype html><html lang="it"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width">'
    '<title>Dispositivo bloccato</title></head><body style="font-family:system-ui,sans-serif;max-width:32rem;'
    'margin:4rem auto;padding:0 1rem;color:#0f172a"><h1 style="font-size:1.4rem">Dispositivo bloccato</h1>'
    "<p>L'Admin ha bloccato questo dispositivo: non può collegarsi al programma della gara. "
    "Per essere sbloccati rivolgersi allo staff.</p></body></html>")


@app.middleware("http")
async def access_gate(request: Request, call_next):
    """Dispositivi non locali: accesso con la password (una sessione per dispositivo), poi solo
    le aree permesse dal ruolo della sessione (vedi auth.session_allows)."""
    local = auth.is_local(request)
    request.state.is_local = local
    request.state.session = None
    # Il percorso che il router eseguirà davvero (scope), mai request.url.path: Starlette lo ricostruisce
    # dall'intestazione Host, che un attaccante sceglie (BadHost, CVE-2026-48710).
    path = request.scope["path"]
    query = request.scope.get("query_string", b"").decode("latin-1")
    if not local and auth.bloccato(auth.client_ip(request)):
        # Dispositivo bloccato dall'Admin: nessuna pagina, nemmeno quella di accesso, finché non viene sbloccato
        return HTMLResponse(PAGINA_BLOCCATO, status_code=403)
    if local or path in ("/accesso", "/favicon.ico") or path.startswith("/static/"):
        return await call_next(request)
    session = auth.get_session(request)
    if session is None:
        if path.startswith("/display/api/") or path.endswith("/stato"):
            return JSONResponse({"detail": "Accesso richiesto"}, status_code=401)
        target = path + (f"?{query}" if query else "")
        nxt = f"?next={quote(target)}" if request.method == "GET" and path not in ("/", "/esci") else ""
        return RedirectResponse(f"/accesso{nxt}", status_code=303)
    request.state.session = session
    if path == "/esci":
        return await call_next(request)
    permission = auth.permission_for_path(path)
    if permission is not None and auth.session_allows(session, permission, path):
        return await call_next(request)
    return RedirectResponse(auth.home_for(session), status_code=303)


@app.middleware("http")
async def device_cookie(request: Request, call_next):
    """Assegna a ogni browser un identificativo stabile (per filtrare le sue consegne)."""
    device = request.cookies.get(auth.DEVICE_COOKIE, "")
    is_new = not auth.valid_device_id(device)
    if is_new:
        device = auth.new_device_id()
    request.state.device_id = device
    response = await call_next(request)
    if is_new:
        response.set_cookie(auth.DEVICE_COOKIE, device, max_age=auth.DEVICE_COOKIE_MAX_AGE,
                            httponly=True, samesite="strict", secure=request.url.scheme == "https")
    return response


def _allowed_host(hostname: str) -> bool:
    """Nomi con cui si può raggiungere il server: un indirizzo IP, localhost o il nome del computer.
    Rifiutare gli altri nomi blocca il "DNS rebinding" (un sito che si spaccia per il server)."""
    if not hostname:
        return False
    try:
        ipaddress.ip_address(hostname.strip("[]"))
        return True
    except ValueError:
        pass
    name = socket.gethostname().lower()
    return hostname.lower() in ("localhost", name, f"{name}.local")


# Intestazione Host: un nome (lettere, cifre, punti, trattini) o un indirizzo IPv6 tra parentesi, e la porta.
# Nient'altro: Starlette (< 1.0.1) unisce Host e percorso per ricostruire request.url, e un Host come
# "server:8443/static/x?" spostava il percorso visto dai controlli (BadHost, CVE-2026-48710).
_HOST = re.compile(r"(?:\[(?P<ip6>[0-9A-Fa-f:.]+)\]|(?P<nome>[A-Za-z0-9.-]{1,253}))(?::\d{1,5})?")


def _host(request: Request) -> tuple[str, str] | None:
    """(intestazione Host, nome del server) se l'intestazione è fatta come deve, altrimenti None."""
    host = request.headers.get("host")
    m = _HOST.fullmatch(host) if host else None
    if m is None:
        return None
    return host.lower(), (m.group("ip6") or m.group("nome")).lower()


_SECURITY_HEADERS = {
    "X-Frame-Options": "DENY",                                  # nessuna pagina dentro un'altra (clickjacking)
    "Content-Security-Policy": "frame-ancestors 'none'",
    "X-Content-Type-Options": "nosniff",
    "Referrer-Policy": "same-origin",
}


def _pagina_esistente(scope) -> bool:
    """Il percorso corrisponde a una pagina del programma (o a /static, dove il file può comunque mancare)?"""
    from starlette.routing import Match
    return any(route.matches(scope)[0] != Match.NONE for route in app.router.routes)


@app.middleware("http")
async def security(request: Request, call_next):
    """Primo controllo di ogni richiesta (è il middleware più esterno).

    - Gli altri dispositivi usano solo HTTPS: sulla porta HTTP ricevono soltanto il rimando
      all'indirizzo HTTPS (senza contenuti, e i cookie di accesso lì non vengono inviati).
    - Nome del server ammesso solo se è un indirizzo IP, localhost o il nome del computer.
    - Moduli inviati da un'altra origine rifiutati (protezione CSRF, oltre ai cookie SameSite).
    - Intestazioni di sicurezza e niente cache per pagine e dati.
    """
    scheme, path = request.scope["scheme"], request.scope["path"]
    query = request.scope.get("query_string", b"").decode("latin-1")
    host = _host(request)
    remoto = not auth.is_local(request)
    if host is None:
        # Host costruito male (con un percorso, spazi…): nessun browser lo manda, è il trucco BadHost
        if remoto:
            auth.blocca_automatico(auth.client_ip(request), "intestazione Host costruita apposta")
        return PlainTextResponse("Indirizzo non valido", status_code=400)
    if not _allowed_host(host[1]):  # nome sconosciuto: può essere un errore di battitura, niente blocco
        return PlainTextResponse("Indirizzo non valido", status_code=400)
    # Nessun indirizzo del programma contiene "\" o caratteri di controllo. In /static niente ":" (flussi NTFS)
    # né "//": su Windows "\\computer\cartella" fa collegare il server in SMB a un altro computer prima di
    # ogni controllo (CVE-2026-48818, Starlette < 1.1.0), con la sua impronta NTLM e un thread fermo a lungo.
    # I browser trasformano "\" in "/" e non mandano caratteri di controllo: chi li manda costruisce le richieste
    # apposta, e il dispositivo viene bloccato.
    if "\\" in path or any(ord(c) < 32 or ord(c) == 127 for c in path):
        if remoto:
            auth.blocca_automatico(auth.client_ip(request), "indirizzo con «\\» o caratteri di controllo")
        return PlainTextResponse("Indirizzo non valido", status_code=400)
    if path.startswith("/static/") and (":" in path or "//" in path):
        if remoto:
            auth.blocca_automatico(auth.client_ip(request), "percorso di rete o di sistema in /static")
        return PlainTextResponse("Non trovato", status_code=404)
    if scheme == "http" and not auth.is_local(request):
        https_port = getattr(request.app.state, "https_port", None)
        if https_port is None:
            return PlainTextResponse("Collegarsi con l'indirizzo HTTPS mostrato dal programma.", status_code=403)
        nome = host[1] if ":" not in host[1] else f"[{host[1]}]"
        target = f"https://{nome}:{https_port}{quote(path)}" + (f"?{query}" if query else "")
        return RedirectResponse(target, status_code=301 if request.method == "GET" else 307)
    if request.method not in ("GET", "HEAD", "OPTIONS"):
        origin = request.headers.get("origin") or request.headers.get("referer")
        if origin:
            o = urlsplit(origin)
            if origin != "null" and (o.scheme, o.netloc.lower()) != (scheme, host[0]):
                auth.events.add(f"{auth.client_ip(request)}: richiesta da un'altra origine rifiutata ({o.netloc})")
                return PlainTextResponse("Richiesta da un'altra origine rifiutata", status_code=403)
            if origin == "null":
                return PlainTextResponse("Richiesta da un'altra origine rifiutata", status_code=403)
    response = await call_next(request)
    # Esplorazione: percorsi che non sono pagine del programma (a chi non ha fatto l'accesso si risponde con il
    # rimando all'accesso, non con 404, quindi conta il percorso e non solo la risposta)
    if (remoto and (response.status_code == 404 or not _pagina_esistente(request.scope))
            and auth.esploratore.non_trovata(auth.client_ip(request))):
        auth.blocca_automatico(auth.client_ip(request),
                               f"{auth.EsploratoreDiPagine.MAX} pagine inesistenti in pochi minuti (esplorazione)")
    for k, v in _SECURITY_HEADERS.items():
        response.headers.setdefault(k, v)
    if not path.startswith("/static/"):
        response.headers.setdefault("Cache-Control", "no-store")
    return response


class LimiteCorpo:
    """Gli altri dispositivi inviano solo moduli piccoli (accesso, risposte, jolly): una richiesta più grande di
    MAX byte viene rifiutata (413) prima di essere letta tutta. Senza questo limite chiunque nella rete, anche
    senza password, potrebbe esaurire la memoria del server con una sola richiesta enorme (anche inviata a pezzi,
    senza Content-Length). Il computer server non ha limiti qui: carica backup e loghi (con i loro controlli).
    È il primo strato dell'applicazione (aggiunto per ultimo): legge il corpo e lo ripassa agli altri.

    Dai dispositivi in rete anche: niente moduli multipart (servono solo per caricare file, cosa che fa solo
    l'Admin; il loro analizzatore ha avuto più problemi noti, es. CVE-2026-40347) e moduli con al massimo
    MAX_CAMPI campi, senza ";" come separatore. I moduli del programma ne hanno 2-5; uno da 60 KB con 31000 campi
    teneva fermo il server per 0,1-0,3 s, e separati da ";" l'analisi diventava quadratica (CVE-2026-53539)."""
    MAX = 16 * 1024
    MAX_CAMPI = 20

    def __init__(self, app):
        self.app = app
        self._segnalate: dict[str, float] = {}  # indirizzo -> ultimo evento (uno al minuto, non uno per richiesta)

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http" or (scope.get("client") or ("",))[0] in auth.LOOPBACK:
            return await self.app(scope, receive, send)
        intestazioni = dict(scope.get("headers") or [])
        tipo = intestazioni.get(b"content-type", b"").split(b";")[0].strip().lower()
        if tipo.startswith(b"multipart/"):
            return await self._rifiuta(scope, receive, send, 415, "Invio di file non permesso da questo dispositivo")
        lunghezza = intestazioni.get(b"content-length")
        if lunghezza is not None and (not lunghezza.isdigit() or int(lunghezza) > self.MAX):
            return await self._rifiuta(scope, receive, send)
        messaggi, letti = [], 0
        while True:
            m = await receive()
            messaggi.append(m)
            if m["type"] != "http.request" or not m.get("more_body"):
                break
            letti += len(m.get("body", b""))
            if letti > self.MAX:
                return await self._rifiuta(scope, receive, send)
        if sum(len(m.get("body", b"")) for m in messaggi) > self.MAX:
            return await self._rifiuta(scope, receive, send)
        if tipo == b"application/x-www-form-urlencoded":
            corpo = b"".join(m.get("body", b"") for m in messaggi)
            if b";" in corpo or corpo.count(b"&") >= self.MAX_CAMPI:  # i browser scrivono ";" come %3B
                return await self._rifiuta(scope, receive, send, 400, "Modulo non valido")

        async def rilegge():
            return messaggi.pop(0) if messaggi else await receive()
        await self.app(scope, rilegge, send)

    async def _rifiuta(self, scope, receive, send, stato: int = 413, testo: str = "Richiesta troppo grande"):
        ip = (scope.get("client") or ("",))[0]
        adesso = time.monotonic()
        if adesso - self._segnalate.get(ip, -60.0) >= 60:
            if len(self._segnalate) > 1000:
                self._segnalate.clear()
            self._segnalate[ip] = adesso
            auth.events.add(f"{ip}: richiesta rifiutata ({testo.lower()}, {scope.get('path', '')})")
        # Le pagine del programma mandano dalla rete solo moduli piccoli, senza file né ";", con pochi campi: chi
        # manda altro costruisce le richieste apposta (sovraccarico, difetti noti degli analizzatori). Bloccato.
        auth.blocca_automatico(ip, f"richiesta costruita apposta: {testo.lower()}")
        await PlainTextResponse(testo, status_code=stato, headers={"Connection": "close"})(scope, receive, send)


app.add_middleware(LimiteCorpo)


class LimiteFrequenza:
    """Gli altri dispositivi fanno al massimo RITMO richieste al secondo (con una scorta di SCORTA): una pagina
    aperta ne fa una ogni 1-2 secondi. Chi ne manda di più (anche una squadra con il suo account) riceve 429 subito,
    senza database né calcoli: altrimenti una raffica di richieste terrebbe occupato il server e rallenterebbe
    display e inserimenti di tutti durante la gara. Contano anche i file statici (una pagina ne chiede una decina:
    la scorta basta), perché li legge un thread del server. Escluso il computer server."""
    RITMO, SCORTA = 20.0, 100.0

    def __init__(self, app):
        self.app = app
        self._secchi: dict[str, tuple[float, float]] = {}  # indirizzo -> (gettoni, ultimo aggiornamento)
        self._segnalate: dict[str, float] = {}

    async def __call__(self, scope, receive, send):
        ip = (scope.get("client") or ("",))[0]
        if scope["type"] != "http" or ip in auth.LOOPBACK:
            return await self.app(scope, receive, send)
        adesso = time.monotonic()
        gettoni, prima = self._secchi.get(ip, (self.SCORTA, adesso))
        gettoni = min(self.SCORTA, gettoni + (adesso - prima) * self.RITMO)
        if len(self._secchi) > 10000:
            self._secchi.clear()
        if gettoni < 1:
            self._secchi[ip] = (gettoni, adesso)
            if adesso - self._segnalate.get(ip, -60.0) >= 60:
                if len(self._segnalate) > 1000:
                    self._segnalate.clear()
                self._segnalate[ip] = adesso
                auth.events.add(f"{ip}: troppe richieste al secondo, alcune rifiutate")
            return await PlainTextResponse("Troppe richieste: riprovare tra poco", status_code=429,
                                           headers={"Retry-After": "1"})(scope, receive, send)
        self._secchi[ip] = (gettoni - 1, adesso)
        await self.app(scope, receive, send)


app.add_middleware(LimiteFrequenza)


def _safe_next(nxt: str) -> str:
    """Pagina a cui tornare dopo l'accesso: solo un percorso di questo server. Niente "//" o "\\" (un altro
    sito per il browser) né caratteri di controllo (i browser tolgono tabulazioni e a capo: "/\\t/sito")."""
    if (nxt.startswith("/") and not nxt.startswith("//") and "\\" not in nxt
            and not any(ord(c) < 32 or ord(c) == 127 for c in nxt)):
        return nxt
    return "/"


@app.get("/accesso", response_class=HTMLResponse)
async def accesso_form(request: Request, next: str = "/", db: Session = Depends(get_db)):
    return templates.TemplateResponse(request, "accesso.html", {
        "request": request, "next": _safe_next(next), "configured": auth.accesso_configurato(db),
    })


# Verifica delle password (PBKDF2, lenta apposta) in un thread, così il server intanto risponde agli altri. Una
# verifica alla volta per indirizzo, perché controllo dei tentativi e conteggio degli errori restino in fila anche con
# richieste in parallelo; al massimo VERIFICHE_INSIEME in tutto, per non occupare tutti i processori.
VERIFICHE_INSIEME = 4
_verifiche = asyncio.Semaphore(VERIFICHE_INSIEME)
_in_fila: dict[str, asyncio.Lock] = {}


@app.post("/accesso")
async def accesso(
    request: Request, username: str = Form(""), password: str = Form(""), next: str = Form("/"),
    db: Session = Depends(get_db),
):
    nxt = _safe_next(next)
    ip = auth.client_ip(request)

    def rifiuta(errore: str, status: int):
        return templates.TemplateResponse(request, "accesso.html", {
            "request": request, "next": nxt, "configured": auth.accesso_configurato(db), "error": errore,
            "username": username.strip()[:64],
        }, status_code=status)

    attesa = auth.limiter.wait_seconds(ip)
    if attesa:
        return rifiuta(f"Troppi tentativi errati: riprovare tra {attesa} secondi.", 429)
    if request.scope["scheme"] != "https":  # solo il computer server arriva qui senza HTTPS, e non ne ha bisogno
        return RedirectResponse(nxt, status_code=303)
    fila = _in_fila.setdefault(ip, asyncio.Lock())
    async with fila:
        attesa = auth.limiter.wait_seconds(ip)  # di nuovo: intanto un'altra richiesta da qui può aver sbagliato
        if attesa:
            return rifiuta(f"Troppi tentativi errati: riprovare tra {attesa} secondi.", 429)
        async with _verifiche:
            account = await asyncio.to_thread(auth.autentica, db, username, password)
        if account is None:
            auth.limiter.failure(ip)
            auth.events.add(f"{ip}: accesso non riuscito ({username.strip()[:40] or 'senza nome utente'})")
    if not fila.locked() and len(_in_fila) > 1000:
        for chiave in [k for k, v in _in_fila.items() if not v.locked()]:
            del _in_fila[chiave]
    if account is None:
        await asyncio.sleep(1)
        return rifiuta("Nome utente o password errati", 401)
    auth.limiter.success(ip)
    token = auth.create_session(db, request, account)
    auth.events.add(f"{ip}: accesso riuscito come {account.username}")
    # Gli account di gara vanno dritti alla loro pagina (la pagina chiesta, se è permessa, la riapre il gate).
    if account.kind != auth.KIND_ADMIN and nxt in ("/", "/inserimento/", "/display/"):
        nxt = auth.home_for(auth.get_session_info(db, account, token))
    response = RedirectResponse(nxt, status_code=303)
    response.set_cookie(auth.COOKIE_NAME, token, max_age=auth.COOKIE_MAX_AGE,
                        httponly=True, secure=True, samesite="strict", path="/")
    return response


@app.get("/esci")
async def esci(request: Request):
    auth.logout(request)
    response = RedirectResponse("/accesso", status_code=303)
    response.delete_cookie(auth.COOKIE_NAME, path="/", secure=True, httponly=True, samesite="strict")
    return response


async def broadcast_loop():
    """Ogni secondo: battito del server e aggiornamento della cache per le gare in corso.

    Non deve mai fermarsi: un battito fermo con il server acceso verrebbe scambiato
    per una chiusura al riavvio successivo.
    """
    from gdm.models import Competition
    from gdm.database import load_comp_full
    from gdm.engine import compute_state
    from gdm.cache import state_cache
    while True:
        await asyncio.sleep(1)
        db = SessionLocal()
        try:
            tempo.heartbeat(db)
            for comp_id in tempo.end_expired(db):  # allo scadere del tempo la gara termina da sola
                state_cache.invalidate(comp_id)
                log.info("Gara %s terminata allo scadere del tempo", comp_id)
            comp_ids = [
                c.id for c in db.query(Competition.id)
                .filter(Competition.status == "running").all()
            ]
            for comp_id in comp_ids:
                comp = load_comp_full(comp_id, db)
                if comp:
                    prob_states, team_scores = compute_state(comp)
                    state_cache.set(comp_id, (prob_states, team_scores))
        except Exception:
            log.exception("Errore nel ciclo di aggiornamento (si riprova tra un secondo)")
        finally:
            db.close()


def _backup_automatici():
    db = SessionLocal()
    try:
        backup.pianificatore.esegui(db)
        auth.pulizia_inattivita(db)  # 24 ore senza attività dei dispositivi: password cancellata, tutti scollegati
    finally:
        db.close()


async def backup_loop():
    """Ogni 2 secondi: backup a ogni minuto delle gare in corso, backup definitivo delle gare terminate,
    pulizia all'archiviazione (vedi backup.py); password e accessi cancellati dopo 24 ore senza attività
    (vedi auth.py). In un thread, per non fermare le pagine mentre scrive."""
    while True:
        await asyncio.sleep(2)
        try:
            await asyncio.to_thread(_backup_automatici)
        except Exception:
            log.exception("Errore nei backup automatici (si riprova tra poco)")


@app.get("/favicon.ico", include_in_schema=False)
async def favicon():
    """Icona chiesta dai browser in automatico (le pagine indicano anche la versione SVG)."""
    return FileResponse(STATIC_DIR / "favicon.ico", media_type="image/x-icon")


@app.get("/", response_class=HTMLResponse)
async def root(request: Request):
    return templates.TemplateResponse(request, "index.html", {"request": request})


if __name__ == "__main__":
    from gdm import server
    server.run(server.create_servers(app))
