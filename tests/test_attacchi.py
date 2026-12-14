"""Attacchi simulati (penetration test): ogni controllo prova un attacco e verifica che non riesca.

- Backup malevoli: account "admin" nascosti in un file da importare, logo con un tipo di file non immagine,
  viste, trigger e colonne calcolate (codice che il database eseguirebbe leggendo il file).
- Fogli CSV: formule nascoste dietro un carattere invisibile (tabulazione, a capo).
- Display: nomi di squadre, città e problemi con codice HTML (XSS) nel viewer.
- Accesso: stesso tempo di risposta con nomi utente esistenti e inesistenti (niente elenco dei nomi a tentativi).
- Dispositivi in rete: richieste enormi (anche "a pezzi") rifiutate prima di essere lette, firma dell'elenco delle
  gare negata agli account di gara, display pubblico che riceve solo i dati della vista che mostra,
  risposte con cifre non ASCII rifiutate, percorsi con ".." e nomi del server falsi.
"""
import http.client
import json
import re
import sqlite3
import sys
import time
import urllib.parse
import urllib.request
from urllib.parse import unquote

from _util import APP, BASE, REMOTE, REMOTE_IP, TLS_PORT, check, db, finish, opener, req, skip, tls_context
from gdm import auth, backup as B

# ============================================================================================
# 1. File: backup malevoli (li importa l'Admin, ma il file può arrivare da chiunque)
# ============================================================================================
B.GARE.mkdir(parents=True, exist_ok=True)
esportato = urllib.request.urlopen(BASE + "/admin/backup/esporta/1").read()


def file_malevolo(nome: str, *sql, params=()) -> str:
    """Un file esportato dal programma, modificato con le istruzioni SQL indicate. Ritorna il nome relativo."""
    p = B.GARE / nome
    p.write_bytes(esportato)
    c = sqlite3.connect(p)
    for i, s in enumerate(sql):
        c.execute(s, params[i] if i < len(params) else ())
    c.commit()
    c.close()
    return p.relative_to(B.BACKUP_DIR).as_posix()


def ripristina(relativo: str, scelta: str = "entrambe") -> str:
    """Ripristino del file come gara a sé; ritorna l'errore mostrato all'Admin ("" se importato)."""
    st, h, _ = req("/admin/backup/ripristina", {"f": relativo})
    loc = h.get("location", "")
    if "errore=" in loc:
        return unquote(loc)
    st, h, _ = req(loc, {"gara-1": scelta})
    loc = unquote(h.get("location", ""))
    return loc if "errore=" in loc else ""


SALT = "00" * 16
HASH = auth._hash("intruso-123", SALT)
gare_prima = db("SELECT max(id) FROM competitions")[0][0]
errore = ripristina(file_malevolo(
    "con-admin.db",
    "INSERT INTO accounts (username, kind, competition_id, password_salt, password_hash, password_plain, created_at) "
    "VALUES ('intruso', 'admin', 1, ?, ?, 'intruso-123', CURRENT_TIMESTAMP)",
    "INSERT INTO accounts (username, kind, competition_id, password_plain, team_ids_json, created_at) "
    "VALUES ('Nome Strano!', 'squadre', 1, 'Abel-Cubo-1234', '[1]', CURRENT_TIMESTAMP)",
    "UPDATE competitions SET logo = ?, logo_type = 'text/html', logo_version = 'abc'",
    params=((SALT, HASH), (), (b"<script>alert(1)</script>",))))
nuova = db("SELECT max(id) FROM competitions")[0][0]
check("backup con un account «admin» nascosto: la gara si importa, ma senza account con accesso completo",
      not errore and nuova != gare_prima
      and db("SELECT COUNT(*) FROM accounts WHERE kind NOT IN ('pubblico', 'squadre') AND competition_id IS NOT NULL")[0][0] == 0
      and db("SELECT COUNT(*) FROM accounts WHERE kind='admin'")[0][0] == 1, errore)
check("...e nessun account importato con una password cifrata (quelle di gara sono leggibili)",
      db(f"SELECT COUNT(*) FROM accounts WHERE competition_id={nuova} AND password_hash IS NOT NULL")[0][0] == 0)
nomi = [u for (u,) in db(f"SELECT username FROM accounts WHERE competition_id={nuova}")]
check("nomi utente importati non validi sostituiti con nomi validi (minuscole, cifre, - . _)",
      nomi and all(re.fullmatch(r"[a-z0-9][a-z0-9._-]{1,63}", u) for u in nomi), str(nomi))
st, h, corpo = req(f"/display/logo/{nuova}?v=abc")
check("logo importato con un tipo non immagine (text/html): non servito come pagina",
      st == 404 or (h.get("content-type", "").startswith("image/") and "sandbox" in h.get("content-security-policy", "")),
      f"{st} {h.get('content-type')}")
check("...e la gara importata non ha logo", db(f"SELECT logo_type FROM competitions WHERE id={nuova}") == [(None,)])

