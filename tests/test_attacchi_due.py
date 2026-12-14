"""Attacchi simulati, secondo giro: componenti usati dal programma (vulnerabilità note di Starlette e
python-multipart), TLS e crittografia, risorse del server. Ogni controllo prova un attacco e verifica che non riesca.

- Dispositivi in rete senza password: percorsi UNC in /static (il server si collegherebbe in SMB a un altro
  computer: furto dell'impronta NTLM e thread del server occupati), intestazione Host con un percorso (BadHost:
  il controllo d'accesso vedeva un percorso diverso da quello eseguito), moduli con ";" (analisi quadratica),
  moduli multipart (righe vuote registrate una a una), intestazioni enormi, connessioni lasciate a metà.
- TLS: versioni e rinegoziazione; certificato.
- Accesso: lavoro della password (PBKDF2) fuori dal ciclo del server e con iterazioni sufficienti, password di
  admin robusta, confronto delle password a lunghezza costante, righe del registro non falsificabili.
- Importazione: database con vincoli che allocherebbero memoria durante l'aggiornamento del file.
"""
import http.client
import json
import os
import re
import socket
import ssl
import subprocess
import sys
import threading
import time
import urllib.parse
import urllib.request

from _util import APP, BASE, CERT, REMOTE, REMOTE_IP, TLS_PORT, check, db, finish, opener, req, skip, tls_context
from gdm import auth


def pid_server() -> int | None:
    """Processo del server di prova (quello in ascolto sulla porta HTTPS)."""
    out = subprocess.run(["netstat", "-ano", "-p", "TCP"], capture_output=True, text=True).stdout
    for riga in out.splitlines():
        parti = riga.split()
        if len(parti) == 5 and parti[1].endswith(f":{TLS_PORT}") and parti[3] == "LISTENING":
            return int(parti[4])
    return None


def memoria_picco(pid: int) -> int:
    """Picco di memoria del processo (working set di picco), in byte."""
    out = subprocess.run(["powershell", "-NoProfile", "-Command", f"(Get-Process -Id {pid}).PeakWorkingSet64"],
                         capture_output=True, text=True).stdout.strip()
    return int(out) if out.isdigit() else 0


class Sonda:
    """Misura quanto il server ci mette a rispondere a una pagina leggera del computer server mentre succede altro:
    un'attesa lunga vuol dire che il ciclo del server (o i suoi thread) sono occupati per tutti."""
    def __init__(self, path="/accesso"):
        self.path, self.attese, self._fine = path, [], threading.Event()
        self._t = threading.Thread(target=self._gira, daemon=True)

    def _gira(self):
        while not self._fine.is_set():
            t = time.time()
            try:
                urllib.request.urlopen(BASE + self.path, timeout=120).read()
            except Exception:
                pass
            self.attese.append(time.time() - t)
            time.sleep(0.02)

    def __enter__(self):
        self._t.start()
        return self

    def __exit__(self, *a):
        self._fine.set()
        self._t.join()

    @property
    def massima(self) -> float:
        return max(self.attese or [0.0])


def https_grezza(metodo: str, path: str, corpo: bytes | None = None, headers: dict | None = None,
                 timeout: float = 90) -> tuple:
    """Richiesta HTTPS dal dispositivo in rete, intestazioni a scelta. (stato, corpo, secondi)."""
    conn = http.client.HTTPSConnection(REMOTE_IP, TLS_PORT, context=tls_context(), timeout=timeout)
    t = time.time()
    try:
        conn.request(metodo, path, body=corpo, headers=headers or {})
        r = conn.getresponse()
        dati = r.read()
        return r.status, dati, time.time() - t
    except Exception as e:
        return type(e).__name__, b"", time.time() - t
    finally:
        conn.close()


if not REMOTE:
    skip("nessun indirizzo secondario per simulare un dispositivo in rete")
    finish()
    sys.exit(0)

SERVER = pid_server()
check("processo del server di prova trovato", SERVER is not None)

# ============================================================================================
# 1. /static con un percorso UNC (\\computer\cartella): su Windows il server prova a collegarsi in SMB
#    a quel computer prima di controllare che il file sia nella cartella (CVE-2026-48818, Starlette < 1.1.0).
#    Si usa 192.0.2.1, indirizzo riservato alla documentazione: nessuno risponde, nessuna credenziale esce.
# ============================================================================================
UNC = "/static/%5C%5C192.0.2.1%5Ccondivisa%5Cfile.css"
collegamenti_smb = []


