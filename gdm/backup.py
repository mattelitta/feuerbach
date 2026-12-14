"""Backup, esportazione e importazione delle gare.

Un solo formato per tutto: un file SQLite con la stessa struttura del database del programma, che
contiene una gara o più gare (con squadre, problemi, consegne, jolly, bonus, avanzamenti e display),
senza l'account admin, gli accessi dei dispositivi e le impostazioni. Gli account della gara (display
pubblico e squadre, con le password leggibili) ci sono solo nei backup, non nei file esportati. Esportare, fare un backup e importare usano quel formato, e
ripristinare un backup è importarlo.

Cartelle (dentro DATA_DIR/backup):
  aggiornamenti/              copie dell'intero database prima di un aggiornamento (migrations.py)
  gare/<gara>.db              backup definitivo di ogni gara: alla fine, a ogni calcolo della classifica
                              finale e all'archiviazione (sovrascritto, mai cancellato dal programma)
  gare/eliminate/             copie delle gare prima di eliminarle o sostituirle con un'importazione
  gare/durante la gara/<gara>/minuto-NNN.db
                              backup a ogni minuto di gara: restano gli ultimi 5 e uno per ogni quarto
                              d'ora; la cartella si cancella quando la gara viene archiviata
Le gare si riconoscono dal codice univoco `Competition.uid` (le prime 6 cifre compaiono nei nomi dei file),
non dall'id, che cambia da un database all'altro.
"""
import json
import logging
import os
import re
import secrets
import shutil
import sqlite3
import time
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path

from gdm.logo import TIPI as LOGO_TIPI
from gdm.paths import DATA_DIR, DB_PATH, ROOT_DIR

log = logging.getLogger(__name__)

BACKUP_DIR = DATA_DIR / "backup"
AGGIORNAMENTI = BACKUP_DIR / "aggiornamenti"
GARE = BACKUP_DIR / "gare"
ELIMINATE = GARE / "eliminate"
DURANTE = GARE / "durante la gara"
STAGING = BACKUP_DIR / ".da importare"  # file caricati in attesa delle scelte dell'Admin

RECENTI = 5            # backup durante la gara: ultimi da tenere
QUARTO_D_ORA = 15      # ... più uno per ogni quarto d'ora di gara
META_KEY = "gdm_esportazione"  # riga di `settings` con le informazioni sul file esportato

# Tabelle con le righe di una gara (colonna competition_id), nell'ordine in cui si copiano.
TABELLE_GARA = ["teams", "problems", "submissions", "jolly_choices", "penalties", "time_adjustments", "displays"]


class ErroreImportazione(Exception):
    """Errore con un messaggio già adatto all'Admin."""


def versione_app() -> str:
    try:
        return (ROOT_DIR / "VERSION").read_text(encoding="utf-8").strip()
    except OSError:
        return ""


# --- nomi dei file ---

def _pulisci(testo: str) -> str:
    """Testo utilizzabile come nome di file su Windows."""
    testo = re.sub(r'[<>:"/\\|?*\x00-\x1f]', " ", testo)
    testo = re.sub(r"\s+", " ", testo).strip().rstrip(". ")
    return testo[:80] or "gara"


def nome_gara(comp) -> str:
    """Nome dei file di una gara: "Nome 2026-05-29 (a1b2c3)" (data solo se indicata)."""
    base = comp.name + (f" {comp.date}" if comp.date else "")
    return f"{_pulisci(base)} ({(comp.uid or '')[:6]})"


def _suffisso(comp) -> str:
    return f"({(comp.uid or '')[:6]})"


def _trova(cartella: Path, comp, file: bool) -> list[Path]:
    """File o cartelle di una gara in `cartella`, anche con un nome vecchio (la gara è stata rinominata)."""
    if not cartella.is_dir():
        return []
    suff = _suffisso(comp)
    if file:
        return [p for p in cartella.iterdir() if p.is_file() and p.suffix == ".db" and p.stem.endswith(suff)]
    return [p for p in cartella.iterdir() if p.is_dir() and p.name.endswith(suff)]


def _scrivi_atomico(crea, dest: Path):
    """Crea il file in un nome temporaneo e lo sposta al suo posto solo se è completo."""
    dest.parent.mkdir(parents=True, exist_ok=True)
    tmp = dest.with_name(dest.name + ".tmp")
    tmp.unlink(missing_ok=True)
    try:
        crea(tmp)
        os.replace(tmp, dest)
    finally:
        tmp.unlink(missing_ok=True)


# --- esportazione ---

