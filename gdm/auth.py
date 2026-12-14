"""Accesso degli altri dispositivi della rete.

- Il computer server (127.0.0.1) non ha bisogno di accesso: è l'unico che apre Admin e Regia, e può tutto.
- Gli altri dispositivi entrano con nome utente e password di un account (models.Account):
  - admin: uno per tutto il programma, come la vecchia password unica: inserimento e display di tutte le
    gare, in ogni momento, con le correzioni;
  - pubblico: uno per gara, apre solo il display pubblico della gara;
  - squadre: account di una gara per alcune squadre: display pubblico e inserimento di risposte e jolly solo
    per quelle squadre e solo nei tempi della gara; storico solo se la gara lo permette; nessuna correzione.
  Gli account di gara valgono finché la gara non è archiviata.
- Ogni accesso riuscito crea una sessione propria (token casuale nel cookie, impronta nel database) legata
  all'account, che l'Admin vede e può revocare.
- Cosa può fare chi fa una richiesta lo dice `accesso(request)`: i percorsi di inserimento e display lo
  controllano su ogni richiesta (gara, squadre, display, tempi), non solo nascondendo i pulsanti.
- Tentativi di accesso limitati per indirizzo e in totale (vedi LoginLimiter).
- Dopo 24 ore senza attività dei dispositivi la password dell'account admin viene cancellata e tutti i
  dispositivi scollegati (vedi pulizia_inattivita).
"""
import hashlib
import hmac
import json
import re
import secrets
import socket
import time
from collections import deque
from dataclasses import dataclass
from datetime import datetime, timedelta

from fastapi import HTTPException, Request
from sqlalchemy import func

from gdm.database import SessionLocal
from gdm.models import AccessSession, Account, Competition, Display, Setting

# Prefisso __Host-: il browser lo accetta solo da HTTPS, senza dominio e con Path=/, quindi
# nessuno può impostarlo dalla porta HTTP o da un altro indirizzo.
COOKIE_NAME = "__Host-gdm-accesso"
SESSION_MAX_IDLE = timedelta(days=30)   # una sessione inutilizzata per 30 giorni scade
COOKIE_MAX_AGE = 30 * 24 * 3600
LAST_SEEN_EVERY = 30                    # secondi tra un aggiornamento di last_seen e il successivo
LOOPBACK = ("127.0.0.1", "::1")
# Password di admin: almeno 8 caratteri (scelta dell'utente, 2026-12-14: 15, il minimo NIST SP 800-63B-4 per le
# password usate da sole, era scomodo da scrivere sui tablet), più i controlli su ripetizioni e parole ovvie qui
# sotto. Dalla rete i tentativi sono pochi (dopo 5 errori l'indirizzo è bloccato, sempre più a lungo).
MIN_PASSWORD = 8
# Parole che rendono una password facile da indovinare: il nome del programma e dell'account, le più comuni
# (NIST chiede di controllare almeno le parole legate al servizio e quelle note come usate spesso).
PAROLE_VIETATE = ("feuerbach", "admin", "password", "qwerty", "12345")
INATTIVITA_MAX = timedelta(hours=24)   # senza attività dei dispositivi: password cancellata, tutti scollegati
K_ATTIVITA = "ultima_attivita_accessi"  # impostazioni: ultima password impostata o accesso riuscito (UTC)
K_PULIZIA = "pulizia_inattivita"        # impostazioni: quando la password è stata cancellata per inattività

DEVICE_COOKIE = "dispositivo"
DEVICE_COOKIE_MAX_AGE = 400 * 24 * 3600  # massimo consentito dai browser

