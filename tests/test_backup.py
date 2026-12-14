"""Backup: codice univoco delle gare, esportazione, importazione con i conflitti (sostituisci, tieni entrambe,
salta), backup durante la gara (ultimi 5 + quarti d'ora), backup definitivo, pulizia all'archiviazione,
copie prima di eliminare o sostituire, cartelle, file non validi o di altre versioni."""
import json
import sqlite3
import tempfile
import time
import urllib.error
import urllib.parse
import urllib.request
import uuid
from datetime import datetime, timedelta
from pathlib import Path
from types import SimpleNamespace

from _util import BASE, DATI, DB, check, db, finish, make_legacy_db, opener, req
from gdm import backup as B
from gdm import migrations

BK = DATI / "backup"
TMP = Path(tempfile.mkdtemp(prefix="gdm-backup-test-"))


def scarica(percorso: str) -> bytes:
    return urllib.request.urlopen(BASE + percorso, timeout=15).read()


def carica(contenuto: bytes, nome: str = "gare.db") -> str:
    """Carica un file da importare; ritorna l'indirizzo a cui rimanda il server."""
    confine = uuid.uuid4().hex
    corpo = (f'--{confine}\r\nContent-Disposition: form-data; name="file"; filename="{nome}"\r\n'
             "Content-Type: application/octet-stream\r\n\r\n").encode() + contenuto + f"\r\n--{confine}--\r\n".encode()
    r = urllib.request.Request(BASE + "/admin/backup/importa", data=corpo, method="POST",
                               headers={"Content-Type": f"multipart/form-data; boundary={confine}"})
    try:
        opener().open(r, timeout=15)
    except urllib.error.HTTPError as e:
        return e.headers.get("location", "")
    return ""


def codice(location: str) -> str:
    return location.rsplit("/", 1)[-1] if location.startswith("/admin/backup/importa/") else ""


def scegli(cod: str, scelte: dict) -> str:
    return req(f"/admin/backup/importa/{cod}", scelte)[1].get("location", "")


def file_db(contenuto: bytes, nome: str) -> Path:
    p = TMP / nome
    p.write_bytes(contenuto)
    return p


def conta(p: Path, sql: str):
    c = sqlite3.connect(p)
    try:
        return c.execute(sql).fetchall()
    finally:
        c.close()


def aspetta(cond, secondi: float = 10) -> bool:
    fine = time.time() + secondi
    while time.time() < fine:
        if cond():
            return True
        time.sleep(0.25)
    return cond()


def gara(comp_id: int) -> SimpleNamespace:
    nome, data, uid = db("SELECT name, date, uid FROM competitions WHERE id=?", (comp_id,))[0]
    return SimpleNamespace(id=comp_id, name=nome, date=data, uid=uid)


def tempo_di_gara(comp_id: int) -> float:
    c = sqlite3.connect(DB)
    c.row_factory = sqlite3.Row
    try:
        return B._elapsed(dict(c.execute("SELECT * FROM competitions WHERE id=?", (comp_id,)).fetchone()), datetime.utcnow())
    finally:
        c.close()


# --- funzioni pure ---
check("da tenere: ultimi 5 e il primo di ogni quarto d'ora",
      B.da_tenere(list(range(41))) == {0, 15, 30, 36, 37, 38, 39, 40})
check("da tenere: un quarto d'ora saltato da un avanzamento tiene il primo backup dopo",
      B.da_tenere([0, 7, 16, 31, 32, 33, 34]) == {0, 16, 31, 32, 33, 34})
check("nome dei file: caratteri non ammessi da Windows tolti, data e codice breve",
      B.nome_gara(SimpleNamespace(name='Gara: A/B "finale"?', date="2026-05-29", uid="abcdef123")) == "Gara A B finale 2026-05-29 (abcdef)")

# --- codice univoco ---
uid1 = gara(1).uid
check("ogni gara ha un codice univoco di 32 caratteri", len(uid1) == 32)
req("/admin/gara/1/copia", {})
check("una copia della gara riceve un codice nuovo", gara(2).uid not in ("", uid1))

# --- eliminazione: prima una copia ---
req("/admin/gara/2/elimina", {})
eliminate = list((BK / "gare" / "eliminate").glob("*eliminata*.db"))
check("eliminare una gara ne salva prima una copia tra le eliminate",
      len(eliminate) == 1 and conta(eliminate[0], "SELECT name FROM competitions") == [("Gara di Prova (copia)",)]
      and not db("SELECT 1 FROM competitions WHERE id=2"))

# --- esportazione ---
req("/admin/password-accesso", {"password": "una frase lunga e sicura"})
req("/regia/1/display/aggiungi", {"name": "Proiettore"})
display1 = db("SELECT id FROM displays WHERE competition_id=1")[0][0]
F0 = scarica("/admin/backup/esporta/1")
f0 = file_db(F0, "f0.db")
check("esportazione di una gara: struttura attuale, una gara con le sue squadre, problemi e display",
      conta(f0, "PRAGMA user_version")[0][0] == migrations.SCHEMA_VERSION
      and conta(f0, "SELECT COUNT(*), uid FROM competitions") == [(1, uid1)]
      and conta(f0, "SELECT COUNT(*) FROM teams")[0][0] == 4 and conta(f0, "SELECT COUNT(*) FROM displays")[0][0] == 1)
