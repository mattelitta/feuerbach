"""Sicurezza in rete: HTTPS, sessioni per dispositivo, limiti ai tentativi, controlli su origine e nome
del server, intestazioni, e dati nascosti che non devono nemmeno arrivare ai display."""
import json
import re
import sys
import urllib.error
import urllib.parse
import urllib.request

from _util import (BASE, CERT, REMOTE, REMOTE_HTTP, REMOTE_IP, check, db, finish, opener, req, skip)

if not REMOTE:
    skip("nessun indirizzo secondario per simulare un dispositivo in rete")
    sys.exit(0)

PASSWORD = "segreta della gara 123"


def r(path, data=None, op=None):
    return req(path, data, op=op, base=REMOTE)


def raw(url, data=None, headers=None, op=None):
    """Richiesta con intestazioni a scelta: (status, headers, testo)."""
    body = urllib.parse.urlencode(data).encode() if data is not None else None
    rq = urllib.request.Request(url, body, headers=headers or {})
    try:
        resp = (op or opener()).open(rq, timeout=15)
        return resp.status, resp.headers, resp.read().decode()
    except urllib.error.HTTPError as e:
        return e.code, e.headers, e.read().decode()


def entra(op):
    return r("/accesso", {"username": "admin", "password": PASSWORD, "next": "/inserimento/"}, op=op)


# --- certificato ---
from cryptography import x509  # noqa: E402
cert = x509.load_pem_x509_certificate(CERT.read_bytes())
san = {str(ip) for ip in cert.extensions.get_extension_for_class(x509.SubjectAlternativeName).value
       .get_values_for_type(x509.IPAddress)}
check("certificato creato al primo avvio, valido per gli indirizzi del computer", REMOTE_IP in san and "127.0.0.1" in san)
check("la chiave privata resta nella cartella dei dati, fuori dal progetto pubblicato",
      (CERT.parent / "chiave.pem").exists() and "dati/" in (CERT.parents[2] / ".gitignore").read_text(encoding="utf-8"))

# --- negoziazione TLS: 1.3, e 1.2 sia con cifrari moderni (molti telefoni e tablet) sia con i vecchi ---
import socket  # noqa: E402
import ssl  # noqa: E402
_porta = int(REMOTE.rsplit(":", 1)[1])


def negozia(minimo, massimo, cifrari=None):
    ctx = ssl.create_default_context(cafile=str(CERT))
    ctx.minimum_version, ctx.maximum_version = minimo, massimo
    if cifrari:
        ctx.set_ciphers(cifrari)
    try:
        with (socket.create_connection((REMOTE_IP, _porta), timeout=5) as s,
              ctx.wrap_socket(s, server_hostname=REMOTE_IP) as t):
            return t.version()
    except (ssl.SSLError, OSError) as e:
        return f"errore: {e}"


V = ssl.TLSVersion
check("TLS 1.3 accettato", negozia(V.TLSv1_3, V.TLSv1_3) == "TLSv1.3")
check("TLS 1.2 con soli cifrari moderni (AES-GCM, ChaCha20) accettato",
      negozia(V.TLSv1_2, V.TLSv1_2, "ECDHE+AESGCM:ECDHE+CHACHA20") == "TLSv1.2")
check("TLS 1.2 con cifrari più vecchi (AES-CBC) ancora accettato",
      negozia(V.TLSv1_2, V.TLSv1_2, "ECDHE+AES:!AESGCM") == "TLSv1.2")


# --- porta HTTPS chiamata in chiaro (indirizzo scritto senza «https://»): rimando, non connessione chiusa ---
def in_chiaro(richiesta: bytes) -> bytes:
    with socket.create_connection((REMOTE_IP, _porta), timeout=5) as s:
        s.sendall(richiesta)
        risposta = b""
        while chunk := s.recv(4096):
            risposta += chunk
        return risposta


risposta = in_chiaro(b"GET /display/?x=1 HTTP/1.1\r\nHost: " + REMOTE_IP.encode() + b"\r\n\r\n")
check("porta HTTPS in chiaro: rimando a https:// sullo stesso indirizzo e percorso",
      risposta.startswith(b"HTTP/1.1 301 ")
      and f"\r\nLocation: {REMOTE}/display/?x=1\r\n".encode() in risposta, risposta[:200])
check("porta HTTPS in chiaro: nessun contenuto dell'applicazione", risposta.endswith(b"\r\n\r\n")
      and b"Feuerbach" not in risposta and b"gdm-accesso" not in risposta)