def _elapsed(riga: dict, adesso: datetime) -> float:
    """Tempo di gara di una riga della tabella competitions (come Competition.elapsed_seconds)."""
    started = _data(riga.get("started_at"))
    if started is None:
        return 0.0
    fine = adesso
    if riga.get("status") == "ended" and riga.get("ended_at"):
        fine = _data(riga["ended_at"])
    paused = riga.get("total_paused_seconds") or 0.0
    if riga.get("status") == "paused" and riga.get("paused_at"):
        paused += (fine - _data(riga["paused_at"])).total_seconds()
    return max(0.0, (fine - started).total_seconds() - paused + (riga.get("time_offset_seconds") or 0.0))


def _data(valore) -> datetime | None:
    if valore in (None, ""):
        return None
    if isinstance(valore, datetime):
        return valore
    return datetime.fromisoformat(str(valore))


def esporta(dest: Path, comp_ids: list[int] | None = None, tipo: str = "esportazione", sorgente: Path | None = None,
            account: bool = False):
    """Scrive in `dest` le gare indicate (tutte se None) con la struttura del database del programma.
    account=True (solo i backup) aggiunge gli account delle gare, con le loro password leggibili."""
    sorgente = sorgente or DB_PATH

    def crea(tmp: Path):
        conn = sqlite3.connect(tmp)
        try:
            conn.execute("ATTACH DATABASE ? AS src", (str(sorgente),))
            versione = conn.execute("PRAGMA src.user_version").fetchone()[0]
            schema = conn.execute("SELECT type, name, sql FROM src.sqlite_master "
                                  "WHERE sql IS NOT NULL AND name NOT LIKE 'sqlite_%' "
                                  "ORDER BY type = 'index'").fetchall()
            conn.execute("BEGIN")  # le letture che seguono vedono tutte lo stesso stato del database
            for _, _, sql in schema:
                conn.execute(sql)
            filtro, param = ("", ()) if comp_ids is None else (
                f" WHERE {{col}} IN ({','.join('?' * len(comp_ids))})", tuple(comp_ids))
            conn.execute("INSERT INTO main.competitions SELECT * FROM src.competitions" + filtro.format(col="id"), param)
            for tabella in TABELLE_GARA:
                conn.execute(f"INSERT INTO main.{tabella} SELECT * FROM src.{tabella}"
                             + filtro.format(col="competition_id"), param)
            if account and _ha_tabella(conn, "src", "accounts"):
                conn.execute("INSERT INTO main.accounts SELECT * FROM src.accounts WHERE competition_id IS NOT NULL"
                             + filtro.replace(" WHERE ", " AND ").format(col="competition_id"), param)
            conn.row_factory = sqlite3.Row
            adesso = datetime.utcnow()
            tempi = {r["uid"]: _elapsed(dict(r), adesso) for r in conn.execute("SELECT * FROM main.competitions")}
            conn.row_factory = None
            meta = {"versione_app": versione_app(), "creato_utc": adesso.isoformat(), "tipo": tipo, "tempo_di_gara": tempi}
            conn.execute("INSERT INTO main.settings (key, value) VALUES (?, ?)", (META_KEY, json.dumps(meta)))
            conn.commit()
            conn.execute("DETACH DATABASE src")
            conn.execute(f"PRAGMA user_version = {int(versione)}")
        finally:
            conn.close()

    _scrivi_atomico(crea, dest)


def _ha_tabella(conn, schema: str, tabella: str) -> bool:
    return conn.execute(f"SELECT 1 FROM {schema}.sqlite_master WHERE type='table' AND name=?", (tabella,)).fetchone() is not None


# --- backup automatici ---

def backup_finale(comp):
    """Backup definitivo della gara (alla fine, a ogni calcolo della classifica finale, all'archiviazione)."""
    dest = GARE / f"{nome_gara(comp)}.db"
    esporta(dest, [comp.id], tipo="finale", account=True)
    for vecchio in _trova(GARE, comp, file=True):  # nome cambiato: il backup vecchio è sostituito dal nuovo
        if vecchio != dest:
            vecchio.unlink(missing_ok=True)
    return dest


def copia_prima_di(comp, motivo: str) -> Path:
    """Copia permanente di una gara prima di eliminarla o sostituirla."""
    stamp = datetime.now().strftime("%Y-%m-%d %H-%M-%S")
    dest = ELIMINATE / f"{nome_gara(comp)} - {motivo} il {stamp}.db"
    esporta(dest, [comp.id], tipo=motivo, account=True)
    return dest