check("esportazione: niente password né accessi, solo le informazioni sul file",
      [k for (k,) in conta(f0, "SELECT key FROM settings")] == [B.META_KEY]
      and conta(f0, "SELECT COUNT(*) FROM access_sessions")[0][0] == 0
      and json.loads(conta(f0, "SELECT value FROM settings")[0][0])["tipo"] == "esportazione")
tutte = file_db(scarica("/admin/backup/esporta-tutto"), "tutte.db")
check("esportazione di tutte le gare", conta(tutte, "SELECT COUNT(*) FROM competitions")[0][0] == 1)

# --- importazione: conflitto con la stessa gara ---
loc = carica(F0)
cod = codice(loc)
pagina = req(loc)[2] if cod else ""
check("importare la stessa gara: pagina delle scelte con il conflitto (sostituisci, entrambe, salta)",
      "già presente" in pagina and 'value="sostituisci"' in pagina and 'value="entrambe"' in pagina
      and 'value="salta"' in pagina, loc)
esito = scegli(cod, {})
check("senza scelta la gara viene saltata e il file in attesa cancellato",
      "Nessuna" in urllib.parse.unquote(esito) and db("SELECT COUNT(*) FROM competitions")[0][0] == 1
      and not list(B.STAGING.glob("*.db")))
cod = codice(carica(F0))
esito = urllib.parse.unquote(scegli(cod, {"gara-1": "entrambe"}))
nuova = db("SELECT id, name, uid FROM competitions WHERE id <> 1")
check("tieni entrambe: la gara del file entra come «(importata)» con un codice nuovo e un id nuovo",
      len(nuova) == 1 and nuova[0][1] == "Gara di Prova (importata)" and nuova[0][2] not in ("", uid1)
      and "Importate" in esito, esito)
id_importata = nuova[0][0]
check("tieni entrambe: squadre, problemi e display ricollegati alla gara nuova (display senza indirizzo)",
      db(f"SELECT COUNT(*) FROM teams WHERE competition_id={id_importata}")[0][0] == 4
      and db(f"SELECT COUNT(*) FROM problems WHERE competition_id={id_importata}")[0][0] == 4
      and db(f"SELECT name, ip_address FROM displays WHERE competition_id={id_importata}") == [("Proiettore", "")])

# --- una gara in corso non si sostituisce ---
db("UPDATE competitions SET duration_minutes=120, jolly_time_minutes=60, threshold_minute=100, blackout_minute=100 WHERE id=1")
req("/admin/gara/1/avvia", {})
for squadra, risposta in (("01", "0042"), ("02", "1111")):
    req("/inserimento/1/soluzione", {"team_number": squadra, "problem_number": "01", "answer": risposta})
cod = codice(carica(F0))
esito = urllib.parse.unquote(scegli(cod, {"gara-1": "sostituisci"}))
check("sostituire una gara in corso è rifiutato (prima va messa in pausa)",
      "in corso" in esito and db("SELECT COUNT(*) FROM submissions WHERE competition_id=1")[0][0] == 2, esito)
req(f"/admin/backup/importa/{cod}/annulla", {})

# --- backup durante la gara ---
cartella = B.DURANTE / B.nome_gara(gara(1))


def minuti():
    return sorted(int(p.stem.split("-")[1]) for p in cartella.glob("minuto-*.db"))


check("alla partenza: backup del minuto 0", aspetta(lambda: 0 in minuti()), str(minuti()))
for avanti, atteso in ((7, 7), (9, 16), (15, 31), (1, 32), (1, 33), (1, 34)):
    req("/admin/gara/1/avanza-tempo", {"minutes": str(avanti), "seconds": "0"})
    aspetta(lambda: atteso in minuti())
check("durante la gara: restano gli ultimi 5 e il primo di ogni quarto d'ora", minuti() == [0, 16, 31, 32, 33, 34], str(minuti()))
m34 = cartella / "minuto-034.db"
check("il backup durante la gara contiene le consegne, ed è segnato come tale",
      m34.exists() and conta(m34, "SELECT COUNT(*) FROM submissions")[0][0] == 2
      and json.loads(conta(m34, f"SELECT value FROM settings WHERE key='{B.META_KEY}'")[0][0])["tipo"] == "durante la gara")
pagina = req("/admin/backup")[2]
check("pagina Backup: elenca i backup durante la gara con Scarica e Ripristina",
      "minuto-034.db" in pagina and "Ripristina" in pagina and "Definitivi" in pagina)

# --- ripristino di un backup fatto durante la gara: in pausa al minuto del backup ---
loc = req("/admin/backup/ripristina", {"f": m34.relative_to(BK).as_posix()})[1].get("location", "")
pagina = req(loc)[2]
check("ripristinare un backup porta alla pagina delle scelte (gara in corso: avviso sulla pausa)",
      "Era in corso al minuto 34" in pagina, loc)
