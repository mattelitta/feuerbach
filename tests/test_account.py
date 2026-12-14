"""Account con nome utente e password: admin (la password di prima), display pubblico e squadre di una gara.
Migrazione, creazione (anche uno per squadra), password leggibili, limiti degli account di gara (gara, squadre,
display pubblico, tempi, storico, correzioni), revoche, archiviazione, backup ed esportazioni."""
import json
import re
import sqlite3
import sys
import tempfile
from pathlib import Path
from urllib.parse import unquote

from sqlalchemy import create_engine

from _util import APP, REMOTE, check, db, finish, make_legacy_db, opener, req, skip
from gdm import migrations
from gdm import models  # noqa: F401
from gdm.database import Base

# --- migrazione: la password di prima diventa quella dell'account admin, i dispositivi restano collegati ---
tmp = Path(tempfile.mkdtemp(prefix="gdm-account-")) / "vecchio.db"
make_legacy_db(tmp)
c = sqlite3.connect(tmp)
c.execute("UPDATE competitions SET status='ended'")
c.execute("INSERT INTO settings (key, value) VALUES ('access_password_salt', 'aa'), ('access_password_hash', 'bb')")
c.execute("INSERT INTO access_sessions (token_hash, role, created_at, last_seen, ip, user_agent) "
          "VALUES ('t', 'completo', CURRENT_TIMESTAMP, CURRENT_TIMESTAMP, '10.0.0.9', 'prova')")
c.commit()
c.close()
e = create_engine(f"sqlite:///{tmp.as_posix()}")
migrations.run(e, tmp, lambda: Base.metadata.create_all(bind=e), fai_backup=False)
e.dispose()
c = sqlite3.connect(tmp)
admin = c.execute("SELECT id, username, password_salt, password_hash FROM accounts WHERE kind='admin'").fetchall()
check("migrazione: la vecchia password diventa quella dell'account «admin», i dispositivi restano collegati come admin",
      admin == [(admin[0][0], "admin", "aa", "bb")] if admin else False
      and c.execute("SELECT account_id FROM access_sessions").fetchall() == [(admin[0][0],)]
      and not c.execute("SELECT 1 FROM settings WHERE key LIKE 'access_password%'").fetchall())
check("migrazione: le gare già salvate tengono il display pubblico acceso (lo usavano già)",
      c.execute("SELECT public_display_enabled FROM competitions").fetchall() == [(1,)])
c.close()

# --- display pubblico e account della gara ---
req("/admin/gara/1")  # la pagina della gara li crea se mancano (gare di prima)
pubblico_disp = db("SELECT id, name FROM displays WHERE competition_id=1 AND is_public=1")
pubblico = db("SELECT username, password_plain FROM accounts WHERE competition_id=1 AND kind='pubblico'")
FORMATO = re.compile(r"^[A-Za-z-]+-[A-Za-z]+-\d{4}$")
from gdm.account import MATEMATICI, OGGETTI  # noqa: E402
check("parole delle password: niente termini fraintendibili («Seno», «Coseno»), solo lettere (facili da scrivere e "
      "dettare, senza trattini che spezzino lo schema), nessun doppione",
      not {"Seno", "Coseno"} & set(OGGETTI) and all(w.isalpha() for w in MATEMATICI + OGGETTI)
      and len(set(OGGETTI)) == len(OGGETTI) == 58 and len(set(MATEMATICI)) == len(MATEMATICI) == 60)
check("ogni gara ha il display «Pubblico» e il suo account, con una password leggibile",
      len(pubblico_disp) == 1 and pubblico_disp[0][1] == "Pubblico" and len(pubblico) == 1
      and pubblico[0][0].startswith("pubblico-") and FORMATO.match(pubblico[0][1]), str(pubblico))
st, h, _ = req("/admin/gara/1/accessi/per-squadra", {})
squadre = db("SELECT a.username, a.password_plain, a.team_ids_json, t.name FROM accounts a "
             "JOIN teams t ON a.team_ids_json = '[' || t.id || ']' WHERE a.kind='squadre' ORDER BY t.number")