def cartella_durante(comp, crea: bool = True) -> Path:
    """Cartella dei backup durante la gara (rinominata se il nome della gara è cambiato)."""
    dest = DURANTE / nome_gara(comp)
    for vecchia in _trova(DURANTE, comp, file=False):
        if vecchia != dest and not dest.exists():
            vecchia.rename(dest)
    if crea:
        dest.mkdir(parents=True, exist_ok=True)
    return dest


def _minuto(p: Path) -> int | None:
    m = re.fullmatch(r"minuto-(\d+)", p.stem)
    return int(m.group(1)) if m else None


def da_tenere(minuti: list[int]) -> set[int]:
    """Backup durante la gara da conservare: gli ultimi RECENTI e, per ogni quarto d'ora, il primo
    backup dal suo inizio (il minuto 15, 30… o il primo dopo, se un avanzamento del tempo l'ha saltato)."""
    minuti = sorted(set(minuti))
    tenere = set(minuti[-RECENTI:])
    for m in minuti:
        quarto = m // QUARTO_D_ORA
        if not any(x // QUARTO_D_ORA == quarto and x < m for x in minuti):
            tenere.add(m)
    return tenere


def backup_minuto(comp, minuto: int) -> Path:
    """Backup al minuto di gara indicato, poi pulizia di quelli non più necessari."""
    cartella = cartella_durante(comp)
    dest = cartella / f"minuto-{minuto:03d}.db"
    esporta(dest, [comp.id], tipo="durante la gara", account=True)
    file = {m: p for p in cartella.glob("minuto-*.db") if (m := _minuto(p)) is not None}
    tenere = da_tenere(list(file))
    for m, p in file.items():
        if m not in tenere:
            p.unlink(missing_ok=True)
    return dest


def ultimo_minuto(comp) -> int:
    """Minuto dell'ultimo backup durante la gara (-1 se non ce ne sono)."""
    cartella = cartella_durante(comp, crea=False)
    if not cartella.is_dir():
        return -1
    return max((m for p in cartella.glob("minuto-*.db") if (m := _minuto(p)) is not None), default=-1)


def cancella_durante(comp):
    for cartella in {cartella_durante(comp, crea=False), *_trova(DURANTE, comp, file=False)}:
        shutil.rmtree(cartella, ignore_errors=True)


class Pianificatore:
    """Decide quando fare i backup automatici; chiamato ogni pochi secondi dal ciclo del server."""

    def __init__(self):
        self._ultimo: dict[str, int] = {}     # uid -> minuto dell'ultimo backup durante la gara
        self._finali: set[str] = set()        # uid di gare terminate con il backup definitivo già fatto
        self._archiviate: set[str] = set()    # uid già sistemate dopo l'archiviazione

    def esegui(self, db):
        from gdm.models import Competition
        for comp in db.query(Competition).filter(Competition.status.in_(("running", "ended"))):
            try:
                if comp.status == "running":
                    minuto = int(comp.elapsed_seconds() // 60)
                    if comp.uid not in self._ultimo:
                        self._ultimo[comp.uid] = ultimo_minuto(comp)
                    if minuto < self._ultimo[comp.uid]:  # tempo corretto all'indietro (avanzamento ridotto)
                        self._ultimo[comp.uid] = minuto - 1
                    if minuto > self._ultimo[comp.uid]:
                        backup_minuto(comp, minuto)
                        self._ultimo[comp.uid] = minuto
                elif comp.is_archived():
                    # Anche l'archiviazione automatica (24 ore dopo la fine): backup definitivo aggiornato,
                    # poi via i backup durante la gara.
                    if comp.uid not in self._archiviate:
                        if _trova(DURANTE, comp, file=False) or not _trova(GARE, comp, file=True):
                            archiviata(comp)
                        self._archiviate.add(comp.uid)
                else:
                    # Terminata (anche allo scadere del tempo): backup definitivo, se non c'è ancora.
                    self._archiviate.discard(comp.uid)
                    if comp.uid not in self._finali:
                        if not _trova(GARE, comp, file=True):
                            backup_finale(comp)
                        self._finali.add(comp.uid)
            except Exception:
                log.exception("Backup automatico della gara %s non riuscito", comp.id)


def archiviata(comp):
    """All'archiviazione: backup definitivo aggiornato e cancellazione dei backup durante la gara."""
    backup_finale(comp)
    cancella_durante(comp)


pianificatore = Pianificatore()


# --- elenco dei backup (pagina Admin) ---

@dataclass
class FileBackup:
    percorso: Path
    relativo: str
    nome: str
    dimensione: int
    modificato: datetime


@dataclass
class GruppoBackup:
    titolo: str
    file: list[FileBackup] = field(default_factory=list)


def _info(p: Path) -> FileBackup:
    st = p.stat()
    return FileBackup(p, p.relative_to(BACKUP_DIR).as_posix(), p.name, st.st_size, datetime.fromtimestamp(st.st_mtime))


def elenco() -> dict:
    """Backup presenti, per la pagina Admin."""
    def files(cartella: Path, schema: str = "*.db") -> list[FileBackup]:
        if not cartella.is_dir():
            return []
        return sorted((_info(p) for p in cartella.glob(schema) if p.is_file()), key=lambda f: f.modificato, reverse=True)
    durante = []
    if DURANTE.is_dir():
        for cartella in sorted((c for c in DURANTE.iterdir() if c.is_dir()), key=lambda c: c.name.lower()):
            gruppo = GruppoBackup(cartella.name, sorted(files(cartella, "minuto-*.db"), key=lambda f: f.nome, reverse=True))
            if gruppo.file:
                durante.append(gruppo)
    return {
        "definitivi": sorted(files(GARE), key=lambda f: f.nome.lower()),
        "durante": durante,
        "eliminate": files(ELIMINATE),
        "aggiornamenti": files(AGGIORNAMENTI),
    }


def risolvi(relativo: str) -> Path:
    """Percorso di un backup dal nome relativo usato nelle pagine; solo file .db dentro la cartella dei backup."""
    p = (BACKUP_DIR / relativo).resolve()
    if p.suffix != ".db" or not p.is_file() or BACKUP_DIR.resolve() not in p.parents or STAGING.resolve() in p.parents:
        raise ErroreImportazione("Backup non trovato.")
    return p


# --- importazione ---

@dataclass
class GaraNelFile:
    id: int
    uid: str
    name: str
    date: str
    status: str
    squadre: int
    problemi: int
    consegne: int
    tempo_di_gara: float
    ultima_modifica: str
    conflitto_id: int | None = None       # gara presente con lo stesso codice
    conflitto_stato: str = ""
    conflitto_consegne: int = 0
    conflitto_modifica: str = ""
    doppione_id: int | None = None        # gara presente con stesso nome e data ma codice diverso
    doppione_nome: str = ""


def _pulisci_staging():
    if STAGING.is_dir():
        limite = time.time() - 24 * 3600
        for p in STAGING.glob("*.db"):
            if p.stat().st_mtime < limite:
                p.unlink(missing_ok=True)


def prepara(sorgente: Path) -> str:
    """Copia un file da importare nell'area di attesa, lo controlla e lo porta alla struttura attuale.
    Ritorna il codice con cui ritrovarlo. Solleva ErroreImportazione."""
    _pulisci_staging()
    STAGING.mkdir(parents=True, exist_ok=True)
    codice = secrets.token_hex(8)
    dest = STAGING / f"{codice}.db"
    shutil.copyfile(sorgente, dest)
    try:
        _controlla_e_aggiorna(dest)
    except Exception:
        dest.unlink(missing_ok=True)
        raise
    return codice


LIMITE_VALORE = 32 * 1024 * 1024  # byte al massimo per un testo o un dato (i loghi sono al più 5 MB)


def _difese(conn):
    """Connessione SQLite a un file che arriva da fuori ("Defense against the dark arts" di sqlite.org): nessun
    valore oltre LIMITE_VALORE (un vincolo CHECK come length(hex(zeroblob(200000000))) faceva allocare ~1 GB
    durante l'aggiornamento del file), schema non fidato, controllo delle celle, niente mmap, modalità difensiva."""
    conn.setlimit(sqlite3.SQLITE_LIMIT_LENGTH, LIMITE_VALORE)
    conn.execute("PRAGMA trusted_schema = OFF")
    conn.execute("PRAGMA cell_size_check = ON")
    conn.execute("PRAGMA mmap_size = 0")
    if hasattr(conn, "setconfig"):
        conn.setconfig(sqlite3.SQLITE_DBCONFIG_DEFENSIVE, True)
    return conn


def _controlla_e_aggiorna(p: Path):
    from gdm import migrations
    with open(p, "rb") as f:
        if f.read(16) != b"SQLite format 3\x00":
            raise ErroreImportazione("Il file non è un backup di Feuerbach (non è un database).")
    try:
        conn = _difese(sqlite3.connect(p))
        try:
            estranei = _codice_nel_file(conn)  # prima di ogni altra lettura
            ok = "ok" if estranei else conn.execute("PRAGMA quick_check").fetchone()[0]
            versione = conn.execute("PRAGMA user_version").fetchone()[0]
            ha_gare = conn.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='competitions'").fetchone()
        finally:
            conn.close()
    except sqlite3.DatabaseError:
        raise ErroreImportazione("Il file è danneggiato o non è un backup di Feuerbach.")
    if ok != "ok":
        raise ErroreImportazione("Il file è danneggiato: non si può importare.")
    if estranei:
        log.warning("File da importare rifiutato: contiene %s", estranei)
        raise ErroreImportazione(f"Il file non è un backup di Feuerbach: contiene {estranei}, che il programma "
                                 "non crea mai. Non è stato importato.")
    if not ha_gare:
        raise ErroreImportazione("Il file non contiene gare di Feuerbach.")
    if versione > migrations.SCHEMA_VERSION:
        raise ErroreImportazione("Il file è stato creato da una versione più recente di Feuerbach: "
                                 "per importarlo bisogna prima aggiornare il programma.")
    if versione < migrations.SCHEMA_VERSION:
        from sqlalchemy import create_engine
        from gdm.database import Base
        from gdm import models  # noqa: F401
        from sqlalchemy import event
        e = create_engine(f"sqlite:///{p.as_posix()}")
        event.listen(e, "connect", lambda connessione, _record: _difese(connessione))
        try:
            migrations.run(e, p, lambda: Base.metadata.create_all(bind=e), fai_backup=False)
        except Exception as ex:
            raise ErroreImportazione("Il file è di una versione precedente e non è stato possibile adattarlo.") from ex
        finally:
            e.dispose()


def _codice_nel_file(conn) -> str:
    """Oggetti che il programma non crea mai e che farebbero eseguire codice a chi legge il file: viste (al posto
    di una tabella potrebbero calcolare all'infinito), trigger, tabelle virtuali e colonne calcolate. "" se non
    ce ne sono."""
    trovati = []
    for tipo, nome, sql in conn.execute("SELECT type, name, sql FROM sqlite_master"):
        if tipo in ("view", "trigger"):
            trovati.append(f"{'una vista' if tipo == 'view' else 'un trigger'} ({nome})")
        elif tipo == "table" and re.match(r"\s*create\s+virtual\b", sql or "", re.I):
            trovati.append(f"una tabella virtuale ({nome})")
        elif tipo == "table" and not nome.startswith("sqlite_"):
            # table_xinfo: hidden 2 e 3 sono le colonne calcolate (GENERATED ALWAYS AS)
            if conn.execute("SELECT 1 FROM pragma_table_xinfo(?) WHERE hidden IN (2, 3)", (nome,)).fetchone():
                trovati.append(f"una colonna calcolata ({nome})")
    return ", ".join(trovati[:3])


def file_in_attesa(codice: str) -> Path:
    if not re.fullmatch(r"[0-9a-f]{16}", codice or ""):
        raise ErroreImportazione("Importazione non trovata: caricare di nuovo il file.")
    p = STAGING / f"{codice}.db"
    if not p.is_file():
        raise ErroreImportazione("Importazione scaduta o già completata: caricare di nuovo il file.")
    return p


def _righe(conn, sql, params=()) -> list[dict]:
    conn.row_factory = sqlite3.Row
    try:
        return [dict(r) for r in conn.execute(sql, params)]
    finally:
        conn.row_factory = None


def _meta(conn) -> dict:
    try:
        r = conn.execute("SELECT value FROM settings WHERE key = ?", (META_KEY,)).fetchone()
        return json.loads(r[0]) if r else {}
    except (sqlite3.DatabaseError, ValueError):
        return {}


def _formatta(valore) -> str:
    """Data e ora (salvate in UTC nel database) nell'ora locale del computer."""
    d = _data(valore)
    return (d + (datetime.now() - datetime.utcnow())).strftime("%d/%m/%Y %H:%M") if d else ""


def _ultima_modifica(conn, comp_id: int, riga: dict) -> datetime | None:
    """Ultimo evento registrato di una gara (consegna, jolly, bonus, fine, calcolo della classifica)."""
    date = [_data(riga.get(c)) for c in ("ended_at", "final_computed_at", "started_at", "created_at")]
    for tabella, col in (("submissions", "submitted_at"), ("jolly_choices", "submitted_at"), ("penalties", "created_at")):
        r = conn.execute(f"SELECT max({col}) FROM {tabella} WHERE competition_id = ?", (comp_id,)).fetchone()
        date.append(_data(r[0]) if r and r[0] else None)
    date = [d for d in date if d]
    return max(date) if date else None


def _tempo_nel_file(riga: dict, meta: dict) -> float:
    """Tempo di gara raggiunto da una gara nel momento in cui il file è stato creato."""
    if riga.get("status") == "running":
        salvato = meta.get("tempo_di_gara", {}).get(riga.get("uid"))
        if salvato is not None:
            return float(salvato)
        # File senza informazioni (es. copia dell'intero database): l'ultimo battito del server.
        return _elapsed(riga, _data(riga.get("last_alive_at")) or datetime.utcnow())
    return _elapsed(riga, datetime.utcnow())


def analizza(p: Path, db) -> tuple[list[GaraNelFile], dict]:
    """Gare contenute in un file in attesa, con gli eventuali conflitti con quelle presenti."""
    from gdm.models import Competition, Submission
    conn = _difese(sqlite3.connect(p))
    live = sqlite3.connect(DB_PATH)
    try:
        meta = _meta(conn)
        gare = []
        for r in _righe(conn, "SELECT * FROM competitions ORDER BY id"):
            conta = {t: conn.execute(f"SELECT COUNT(*) FROM {t} WHERE competition_id = ?", (r["id"],)).fetchone()[0]
                     for t in ("teams", "problems", "submissions")}
            g = GaraNelFile(
                id=r["id"], uid=r.get("uid") or "", name=r["name"], date=r.get("date") or "", status=r["status"],
                squadre=conta["teams"], problemi=conta["problems"], consegne=conta["submissions"],
                tempo_di_gara=_tempo_nel_file(r, meta),
                ultima_modifica=_formatta(_ultima_modifica(conn, r["id"], r)),
            )
            presente = db.query(Competition).filter(Competition.uid == g.uid).first() if g.uid else None
            if presente:
                g.conflitto_id = presente.id
                g.conflitto_stato = presente.status
                g.conflitto_consegne = db.query(Submission).filter(Submission.competition_id == presente.id).count()
                riga = _righe(live, "SELECT * FROM competitions WHERE id = ?", (presente.id,))[0]
                g.conflitto_modifica = _formatta(_ultima_modifica(live, presente.id, riga))
            else:
                simile = db.query(Competition).filter(Competition.name == g.name, Competition.date == g.date).first()
                if simile:
                    g.doppione_id, g.doppione_nome = simile.id, simile.name
            gare.append(g)
        return gare, meta
    finally:
        conn.close()
        live.close()


@dataclass
class EsitoImportazione:
    importate: list[str] = field(default_factory=list)
    sostituite: list[str] = field(default_factory=list)
    saltate: list[str] = field(default_factory=list)
    in_pausa: list[str] = field(default_factory=list)
    id_toccati: list[int] = field(default_factory=list)

    def messaggio(self) -> str:
        parti = []
        if self.importate:
            parti.append("Importate: " + ", ".join(self.importate) + ".")
        if self.sostituite:
            parti.append("Sostituite: " + ", ".join(self.sostituite) + " (la versione precedente è tra le copie delle gare eliminate).")
        if self.in_pausa:
            parti.append("Erano in corso e sono state importate in pausa al minuto raggiunto: " + ", ".join(self.in_pausa)
                         + ". Per ripartire, premere Riprendi nella pagina della gara.")
        if self.saltate and not (self.importate or self.sostituite):
            parti.append("Nessuna gara importata.")
        return " ".join(parti)


def _colonne(conn, tabella: str, schema: str = "main") -> list[str]:
    return [r[1] for r in conn.execute(f"PRAGMA {schema}.table_info({tabella})")]


def importa(codice: str, scelte: dict[int, str], db) -> EsitoImportazione:
    """Importa le gare di un file in attesa secondo le scelte dell'Admin (id nel file -> "importa",
    "sostituisci", "entrambe" o "salta"). Solleva ErroreImportazione senza aver cambiato nulla."""
    from gdm.models import Competition
    p = file_in_attesa(codice)
    gare, meta = analizza(p, db)
    esito = EsitoImportazione()
    da_fare = []
    for g in gare:
        scelta = scelte.get(g.id, "salta")
        if scelta not in ("importa", "sostituisci", "entrambe"):
            esito.saltate.append(g.name)
            continue
        if scelta == "sostituisci":
            if g.conflitto_id is None:
                scelta = "importa"
            else:
                presente = db.get(Competition, g.conflitto_id)
                if presente.status == "running":
                    raise ErroreImportazione(f"La gara «{presente.name}» è in corso: per sostituirla bisogna prima "
                                             "metterla in pausa (o terminarla).")
        elif scelta == "importa" and g.conflitto_id is not None:
            raise ErroreImportazione(f"La gara «{g.name}» è già presente: scegliere se sostituirla, tenerle entrambe o saltarla.")
        da_fare.append((g, scelta))
    if not da_fare:
        esito.saltate = [g.name for g in gare]
        p.unlink(missing_ok=True)
        return esito

    # Copie di sicurezza delle gare che verranno sostituite, prima di toccare qualunque cosa.
    for g, scelta in da_fare:
        if scelta == "sostituisci":
            copia_prima_di(db.get(Competition, g.conflitto_id), "sostituita")
    db.close()  # la sessione non deve tenere aperta una transazione sul database mentre lo si modifica

    adesso = datetime.utcnow()
    conn = _difese(sqlite3.connect(DB_PATH, timeout=30))  # con il file importato collegato (ATTACH)
    try:
        conn.execute("ATTACH DATABASE ? AS f", (str(p),))
        conn.execute("BEGIN IMMEDIATE")
        for g, scelta in da_fare:
            nuovo_id = _copia_gara(conn, g, scelta, meta, adesso)
            esito.id_toccati.append(nuovo_id)
            nome = g.name + (" (importata)" if scelta == "entrambe" else "")
            (esito.sostituite if scelta == "sostituisci" else esito.importate).append(f"«{nome}»")
            if g.status == "running":
                esito.in_pausa.append(f"«{nome}»")
        conn.commit()
    except ErroreImportazione:
        conn.rollback()
        raise
    except Exception as e:
        conn.rollback()
        log.exception("Importazione non riuscita")
        raise ErroreImportazione("Importazione non riuscita: nessuna gara è stata modificata.") from e
    finally:
        conn.close()
    p.unlink(missing_ok=True)
    return esito


def _copia_gara(conn, g: GaraNelFile, scelta: str, meta: dict, adesso: datetime) -> int:
    """Copia una gara dal file (schema f) al database; ritorna il suo id nel database."""
    riga = _righe(conn, "SELECT * FROM f.competitions WHERE id = ?", (g.id,))[0]
    cols_db = set(_colonne(conn, "competitions"))
    if scelta == "entrambe":
        riga["name"] = riga["name"] + " (importata)"
        riga["uid"] = secrets.token_hex(16)
    if riga.get("status") == "running":
        # Una gara in corso nel file riparte in pausa al minuto del backup (non al minuto di adesso).
        started = _data(riga["started_at"])
        riga["status"] = "paused"
        riga["paused_at"] = adesso.strftime("%Y-%m-%d %H:%M:%S.%f")
        riga["total_paused_seconds"] = ((adesso - started).total_seconds()
                                        + (riga.get("time_offset_seconds") or 0.0) - g.tempo_di_gara)
    for c in ("last_alive_at", "recovery_crash_at", "recovery_downtime_seconds"):
        if c in riga:
            riga[c] = None
    if riga.get("logo_type") not in LOGO_TIPI:  # solo i tipi che crea il programma (logo.py): mai una pagina HTML
        riga["logo"] = riga["logo_type"] = riga["logo_version"] = None
    colonne = [c for c in riga if c in cols_db and c != "id"]

    vecchie_squadre: dict[int, int] = {}  # sostituisci: id -> numero delle squadre di prima (per gli account)
    if scelta == "sostituisci":
        comp_id = g.conflitto_id
        vecchie_squadre = dict(conn.execute("SELECT id, number FROM main.teams WHERE competition_id = ?", (comp_id,)))
        for tabella in TABELLE_GARA:
            if tabella != "displays":  # i display restano: gli schermi già collegati continuano a funzionare
                conn.execute(f"DELETE FROM main.{tabella} WHERE competition_id = ?", (comp_id,))
        conn.execute(f"UPDATE main.competitions SET {', '.join(f'{c} = ?' for c in colonne)} WHERE id = ?",
                     [riga[c] for c in colonne] + [comp_id])
    else:
        cur = conn.execute(f"INSERT INTO main.competitions ({', '.join(colonne)}) VALUES ({', '.join('?' * len(colonne))})",
                           [riga[c] for c in colonne])
        comp_id = cur.lastrowid

    mappe: dict[str, dict[int, int]] = {"teams": {}, "problems": {}}
    for tabella in TABELLE_GARA:
        if tabella == "displays" and scelta == "sostituisci":
            continue
        cols = set(_colonne(conn, tabella))
        for r in _righe(conn, f"SELECT * FROM f.{tabella} WHERE competition_id = ? ORDER BY id", (g.id,)):
            vecchio = r.pop("id")
            r["competition_id"] = comp_id
            if "team_id" in r:
                r["team_id"] = mappe["teams"].get(r["team_id"])
            if "problem_id" in r:
                r["problem_id"] = mappe["problems"].get(r["problem_id"])
            if tabella == "displays":
                r["ip_address"], r["last_seen"] = "", None
            if r.get("team_id", 0) is None or r.get("problem_id", 0) is None:
                continue  # riga orfana nel file (squadra o problema mancanti): non si importa
            c = [k for k in r if k in cols]
            cur = conn.execute(f"INSERT INTO main.{tabella} ({', '.join(c)}) VALUES ({', '.join('?' * len(c))})",
                               [r[k] for k in c])
            if tabella in mappe:
                mappe[tabella][vecchio] = cur.lastrowid
    _copia_account(conn, g, scelta, comp_id, mappe["teams"], vecchie_squadre)
    return comp_id


def _copia_account(conn, g: GaraNelFile, scelta: str, comp_id: int, nuove_squadre: dict[int, int],
                   vecchie_squadre: dict[int, int]):
    """Account della gara: quelli del file (un backup) con le squadre ricollegate e un nome nuovo se il loro è
    già usato; se il file non ne ha (un file esportato) e la gara viene sostituita, restano i suoi, ricollegati
    alle squadre con lo stesso numero."""
    righe = _righe(conn, "SELECT * FROM f.accounts WHERE competition_id = ?", (g.id,)) if _ha_tabella(conn, "f", "accounts") else []
    presenti = [r[0] for r in conn.execute("SELECT id FROM main.accounts WHERE competition_id = ?", (comp_id,))]
    if not righe:
        if scelta == "sostituisci" and presenti:
            per_numero = dict(conn.execute("SELECT number, id FROM main.teams WHERE competition_id = ?", (comp_id,)))
            for acc_id, squadre in conn.execute("SELECT id, team_ids_json FROM main.accounts WHERE competition_id = ?",
                                                (comp_id,)).fetchall():
                vecchie = json.loads(squadre) if squadre else []
                nuove = [per_numero[vecchie_squadre[t]] for t in vecchie
                         if t in vecchie_squadre and vecchie_squadre[t] in per_numero]
                conn.execute("UPDATE main.accounts SET team_ids_json = ? WHERE id = ?", (json.dumps(sorted(nuove)), acc_id))
        return
    if presenti:  # sostituisci: gli account di prima lasciano il posto a quelli del backup
        segni = ",".join("?" * len(presenti))
        conn.execute(f"DELETE FROM main.access_sessions WHERE account_id IN ({segni})", presenti)
        conn.execute(f"DELETE FROM main.accounts WHERE id IN ({segni})", presenti)
    cols = set(_colonne(conn, "accounts"))
    for r in righe:
        # Solo account di gara come li crea il programma: un file può contenere qualunque cosa (es. un account
        # "admin" con una password nota, che darebbe l'accesso completo e non verrebbe mai cancellato).
        if r.get("kind") not in ("pubblico", "squadre"):
            log.warning("Importazione: account «%s» di tipo «%s» ignorato", r.get("username"), r.get("kind"))
            continue
        r.pop("id", None)
        r["competition_id"] = comp_id
        r["password_salt"] = r["password_hash"] = None
        r["password_plain"] = str(r.get("password_plain") or "")[:100] or None
        try:
            vecchie = [int(t) for t in json.loads(r.get("team_ids_json") or "[]")]
        except (ValueError, TypeError):
            vecchie = []
        r["team_ids_json"] = json.dumps(sorted(nuove_squadre[t] for t in vecchie if t in nuove_squadre))
        nome = str(r.get("username") or "").strip().lower()
        r["username"] = nome if re.fullmatch(r"[a-z0-9][a-z0-9._-]{1,39}", nome) else "account"
        base = r["username"].rsplit("-", 1)[0] if "-" in r["username"] else r["username"]
        while conn.execute("SELECT 1 FROM main.accounts WHERE username = ?", (r["username"],)).fetchone():
            r["username"] = f"{base}-{''.join(secrets.choice('abcdefghjkmnpqrstuvwxyz23456789') for _ in range(3))}"
        c = [k for k in r if k in cols]
        conn.execute(f"INSERT INTO main.accounts ({', '.join(c)}) VALUES ({', '.join('?' * len(c))})", [r[k] for k in c])