def bloccato_e_sblocca(motivo: str) -> bool:
    """Il dispositivo simulato è stato bloccato in automatico (pagina di blocco, motivo nella home Admin)?
    Poi lo sblocca dal computer server, per le prove che seguono."""
    st = https_grezza("GET", "/accesso")[0]
    home = req("/admin/")[2]
    ok = st == 403 and "Bloccato in automatico" in home and motivo in home
    req("/admin/dispositivi/sblocca", {"ip": REMOTE_IP})
    return ok and https_grezza("GET", "/accesso")[0] == 200


def osserva_smb(fine: threading.Event):
    while not fine.is_set():
        out = subprocess.run(["netstat", "-ano", "-p", "TCP"], capture_output=True, text=True).stdout
        collegamenti_smb.extend(r.split() for r in out.splitlines() if "192.0.2.1:445" in r or "192.0.2.1:139" in r)
        time.sleep(0.3)


fine = threading.Event()
osservatore = threading.Thread(target=osserva_smb, args=(fine,), daemon=True)
osservatore.start()
st, _, durata = https_grezza("GET", UNC, timeout=90)
fine.set()
osservatore.join()
# (il collegamento SMB lo apre il client SMB di Windows, nel processo di sistema, non il processo del server)
visti = sorted({" ".join(c[1:]) for c in collegamenti_smb if c})
check("/static con un percorso UNC, senza password: nessun collegamento SMB verso un altro computer, risposta subito",
      not visti and st in (400, 404) and durata < 2, f"stato {st} in {durata:.1f} s, collegamenti SMB: {visti[:3]}")
check("...e il dispositivo che l'ha mandato è bloccato in automatico (fino allo sblocco dell'Admin)",
      bloccato_e_sblocca("caratteri di controllo"))

# 45 richieste così insieme: i thread del server (40) restano occupati e si fermano tutte le pagine
# (indirizzi diversi: Windows ricorda per un po' i computer che non rispondono)
richieste = [threading.Thread(target=https_grezza, args=("GET", UNC.replace("192.0.2.1", f"192.0.2.{i + 10}")),
                              daemon=True) for i in range(45)]
for t in richieste:
    t.start()
time.sleep(2)
t0 = time.time()
try:
    urllib.request.urlopen(BASE + "/admin/", timeout=120).read()
except Exception:
    pass
attesa_admin = time.time() - t0
for t in richieste:
    t.join()
check("45 percorsi UNC insieme: le pagine del computer server rispondono ancora subito (thread non esauriti)",
      attesa_admin < 2, f"pagina Admin dopo {attesa_admin:.1f} s")
req("/admin/dispositivi/sblocca", {"ip": REMOTE_IP})

# ============================================================================================
# 2. Host con un percorso (BadHost, CVE-2026-48710, Starlette < 1.0.1): il controllo d'accesso legge
#    request.url.path, ricostruito dall'intestazione Host; il router esegue il percorso vero.
# ============================================================================================
for vero in ("/openapi.json", "/docs", "/"):
    st, corpo, _ = https_grezza("GET", vero, headers={"Host": f"{REMOTE_IP}:{TLS_PORT}/static/x?"})
    check(f"Host «{REMOTE_IP}:{TLS_PORT}/static/x?» e percorso {vero}, senza password: rifiutato",
          st in (400, 401, 403, 303) and b"openapi" not in corpo and b"swagger" not in corpo.lower(), f"stato {st}")
    check(f"...e il dispositivo è bloccato in automatico ({vero})", bloccato_e_sblocca("intestazione Host"))
st, corpo, _ = https_grezza("GET", "/openapi.json")
check("...e senza trucchi /openapi.json chiede l'accesso", st in (303, 401, 403, 404))

# ============================================================================================
# 3. Moduli costruiti apposta, senza password, sulla pagina di accesso
# ============================================================================================
FORM = {"Content-Type": "application/x-www-form-urlencoded", "Origin": REMOTE}

# 3a. Migliaia di campi: separati da ";" (CVE-2026-53539, python-multipart < 0.0.27: per ogni campo cerca "&"
#     fino alla fine) o da "&". Con 31000 campi (60 KB) il server restava fermo 0,1-0,3 s a ogni invio.
with Sonda() as s:
    stati, bloccati = [], []
    for sep in (b"a;", b"a&"):
        stati.append(https_grezza("POST", "/accesso", b"username=" + sep * 7000, FORM)[0])
        bloccati.append(bloccato_e_sblocca("modulo non valido"))
    grande = https_grezza("POST", "/accesso", b"username=" + b"a;" * 31000, FORM)[0]
    bloccati.append(bloccato_e_sblocca("richiesta troppo grande"))