for nome, sql, cosa in (
    ("con-vista.db", ["ALTER TABLE teams RENAME TO squadre_vere",
                      "CREATE VIEW teams AS WITH RECURSIVE c(x) AS (SELECT 1 UNION ALL SELECT x + 1 FROM c LIMIT 50000) "
                      "SELECT x AS id, 1 AS competition_id, x AS number, 'v' AS name, '' AS city, 0 AS is_guest FROM c"],
     "una vista al posto di una tabella (potrebbe calcolare all'infinito)"),
    ("con-trigger.db", ["CREATE TRIGGER t AFTER UPDATE ON competitions BEGIN DELETE FROM teams; END"], "un trigger"),
    ("con-colonna-calcolata.db", ["ALTER TABLE teams ADD COLUMN x BLOB AS (zeroblob(1000)) VIRTUAL"],
     "una colonna calcolata"),
):
    prima = db("SELECT COUNT(*) FROM competitions")[0][0]
    errore = ripristina(file_malevolo(nome, *sql))
    check(f"backup con {cosa}: rifiutato prima di leggerne i dati",
          "non è un backup" in errore and db("SELECT COUNT(*) FROM competitions")[0][0] == prima, errore or "importato")

# Logo: "bomba di decompressione" (PNG di poche centinaia di KB che dichiara 13000×13000 pixel, più di un GB)
import io  # noqa: E402
import struct  # noqa: E402
import uuid  # noqa: E402
import zlib  # noqa: E402


def png_enorme(lato: int) -> bytes:
    def chunk(t, d):
        return struct.pack(">I", len(d)) + t + d + struct.pack(">I", zlib.crc32(t + d) & 0xffffffff)
    z = zlib.compressobj(9)
    riga = b"\x00" + b"\x7f\x40\x20\xff" * lato
    dati = b"".join(z.compress(riga) for _ in range(lato)) + z.flush()
    return (b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", lato, lato, 8, 6, 0, 0, 0))
            + chunk(b"IDAT", dati) + chunk(b"IEND", b""))


def carica_logo(contenuto: bytes, nome: str) -> str:
    confine = uuid.uuid4().hex
    corpo = (f'--{confine}\r\nContent-Disposition: form-data; name="file"; filename="{nome}"\r\n'
             "Content-Type: application/octet-stream\r\n\r\n").encode() + contenuto + f"\r\n--{confine}--\r\n".encode()
    rq = urllib.request.Request(BASE + "/admin/gara/1/logo", data=corpo, method="POST",
                                headers={"Content-Type": f"multipart/form-data; boundary={confine}"})
    try:
        opener().open(rq, timeout=60)
    except urllib.error.HTTPError as e:
        return unquote(e.headers.get("location", ""))
    return ""


import urllib.error  # noqa: E402
bomba = png_enorme(13000)
t0 = time.time()
esito = carica_logo(bomba, "logo.png")
check("logo PNG da 13000×13000 pixel in un file piccolo: rifiutato prima di decodificarlo",
      len(bomba) < 1024 * 1024 and "troppo grande" in esito and db("SELECT logo_type FROM competitions WHERE id=1") == [(None,)]
      and time.time() - t0 < 5, f"{len(bomba) // 1024} KB, {time.time() - t0:.1f} s, {esito}")
from PIL import Image  # noqa: E402
foto = io.BytesIO()
Image.new("RGB", (7000, 5000), (30, 60, 120)).save(foto, "JPEG", quality=60)
esito = carica_logo(foto.getvalue(), "foto.jpg")
check("una foto JPEG grande (7000×5000, 35 milioni di pixel) è ancora accettata (decodificata già ridotta)",
      "logo_esito" in esito and db("SELECT logo_type FROM competitions WHERE id=1") == [("image/png",)], esito)
req("/admin/gara/1/logo/elimina", {})

# Importazione di un file grande (anche di 150 MB, sotto il limite di 500): il server continua a rispondere
import threading  # noqa: E402

grande_db = B.GARE / "grande.db"
grande_db.write_bytes(esportato)
c = sqlite3.connect(grande_db)
c.execute("CREATE TABLE riempitivo (x BLOB)")
c.execute("WITH RECURSIVE n(i) AS (SELECT 1 UNION ALL SELECT i + 1 FROM n LIMIT 150) "
          "INSERT INTO riempitivo SELECT zeroblob(1000000) FROM n")
c.commit()
c.close()
attese, fine = [], threading.Event()


def sonda():
    while not fine.is_set():
        t = time.time()
        req("/accesso")
        attese.append(time.time() - t)
        time.sleep(0.02)


th = threading.Thread(target=sonda)
th.start()
t0 = time.time()
confine = uuid.uuid4().hex
corpo = (f'--{confine}\r\nContent-Disposition: form-data; name="file"; filename="grande.db"\r\n'
         "Content-Type: application/octet-stream\r\n\r\n").encode() + grande_db.read_bytes() + f"\r\n--{confine}--\r\n".encode()
rq = urllib.request.Request(BASE + "/admin/backup/importa", data=corpo, method="POST",
                            headers={"Content-Type": f"multipart/form-data; boundary={confine}"})
