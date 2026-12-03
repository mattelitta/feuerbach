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
try:
    from playwright.sync_api import sync_playwright
except ImportError:
    sync_playwright = None
    skip("Playwright non installato: XSS nel browser non verificata (resta il controllo sul codice)")
if sync_playwright:
    ESCA = '<img src=x onerror="window.__xss=(window.__xss||0)+1">'
    req("/admin/gara/1")  # crea il display pubblico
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
st, _, _ = r(opener(), "/accesso", {"username": "x", "password": "y", "next": "/"})
check("una richiesta normale passa ancora", st == 401)

u1, p1, _ = squadre[0]
pub = db("SELECT username, password_plain FROM accounts WHERE competition_id=1 AND kind='pubblico'")[0]
sq, st = entra(u1, p1)
check("account della squadra 01: accesso", st == 303)
check("firma dell'elenco di tutte le gare negata agli account di gara", r(sq, "/inserimento/api/firma")[0] == 403)

req("/admin/gara/1/avvia", {})
for path in ("/inserimento/1/../../admin/", "/inserimento/%2e%2e/admin/", "/display/..%2fadmin%2f",
             "/inserimento/1/..%5c..%5cadmin", "/static/..%2f..%2fgdm%2fauth.py", "/static/../gdm/auth.py"):
    st, h, corpo = r(sq, path)
    check(f"percorso con «..» ({path}): niente Admin né file del programma",
          st in (303, 400, 403, 404) and "Nuova gara" not in corpo and "pbkdf2" not in corpo, str(st))

st, _, _ = r(sq, "/inserimento/1/soluzione", {"team_number": "01", "problem_number": "01", "answer": "４２"})
check("risposta con cifre non ASCII (４２) rifiutata come non valida",
      db("SELECT COUNT(*) FROM submissions WHERE answer NOT GLOB '[0-9][0-9][0-9][0-9]'")[0][0] == 0)
for numero in ("²", "9" * 5000):
    st, h, _ = r(sq, "/inserimento/1/soluzione", {"team_number": numero, "problem_number": "01", "answer": "1"})
    check(f"numero di squadra strano ({numero[:6]}…): messaggio d'errore, non un errore del server",
          st == 303 and "errore=" in h.get("location", ""), str(st))

# il display pubblico mostra un messaggio: il server non deve inviare punteggi né griglia
pub_disp = db("SELECT id FROM displays WHERE competition_id=1 AND is_public=1")[0][0]
risposta1 = db("SELECT answer FROM problems WHERE competition_id=1 AND number=1")[0][0]
r(sq, "/inserimento/1/soluzione", {"team_number": "01", "problem_number": "01", "answer": risposta1})
api = f"/display/api/1/schermo/{pub_disp}/stato"
for vista in ("message", "test", "problem_values", "final_ranking"):
    req(f"/regia/1/display/{pub_disp}/vista", {"view": vista})
    d = json.loads(r(sq, api)[2])
    check(f"display pubblico sulla vista «{vista}»: nessuna squadra né risolutori nei dati",
          d["view"] == vista and d["teams"] == [] and all(p["num_solvers"] is None for p in d["problems"]))
req(f"/regia/1/display/{pub_disp}/vista", {"view": "ranking"})
d = json.loads(r(sq, api)[2])
check("display pubblico sulla classifica: punti totali sì, dettaglio per problema e risolutori no",
      d["teams"] and all("total" in t and "problem_contributions" not in t and "problem_solved" not in t
                         for t in d["teams"]) and all(p["num_solvers"] is None for p in d["problems"]))
req(f"/regia/1/display/{pub_disp}/vista", {"view": "matrix"})
d = json.loads(r(sq, api)[2])
check("display pubblico sulla griglia: il dettaglio c'è (è quello che mostra)",
      d["teams"] and all("problem_solved" in t for t in d["teams"]) and d["problems"][0]["num_solvers"] is not None)

# host falso, anche come indirizzo HTTPS
conn = http.client.HTTPSConnection(REMOTE_IP, TLS_PORT, context=tls_context(), timeout=10)
conn.request("GET", "/inserimento/", headers={"Host": "attaccante.example"})
check("nome del server falso anche su HTTPS: rifiutato", conn.getresponse().status == 400)
conn.close()

finish()