check("moduli di accesso con 7000 campi (separati da «;» o da «&») rifiutati (400) e oltre 16 KB (413), "
      "senza fermare il server", stati == [400, 400] and grande == 413 and s.massima < 0.1,
      f"stati {stati} e {grande}, attesa massima delle altre pagine {s.massima:.2f} s")
check("...e ogni volta il dispositivo è bloccato in automatico", all(bloccati), str(bloccati))

# 3b. Multipart con migliaia di righe vuote prima del confine (CVE-2024-53981, python-multipart < 0.0.18):
#     ogni byte scartato è una riga nel registro
LOG = APP / "server.log"
prima = LOG.stat().st_size if LOG.exists() else 0
corpo = (b"\r\n" * 30000 + b"--CONFINE\r\nContent-Disposition: form-data; name=\"username\"\r\n\r\nx\r\n--CONFINE--\r\n")
with Sonda() as s:
    st, _, durata = https_grezza("POST", "/accesso", corpo, {"Content-Type": "multipart/form-data; boundary=CONFINE",
                                                            "Origin": REMOTE})
time.sleep(0.5)
cresciuto = (LOG.stat().st_size if LOG.exists() else 0) - prima
check("modulo multipart con 60 KB di righe vuote: rifiutato, registro e server tranquilli",
      st in (400, 413, 415) and cresciuto < 20_000 and s.massima < 0.5,
      f"stato {st}, registro +{cresciuto // 1024} KB, attesa massima {s.massima:.2f} s")
check("...e il dispositivo è bloccato in automatico", bloccato_e_sblocca("invio di file"))

# 3c. Esplorazione: tante pagine che non esistono (/.env, /wp-admin…) dallo stesso dispositivo
cercate = [f"/{p}" for p in (".env", "wp-admin/", "wp-login.php", ".git/config", "phpmyadmin/", "admin.php",
                             "config.json", "backup.zip", "server-status", "actuator/env")] * 2
stati = [https_grezza("GET", p)[0] for p in cercate]
check(f"{len(cercate)} pagine inesistenti di seguito (esplorazione automatica): dispositivo bloccato in automatico",
      bloccato_e_sblocca("pagine inesistenti") and 404 not in stati[:5], str(stati[-3:]))
stati = [https_grezza("GET", "/apple-touch-icon-precomposed.png")[0] for _ in range(3)]
check("qualche pagina inesistente (icone cercate dai telefoni): nessun blocco", https_grezza("GET", "/accesso")[0] == 200)

# ============================================================================================
# 4. Intestazioni enormi e connessioni lasciate a metà
# ============================================================================================
picco_prima = memoria_picco(SERVER)
st, _, durata = https_grezza("GET", "/accesso", headers={"X-Riempitivo": "a" * (40 * 1024 * 1024)}, timeout=120)
picco_dopo = memoria_picco(SERVER)
check("richiesta con un'intestazione di 40 MB, senza password: rifiutata senza tenerla in memoria",
      st in (400, 413, 431, "RemoteDisconnected", "ConnectionResetError", "BrokenPipeError", "ConnectionAbortedError")
      and picco_dopo - picco_prima < 20 * 1024 * 1024,
      f"stato {st} in {durata:.1f} s, picco di memoria +{(picco_dopo - picco_prima) >> 20} MB")


def connessione_a_meta() -> ssl.SSLSocket | None:
    try:
        s = socket.create_connection((REMOTE_IP, TLS_PORT), timeout=10)
        t = tls_context().wrap_socket(s, server_hostname=REMOTE_IP)
        t.sendall(b"GET /accesso HTTP/1.1\r\nHost: " + REMOTE_IP.encode() + b"\r\nX-A: 1\r\n")  # mai finita
        return t
    except OSError:
        return None


from gdm.server import ConnessioniPerIndirizzo, ProtocolloHttp  # noqa: E402
aperte = [c for c in (connessione_a_meta() for _ in range(200)) if c]
check(f"200 connessioni dallo stesso dispositivo: il server ne accetta al massimo {ConnessioniPerIndirizzo.MAX}",
      0 < len(aperte) <= ConnessioniPerIndirizzo.MAX, f"accettate {len(aperte)}")
