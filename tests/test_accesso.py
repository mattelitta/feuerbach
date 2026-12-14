"""Password di accesso e permessi dei dispositivi in rete (Inserimento e Display sì, Admin e Regia no)."""
import sys
import time

from _util import REMOTE, check, finish, opener, req, skip

if not REMOTE:
    skip("nessun indirizzo secondario per simulare un dispositivo in rete")
    sys.exit(0)

remote = opener()
local = opener()


def r(path, data=None):
    return req(path, data, op=remote, base=REMOTE)


st, h, _ = r("/inserimento/")
check("remoto senza cookie -> pagina di accesso", st == 303 and h["location"].startswith("/accesso?next=/inserimento/"))
st, _, b = r("/accesso")
check("password non impostata -> messaggio", st == 200 and "non è ancora configurato" in b)
check("pagina di accesso: tasto del tema sì, 'Esci' no", 'id="tasto-tema"' in b and 'href="/esci"' not in b)
import urllib.request as _ur  # noqa: E402  (l'icona è binaria: niente req(), che decodifica il testo)
from _util import tls_context  # noqa: E402
with _ur.build_opener(_ur.HTTPSHandler(context=tls_context())).open(REMOTE + "/favicon.ico", timeout=10) as ico:
    check("favicon raggiungibile anche senza accesso (pagina di login)", ico.status == 200)
st, _, css = r("/static/css/scuro.css")
check("foglio della modalità scura raggiungibile anche senza accesso", st == 200 and "html.scuro" in css)
st, _, _ = r("/display/api/1/schermo/1/stato")
check("API display senza cookie -> 401", st == 401)
st, _, b = req("/", op=local)
check("il computer server passa e vede Admin", st == 200 and 'href="/admin/"' in b)
st, h, _ = r("/admin/password-accesso", {"password": "segreta della gara 123"})
check("un remoto non può impostare la password", st == 303 and h["location"].startswith("/accesso"))
st, _, _ = req("/admin/password-accesso", {"password": "segreta della gara 123"}, op=local)
check("il computer server imposta la password", st == 303)
pagina = r("/accesso")[2]
check("pagina di accesso: tasto «Mostra» per leggere la password scritta (il campo resta di tipo password)",
      'aria-controls="campo-password"' in pagina and 'id="campo-password" name="password" type="password"' in pagina
      and 'autocomplete="current-password"' in pagina)

t0 = time.time()
st, _, b = r("/accesso", {"username": "admin", "password": "sbagliata", "next": "/inserimento/"})
check("password errata -> 401 con ritardo", st == 401 and "Nome utente o password errati" in b and time.time() - t0 >= 1)
st, h, _ = r("/accesso", {"username": "admin", "password": "segreta della gara 123", "next": "//evil.com"})
check("'next' verso un altro sito neutralizzato", st == 303 and h["location"] == "/")
st, h, _ = r("/accesso", {"username": "admin", "password": "segreta della gara 123", "next": "/inserimento/"})
check("password corretta -> redirect a next", st == 303 and h["location"] == "/inserimento/")

st, h, _ = r("/")
check("remoto: la home porta all'inserimento", st == 303 and h["location"] == "/inserimento/")
st, _, b = r("/inserimento/")
check("remoto: barra con solo Inserimento, Display, Esci",
      st == 200 and 'href="/esci"' in b and 'href="/display/"' in b and 'href="/regia/"' not in b)
req("/regia/1/display/aggiungi", {"name": "Proiettore"}, op=local)
for p in ("/inserimento/1", "/display/", "/display/1", "/display/1/schermo/1"):
    st, _, _ = r(p)
    check(f"remoto apre {p}", st == 200)
st, _, b = r("/display/api/1/schermo/1/stato")
check("remoto: API display con dati", st == 200 and '"view"' in b)
import json  # noqa: E402
from _util import REMOTE_IP as IP_REMOTO  # noqa: E402
schermo = json.loads(b).get("schermo", {}) if st == 200 else {}
check("remoto: la vista di prova mostra il suo indirizzo e l'accesso con cui è collegato (completo)",
      schermo.get("ip") == IP_REMOTO and schermo.get("ruolo") == "admin" and schermo.get("accesso") == "Completo" and schermo.get("utente") == "admin",
      str(schermo))

# --- regia: tutti i dispositivi collegati allo stesso display, e aggiornamento quando uno si collega ---
import re  # noqa: E402
from _util import REMOTE_IP  # noqa: E402
regia = req("/regia/1", op=local)[2]
check("regia: un dispositivo collegato al display, con il suo indirizzo",
      "● Collegato" in regia and REMOTE_IP in regia)
url_firma, firma1 = re.search(r'const URL_FIRMA = "([^"]+)", FIRMA = "([0-9a-f]+)"', regia).groups()
req("/display/api/1/schermo/1/stato", op=local)  # anche il computer server mostra lo stesso display
check("un secondo dispositivo sullo stesso display: la regia si aggiorna (firma cambiata)",
      req(url_firma, op=local)[2] != firma1)
regia = req("/regia/1", op=local)[2]
check("regia: tutti gli indirizzi dei dispositivi sullo stesso display",
      "2 dispositivi collegati" in regia and REMOTE_IP in regia and "127.0.0.1" in regia)
st, _, b = r("/inserimento/api/firma")
check("remoto: firma dell'elenco gare per l'aggiornamento automatico", st == 200 and len(b) == 16)
st, h, _ = r("/admin/api/gara/1/firma")
check("remoto: nessuna firma delle pagine Admin e Regia", st == 303 and "/admin" not in h["location"])
for p in ("/admin/", "/regia/", "/regia/1", "/admin/gara/1/vista/ranking", "/admin/api/gara/1/vista/ranking/stato"):
    st, h, _ = r(p)
    check(f"remoto bloccato su {p}", st == 303 and h["location"] == "/inserimento/")
st, h, _ = r("/regia/1/display/1/vista", {"view": "ranking"})
check("remoto non può cambiare vista dalla regia", st == 303 and h["location"] == "/inserimento/")

req("/admin/password-accesso", {"password": "nuova chiave della gara"}, op=local)
st, _, _ = r("/inserimento/")
check("cambiare password disconnette i dispositivi", st == 303)
r("/accesso", {"username": "admin", "password": "nuova chiave della gara", "next": "/"})
st, h, _ = r("/esci")
check("esci -> pagina di accesso", st == 303 and h["location"] == "/accesso")
st, _, _ = r("/inserimento/")
check("dopo esci serve di nuovo la password", st == 303)
finish()