check("un account per ogni squadra: nome dalla squadra con il suo numero e un suffisso casuale, password leggibile",
      len(squadre) == 4 and all(u.startswith(n.lower()[:5]) and re.fullmatch(r"[a-z0-9-]+-\d{2}[a-z2-9]{2}", u)
                                and FORMATO.match(p) for u, p, _, n in squadre), str(squadre))
st, h, _ = req("/admin/gara/1/accessi/per-squadra", {})
check("ripetuto: nessun account in più (le squadre ne hanno già uno)",
      db("SELECT COUNT(*) FROM accounts WHERE kind='squadre'")[0][0] == 4 and "già un account" in unquote(h["location"]))
pagina = req("/admin/gara/1/accessi")[2]
stampa = req("/admin/gara/1/accessi/stampa")[2]
check("pagina Accessi: nomi utente, password da mostrare con un tasto; stampa delle credenziali",
      all(u in pagina and p in pagina for u, p, _, _ in squadre) and "Mostra" in pagina
      and all(u in stampa and p in stampa for u, p, _, _ in squadre) and pubblico[0][1] in stampa)
team1, team2 = db("SELECT id FROM teams WHERE competition_id=1 AND number=1")[0][0], db("SELECT id FROM teams WHERE competition_id=1 AND number=2")[0][0]
st, h, _ = req("/admin/gara/1/accessi/nuovo", {"username": "Staff-Aula 2", "squadre": [str(team1)]})
check("nome utente non valido rifiutato", "non valido" in unquote(h["location"]))
st, h, _ = req("/admin/gara/1/accessi/nuovo", {"username": "staff-aula2", "squadre": [str(team1), str(team2)]})
check("account per più squadre con un nome scelto",
      db("SELECT team_ids_json FROM accounts WHERE username='staff-aula2'") == [(json.dumps(sorted([team1, team2])),)])
st, h, _ = req("/admin/gara/1/accessi/nuovo", {"username": "staff-aula2", "squadre": [str(team1)]})
check("nome utente già usato rifiutato", "già usato" in unquote(h["location"]))
pub_id = pubblico_disp[0][0]
st, h, _ = req(f"/regia/1/display/{pub_id}/elimina", {})
st2, h2, _ = req(f"/regia/1/display/{pub_id}/interno", {"interno": "1"})
check("il display pubblico non si elimina e non diventa interno",
      "errore" in h["location"] and "errore" in h2["location"]
      and db(f"SELECT internal FROM displays WHERE id={pub_id}") == [(0,)])

if not REMOTE:
    skip("nessun indirizzo secondario: controlli dei dispositivi in rete saltati")
    finish()
    sys.exit(0)

req("/regia/1/display/aggiungi", {"name": "Sala staff"})
sala = db("SELECT id FROM displays WHERE name='Sala staff'")[0][0]
req("/admin/gara/1/copia", {})  # un'altra gara


def entra(username, password):
    op = opener()
    st, h, _ = req("/accesso", {"username": username, "password": password, "next": "/"}, op=op, base=REMOTE)
    return op, st, h.get("location", "")


def r(op, path, data=None):
    return req(path, data, op=op, base=REMOTE)


# --- account del display pubblico ---
op, st, loc = entra(pubblico[0][0], pubblico[0][1])
check("display pubblico: dopo l'accesso va dritto al suo display", st == 303 and loc == f"/display/1/schermo/{pub_id}", loc)
check("display pubblico: apre il suo display e i suoi dati", r(op, f"/display/1/schermo/{pub_id}")[0] == 200
      and r(op, f"/display/api/1/schermo/{pub_id}/stato")[0] == 200)