risposta = in_chiaro(b"GET http://altro.example/x HTTP/1.1\r\nHost: altro.example\r\n\r\n")
check("porta HTTPS in chiaro: il rimando usa l'indirizzo della connessione, non quello dichiarato",
      f"\r\nLocation: {REMOTE}/\r\n".encode() in risposta, risposta[:200])
check("dopo le richieste in chiaro la porta HTTPS funziona ancora", negozia(V.TLSv1_3, V.TLSv1_3) == "TLSv1.3")

# --- porta HTTP: per gli altri dispositivi solo il rimando a HTTPS ---
st, h, b = req("/inserimento/1?x=1", base=REMOTE_HTTP)
check("remoto su HTTP: rimandato all'indirizzo HTTPS, stesso percorso",
      st == 301 and h["location"] == f"{REMOTE}/inserimento/1?x=1")
check("remoto su HTTP: nessun contenuto e nessun cookie di accesso",
      "Feuerbach" not in b and all("gdm-accesso" not in c for c in h.get_all("set-cookie") or []))
st, h, _ = req("/inserimento/1/soluzione", {"team_number": "01"}, base=REMOTE_HTTP)
check("remoto su HTTP: anche gli invii vengono rimandati (307), non eseguiti", st == 307)

# --- password e sessioni ---
req("/admin/password-accesso", {"password": PASSWORD})
st, h, _ = req("/admin/password-accesso", {"password": "corta"})
check("password sotto gli 8 caratteri rifiutata con avviso", "errore=" in h["location"])
check("la password rifiutata non sostituisce quella valida", entra(opener())[0] == 303)

a, b_ = opener(), opener()
st, h, _ = entra(a)
cookie = next((c for c in h.get_all("set-cookie", []) if c.startswith("__Host-gdm-accesso=")), "")
attr = cookie.lower()
check("cookie di accesso: __Host-, Secure, HttpOnly, SameSite=Strict, Path=/, senza dominio",
      cookie and "secure" in attr and "httponly" in attr and "samesite=strict" in attr
      and "path=/" in attr and "domain" not in attr, cookie)
token = cookie.split("=", 1)[1].split(";")[0]
entra(b_)
righe = db("SELECT token_hash FROM access_sessions")
check("ogni accesso è una sessione a sé (due dispositivi, due sessioni)", len(righe) >= 3)
check("nel database c'è solo l'impronta del token, non il token", all(token not in rr[0] for rr in righe))
check("entrambi i dispositivi lavorano", r("/inserimento/", op=a)[0] == 200 and r("/inserimento/", op=b_)[0] == 200)

home = req("/admin/")[2]
check("Admin: elenco dei dispositivi collegati con indirizzo", "Dispositivi collegati" in home and REMOTE_IP in home)
sid = db("SELECT id FROM access_sessions ORDER BY id DESC LIMIT 1")[0][0]  # la sessione di b_
st, h, _ = req(f"/admin/dispositivi/{sid}/scollega", {})
check("Admin scollega un dispositivo (esito)", "esito=" in h["location"])
check("il dispositivo scollegato deve rifare l'accesso", r("/inserimento/", op=b_)[0] == 303)
check("gli altri dispositivi restano collegati", r("/inserimento/", op=a)[0] == 200)
st, h, _ = r(f"/admin/dispositivi/{sid}/scollega", {}, op=a)
check("un dispositivo in rete non può scollegare gli altri", st == 303 and "/admin/" not in h["location"])

falso = opener()
st, _, _ = raw(f"{REMOTE}/inserimento/", headers={"Cookie": "__Host-gdm-accesso=" + "x" * 43}, op=falso)
check("token inventato rifiutato", st == 303)
st, _, _ = raw(f"{REMOTE}/inserimento/", headers={"Cookie": "accesso=" + "a" * 64}, op=opener())
check("il vecchio cookie unico della 1.2 non vale più", st == 303)

prima = db("SELECT COUNT(*) FROM access_sessions")[0][0]
r("/esci", op=a)
check("'Esci' chiude la sessione anche sul server",
      r("/inserimento/", op=a)[0] == 303 and db("SELECT COUNT(*) FROM access_sessions")[0][0] == prima - 1)
entra(a)
entra(b_)
req("/admin/dispositivi/scollega-tutti", {})
check("'Scollega tutti': nessuno resta dentro",
      r("/inserimento/", op=a)[0] == 303 and r("/inserimento/", op=b_)[0] == 303
      and db("SELECT COUNT(*) FROM access_sessions")[0][0] == 0)