time.sleep(ProtocolloHttp.ATTESA_RICHIESTA + 5)
ancora = 0
for c in aperte:
    try:
        c.settimeout(0.2)
        ancora += c.recv(1) != b""  # b"" = chiusa dal server
    except (socket.timeout, TimeoutError):
        ancora += 1  # ancora aperta, in attesa
    except OSError:
        pass
    finally:
        try:
            c.close()
        except OSError:
            pass
check(f"richieste lasciate a metà: il server chiude le connessioni dopo {ProtocolloHttp.ATTESA_RICHIESTA:.0f} s "
      "(slowloris)", ancora == 0, f"{ancora} ancora aperte su {len(aperte)}")
check("...e poi lo stesso dispositivo lavora normalmente", https_grezza("GET", "/accesso")[0] == 200)

# ============================================================================================
# 5. TLS
# ============================================================================================


def negozia(versione) -> str:
    ctx = ssl.SSLContext(ssl.PROTOCOL_TLS_CLIENT)
    ctx.check_hostname, ctx.verify_mode = False, ssl.CERT_NONE
    ctx.minimum_version = ctx.maximum_version = versione
    try:
        ctx.set_ciphers("ALL:@SECLEVEL=0")
    except ssl.SSLError:
        pass
    try:
        with socket.create_connection((REMOTE_IP, TLS_PORT), timeout=5) as s, \
                ctx.wrap_socket(s, server_hostname=REMOTE_IP) as t:
            return t.version() or ""
    except (ssl.SSLError, OSError) as e:
        return f"rifiutata ({type(e).__name__})"


vecchie = {v.name: negozia(v) for v in (ssl.TLSVersion.TLSv1, ssl.TLSVersion.TLSv1_1)}
check("TLS 1.0 e 1.1 rifiutati", all(r.startswith("rifiutata") for r in vecchie.values()), str(vecchie))
try:
    rin = subprocess.run(["openssl", "s_client", "-connect", f"{REMOTE_IP}:{TLS_PORT}", "-tls1_2"],
                         input="R\n", capture_output=True, text=True, timeout=20)
    testo = rin.stdout + rin.stderr
    check("rinegoziazione TLS 1.2 chiesta dal dispositivo: rifiutata (niente lavoro crittografico a richiesta)",
          "RENEGOTIATING" in testo and not re.search(r"RENEGOTIATING\s*\n.*verify return:1", testo, re.S)
          and ("no renegotiation" in testo.lower() or "handshake failure" in testo.lower()
               or "unexpected eof" in testo.lower() or "errno" in testo.lower() or "alert" in testo.lower()),
          testo[-300:].replace("\n", " | "))
except FileNotFoundError:
    skip("openssl non disponibile: rinegoziazione non provata")

from cryptography import x509  # noqa: E402
from cryptography.hazmat.primitives.asymmetric import ec  # noqa: E402
cert = x509.load_pem_x509_certificate(CERT.read_bytes())
durata_cert = (cert.not_valid_after_utc - cert.not_valid_before_utc).days
vincoli = cert.extensions.get_extension_for_class(x509.BasicConstraints).value
check("certificato: chiave EC P-256, firma SHA-256, al massimo 825 giorni, non è un'autorità",
      isinstance(cert.public_key(), ec.EllipticCurvePublicKey) and cert.public_key().curve.name == "secp256r1"
      and cert.signature_hash_algorithm.name == "sha256" and durata_cert <= 825 and not vincoli.ca,
      f"{cert.public_key().curve.name}, {cert.signature_hash_algorithm.name}, {durata_cert} giorni, CA={vincoli.ca}")

# ============================================================================================
# 6. Password
# ============================================================================================
from gdm.database import SessionLocal  # noqa: E402

PASSWORD_BUONA = "tre parole lunghe a caso 7"
st, h, _ = req("/admin/password-accesso", {"password": PASSWORD_BUONA})
admin = db("SELECT password_salt, password_hash FROM accounts WHERE kind='admin'")[0]
iterazioni = None
m = re.match(r"pbkdf2_sha256\$(\d+)\$", admin[1] or "")
if m:
    iterazioni = int(m.group(1))
check("password di admin: PBKDF2-SHA256 con almeno 600000 iterazioni (OWASP), indicate nella riga salvata",
      iterazioni is not None and iterazioni >= 600_000, f"impronta salvata: {str(admin[1])[:30]}…")