check("display pubblico: niente altri display, niente inserimento",
      r(op, f"/display/1/schermo/{sala}")[0] == 403 and r(op, f"/display/api/1/schermo/{sala}/stato")[0] == 403
      and r(op, "/inserimento/1")[0] == 303 and r(op, "/inserimento/1/soluzione",
                                                  {"team_number": "01", "problem_number": "01", "answer": "1"})[0] == 303
      and db("SELECT COUNT(*) FROM submissions")[0][0] == 0)
st, _, barra = r(op, f"/display/1")
check("display pubblico: l'elenco dei display rimanda al suo", st == 303)
op, st, loc = entra(pubblico[0][0], "sbagliata")
check("password sbagliata: rifiutata", st == 401)

# --- account di una squadra ---
u1, p1 = squadre[0][0], squadre[0][1]
sq, st, loc = entra(u1, p1)
check("account della squadra 01: dopo l'accesso va dritto all'inserimento della sua gara", st == 303 and loc == "/inserimento/1", loc)
pagina = r(sq, "/inserimento/1")[2]
risposte_giuste = [r[0] for r in db("SELECT answer FROM problems WHERE competition_id=1")]
check("la pagina di inserimento di una squadra non contiene le risposte giuste (né CORRETTA/ERRATA nella conferma)",
      not any(f'"{a}"' in pagina or f"'{a}'" in pagina for a in risposte_giuste) and "MOSTRA_ESITO = false" in pagina
      and "'CORRETTA'" not in pagina)
pagina_admin = req("/inserimento/1")[2]
check("staff e admin invece le hanno (per la conferma CORRETTA/ERRATA)",
      all(f'{n}: "{a}",' in pagina_admin for n, a in db("SELECT number, answer FROM problems WHERE competition_id=1"))
      and "MOSTRA_ESITO = true" in pagina_admin)
check("pagina di inserimento: numero della squadra già scritto e bloccato, niente storico né jolly mancanti",
      'const SQUADRA_FISSA = "01"' in pagina and "readonly" in pagina and "Storico consegne" not in pagina
      and "jolly-mancanti" not in pagina and "← Tutte le gare" not in pagina)


def consegna(op, squadra, risposta="0042", problema="01"):
    st, h, _ = r(op, "/inserimento/1/soluzione", {"team_number": squadra, "problem_number": problema, "answer": risposta})
    return unquote(h.get("location", ""))


def jolly(op, squadra, problema="02"):
    st, h, _ = r(op, "/inserimento/1/jolly", {"team_number": squadra, "problem_number": problema})
    return unquote(h.get("location", ""))


check("prima della partenza non si inserisce", "non è ancora iniziata" in consegna(sq, "01"))
req("/admin/gara/1/avvia", {})
check("a gara in corso: risposta per la sua squadra registrata", "errore" not in consegna(sq, "01")
      and db(f"SELECT COUNT(*) FROM submissions WHERE team_id={team1}")[0][0] == 1)
check("risposta per un'altra squadra rifiutata", "non può inserire per la squadra 02" in consegna(sq, "02")
      and db(f"SELECT COUNT(*) FROM submissions WHERE team_id={team2}")[0][0] == 0)
check("jolly per la sua squadra entro la scadenza", "errore" not in jolly(sq, "01"))
req("/inserimento/1/jolly", {"team_number": "02", "problem_number": "03"})  # l'admin, dal computer server
stato = json.loads(r(sq, "/inserimento/1/stato")[2])
check("lo stato della gara non rivela i jolly delle altre squadre", stato["jolly"] == {"1": 2}, str(stato["jolly"]))
req("/admin/gara/1/pausa", {})
check("in pausa non si inserisce", "in pausa" in consegna(sq, "01"))
req("/admin/gara/1/avvia", {})  # ripresa
req("/admin/gara/1/avanza-tempo", {"minutes": "6", "seconds": "0"})
check("dopo la scadenza dei jolly: jolly rifiutato, risposte ancora sì",
      "jolly è scaduto" in jolly(sq, "01") and "errore" not in consegna(sq, "01", "0001"))
