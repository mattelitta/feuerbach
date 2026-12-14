"""Dopo 24 ore senza attività dei dispositivi la password di accesso viene cancellata e tutti i dispositivi
scollegati (auth.pulizia_inattivita: all'avvio del server e poi ogni 2 secondi)."""
import time
from datetime import datetime, timedelta

from _util import check, db, finish, req
from gdm import auth
from gdm.database import SessionLocal


def aspetta(cond, secondi: float = 10) -> bool:
    fine = time.time() + secondi
    while time.time() < fine:
        if cond():
            return True
        time.sleep(0.25)
    return cond()


def password() -> bool:
    return bool(db("SELECT 1 FROM accounts WHERE kind='admin' AND password_hash IS NOT NULL"))


def fa(ore: float) -> str:
    return (datetime.utcnow() - timedelta(hours=ore)).isoformat(sep=" ")


req("/admin/password-accesso", {"password": "una frase lunga e sicura"})
attivita = db(f"SELECT value FROM settings WHERE key='{auth.K_ATTIVITA}'")
home = req("/admin/")[2]
check("password impostata: l'attività parte da adesso e la home Admin dice quando scadrà",
      password() and attivita and "Dopo 24 ore senza attività dei dispositivi" in home and "succederà il" in home)

# Un dispositivo collegato con una pagina aperta di recente tiene viva la password anche se è stata
# impostata molto tempo fa.
db("INSERT INTO access_sessions (token_hash, role, created_at, last_seen, ip, user_agent, account_id) "
   "VALUES ('a', 'admin', ?, ?, '10.0.0.5', 'prova', (SELECT id FROM accounts WHERE kind='admin'))", (fa(30), fa(2)))
db(f"UPDATE settings SET value=? WHERE key='{auth.K_ATTIVITA}'", (fa(30).replace(" ", "T"),))
time.sleep(5)
check("un dispositivo attivo da meno di 24 ore: password e accessi restano", password()
      and db("SELECT COUNT(*) FROM access_sessions")[0][0] == 1)

# un dispositivo bloccato dall'Admin: il blocco si azzera con la pulizia (alla gara dopo l'indirizzo può essere di altri)
db("INSERT INTO access_sessions (token_hash, role, created_at, last_seen, ip, user_agent, account_id) "
   "VALUES ('b', 'admin', ?, ?, '10.0.0.6', 'prova', (SELECT id FROM accounts WHERE kind='admin'))", (fa(30), fa(26)))
req(f"/admin/dispositivi/{db("SELECT id FROM access_sessions WHERE ip='10.0.0.6'")[0][0]}/blocca", {})
check("dispositivo bloccato dall'Admin (prima della pulizia)", "Dispositivi bloccati (1)" in req("/admin/")[2])
db("UPDATE access_sessions SET last_seen=?", (fa(25),))
check("24 ore senza attività: password cancellata e tutti i dispositivi scollegati",
      aspetta(lambda: not password()) and db("SELECT COUNT(*) FROM access_sessions")[0][0] == 0
      and db(f"SELECT 1 FROM settings WHERE key='{auth.K_PULIZIA}'"))
home = req("/admin/")[2]
check("pulizia dopo 24 ore: anche i blocchi dell'Admin sono tolti",
      "Dispositivi bloccati (0)" in home and db(f"SELECT value FROM settings WHERE key='{auth.K_BLOCCATI}'") == [("{}",)])
check("home Admin: avviso della password cancellata per inattività, da impostare di nuovo",
      "Password cancellata il" in home and "dopo 24 ore" in home and "succederà il" not in home)
st, _, pagina = req("/accesso")
check("pagina di accesso dei dispositivi: nessuna password impostata", st == 200 and password() is False)

req("/admin/password-accesso", {"password": "un'altra frase sicura 9"})
check("nuova password: l'avviso sparisce e le 24 ore ripartono",
      password() and not db(f"SELECT 1 FROM settings WHERE key='{auth.K_PULIZIA}'")
      and "Password cancellata il" not in req("/admin/")[2])

# Password impostata da una versione precedente (senza data dell'ultima attività): le 24 ore partono ora.
db(f"DELETE FROM settings WHERE key='{auth.K_ATTIVITA}'")
s = SessionLocal()
try:
    adesso = datetime.utcnow()
    cancellata = auth.pulizia_inattivita(s, adesso)
    dopo = auth.pulizia_inattivita(s, adesso + timedelta(hours=23))
    poi = auth.pulizia_inattivita(s, adesso + timedelta(hours=24, minutes=1))
finally:
    s.close()
check("password di una versione precedente: le 24 ore partono dal primo controllo",
      cancellata is False and dopo is False and poi is True and not password())
finish()