try:
    opener().open(rq, timeout=120)
    dove = ""
except urllib.error.HTTPError as e:
    dove = e.headers.get("location", "")
loc = dove
if "/importa/" in loc:
    st, _, pagina = req(loc)  # analisi del file
    req(loc, {"gara-1": "entrambe"})  # importazione
durata = time.time() - t0
fine.set()
th.join()
del corpo
check("importazione di un file da 150 MB: il server risponde intanto alle altre pagine (al più mezzo secondo)",
      "/importa/" in loc and attese and max(attese) < 0.5,
      f"importazione {durata:.1f} s, attesa massima {max(attese or [0]):.2f} s su {len(attese)} richieste")
grande_db.unlink()

# ============================================================================================
# 2. Fogli CSV: formule nascoste
# ============================================================================================
db("UPDATE teams SET name=?, city=? WHERE competition_id=1 AND number=1", ("\t=HYPERLINK(\"http://x\")", "\r+1+2"))
csv = urllib.request.urlopen(BASE + "/admin/gara/1/dati/classifica.csv").read().decode("utf-8-sig")
check("CSV: un nome che comincia con tabulazione o a capo prima di = + - @ non diventa una formula",
      "'\t=HYPERLINK" in csv and "'\r+1+2" in csv, repr(csv[:300]))

# ============================================================================================
# 3. Display: nomi con codice HTML (XSS)
# ============================================================================================
viewer = (APP / "gdm" / "templates" / "display" / "viewer.html").read_text(encoding="utf-8")
script = viewer.split("<script>", 1)[1]
crudi = [m.group(0) for m in re.finditer(r"(?<!escapeHtml\()\b(?:t|p)\.(?:name|city)\b", script)]
crudi += [m.group(0) for m in re.finditer(r"\$\{state\.view\}", script)]
check("viewer dei display: nomi di squadre, città, problemi e vista sempre passati da escapeHtml", not crudi, str(crudi))

# Nel browser vero (se c'è Playwright): sul computer server il display ha l'accesso completo, quindi uno script
# nel nome di una squadra potrebbe comandare l'Admin.
req("/admin/gara/1")  # crea il display pubblico (serve anche ai controlli che seguono)
try:
    from playwright.sync_api import Error as PlaywrightError, sync_playwright
except ImportError:
    sync_playwright = None
    skip("Playwright non installato: XSS nel browser non verificata (resta il controllo sul codice)")
if sync_playwright:
    with sync_playwright() as pw:
        try:
            pw.chromium.launch().close()
        except PlaywrightError:
            sync_playwright = None
            skip("Chromium per Playwright non installato (py -m playwright install chromium): XSS nel browser "
                 "non verificata (resta il controllo sul codice)")
if sync_playwright:
    ESCA = '<img src=x onerror="window.__xss=(window.__xss||0)+1">'
    disp = db("SELECT id FROM displays WHERE competition_id=1 AND is_public=1")[0][0]
    db("UPDATE teams SET name=?, city=? WHERE competition_id=1 AND number=2", (ESCA + "Eulero", ESCA))
    db("UPDATE problems SET name=? WHERE competition_id=1 AND number=2", (ESCA + "Geometria",))
    eseguiti = {}
    with sync_playwright() as pw:
        browser = pw.chromium.launch()
        pagina = browser.new_page()
        for vista in ("team_list", "ranking", "problem_values", "matrix", ESCA):
            db("UPDATE displays SET current_view=? WHERE id=?", (vista, disp))
            pagina.goto(f"{BASE}/display/1/schermo/{disp}", wait_until="networkidle")
            pagina.wait_for_timeout(300)
            eseguiti[vista[:15]] = (pagina.evaluate("window.__xss || 0"),
                                    pagina.locator("#main-content img[src='x']").count(),
                                    "onerror" in pagina.inner_text("#main-content") or vista == "matrix")
        browser.close()
    check("browser: nomi con codice HTML mostrati come testo in ogni vista, nessuno script eseguito",
          all(n == 0 and img == 0 and testo for n, img, testo in eseguiti.values()), str(eseguiti))
    db("UPDATE displays SET current_view='ranking' WHERE id=?", (disp,))

# Pagine disegnate dal server (Jinja): nomi con codice HTML sempre come testo
SCRIPT = "<script>window.__xss=1</script>"
db("UPDATE teams SET name=?, city=? WHERE competition_id=1 AND number=3", ('"><' + SCRIPT[1:] + "Gauss", "'" + SCRIPT))
db("UPDATE problems SET name=? WHERE competition_id=1 AND number=3", ("</textarea>" + SCRIPT,))
db("UPDATE competitions SET name=?, message_title=?, message_text=? WHERE id=1",
   ("Gara " + SCRIPT, SCRIPT, SCRIPT))