# --- limite ai tentativi ---
c = opener()
for _ in range(5):
    r("/accesso", {"username": "admin", "password": "sbagliata", "next": "/"}, op=c)
st, _, b = entra(c)
check("dopo 5 password errate anche quella giusta è rifiutata per un po' (429)",
      st == 429 and "Troppi tentativi" in b)
home = req("/admin/")[2]
check("Admin: blocco segnalato con il tasto per toglierlo", "Tentativi di accesso bloccati" in home and "/admin/sicurezza/sblocca" in home)
check("Admin: eventi recenti (accesso non riuscito, con il nome utente; blocco)", "accesso non riuscito (admin)" in home and "bloccato per 60 s" in home)
req("/admin/sicurezza/sblocca", {})
check("tolto il blocco, l'accesso funziona", entra(c)[0] == 303)

# --- origine, nome del server, intestazioni ---
st, _, _ = raw(f"{BASE}/admin/", headers={"Host": "gare.example.com"})
check("nome del server sconosciuto rifiutato (DNS rebinding)", st == 400)
st, _, _ = raw(f"{BASE}/admin/", headers={"Host": f"localhost:{BASE.rsplit(':', 1)[1]}"})
check("localhost ammesso", st == 200)
req("/admin/gara/1/avvia", {})
cookie_c = next(ck for ck in c.handlers if isinstance(ck, urllib.request.HTTPCookieProcessor)).cookiejar
intestazione = "; ".join(f"{k.name}={k.value}" for k in cookie_c)
st, _, b = raw(f"{REMOTE}/inserimento/1/soluzione", {"team_number": "01", "problem_number": "01", "answer": "0042"},
               headers={"Origin": "https://sito-malevolo.example", "Cookie": intestazione})
check("invio da un'altra origine rifiutato (CSRF)", st == 403)
check("...e nessuna consegna registrata", db("SELECT COUNT(*) FROM submissions")[0][0] == 0)
st, _, _ = raw(f"{REMOTE}/inserimento/1/soluzione", {"team_number": "01", "problem_number": "01", "answer": "0042"},
               headers={"Origin": REMOTE, "Cookie": intestazione})
check("invio dalla stessa origine accettato", st == 303 and db("SELECT COUNT(*) FROM submissions")[0][0] == 1)
st, _, _ = raw(f"{BASE}/admin/gara/1/pausa", {}, headers={"Origin": "null"})
check("origine 'null' rifiutata anche sul computer server", st == 403 and
      db("SELECT status FROM competitions WHERE id=1")[0][0] == "running")
st, h, _ = r("/inserimento/", op=c)
check("intestazioni: niente iframe, nosniff, nessuna cache",
      h.get("x-frame-options") == "DENY" and "frame-ancestors 'none'" in h.get("content-security-policy", "")
      and h.get("x-content-type-options") == "nosniff" and h.get("cache-control") == "no-store")
st, h, _ = r("/static/css/scuro.css", op=c)
check("i file statici restano in cache", h.get("cache-control") != "no-store")

# --- i display ricevono solo ciò che mostrano ---
req("/regia/1/display/aggiungi", {"name": "Schermo"})
disp = db("SELECT id FROM displays WHERE competition_id=1")[0][0]
api = f"/display/api/1/schermo/{disp}/stato"
raw(f"{REMOTE}/display/1/schermo/{disp}", headers={"X-Forwarded-For": "6.6.6.6"}, op=c)
check("l'indirizzo del display non si può falsificare con X-Forwarded-For",
      db(f"SELECT ip_address FROM displays WHERE id={disp}")[0][0] == REMOTE_IP)
risposte = {n: a for n, a in db("SELECT number, answer FROM problems WHERE competition_id=1")}
for t, p in ((2, 2), (1, 2)):
    req("/inserimento/1/soluzione", {"team_number": f"{t:02d}", "problem_number": f"{p:02d}", "answer": risposte[p]})
d = json.loads(r(api, op=c)[2])
check("senza oscuramento i display hanno i punteggi", d["teams"] and "total" in d["teams"][0])
req("/admin/gara/1/oscuramento", {"oscurata": "1"})
st, _, b = r(api, op=c)
d = json.loads(b)
check("con l'oscuramento il server non invia punteggi né griglia",
      d["blackout_active"] and d["teams"] == [] and '"total"' not in b and "problem_contributions" not in b)