deboli = {}
for prova in ("password1", "gauss7", "feuerbach-feuerbach", "aaaaaaaaaaaaaaaaaaaa", "123456789012345678", "aabbaabb"):
    st, h, _ = req("/admin/password-accesso", {"password": prova})
    deboli[prova] = "errore=" in h.get("location", "")
check("password di admin deboli rifiutate (meno di 8 caratteri, ripetizioni, nome del programma, parole ovvie)",
      all(deboli.values()), str(deboli))
req("/admin/password-accesso", {"password": PASSWORD_BUONA})

# Il calcolo della password non ferma il server: accessi errati mentre si misura una pagina del computer server
with Sonda() as s:
    for _ in range(4):
        https_grezza("POST", "/accesso", b"username=admin&password=sbagliata&next=/", FORM)
check("accessi errati (PBKDF2): le altre pagine non aspettano il calcolo", s.massima < 0.15,
      f"attesa massima {s.massima:.2f} s")
auth.limiter.reset()
req("/admin/sicurezza/sblocca", {})

# confronto delle password degli account di gara: stessa lunghezza qualunque sia la password provata
import hmac  # noqa: E402
lunghezze = []
originale = hmac.compare_digest
auth.hmac.compare_digest = lambda a, b: (lunghezze.append((len(a), len(b))), originale(a, b))[1]
req("/admin/gara/1")
req("/admin/gara/1/accessi/per-squadra", {})
squadra = db("SELECT username FROM accounts WHERE kind='squadre' LIMIT 1")[0][0]
sessione = SessionLocal()
try:
    for prova in ("x", "una-password-molto-molto-lunga-che-non-e-quella"):
        auth.autentica(sessione, squadra, prova)
finally:
    auth.hmac.compare_digest = originale
    sessione.close()
check("password degli account di gara confrontate a lunghezza fissa (la durata non dice quanto è lunga)",
      lunghezze and len({x for coppia in lunghezze for x in coppia}) == 1, str(lunghezze))

# registro: un nome utente con "a capo" non crea righe false
falso = "x\nFALSO: accesso riuscito come admin"  # (il nome finisce nel registro tagliato a 40 caratteri)
https_grezza("POST", "/accesso", urllib.parse.urlencode({"username": falso, "password": "y", "next": "/"}).encode(), FORM)
time.sleep(0.3)
righe = (LOG.read_text(encoding="utf-8", errors="replace") if LOG.exists() else "").splitlines()
check("nome utente con «a capo»: nessuna riga falsa nel registro",
      not any(r.startswith("FALSO") for r in righe))
auth.limiter.reset()
req("/admin/sicurezza/sblocca", {})

# ============================================================================================
# 7. Importazione: file di una versione precedente con un vincolo CHECK che alloca ~1 GB a ogni riga aggiornata
#    (le migrazioni scrivono nel file da importare)
# ============================================================================================
import sqlite3  # noqa: E402
from gdm import backup as B, migrations  # noqa: E402
from _util import DB  # noqa: E402

trappola = APP / "trappola.db"
trappola.unlink(missing_ok=True)
sorgente, dest = sqlite3.connect(DB), sqlite3.connect(trappola)
sorgente.backup(dest)  # copia coerente del database di prova
sorgente.close()
schema = dest.execute("SELECT sql FROM sqlite_master WHERE name='competitions'").fetchone()[0]
dest.execute("PRAGMA writable_schema = ON")  # come chi prepara il file: il vincolo non viene verificato ora
dest.execute("UPDATE sqlite_master SET sql = ? WHERE name = 'competitions'",
             (schema.rstrip().rstrip(")") + ", CHECK (length(hex(zeroblob(200000000))) > 0))",))
dest.execute(f"PRAGMA user_version = {migrations.SCHEMA_VERSION - 1}")
dest.commit()
dest.close()
picco_prima = memoria_picco(os.getpid())
t0 = time.time()
try:
    B.prepara(trappola)
    esito = "importato"
except B.ErroreImportazione as e:
    esito = str(e)
picco_dopo = memoria_picco(os.getpid())
check("file con un vincolo CHECK che alloca 400 MB: rifiutato senza occupare memoria",
      esito != "importato" and picco_dopo - picco_prima < 100 * 1024 * 1024,
      f"{esito[:80]}; picco di memoria +{(picco_dopo - picco_prima) >> 20} MB in {time.time() - t0:.1f} s")
trappola.unlink(missing_ok=True)

finish()