req("/regia/1/display/aggiungi", {"name": "Sala " + SCRIPT})
sala = db("SELECT id FROM displays WHERE competition_id=1 AND is_public=0")[0][0]
pubblico_id = db("SELECT id FROM displays WHERE competition_id=1 AND is_public=1")[0][0]
req("/admin/gara/1/accessi/per-squadra", {})
pagine = ["/admin/", "/admin/gara/1", "/admin/gara/1/modifica", "/admin/gara/1/accessi", "/admin/gara/1/accessi/stampa",
          "/regia/", "/regia/1", "/inserimento/", "/inserimento/1", "/inserimento/1/consegne", "/display/", "/display/1",
          f"/display/1/schermo/{sala}", f"/display/1/schermo/{pubblico_id}", "/admin/backup", "/admin/gara/1/vista/ranking"]
crude = [p for p in pagine if SCRIPT in req(p)[2]]
check("pagine Admin, Regia, Inserimento e Display: nomi di gara, squadre, problemi, display e messaggio come testo",
      not crude, str(crude))
db("UPDATE competitions SET name='Gara di Prova', message_title='', message_text='' WHERE id=1")
db("UPDATE teams SET name='Gauss', city='Roma' WHERE competition_id=1 AND number=3")
db("UPDATE problems SET name='Combinatoria' WHERE competition_id=1 AND number=3")

# Admin, Regia, Accessi e Backup rifiutano un dispositivo in rete anche da soli, senza il middleware di accesso
import asyncio  # noqa: E402
from fastapi import FastAPI  # noqa: E402
from gdm.routers import accessi as r_accessi, admin as r_admin, backup as r_backup, regia as r_regia  # noqa: E402

nudo = FastAPI()  # i router senza i middleware di main.py
nudo.include_router(r_backup.router, prefix="/admin/backup")
nudo.include_router(r_accessi.router, prefix="/admin")
nudo.include_router(r_admin.router, prefix="/admin")
nudo.include_router(r_regia.router, prefix="/regia")


def chiama_da(ip: str, metodo: str, path: str) -> int:
    stato = {}

    async def receive():
        return {"type": "http.request", "body": b"", "more_body": False}

    async def send(m):
        if m["type"] == "http.response.start":
            stato["s"] = m["status"]
    scope = {"type": "http", "method": metodo, "path": path, "raw_path": path.encode(), "query_string": b"",
             "headers": [(b"host", b"127.0.0.1")], "client": (ip, 50000), "server": ("127.0.0.1", 80),
             "scheme": "http", "root_path": "", "http_version": "1.1", "app": nudo}
    asyncio.run(nudo(scope, receive, send))
    return stato.get("s", 0)


percorsi = [("GET", "/regia/"), ("GET", "/regia/1"), ("POST", "/regia/1/rivela"), ("POST", "/regia/1/messaggio"),
            ("GET", "/admin/"), ("POST", "/admin/gara/1/termina"), ("GET", "/admin/gara/1/accessi/stampa"),
            ("GET", "/admin/backup")]
da_rete = {p: chiama_da("10.0.0.99", m, p) for m, p in percorsi}
check("router di Admin, Regia, Accessi e Backup: 403 a un dispositivo in rete anche senza il middleware",
      all(s == 403 for s in da_rete.values()), str(da_rete))
check("...e il computer server li apre", chiama_da("127.0.0.1", "GET", "/regia/1") == 200)

# Cifre "strane" ("²" è una cifra per str.isdigit(), ma int() la rifiuta) nei moduli dell'Admin: mai un errore 500
gare_prima = db("SELECT COUNT(*) FROM competitions")[0][0]
strane = {
    "elenco problemi (numero e risposta)": req("/admin/gara/1/problemi/anteprima", {"testo": "²;Algebra;1\n5;Geo;²"})[0],
    "elenco squadre (numero)": req("/admin/gara/1/squadre/anteprima", {"testo": "²;Squadra;Città"})[0],
    "qualificate": req("/admin/crea", {"name": "X", "threshold_minute": "60", "blackout_minute": "80",
                                       "qualificazione": "1", "num_qualified": "²"})[0],
    "minuti per le domande": req("/admin/crea", {"name": "X", "threshold_minute": "60", "blackout_minute": "80",
                                                 "questions_minutes": "²"})[0],
    "squadre di un account": req("/admin/gara/1/accessi/nuovo", {"username": "", "squadre": ["²"]})[0],
    "consegna aggiunta (minuti)": req("/inserimento/1/consegne/aggiungi", {"team_id": "1", "problem_id": "1",
                                                                          "answer": "1", "minutes": "²", "seconds": "0"})[0],
}
try:
    st_regia = urllib.request.urlopen(urllib.request.Request(BASE + "/regia/1", headers={"Cookie": "gdm_regia_1=1.²"})).status
except urllib.error.HTTPError as e:
    st_regia = e.code
strane["Regia con il cookie dei display chiusi"] = st_regia
check("cifre come «²» nei moduli dell'Admin, negli elenchi e nei cookie: avviso o pagina, mai un errore del server",
      all(s != 500 for s in strane.values()) and db("SELECT COUNT(*) FROM competitions")[0][0] == gare_prima, str(strane))