check("storico non visibile se la gara non lo permette", r(sq, "/inserimento/1/consegne")[0] == 403)
db("UPDATE competitions SET team_history_visible=1 WHERE id=1")
st, _, storico = r(sq, "/inserimento/1/consegne")
sub2 = db(f"SELECT id FROM submissions WHERE team_id={team1}")[0][0]
check("storico permesso: solo le consegne della sua squadra, senza Modifica ed Elimina",
      st == 200 and "Pitagora" in storico and "Eulero" not in storico and "/modifica" not in storico and "/elimina" not in storico)
check("storico delle squadre: nessun esito (né colonna né colori): non sanno se una risposta è giusta",
      "Corretta" not in storico and "Errata" not in storico and ">Esito<" not in storico
      and "bg-green-50" not in storico and "bg-red-50" not in storico)
check("nessuna correzione e niente jolly mancanti",
      r(sq, f"/inserimento/1/consegne/{sub2}/elimina", {})[0] == 403 and r(sq, f"/inserimento/1/consegne/{sub2}/modifica")[0] == 403
      and r(sq, "/inserimento/1/jolly-mancanti", {})[0] == 403)
check("display: solo quello pubblico", r(sq, f"/display/1/schermo/{pub_id}")[0] == 200 and r(sq, f"/display/1/schermo/{sala}")[0] == 403)

# --- display pubblico: ognuno sceglie la schermata (tra quelle permesse in Regia) e la scala ---
def pubblico_api(op, vista="", scala=""):
    return json.loads(r(op, f"/display/api/1/schermo/{pub_id}/stato?vista={vista}&scala={scala}")[2])


pagina = r(sq, f"/display/1/schermo/{pub_id}")[2]
check("display pubblico: barra per scegliere schermata e scala", 'id="scelta-pubblica"' in pagina and "SCELTA_PUBBLICA = true" in pagina)
check("account di una squadra: dal display un tasto torna all'inserimento della sua gara",
      'href="/inserimento/1" class="torna"' in pagina
      and 'class="torna"' not in r(op, f"/display/1/schermo/{pub_id}")[2])  # l'account del display pubblico no
barra = r(sq, "/inserimento/1")[2]
check("barra in alto degli altri dispositivi: una riga anche su telefono (su schermi stretti solo il logo, niente nome)",
      '<span class="hidden sm:inline">Feuerbach</span>' in barra and 'data-breve="1"' in barra
      and 'data-breve=""' in req("/inserimento/1")[2])
check("un display normale non ha la barra", 'id="scelta-pubblica"' not in req(f"/display/1/schermo/{sala}")[2])
d = pubblico_api(sq)
check("schermate predefinite: classifica, valori dei problemi, classifica finale, messaggio; senza scelta la prima",
      d["viste_permesse"] == ["ranking", "problem_values", "final_ranking", "message"] and d["view"] == "ranking"
      and d["text_scale"] == 3, str(d.get("viste_permesse")))
d = pubblico_api(sq, "problem_values", "6")
check("schermata e scala scelte dal dispositivo", d["view"] == "problem_values" and d["text_scale"] == 6
      and d["problems"] and d["teams"] == [])
d = pubblico_api(sq, "matrix", "99")
check("schermata non permessa: la prima permessa, senza i dati del dettaglio; scala limitata a 7",
      d["view"] == "ranking" and d["text_scale"] == 7 and all("problem_contributions" not in t for t in d["teams"])
      and d["problems"] == [])
check("altri dispositivi non toccati: il display normale tiene la sua vista",
      json.loads(req(f"/display/api/1/schermo/{sala}/stato")[2])["view"] == db(f"SELECT current_view FROM displays WHERE id={sala}")[0][0])
req(f"/regia/1/display/{pub_id}/schermate", {"viste": ["matrix", "test", "ranking", "qualsiasi"]})
check("Regia: schermate salvate nell'ordine standard, senza la vista di prova né valori sconosciuti",
      db(f"SELECT public_views_json FROM displays WHERE id={pub_id}")[0][0] == '["ranking", "matrix"]'
      and "A scelta: Classifica · Matrice" in req("/regia/1")[2])