# Aree dell'applicazione aperte agli altri dispositivi e permesso richiesto da ciascuna.
PERM_INSERIMENTO = "inserimento"
PERM_DISPLAY = "display"
KIND_ADMIN, KIND_PUBBLICO, KIND_SQUADRE = "admin", "pubblico", "squadre"
ADMIN_USERNAME = "admin"
# Aree che ogni tipo di account può aprire (i limiti di gara, squadre e display li controlla `Accesso`).
AREE = {
    KIND_ADMIN: {PERM_INSERIMENTO, PERM_DISPLAY},
    KIND_PUBBLICO: {PERM_DISPLAY},
    KIND_SQUADRE: {PERM_INSERIMENTO, PERM_DISPLAY},
}
KIND_LABELS = {
    KIND_ADMIN: "Completo (inserimento e display di tutte le gare)",
    KIND_PUBBLICO: "Display pubblico (solo visione)",
    KIND_SQUADRE: "Squadre (inserimento per le sue squadre e display pubblico)",
}


def new_device_id() -> str:
    return secrets.token_hex(16)


def valid_device_id(value: str) -> bool:
    return len(value) == 32 and all(c in "0123456789abcdef" for c in value)


def get_local_ip() -> str:
    try:
        s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        s.connect(("8.8.8.8", 80))
        ip = s.getsockname()[0]
        s.close()
        return ip
    except Exception:
        return "N/D"


def client_ip(request: Request) -> str:
    """Indirizzo del dispositivo: quello della connessione (mai intestazioni come X-Forwarded-For)."""
    return request.client.host if request.client else ""


def is_local(request: Request) -> bool:
    """Solo il computer server stesso, attraverso l'indirizzo di loopback.

    Il traffico verso 127.0.0.1 non esce dal computer e nessun altro dispositivo può usare
    quell'indirizzo come mittente."""
    return client_ip(request) in LOOPBACK


# --- Account e password ---

def _get(db, key: str) -> str | None:
    s = db.get(Setting, key)
    return s.value if s else None


def _set(db, key: str, value: str):
    s = db.get(Setting, key)
    if s:
        s.value = value
    else:
        db.add(Setting(key=key, value=value))


# PBKDF2-HMAC-SHA256: 600000 iterazioni (OWASP, Password Storage Cheat Sheet). La riga salvata le indica
# ("pbkdf2_sha256$600000$…"): le impronte di prima (solo esadecimale) avevano 200000 iterazioni, valgono ancora e
# vengono rifatte al primo accesso riuscito.
ITERAZIONI = 600_000
ITERAZIONI_VECCHIE = 200_000
_IMPRONTA = re.compile(r"pbkdf2_sha256\$(\d{1,7})\$([0-9a-f]{64})")


def _hash(password: str, salt: str, iterazioni: int = ITERAZIONI) -> str:
    return hashlib.pbkdf2_hmac("sha256", password.encode(), bytes.fromhex(salt), iterazioni).hex()


def _impronta(password: str) -> tuple[str, str]:
    """Sale nuovo e impronta da salvare per una password."""
    salt = secrets.token_hex(16)
    return salt, f"pbkdf2_sha256${ITERAZIONI}${_hash(password, salt, ITERAZIONI)}"


def _iterazioni(salvata: str) -> tuple[int, str]:
    """Iterazioni e impronta esadecimale di una riga salvata (anche nel formato di prima)."""
    m = _IMPRONTA.fullmatch(salvata or "")
    return (int(m.group(1)), m.group(2)) if m else (ITERAZIONI_VECCHIE, salvata or "")


def problema_password(password: str) -> str | None:
    """Perché una nuova password di admin non va bene (None se va bene)."""
    if len(password) < MIN_PASSWORD:
        return (f"La password deve avere almeno {MIN_PASSWORD} caratteri (meglio se più lunga: per esempio due o "
                "tre parole separate da spazi o trattini).")
    if len(set(password.lower())) < 6:
        return "La password è troppo ripetitiva: usare parole diverse."
    minuscola = password.lower()
    vietata = next((p for p in PAROLE_VIETATE if p in minuscola), None)
    if vietata:
        return f"La password non deve contenere «{vietata}»: è tra le prime che si provano."
    return None