# Log del programma (finestra di avvio): con rotazione, non cresce senza limiti; anche stdout/stderr ci finiscono
import logging  # noqa: E402
import launcher  # noqa: E402  (configura il log in dati/gare-di-mate.log della copia di prova)

gestore = next(h for h in logging.getLogger().handlers if isinstance(h, launcher.RotatingFileHandler))
check("log con rotazione: al massimo 10 MB per file e 5 copie",
      gestore.maxBytes == 10 * 1024 * 1024 and gestore.backupCount == 5
      and gestore.baseFilename.endswith("gare-di-mate.log"))
gestore.maxBytes = 4000  # per la prova: ruota dopo 4 KB
uscita = launcher._VersoIlLog(logging.ERROR)
for i in range(200):
    logging.getLogger("uvicorn.access").info('10.0.0.5:1234 - "GET /display/api/1/schermo/1/stato HTTP/1.1" 200')
uscita.write("Traceback finto\nriga due\nsenza a capo")
gestore.flush()
log_dir = launcher.LOG_PATH.parent
dimensioni = sorted(p.stat().st_size for p in log_dir.glob("gare-di-mate.log*"))
testo = "".join(p.read_text(encoding="utf-8") for p in log_dir.glob("gare-di-mate.log*"))
check("200 righe di accessi con un limite di 4 KB: il file ruota, nessun file oltre il limite, al più 6 file",
      launcher.LOG_PATH.with_name("gare-di-mate.log.1").exists() and max(dimensioni) <= 4200 and len(dimensioni) <= 6,
      str(dimensioni))
check("stdout/stderr dell'eseguibile senza console finiscono nel log riga per riga",
      "ERROR output: Traceback finto" in testo and "ERROR output: riga due" in testo and "senza a capo" not in testo)
logging.getLogger().removeHandler(gestore)
gestore.close()

# ============================================================================================
# 4. Accesso: nessun indizio dal tempo di risposta
# ============================================================================================
from gdm.database import SessionLocal  # noqa: E402

req("/admin/gara/1")  # crea display e account pubblici
req("/admin/gara/1/accessi/per-squadra", {})
squadre = db("SELECT username, password_plain, team_ids_json FROM accounts WHERE competition_id=1 AND kind='squadre' "
             "ORDER BY team_ids_json")
conteggi = []
originale = auth._hash
s = SessionLocal()
try:
    for nome, pw in (("nessuno-xyz", "x"), (squadre[0][0], "sbagliata"), (squadre[0][0], squadre[0][1]),
                     ("admin", "sbagliata")):
        chiamate = []
        auth._hash = lambda *a, _c=chiamate: (_c.append(1), originale(*a))[1]
        auth.autentica(s, nome, pw)
        conteggi.append(len(chiamate))
finally:
    auth._hash = originale
    s.close()
check("accesso: lo stesso calcolo per nomi utente inesistenti, account di gara e admin (tempo uguale)",
      len(set(conteggi)) == 1, str(conteggi))

# Blocco globale provocato di proposito (4 indirizzi × 5 errori): chi non ha sbagliato entra ancora
L = auth.LoginLimiter()
L.success("10.0.0.50")  # un tablet entrato prima della gara
for i in range(4):
    for _ in range(5):
        L.failure(f"10.0.0.{i + 1}")
L.failure("10.0.0.50")  # anche un errore di battitura del tablet
check("blocco globale attivo dopo 20 errori da 4 indirizzi", L.global_locked_until > time.monotonic())
check("...ma un dispositivo nuovo senza errori e uno già entrato possono ancora entrare",
      L.wait_seconds("10.0.0.99") == 0 and L.wait_seconds("10.0.0.50") == 0)
L.failure("10.0.0.98")
check("...mentre un indirizzo nuovo che sbaglia ha un solo tentativo (chi cambia indirizzo non va avanti)",
      L.wait_seconds("10.0.0.98") > 0 and L.wait_seconds("10.0.0.1") > 0)

# ============================================================================================
# 5. Dispositivi in rete
# ============================================================================================
if not REMOTE:
    skip("nessun indirizzo secondario: attacchi dai dispositivi in rete saltati")
    finish()
    sys.exit(0)


def r(op, path, data=None):
    return req(path, data, op=op, base=REMOTE)


def entra(username, password):
    op = opener()
    st, h, _ = r(op, "/accesso", {"username": username, "password": password, "next": "/"})
    return op, st