check("ora la matrice si può scegliere", pubblico_api(sq, "matrix")["view"] == "matrix")
check("solo il display pubblico ha le schermate a scelta", req(f"/regia/1/display/{sala}/schermate", {"viste": ["ranking"]})[0] == 400)
req(f"/regia/1/display/{pub_id}/schermate", {})
check("nessuna schermata permessa: solo il messaggio", pubblico_api(sq, "ranking")["view"] == "message")
req(f"/regia/1/display/{pub_id}/schermate", {"viste": ["ranking", "problem_values", "final_ranking", "message"]})

# --- display pubblico spento nei parametri della gara ---
campi = dict(re.findall(r'name="(\w+)"[^>]*value="([^"]*)"', req("/admin/gara/1/modifica")[2]))
campi.pop("display_pubblico", None)
campi.pop("storico_squadre", None)
req("/admin/gara/1/modifica", campi)
check("parametro salvato: display pubblico spento", db("SELECT public_display_enabled FROM competitions WHERE id=1")[0][0] == 0
      and "Spento" in req("/admin/gara/1")[2] and "Pubblico · spento" in req("/regia/1")[2])
check("spento: l'account del display pubblico non entra e i suoi dispositivi sono scollegati",
      entra(pubblico[0][0], pubblico[0][1])[1] == 401 and r(op, f"/display/1/schermo/{pub_id}")[0] == 303)
barra = r(sq, "/inserimento/1")[2]
check("spento: le squadre non vedono il display (rimandate all'inserimento) e la barra non lo propone",
      r(sq, f"/display/1/schermo/{pub_id}")[0] == 403 and r(sq, f"/display/api/1/schermo/{pub_id}/stato")[0] == 403
      and r(sq, "/display/")[2] == "" and 'href="/display/"' not in barra)
check("spento: le squadre inseriscono come prima", "errore" not in consegna(sq, "01", "0002"))
campi["display_pubblico"] = "1"
req("/admin/gara/1/modifica", campi)
op, st, loc = entra(pubblico[0][0], pubblico[0][1])
check("riacceso: l'account del display pubblico rientra e le squadre lo rivedono",
      st == 303 and r(sq, f"/display/1/schermo/{pub_id}")[0] == 200 and 'href="/display/"' in r(sq, "/inserimento/1")[2])
st, h, _ = req("/admin/crea", {"name": "Nuova", "threshold_minute": "60", "blackout_minute": "80"})
nuova_gara = int(re.search(r"/gara/(\d+)/", h["location"]).group(1))
check("gare nuove: display pubblico spento (va acceso apposta)",
      db(f"SELECT public_display_enabled FROM competitions WHERE id={nuova_gara}")[0][0] == 0)
check("un'altra gara: niente", r(sq, "/inserimento/2")[0] == 403 and r(sq, "/inserimento/2/stato")[0] == 403)

# --- l'account admin può tutto, sempre ---
req("/admin/password-accesso", {"password": "chiave dello staff 2026"})
ad, st, loc = entra("admin", "chiave dello staff 2026")
check("admin: altri display e altre gare", r(ad, f"/display/1/schermo/{sala}")[0] == 200 and r(ad, "/inserimento/2")[0] == 200)
req("/admin/gara/1/termina", {})
check("a gara terminata la squadra non inserisce più, l'admin sì (consegna in ritardo)",
      "terminata" in consegna(sq, "01", "0007") and "errore" not in consegna(ad, "02", "0007")
      and db(f"SELECT is_post_game FROM submissions WHERE team_id={team2}") == [(1,)])