scegli(codice(loc), {"gara-1": "entrambe"})
id_ripresa = db("SELECT max(id) FROM competitions")[0][0]
stato, = db(f"SELECT status FROM competitions WHERE id={id_ripresa}")[0]
t = tempo_di_gara(id_ripresa)
check("la gara in corso nel backup viene importata in pausa al minuto 34, con le sue consegne",
      stato == "paused" and 34 * 60 <= t < 35 * 60
      and db(f"SELECT COUNT(*) FROM submissions WHERE competition_id={id_ripresa}")[0][0] == 2, f"{stato} {t}")

# --- backup definitivo e archiviazione ---
req("/admin/gara/1/termina", {})
finale = B.GARE / f"{B.nome_gara(gara(1))}.db"
check("a fine gara: backup definitivo della gara", finale.exists()
      and conta(finale, "SELECT status FROM competitions") == [("ended",)])
req("/admin/gara/1/calcola-finale", {})
check("il calcolo della classifica finale sovrascrive il backup definitivo",
      conta(finale, "SELECT final_ranking_json IS NOT NULL FROM competitions") == [(1,)])
db("UPDATE competitions SET ended_at=? WHERE id=1", ((datetime.utcnow() - timedelta(days=2)).isoformat(sep=" "),))
check("archiviazione automatica (24 ore dopo la fine): via i backup durante la gara, resta il definitivo",
      aspetta(lambda: not cartella.exists()) and finale.exists())

req(f"/admin/gara/{id_ripresa}/termina", {})
finta = B.DURANTE / B.nome_gara(gara(id_ripresa))
finta.mkdir(parents=True, exist_ok=True)
(finta / "minuto-001.db").write_bytes(b"")
req(f"/admin/gara/{id_ripresa}/archivio", {"archiviata": "1"})
check("archiviazione a mano: via i backup durante la gara, backup definitivo presente",
      not finta.exists() and (B.GARE / f"{B.nome_gara(gara(id_ripresa))}.db").exists())
check("gare con lo stesso nome: backup definitivi distinti (codice nel nome del file)",
      len(list(B.GARE.glob("Gara di Prova (importata)*.db"))) == 1 and len(list(B.GARE.glob("*.db"))) == 2,
      str([p.name for p in B.GARE.glob("*.db")]))

# --- sostituisci ---
cod = codice(carica(F0))
esito = urllib.parse.unquote(scegli(cod, {"gara-1": "sostituisci"}))
check("sostituisci: stessa gara (stesso id) con i dati del file, display della gara presente conservati",
      db("SELECT status FROM competitions WHERE id=1") == [("created",)]
      and db("SELECT COUNT(*) FROM submissions WHERE competition_id=1")[0][0] == 0
      and db("SELECT id FROM displays WHERE competition_id=1") == [(display1,)] and "Sostituite" in esito, esito)
check("sostituisci: prima viene salvata una copia della gara presente",
      len(list((BK / "gare" / "eliminate").glob("*sostituita*.db"))) == 1)

# --- scaricare un backup ---
rel = finale.relative_to(BK).as_posix()
check("scaricare un backup", scarica(f"/admin/backup/scarica?f={urllib.parse.quote(rel)}")[:15] == b"SQLite format 3")
st, h, _ = req("/admin/backup/scarica?f=" + urllib.parse.quote("../gare.db"))
check("non si scaricano file fuori dalla cartella dei backup", st == 303 and "errore" in h.get("location", ""))

# --- file non validi, di altre versioni ---
loc = urllib.parse.unquote(carica(b"questo non e un database"))
check("file che non è un database: rifiutato con un messaggio", "non è un backup" in loc, loc)
nuovo = file_db(F0, "nuovo.db")
c = sqlite3.connect(nuovo)
c.execute("PRAGMA user_version = 999")
c.commit()
c.close()
loc = urllib.parse.unquote(carica(nuovo.read_bytes()))
check("file di una versione più recente: rifiutato", "più recente" in loc, loc)
vecchio = TMP / "vecchio.db"
make_legacy_db(vecchio)
cod = codice(carica(vecchio.read_bytes()))
pagina = req(f"/admin/backup/importa/{cod}")[2] if cod else ""
scegli(cod, {"gara-1": "importa"})
check("file di una versione precedente (1.0): adattato e importato con un codice nuovo",
      "Vecchia gara" in pagina and db("SELECT COUNT(*) FROM competitions WHERE name='Vecchia gara' AND length(uid)=32")[0][0] == 1)

# --- cartella dei backup degli aggiornamenti ---
(DATI / "gare-backup-20250101-000000-schema3.db").write_bytes(b"x")
migrations.sposta_vecchi_backup(DB)
check("i backup degli aggiornamenti delle versioni precedenti vanno nella loro cartella",
      (BK / "aggiornamenti" / "gare-backup-20250101-000000-schema3.db").exists()
      and not (DATI / "gare-backup-20250101-000000-schema3.db").exists())
finish()