def grande(path, byte, chunked=False, cookie=""):
    """POST di `byte` byte dal dispositivo in rete; ritorna lo stato (o "chiusa" se il server chiude)."""
    conn = http.client.HTTPSConnection(REMOTE_IP, TLS_PORT, context=tls_context(), timeout=30)
    headers = {"Content-Type": "application/x-www-form-urlencoded", "Origin": REMOTE}
    if cookie:
        headers["Cookie"] = cookie
    try:
        if chunked:
            pezzi = (b"a" * 65536 for _ in range(byte // 65536))
            conn.request("POST", path, body=pezzi, headers=headers, encode_chunked=True)
        else:
            conn.request("POST", path, body=b"username=" + b"a" * byte, headers=headers)
        return conn.getresponse().status
    except (ConnectionError, OSError):
        return "chiusa"
    finally:
        conn.close()


t0 = time.time()
st = grande("/accesso", 8 * 1024 * 1024)
check("richiesta enorme (8 MB) alla pagina di accesso, senza essere entrati: rifiutata (413)", st in (413, "chiusa"),
      f"{st} in {time.time() - t0:.1f} s")
st = grande("/accesso", 8 * 1024 * 1024, chunked=True)
check("...anche inviata a pezzi senza Content-Length", st in (413, "chiusa"), str(st))
home = req("/admin/")[2]
check("richieste costruite apposta: il dispositivo viene bloccato in automatico, con il motivo",
      r(opener(), "/accesso")[0] == 403 and "Bloccato in automatico" in home and "richiesta troppo grande" in home)
req("/admin/dispositivi/sblocca", {"ip": REMOTE_IP})
st, _, _ = r(opener(), "/accesso", {"username": "x", "password": "y", "next": "/"})
check("sbloccato dall'Admin: una richiesta normale passa ancora", st == 401)
for _ in range(3):
    grande("/accesso", 200 * 1024)
eventi = req("/admin/")[2].count("richiesta rifiutata (richiesta troppo grande")
check("richieste troppo grandi segnalate tra gli eventi una volta al minuto (non riempiono l'elenco)", eventi == 1, str(eventi))
req("/admin/dispositivi/sblocca", {"ip": REMOTE_IP})

# redirect dopo l'accesso: solo pagine del server, nessuna intestazione aggiunta
for nxt in ("//attaccante.example/", "/\\attaccante.example", "https://attaccante.example", "/%5Cattaccante.example",
            "\t//attaccante.example", "/\t/attaccante.example", "/inserimento/\r\nSet-Cookie: x=1"):
    op = opener()
    st, h, corpo = r(op, "/accesso", {"username": squadre[0][0], "password": squadre[0][1], "next": nxt})
    loc = h.get("location", "")
    # (i browser non decodificano %5C e %09 in un percorso: "/%5Csito" resta una pagina del server)
    check(f"accesso con next={nxt!r}: si resta sul server", st == 303 and loc.startswith("/")
          and not loc.startswith(("//", "/\\")) and not re.search(r"[\x00-\x1f\\]", loc)
          and "x=1" not in (h.get("set-cookie") or ""), loc)
    st, _, corpo = r(op, "/accesso?next=" + urllib.parse.quote(nxt))
    campo = re.search(r'name="next" value="([^"]*)"', corpo)
    valore = campo.group(1) if campo else ""
    check("...e il modulo di accesso lo riporta solo come percorso del server",
          valore.startswith("/") and not valore.startswith(("//", "/\\")) and "\n" not in valore, valore)

u1, p1, _ = squadre[0]
pub_disp = db("SELECT id FROM displays WHERE competition_id=1 AND is_public=1")[0][0]
pub = db("SELECT username, password_plain FROM accounts WHERE competition_id=1 AND kind='pubblico'")[0]
sq, st = entra(u1, p1)
check("account della squadra 01: accesso", st == 303)
check("firma dell'elenco di tutte le gare negata agli account di gara", r(sq, "/inserimento/api/firma")[0] == 403)
altre_password = [p for (p,) in db("SELECT password_plain FROM accounts WHERE password_plain IS NOT NULL AND username != ?", (u1,))]
db("UPDATE competitions SET team_history_visible=1 WHERE id=1")
visto = "".join(r(sq, p)[2] for p in ("/inserimento/1", "/inserimento/1/stato", "/inserimento/1/consegne",
                                       f"/display/1/schermo/{pub_disp}", f"/display/api/1/schermo/{pub_disp}/stato"))
check("le pagine di una squadra non contengono le password degli altri account",
      altre_password and not any(p in visto for p in altre_password))
db("UPDATE competitions SET team_history_visible=0 WHERE id=1")

# un'altra gara (id indovinati): niente
req("/admin/gara/1/copia", {})
gara2 = db("SELECT max(id) FROM competitions")[0][0]
req(f"/admin/gara/{gara2}")
pub2 = db(f"SELECT id FROM displays WHERE competition_id={gara2} AND is_public=1")[0][0]
db(f"UPDATE competitions SET team_history_visible=1 WHERE id={gara2}")
altre = {
    "logo": r(sq, f"/display/logo/{gara2}")[0],
    "display": r(sq, f"/display/{gara2}/schermo/{pub2}")[0],
    "api": r(sq, f"/display/api/{gara2}/schermo/{pub2}/stato")[0],
    "api, display di un'altra gara sotto la propria": r(sq, f"/display/api/1/schermo/{pub2}/stato")[0],
    "stato": r(sq, f"/inserimento/{gara2}/stato")[0],
    "storico": r(sq, f"/inserimento/{gara2}/consegne")[0],
    "jolly": r(sq, f"/inserimento/{gara2}/jolly", {"team_number": "01", "problem_number": "01"})[0],
    "risposta": r(sq, f"/inserimento/{gara2}/soluzione", {"team_number": "01", "problem_number": "01", "answer": "1"})[0],
}
check("account di squadra su un'altra gara (logo, display, API, stato, storico, jolly, risposte): sempre rifiutato",
      all(st in (403, 404) for st in altre.values())
      and db(f"SELECT COUNT(*) FROM submissions WHERE competition_id={gara2}")[0][0] == 0, str(altre))

req("/admin/gara/1/avvia", {})
for path in ("/inserimento/1/../../admin/", "/inserimento/%2e%2e/admin/", "/display/..%2fadmin%2f",
             "/inserimento/1/..%5c..%5cadmin", "/static/..%2f..%2fgdm%2fauth.py", "/static/../gdm/auth.py"):
    st, h, corpo = r(sq, path)
    check(f"percorso con «..» ({path}): niente Admin né file del programma",
          st in (303, 400, 403, 404) and "Nuova gara" not in corpo and "pbkdf2" not in corpo, str(st))
# "..%5c" è un «\\»: nessun browser lo manda, quindi il dispositivo è stato bloccato in automatico (e scollegato)
check("percorsi costruiti apposta: dispositivo bloccato in automatico e scollegato",
      r(opener(), "/accesso")[0] == 403 and r(sq, "/inserimento/1")[0] == 403)
req("/admin/dispositivi/sblocca", {"ip": REMOTE_IP})
sq, st = entra(u1, p1)
check("sbloccato dall'Admin: la squadra rientra", st == 303)

st, _, _ = r(sq, "/inserimento/1/soluzione", {"team_number": "01", "problem_number": "01", "answer": "４２"})
check("risposta con cifre non ASCII (４２) rifiutata come non valida",
      db("SELECT COUNT(*) FROM submissions WHERE answer NOT GLOB '[0-9][0-9][0-9][0-9]'")[0][0] == 0)
for numero in ("²", "9" * 5000):
    st, h, _ = r(sq, "/inserimento/1/soluzione", {"team_number": numero, "problem_number": "01", "answer": "1"})
    check(f"numero di squadra strano ({numero[:6]}…): messaggio d'errore, non un errore del server",
          st == 303 and "errore=" in h.get("location", ""), str(st))

# display pubblico: ogni dispositivo sceglie la schermata, e il server invia solo i dati di quella
risposta1 = db("SELECT answer FROM problems WHERE competition_id=1 AND number=1")[0][0]
r(sq, "/inserimento/1/soluzione", {"team_number": "01", "problem_number": "01", "answer": risposta1})
req(f"/regia/1/display/{pub_disp}/schermate",
    {"viste": ["ranking", "team_list", "problem_values", "competition_status", "matrix", "final_ranking", "message"]})


api = f"/display/api/1/schermo/{pub_disp}/stato"


def pubblico(vista):
    return json.loads(r(sq, f"/display/api/1/schermo/{pub_disp}/stato?vista={vista}")[2])


for vista in ("message", "problem_values", "final_ranking"):
    d = pubblico(vista)
    valori = vista == "problem_values"
    check(f"display pubblico sulla vista «{vista}»: nessuna squadra né risolutori nei dati"
          + (", valori dei problemi sì" if valori else ", nemmeno i valori dei problemi"),
          d["view"] == vista and d["teams"] == [] and bool(d["problems"]) == valori
          and all(p["num_solvers"] is None for p in d["problems"]))
d = pubblico("test")
check("display pubblico: la vista di prova non si può chiedere (si riceve la prima permessa)", d["view"] == "ranking")
d = pubblico("ranking")
check("display pubblico sulla classifica: punti totali sì, dettaglio per problema e risolutori no",
      d["teams"] and all("total" in t and "problem_contributions" not in t and "problem_solved" not in t
                         for t in d["teams"]) and all(p["num_solvers"] is None for p in d["problems"]))
d = pubblico("matrix")
check("display pubblico sulla griglia: il dettaglio c'è (è quello che mostra)",
      d["teams"] and all("problem_solved" in t for t in d["teams"]) and d["problems"][0]["num_solvers"] is not None)
req(f"/regia/1/display/{pub_disp}/schermate", {"viste": ["ranking", "message"]})
d = pubblico("matrix")
check("display pubblico: una schermata non permessa dalla Regia non si ottiene chiedendola (niente dettaglio)",
      d["view"] == "ranking" and all("problem_solved" not in t for t in d["teams"]))

# jolly scelto dopo aver visto (dal display) se una risposta consegnata era giusta
team1 = db("SELECT id FROM teams WHERE competition_id=1 AND number=1")[0][0]


def jolly_sq(problema):
    st, h, _ = r(sq, "/inserimento/1/jolly", {"team_number": "01", "problem_number": problema})
    return unquote(h.get("location", ""))


def jolly_ora():
    righe = db("SELECT p.number FROM jolly_choices j JOIN problems p ON p.id = j.problem_id WHERE j.team_id=?", (team1,))
    return righe[0][0] if righe else None


check("squadra: jolly su un problema già consegnato (01) rifiutato", "già consegnato" in jolly_sq("01") and jolly_ora() is None)
check("squadra: jolly su un problema non consegnato (02); poi non si cambia più (si sceglie una volta sola)",
      "errore" not in jolly_sq("02") and "una volta sola" in jolly_sq("03") and jolly_ora() == 2)
r(sq, "/inserimento/1/soluzione", {"team_number": "01", "problem_number": "02", "answer": "1"})
check("squadra: neanche dopo una consegna il jolly si sposta", "una volta sola" in jolly_sq("04") and jolly_ora() == 2)
check("squadra: ripetere la stessa scelta non è un errore", "errore" not in jolly_sq("02") and jolly_ora() == 2)
req("/inserimento/1/jolly", {"team_number": "01", "problem_number": "01"})
check("lo staff dal computer server (o l'admin) resta libero di correggere il jolly", jolly_ora() == 1)

# il telefono di una squadra che guarda il display pubblico non diventa "lo schermo in sala" per la Regia
db("UPDATE displays SET ip_address='192.0.2.10', last_seen=NULL WHERE id=?", (pub_disp,))
r(sq, f"/display/1/schermo/{pub_disp}")
r(sq, api)
check("squadra sul display pubblico: ultimo contatto e indirizzo del display non cambiano, la Regia non la elenca",
      db("SELECT ip_address, last_seen FROM displays WHERE id=?", (pub_disp,)) == [("192.0.2.10", None)]
      and REMOTE_IP not in req("/regia/1")[2])
pd, st = entra(pub[0], pub[1])
r(pd, api)
check("...l'account del display pubblico sì (è il PC del proiettore)",
      db("SELECT ip_address FROM displays WHERE id=?", (pub_disp,)) == [(REMOTE_IP,)])

# raffica di richieste da un account di squadra (su una connessione sola, come farebbe un attaccante)
cookie_sq = "; ".join(f"{c.name}={c.value}" for h in sq.handlers if isinstance(h, urllib.request.HTTPCookieProcessor)
                      for c in h.cookiejar)
conn = http.client.HTTPSConnection(REMOTE_IP, TLS_PORT, context=tls_context(), timeout=10)
stati = []
t0 = time.time()
for _ in range(400):
    conn.request("GET", api, headers={"Cookie": cookie_sq})
    risp = conn.getresponse()
    risp.read()
    stati.append(risp.status)
durata = time.time() - t0
conn.close()
t1 = time.time()
locale = req(f"/display/api/1/schermo/{pub_disp}/stato")[0]
check("raffica di 400 richieste da un account di squadra: oltre la scorta rifiutate subito (429)",
      stati.count(429) > 100 and stati[:50].count(200) == 50, f"{stati.count(200)} ok, {stati.count(429)} rifiutate in {durata:.1f} s")
check("...il computer server non ne risente", locale == 200 and time.time() - t1 < 1)
time.sleep(1.5)
ritmo = [r(sq, api)[0] for _ in range(3) if not time.sleep(0.5)]
check("...e al ritmo di una pagina (2 al secondo) la squadra torna a ricevere i dati", ritmo == [200, 200, 200], str(ritmo))

# X-Forwarded-For con un server avviato su un computer dove FORWARDED_ALLOW_IPS=* (variabile letta da uvicorn)
import os  # noqa: E402
import socket  # noqa: E402
import subprocess  # noqa: E402


def porta_libera():
    with socket.socket() as s:
        s.bind(("0.0.0.0", 0))
        return s.getsockname()[1]


p_http, p_https = porta_libera(), porta_libera()
altro = subprocess.Popen([sys.executable, "-m", "gdm.server", "--http-port", str(p_http), "--https-port", str(p_https)],
                         cwd=APP, env={**os.environ, "FORWARDED_ALLOW_IPS": "*"},
                         stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
try:
    for _ in range(80):
        try:
            urllib.request.urlopen(f"http://127.0.0.1:{p_http}/accesso", timeout=1)
            break
        except Exception:
            time.sleep(0.25)
    conn = http.client.HTTPSConnection(REMOTE_IP, p_https, context=tls_context(), timeout=10)
    conn.request("GET", "/admin/", headers={"X-Forwarded-For": "127.0.0.1"})
    risposta = conn.getresponse()
    check("X-Forwarded-For: 127.0.0.1 da un dispositivo in rete (anche con FORWARDED_ALLOW_IPS=*): niente Admin",
          risposta.status in (303, 401, 403) and "Nuova gara" not in risposta.read().decode(), str(risposta.status))
    conn.close()
finally:
    altro.kill()
    altro.wait()

# host falso, anche come indirizzo HTTPS
conn = http.client.HTTPSConnection(REMOTE_IP, TLS_PORT, context=tls_context(), timeout=10)
conn.request("GET", "/inserimento/", headers={"Host": "attaccante.example"})
check("nome del server falso anche su HTTPS: rifiutato", conn.getresponse().status == 400)
conn.close()

finish()