check("con l'oscuramento niente numero di risolutori", all(p["num_solvers"] is None for p in d["problems"]))
req("/admin/gara/1/termina", {})
req("/admin/gara/1/calcola-finale", {})
nomi = [n for (n,) in db("SELECT name FROM teams WHERE competition_id=1")]
st, _, b = r(api, op=c)
d = json.loads(b)
check("classifica finale prima della rivelazione: solo segnaposto, nessun nome né punto",
      d["final_ready"] and d["final_ranking"] and all(t.get("hidden") for t in d["final_ranking"])
      and not any(n in b for n in nomi))
req("/regia/1/rivela", {})
st, _, b = r(api, op=c)
d = json.loads(b)
in_gara = [t for t in d["final_ranking"] if not t.get("is_guest")]
svelate = [t for t in in_gara if not t.get("hidden")]
foto = [t for t in json.loads(db("SELECT final_ranking_json FROM competitions WHERE id=1")[0][0]) if not t["is_guest"]]
check("dopo una rivelazione: solo l'ultima posizione, con nome e punti",
      len(svelate) == 1 and in_gara[-1] == foto[-1] and all(t.get("hidden") for t in in_gara[:-1]))
check("le posizioni restano tutte (il display disegna i segnaposto)", len(in_gara) == len(foto))
nascosti = [t["name"] for t in foto[:-1]]
check("i nomi non ancora svelati non arrivano al display", not any(re.search(re.escape(n), b) for n in nascosti))

# --- dispositivi bloccati dall'Admin (alla fine: blocca l'indirizzo del dispositivo simulato) ---
from urllib.parse import unquote  # noqa: E402
from gdm import auth as A  # noqa: E402
bl = opener()
entra(bl)
sid = db("SELECT id FROM access_sessions WHERE ip=? ORDER BY id DESC", (REMOTE_IP,))[0][0]
home = req("/admin/")[2]
check("elenco dei dispositivi: tasti «Scollega» e «Blocca», elenco «Dispositivi bloccati»",
      f'/admin/dispositivi/{sid}/blocca' in home and "Dispositivi bloccati (" in home)
st, h, _ = req(f"/admin/dispositivi/{sid}/blocca", {})
check("bloccato: esito, accessi di quell'indirizzo cancellati, blocco salvato (resta dopo un riavvio)",
      "bloccato" in unquote(h["location"]) and db("SELECT COUNT(*) FROM access_sessions WHERE ip=?", (REMOTE_IP,))[0][0] == 0
      and REMOTE_IP in json.loads(db("SELECT value FROM settings WHERE key=?", (A.K_BLOCCATI,))[0][0]))
st1, _, b1 = r("/accesso")
st2, _, b2 = r("/inserimento/", op=bl)
st3, _, _ = r("/accesso", {"username": "admin", "password": PASSWORD, "next": "/inserimento/"})
check("bloccato: nessuna pagina, nemmeno l'accesso, e nemmeno con la password giusta",
      st1 == st2 == st3 == 403 and "Dispositivo bloccato" in b1 and "Dispositivo bloccato" in b2)
check("il computer server non è toccato dal blocco", req("/admin/")[0] == 200)
home = req("/admin/")[2]
check("«Dispositivi bloccati»: indirizzo, chi era e tasto «Sblocca»",
      f'name="ip" value="{REMOTE_IP}"' in home and "Bloccato dall'Admin" in home)
st, h, _ = req("/admin/dispositivi/sblocca", {"ip": REMOTE_IP})
check("sbloccato: di nuovo la pagina di accesso, ma va rifatto l'accesso",
      "sbloccato" in unquote(h["location"]) and r("/accesso")[0] == 200 and r("/inserimento/", op=bl)[0] == 303)
st, h, _ = req("/admin/dispositivi/sblocca", {"ip": REMOTE_IP})
check("sbloccare un indirizzo non bloccato: avviso", "non era bloccato" in unquote(h["location"]))

# sblocco di un indirizzo bloccato in automatico per troppi tentativi errati
for _ in range(5):
    r("/accesso", {"username": "admin", "password": "sbagliata", "next": "/"})
check("troppi tentativi errati: indirizzo bloccato in automatico, compare tra i bloccati con «Sblocca»",
      r("/accesso", {"username": "admin", "password": PASSWORD, "next": "/"})[0] == 429
      and "Troppi tentativi errati: ancora" in req("/admin/")[2])
req("/admin/dispositivi/sblocca", {"ip": REMOTE_IP})
check("sbloccato dall'Admin: si rientra subito con la password giusta", entra(opener())[0] == 303)
finish()