# --- revoche ---
acc_id = db(f"SELECT id FROM accounts WHERE username='{u1}'")[0][0]
req(f"/admin/gara/1/accessi/{acc_id}/password", {})
nuova = db(f"SELECT password_plain FROM accounts WHERE id={acc_id}")[0][0]
check("nuova password: dispositivi scollegati, la vecchia non vale più, la nuova sì",
      r(sq, "/inserimento/1")[0] == 303 and entra(u1, p1)[1] == 401 and entra(u1, nuova)[1] == 303 and nuova != p1)
sq, _, _ = entra(u1, nuova)
req(f"/admin/gara/1/accessi/{acc_id}/squadre", {"squadre": [str(team2)]})
check("squadre cambiate: valgono subito anche per i dispositivi collegati",
      'const SQUADRA_FISSA = "02"' in r(sq, "/inserimento/1")[2])

# --- backup ed esportazioni ---
from gdm import backup as B  # noqa: E402
finale = B.GARE / f"{B.nome_gara(type('C', (), dict(name=db('SELECT name FROM competitions WHERE id=1')[0][0], date=db('SELECT date FROM competitions WHERE id=1')[0][0], uid=db('SELECT uid FROM competitions WHERE id=1')[0][0])))}.db"
c = sqlite3.connect(finale)
nel_backup = c.execute("SELECT COUNT(*) FROM accounts").fetchone()[0]
c.close()
esportato = Path(tempfile.mkdtemp()) / "e.db"
import urllib.request  # noqa: E402
from _util import BASE  # noqa: E402
esportato.write_bytes(urllib.request.urlopen(BASE + "/admin/backup/esporta/1").read())
c = sqlite3.connect(esportato)
nell_esportazione = c.execute("SELECT COUNT(*) FROM accounts").fetchone()[0]
c.close()
check("gli account della gara sono nel backup definitivo, non nel file esportato", nel_backup == 6 and nell_esportazione == 0,
      f"{nel_backup} / {nell_esportazione}")

# --- archiviazione: gli account della gara smettono di funzionare ---
req("/admin/gara/1/archivio", {"archiviata": "1"})
check("gara archiviata: dispositivi delle squadre fuori e accesso rifiutato (l'admin resta)",
      r(sq, "/inserimento/1")[0] == 303 and entra(u1, nuova)[1] == 401 and entra("admin", "chiave dello staff 2026")[1] == 303)

# --- ripristino di un backup con gli account: ricollegati alle squadre nuove, nomi utente non ripetuti ---
loc = req("/admin/backup/ripristina", {"f": finale.relative_to(B.BACKUP_DIR).as_posix()})[1].get("location", "")
req(loc, {"gara-1": "entrambe"})
nuova_gara = db("SELECT max(id) FROM competitions")[0][0]
copiati = db(f"SELECT username, team_ids_json FROM accounts WHERE competition_id={nuova_gara}")
squadre_nuove = {r[0] for r in db(f"SELECT id FROM teams WHERE competition_id={nuova_gara}")}
originali = {r[0] for r in db("SELECT username FROM accounts WHERE competition_id=1")}
check("ripristino come gara a sé: account copiati con nomi nuovi e squadre della gara nuova",
      len(copiati) == 6 and not ({u for u, _ in copiati} & originali)
      and all(set(json.loads(t or "[]")) <= squadre_nuove for _, t in copiati), str(copiati))

# --- dopo 24 ore senza attività si cancella solo la password di admin ---
from datetime import datetime, timedelta  # noqa: E402
from gdm import auth  # noqa: E402
from gdm.database import SessionLocal  # noqa: E402
s = SessionLocal()
try:
    auth.pulizia_inattivita(s, datetime.utcnow() + timedelta(hours=25))
finally:
    s.close()
check("24 ore senza attività: password di admin cancellata, quelle degli account di gara restano",
      db("SELECT password_hash FROM accounts WHERE kind='admin'") == [(None,)]
      and db(f"SELECT COUNT(*) FROM accounts WHERE competition_id={nuova_gara} AND password_plain IS NOT NULL")[0][0] == 6)
finish()