def account_admin(db) -> Account:
    """L'account admin (creato se manca: database nuovo)."""
    a = db.query(Account).filter(Account.kind == KIND_ADMIN).first()
    if a is None:
        a = Account(username=ADMIN_USERNAME, kind=KIND_ADMIN)
        db.add(a)
        db.commit()
    return a


def password_is_set(db) -> bool:
    """L'account admin ha una password."""
    return account_admin(db).password_hash is not None


def accesso_configurato(db) -> bool:
    """Qualcuno può fare l'accesso: password di admin, o account di gare non archiviate."""
    if password_is_set(db):
        return True
    return any(account_attivo(db, a) for a in db.query(Account).filter(Account.kind != KIND_ADMIN))


def set_password(db, password: str):
    """Nuova password dell'account admin: i dispositivi collegati come admin vengono scollegati."""
    admin = account_admin(db)
    gia_impostata = admin.password_hash is not None
    admin.password_salt, admin.password_hash = _impronta(password)
    _set(db, K_ATTIVITA, datetime.utcnow().isoformat())
    pulizia = db.get(Setting, K_PULIZIA)
    if pulizia is not None:
        db.delete(pulizia)
    scollegati = revoke_account(db, admin.id)
    db.commit()
    if not gia_impostata:
        events.add("Password dell'account admin impostata")
    else:
        events.add("Password dell'account admin cambiata"
                   + (f": {scollegati} dispositivi scollegati" if scollegati else ""))


def account_attivo(db, account: Account) -> bool:
    """Un account di gara vale finché la sua gara esiste e non è archiviata; admin solo con la password.
    L'account del display pubblico vale solo se il display pubblico è abilitato nei parametri della gara."""
    if account.kind == KIND_ADMIN:
        return account.password_hash is not None
    comp = db.get(Competition, account.competition_id) if account.competition_id else None
    if account.kind == KIND_PUBBLICO and comp is not None and not comp.public_display_enabled:
        return False
    return comp is not None and not comp.is_archived() and bool(account.password_plain)


def id_display_pubblico(db, competition_id: int | None) -> int | None:
    """Il display pubblico che un account di gara può aprire: None se la gara non l'ha abilitato."""
    if not competition_id:
        return None
    comp = db.get(Competition, competition_id)
    if comp is None or not comp.public_display_enabled:
        return None
    d = db.query(Display).filter(Display.competition_id == competition_id, Display.is_public.is_(True)).first()
    return d.id if d else None


def autentica(db, username: str, password: str) -> Account | None:
    """L'account con questo nome utente e questa password, se può entrare adesso."""
    a = db.query(Account).filter(Account.username == username.strip().lower()).first()
    # Sempre un solo calcolo della password, qualunque sia l'account (o se non esiste): dal tempo di risposta
    # non si capisce quali nomi utente esistono né di che tipo sono. Lento apposta (PBKDF2): la pagina di accesso
    # lo chiama in un thread (main.accesso), così il server intanto risponde agli altri.
    if a is not None and a.kind == KIND_ADMIN and a.password_hash is not None:
        iterazioni, attesa = _iterazioni(a.password_hash)
        if not hmac.compare_digest(_hash(password, a.password_salt, iterazioni), attesa):
            return None
        if iterazioni < ITERAZIONI:  # impronta di una versione precedente: rifatta con le iterazioni di adesso
            a.password_salt, a.password_hash = _impronta(password)
            db.commit()
        return a
    _hash(password, "00" * 16)
    if a is None or a.kind == KIND_ADMIN:
        return None
    # Confronto delle impronte (sempre 32 byte), non dei testi: compare_digest su testi di lunghezza diversa
    # risponde subito, e il tempo direbbe quanto è lunga la password giusta.
    ok = bool(a.password_plain) and hmac.compare_digest(hashlib.sha256(password.encode()).digest(),
                                                         hashlib.sha256(a.password_plain.encode()).digest())
    return a if ok and account_attivo(db, a) else None


# --- Sessioni dei dispositivi ---

@dataclass
class SessionInfo:
    id: int
    account_id: int
    username: str
    kind: str
    competition_id: int | None
    team_ids: frozenset[int]
    public_display_id: int | None
    last_seen: datetime


_sessions: dict[str, SessionInfo] = {}   # impronta del token -> sessione (evita il database a ogni richiesta)


def _token_hash(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


def create_session(db, request: Request, account: Account) -> str:
    """Nuova sessione per il dispositivo che ha fatto l'accesso. Ritorna il token per il cookie."""
    token = secrets.token_urlsafe(32)
    s = AccessSession(
        token_hash=_token_hash(token), role=account.kind, account_id=account.id,
        ip=client_ip(request), user_agent=request.headers.get("user-agent", "")[:300],
        device_id=getattr(request.state, "device_id", None),
    )
    db.add(s)
    _set(db, K_ATTIVITA, datetime.utcnow().isoformat())
    db.commit()
    return token


def get_session(request: Request) -> SessionInfo | None:
    """Sessione valida del dispositivo, o None (cookie assente, revocato, scaduto, account non più valido).
    Riletta dal database al più ogni 30 secondi: un account eliminato o una gara archiviata valgono subito
    per le revoche (che svuotano la cache), entro 30 secondi per l'archiviazione automatica."""
    token = request.cookies.get(COOKIE_NAME, "")
    if not token or len(token) > 100:
        return None
    h = _token_hash(token)
    now = datetime.utcnow()
    info = _sessions.get(h)
    if info is None or (now - info.last_seen).total_seconds() > LAST_SEEN_EVERY:
        db = SessionLocal()
        try:
            s = db.query(AccessSession).filter(AccessSession.token_hash == h).first()
            if s is None or now - s.last_seen > SESSION_MAX_IDLE:
                _sessions.pop(h, None)
                return None
            account = db.get(Account, s.account_id) if s.account_id else None
            if account is None or not account_attivo(db, account):
                _sessions.pop(h, None)
                db.delete(s)
                db.commit()
                return None
            s.last_seen = now
            s.ip = client_ip(request)
            pubblico = id_display_pubblico(db, account.competition_id)
            info = SessionInfo(s.id, account.id, account.username, account.kind, account.competition_id,
                               frozenset(account.team_ids), pubblico, now)
            db.commit()
            _sessions[h] = info
        finally:
            db.close()
    return info


def get_session_info(db, account: Account, token: str) -> SessionInfo:
    """Informazioni della sessione appena creata (per scegliere la pagina iniziale dopo l'accesso)."""
    pubblico = id_display_pubblico(db, account.competition_id)
    s = db.query(AccessSession).filter(AccessSession.token_hash == _token_hash(token)).first()
    return SessionInfo(s.id if s else 0, account.id, account.username, account.kind, account.competition_id,
                       frozenset(account.team_ids), pubblico, datetime.utcnow())


def revoke_session(db, session_id: int):
    s = db.get(AccessSession, session_id)
    if s is not None:
        _sessions.pop(s.token_hash, None)
        db.delete(s)
        db.commit()


def revoke_account(db, account_id: int) -> int:
    """Scollega tutti i dispositivi di un account (senza commit). Ritorna quanti erano."""
    n = db.query(AccessSession).filter(AccessSession.account_id == account_id).delete()
    _sessions.clear()
    return n


def svuota_cache():
    """Le sessioni si rileggono dal database alla prossima richiesta (es. squadre di un account cambiate)."""
    _sessions.clear()


def revoke_all(db):
    db.query(AccessSession).delete()
    db.commit()
    _sessions.clear()


def logout(request: Request):
    token = request.cookies.get(COOKIE_NAME, "")
    if not token:
        return
    db = SessionLocal()
    try:
        s = db.query(AccessSession).filter(AccessSession.token_hash == _token_hash(token)).first()
        if s is not None:
            revoke_session(db, s.id)
    finally:
        db.close()


def permission_for_path(path: str) -> str | None:
    """Permesso necessario per un percorso aperto agli altri dispositivi; None se il percorso
    non è aperto a nessuno di loro (Admin, Regia...)."""
    if path == "/inserimento" or path.startswith("/inserimento/"):
        return PERM_INSERIMENTO
    if path == "/display" or path.startswith("/display/"):
        return PERM_DISPLAY
    return None


def session_allows(session: SessionInfo, permission: str, path: str = "") -> bool:
    """Primo controllo, sull'area (inserimento, display). Gara, squadre e display li controllano i percorsi
    con `accesso(request)`."""
    return permission in AREE.get(session.kind, set())


def home_for(session: SessionInfo) -> str:
    """Pagina iniziale di un dispositivo secondo il suo account."""
    if session.kind == KIND_PUBBLICO:
        if session.competition_id and session.public_display_id:
            return f"/display/{session.competition_id}/schermo/{session.public_display_id}"
        return "/display/"
    if session.kind == KIND_SQUADRE and session.competition_id:
        return f"/inserimento/{session.competition_id}"
    return "/inserimento/"


@dataclass(frozen=True)
class Accesso:
    """Cosa può fare chi fa la richiesta: il computer server e l'account admin tutto e sempre; gli account
    di gara solo la loro gara, le loro squadre e il display pubblico."""
    completo: bool
    kind: str = ""
    competition_id: int | None = None
    team_ids: frozenset[int] = frozenset()
    public_display_id: int | None = None

    def gara(self, comp_id: int):
        """403 se la gara non è quella dell'account."""
        if not self.completo and comp_id != self.competition_id:
            raise HTTPException(status_code=403, detail="Questo account non è abilitato per questa gara")

    def inserimento(self, comp_id: int):
        """403 se l'account non può inserire in questa gara."""
        self.gara(comp_id)
        if not self.completo and self.kind != KIND_SQUADRE:
            raise HTTPException(status_code=403, detail="Questo account non può inserire")

    def squadra(self, team_id: int) -> bool:
        return self.completo or team_id in self.team_ids

    def display(self, disp: Display) -> bool:
        """Gli account di gara aprono solo il display pubblico della loro gara, e solo se è abilitato
        (altrimenti public_display_id è None)."""
        return self.completo or (self.public_display_id is not None and disp.id == self.public_display_id)

    @property
    def corregge(self) -> bool:
        """Correggere ed eliminare consegne, assegnare i jolly mancanti: solo server e admin."""
        return self.completo


def accesso(request: Request) -> Accesso:
    if getattr(request.state, "is_local", False):
        return Accesso(completo=True, kind="server")
    s = getattr(request.state, "session", None)
    if s is None:
        raise HTTPException(status_code=403)
    if s.kind == KIND_ADMIN:
        return Accesso(completo=True, kind=KIND_ADMIN)
    return Accesso(completo=False, kind=s.kind, competition_id=s.competition_id, team_ids=s.team_ids,
                   public_display_id=s.public_display_id)


# --- Pulizia dopo 24 ore senza attività ---

def ultima_attivita(db) -> datetime | None:
    """Ultima attività dei dispositivi: pagina aperta con l'accesso (last_seen, aggiornato ogni 30 s),
    accesso riuscito o password impostata. L'uso dell'Admin sul computer server non conta."""
    valori = []
    v = _get(db, K_ATTIVITA)
    if v:
        try:
            valori.append(datetime.fromisoformat(v))
        except ValueError:
            pass
    m = db.query(func.max(AccessSession.last_seen)).scalar()
    if m:
        valori.append(m)
    return max(valori) if valori else None


def scadenza_inattivita(db) -> datetime | None:
    """Quando password e accessi verranno cancellati se nessun dispositivo li usa (None senza password)."""
    if not password_is_set(db):
        return None
    u = ultima_attivita(db)
    return (u or datetime.utcnow()) + INATTIVITA_MAX


def ultima_pulizia(db) -> datetime | None:
    """Quando la password è stata cancellata per inattività (finché non se ne imposta una nuova)."""
    v = _get(db, K_PULIZIA)
    try:
        return datetime.fromisoformat(v) if v else None
    except ValueError:
        return None


def pulizia_inattivita(db, adesso: datetime | None = None) -> bool:
    """Dopo INATTIVITA_MAX senza attività dei dispositivi cancella la password e scollega tutti.
    Chiamata all'avvio del server (prima che qualcuno possa collegarsi) e poi ogni pochi secondi.
    Ritorna True se ha cancellato qualcosa."""
    adesso = adesso or datetime.utcnow()
    if not password_is_set(db) and not db.query(AccessSession).count():
        return False
    u = ultima_attivita(db)
    if u is None:
        # password impostata da una versione precedente, senza data: le 24 ore partono da adesso
        _set(db, K_ATTIVITA, adesso.isoformat())
        db.commit()
        return False
    if adesso - u < INATTIVITA_MAX:
        return False
    scollegati = db.query(AccessSession).delete()
    admin = account_admin(db)
    admin.password_salt = admin.password_hash = None
    _set(db, K_PULIZIA, adesso.isoformat())
    sblocca_tutti_manuali(db)  # alla gara successiva gli indirizzi possono essere di altri dispositivi
    db.commit()
    _sessions.clear()
    events.add("Nessuna attività dei dispositivi per 24 ore: password dell'account admin cancellata"
               + (f" e {scollegati} dispositivi scollegati" if scollegati else ""))
    return True


# --- Dispositivi bloccati dall'Admin ---
# Per indirizzo (è quello che identifica un dispositivo prima dell'accesso). Un indirizzo bloccato non apre nessuna
# pagina, nemmeno quella di accesso, finché l'Admin non lo sblocca; i suoi accessi vengono cancellati. I blocchi
# restano anche riavviando il programma (impostazione K_BLOCCATI) e si azzerano con la pulizia dopo 24 ore di
# inattività: alla gara successiva il router potrebbe dare quell'indirizzo a un altro dispositivo.
K_BLOCCATI = "dispositivi_bloccati"
_bloccati: dict[str, dict] | None = None  # indirizzo -> {"quando": ISO (UTC), "nota": "browser · account"}


def _carica_bloccati(db=None) -> dict[str, dict]:
    global _bloccati
    if _bloccati is None:
        chiudi = db is None
        db = db or SessionLocal()
        try:
            dati = json.loads(_get(db, K_BLOCCATI) or "{}")
            _bloccati = {str(k): v for k, v in dati.items() if isinstance(v, dict)} if isinstance(dati, dict) else {}
        except ValueError:
            _bloccati = {}
        finally:
            if chiudi:
                db.close()
    return _bloccati


def _salva_bloccati(db):
    _set(db, K_BLOCCATI, json.dumps(_carica_bloccati(db), ensure_ascii=False))
    db.commit()


def bloccato(ip: str) -> bool:
    return ip in _carica_bloccati()


def dispositivi_bloccati(db) -> list[tuple[str, dict]]:
    """Indirizzi bloccati dall'Admin, dal più recente."""
    return sorted(_carica_bloccati(db).items(), key=lambda kv: kv[1].get("quando", ""), reverse=True)


def blocca(db, ip: str, nota: str = "") -> int:
    """Blocca un indirizzo e ne cancella gli accessi. Ritorna quanti dispositivi ha scollegato."""
    _carica_bloccati(db)[ip] = {"quando": datetime.utcnow().isoformat(timespec="seconds"), "nota": nota[:120]}
    n = db.query(AccessSession).filter(AccessSession.ip == ip).delete()
    _salva_bloccati(db)
    _sessions.clear()
    events.add(f"{ip}: bloccato dall'Admin" + (f" ({nota})" if nota else ""))
    return n


def blocca_automatico(ip: str, motivo: str):
    """Blocca un indirizzo che ha mandato una richiesta che un browser, usando le pagine del programma, non manda mai
    (vedi main.py). Come il blocco dell'Admin: resta finché l'Admin non lo sblocca (o fino alla pulizia dopo 24 ore).
    Mai il computer server, e nessun effetto se l'indirizzo è già bloccato."""
    if not ip or ip in LOOPBACK or bloccato(ip):
        return
    db = SessionLocal()
    try:
        _carica_bloccati(db)[ip] = {"quando": datetime.utcnow().isoformat(timespec="seconds"), "nota": "",
                                    "automatico": True, "motivo": motivo[:120]}
        db.query(AccessSession).filter(AccessSession.ip == ip).delete()
        _salva_bloccati(db)
    finally:
        db.close()
    _sessions.clear()
    events.add(f"{ip}: bloccato in automatico ({motivo})")


class EsploratoreDiPagine:
    """Chi cerca pagine che non esistono (/.env, /wp-admin…): oltre MAX risposte 404 in FINESTRA secondi dallo stesso
    indirizzo è un'esplorazione automatica. Qualche 404 capita anche ai browser veri (icone cercate dagli iPhone)."""
    MAX, FINESTRA = 20, 300

    def __init__(self):
        self._visti: dict[str, deque] = {}

    def non_trovata(self, ip: str) -> bool:
        """Registra un 404; True se l'indirizzo ha superato il limite."""
        adesso = time.monotonic()
        if len(self._visti) > 10000:
            self._visti.clear()
        q = self._visti.setdefault(ip, deque())
        q.append(adesso)
        while q and q[0] < adesso - self.FINESTRA:
            q.popleft()
        return len(q) >= self.MAX

    def dimentica(self, ip: str):
        self._visti.pop(ip, None)


esploratore = EsploratoreDiPagine()


def sblocca(db, ip: str) -> bool:
    """Toglie il blocco dell'Admin e quello automatico per i tentativi errati. False se non c'era nessun blocco."""
    trovato = _carica_bloccati(db).pop(ip, None) is not None
    if trovato:
        _salva_bloccati(db)
    esploratore.dimentica(ip)
    trovato = limiter.sblocca(ip) or trovato
    if trovato:
        events.add(f"{ip}: sbloccato dall'Admin")
    return trovato


def sblocca_tutti_manuali(db):
    """Pulizia dopo 24 ore: via tutti i blocchi dell'Admin (non serve commit: lo fa chi chiama)."""
    _carica_bloccati(db).clear()
    _set(db, K_BLOCCATI, "{}")


# --- Limite ai tentativi di accesso ---

class LoginLimiter:
    """Dopo MAX_FAILURES errori in WINDOW secondi un indirizzo è bloccato per LOCK secondi,
    raddoppiati a ogni nuovo blocco (fino a MAX_LOCK). Oltre GLOBAL_MAX errori al minuto da
    tutti gli indirizzi insieme (chi prova a cambiare indirizzo) per GLOBAL_LOCK secondi è bloccato
    ogni indirizzo che ha sbagliato negli ultimi WINDOW secondi: chi cambia indirizzo ha un solo
    tentativo per indirizzo. Restano liberi gli indirizzi senza errori recenti e quelli da cui
    qualcuno è già entrato: altrimenti chiunque, sbagliando apposta da più indirizzi, impedirebbe a
    tutti di entrare durante la gara. Durante un blocco anche la password giusta viene rifiutata,
    altrimenti i tentativi continuerebbero. L'Admin può togliere i blocchi."""
    MAX_FAILURES = 5
    WINDOW = 600
    LOCK = 60
    MAX_LOCK = 900
    GLOBAL_MAX = 20
    GLOBAL_LOCK = 60

    def __init__(self):
        self.entrati: set[str] = set()  # indirizzi da cui qualcuno è entrato (restano anche dopo "Togli i blocchi")
        self.reset()

    def reset(self):
        self.failures: dict[str, deque] = {}
        self.locked_until: dict[str, float] = {}
        self.lock_count: dict[str, int] = {}
        self.ultimo_errore: dict[str, float] = {}
        self.global_failures: deque = deque()
        self.global_locked_until = 0.0

    def wait_seconds(self, ip: str) -> int:
        """Secondi di blocco rimasti per questo indirizzo (0 = può provare)."""
        now = time.monotonic()
        remaining = max(self.locked_until.get(ip, 0) - now, 0)
        if (self.global_locked_until > now and ip not in self.entrati
                and now - self.ultimo_errore.get(ip, -self.WINDOW - 1) <= self.WINDOW):
            remaining = max(remaining, self.global_locked_until - now)
        return int(remaining + 0.999)

    def failure(self, ip: str):
        now = time.monotonic()
        self.ultimo_errore[ip] = now
        if len(self.ultimo_errore) > 10000:  # molti indirizzi diversi: si tengono gli errori recenti
            self.ultimo_errore = {k: v for k, v in self.ultimo_errore.items() if now - v <= self.WINDOW}
        q = self.failures.setdefault(ip, deque())
        q.append(now)
        while q and q[0] < now - self.WINDOW:
            q.popleft()
        if len(q) >= self.MAX_FAILURES:
            n = self.lock_count.get(ip, 0)
            lock = min(self.LOCK * (2 ** n), self.MAX_LOCK)
            self.locked_until[ip] = now + lock
            self.lock_count[ip] = n + 1
            q.clear()
            events.add(f"{ip}: troppi tentativi errati, bloccato per {lock} s")
        g = self.global_failures
        g.append(now)
        while g and g[0] < now - 60:
            g.popleft()
        if len(g) >= self.GLOBAL_MAX and self.global_locked_until < now:
            self.global_locked_until = now + self.GLOBAL_LOCK
            g.clear()
            events.add(f"Troppi tentativi errati da più indirizzi: per {self.GLOBAL_LOCK} s bloccati gli indirizzi "
                       "che hanno sbagliato (non quelli da cui si è già entrati)")

    def success(self, ip: str):
        self.failures.pop(ip, None)
        self.lock_count.pop(ip, None)
        self.ultimo_errore.pop(ip, None)
        self.entrati.add(ip)

    def sblocca(self, ip: str) -> bool:
        """Toglie il blocco automatico di un indirizzo (e ne azzera gli errori). False se non era bloccato."""
        era = self.locked_until.get(ip, 0) > time.monotonic() or self.wait_seconds(ip) > 0
        self.locked_until.pop(ip, None)
        self.failures.pop(ip, None)
        self.lock_count.pop(ip, None)
        self.ultimo_errore.pop(ip, None)  # fuori anche dal blocco di tutti gli indirizzi con errori recenti
        return era

    def active_locks(self) -> list[tuple[str, int]]:
        now = time.monotonic()
        out = [(ip, int(t - now + 0.999)) for ip, t in self.locked_until.items() if t > now]
        if self.global_locked_until > now:
            out.append(("indirizzi con errori recenti", int(self.global_locked_until - now + 0.999)))
        return out


limiter = LoginLimiter()


# --- Registro degli eventi di sicurezza (in memoria, ultimi 100; anche nel file di log) ---

class SecurityEvents:
    def __init__(self):
        self.items: deque = deque(maxlen=100)

    def add(self, text: str):
        import logging
        # Gli eventi contengono testi scelti da chi fa la richiesta (nome utente, percorso): niente "a capo" né
        # altri caratteri di controllo, altrimenti un nome utente aggiungerebbe righe false nel registro.
        text = "".join(c if c.isprintable() else " " for c in text)
        logging.getLogger("sicurezza").warning(text)
        self.items.appendleft((datetime.now(), text))

    def recent(self, n: int = 20) -> list:
        return list(self.items)[:n]


events = SecurityEvents()
