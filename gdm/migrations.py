"""Migrazioni dello schema SQLite, numerate con PRAGMA user_version.

Per cambiare la struttura del database: aggiungere un passaggio in fondo a MIGRATIONS
(mai modificare o riordinare quelli esistenti) e aggiornare i modelli in models.py.
"""
import logging
import shutil
import sqlite3
from datetime import datetime
from pathlib import Path

log = logging.getLogger(__name__)


class MigrationError(Exception):
    pass


class SchemaTooNewError(Exception):
    pass


def _add_column(conn, table: str, column: str, ddl: str):
    columns = {row[1] for row in conn.exec_driver_sql(f"PRAGMA table_info({table})")}
    if column not in columns:
        conn.exec_driver_sql(f"ALTER TABLE {table} ADD COLUMN {column} {ddl}")


# Ogni passaggio deve essere idempotente: i database precedenti alla numerazione
# (user_version = 0) possono averne già applicati alcuni, e SQLite esegue i DDL
# fuori transazione, quindi un passaggio interrotto può essere ripetuto.
def _time_columns(c):
    _add_column(c, "competitions", "time_offset_seconds", "FLOAT DEFAULT 0")
    _add_column(c, "competitions", "last_alive_at", "DATETIME")
    _add_column(c, "competitions", "recovery_crash_at", "DATETIME")
    _add_column(c, "competitions", "recovery_downtime_seconds", "FLOAT")


def _backfill_time_adjustments(c):
    # La tabella time_adjustments la crea create_all; qui si registra come un unico avanzamento
    # l'eventuale tempo già avanzato prima che i singoli avanzamenti venissero salvati.
    c.exec_driver_sql(
        "INSERT INTO time_adjustments (competition_id, seconds, game_seconds_at, reason, created_at) "
        "SELECT id, time_offset_seconds, 0, 'manuale', CURRENT_TIMESTAMP FROM competitions "
        "WHERE time_offset_seconds > 0 "
        "AND id NOT IN (SELECT competition_id FROM time_adjustments)"
    )


def _final_columns(c):
    _add_column(c, "competitions", "insertions_locked", "BOOLEAN DEFAULT 0")
    _add_column(c, "competitions", "final_ranking_json", "TEXT")
    _add_column(c, "competitions", "final_computed_at", "DATETIME")
    # Le gare "bloccate" con la versione precedente restano con gli inserimenti bloccati;
    # la loro classifica finale va calcolata di nuovo con il tasto apposito.
    columns = {row[1] for row in c.exec_driver_sql("PRAGMA table_info(competitions)")}
    if "final_locked" in columns:
        c.exec_driver_sql("UPDATE competitions SET insertions_locked = 1 WHERE final_locked = 1")


def _blackout_columns(c):
    _add_column(c, "competitions", "blackout_manual", "BOOLEAN")
    _add_column(c, "competitions", "blackout_manual_at", "FLOAT")


def _archive_column(c):
    # Il blocco degli inserimenti diventa l'archiviazione: chi era bloccato resta chiuso (archiviato a mano).
    _add_column(c, "competitions", "archived_manual", "BOOLEAN")
    c.exec_driver_sql("UPDATE competitions SET archived_manual = 1 WHERE insertions_locked = 1")


def _uid_column(c):
    # Codice univoco di ogni gara: riconosce la stessa gara in database diversi (importazione dei backup).
    _add_column(c, "competitions", "uid", "VARCHAR(32)")
    c.exec_driver_sql("UPDATE competitions SET uid = lower(hex(randomblob(16))) WHERE uid IS NULL OR uid = ''")


def _message_columns(c):
    # Vista "Messaggio" dei display: testo scritto dalla regia (titolo grande e dettagli).
    _add_column(c, "competitions", "message_title", "VARCHAR(120)")
    _add_column(c, "competitions", "message_text", "TEXT")


def _logo_columns(c):
    # Logo personalizzato della gara, solo per i display (vedi logo.py).
    _add_column(c, "competitions", "logo", "BLOB")
    _add_column(c, "competitions", "logo_type", "VARCHAR(40)")
    _add_column(c, "competitions", "logo_version", "VARCHAR(16)")


def _accounts(c):
    # Account con nome utente e password (tabella accounts, creata da create_all). La password di accesso di
    # prima diventa quella dell'account "admin", e i dispositivi già collegati restano collegati come admin.
    _add_column(c, "access_sessions", "account_id", "INTEGER")
    _add_column(c, "competitions", "team_history_visible", "BOOLEAN DEFAULT 0")
    _add_column(c, "displays", "is_public", "BOOLEAN DEFAULT 0")
    impostazioni = dict(c.exec_driver_sql(
        "SELECT key, value FROM settings WHERE key IN ('access_password_salt', 'access_password_hash')").fetchall())
    if c.exec_driver_sql("SELECT 1 FROM accounts WHERE kind = 'admin'").first() is None:
        c.exec_driver_sql(
            "INSERT INTO accounts (username, kind, password_salt, password_hash, created_at) "
            "VALUES ('admin', 'admin', ?, ?, CURRENT_TIMESTAMP)",
            (impostazioni.get("access_password_salt"), impostazioni.get("access_password_hash")))
    admin_id = c.exec_driver_sql("SELECT id FROM accounts WHERE kind = 'admin'").scalar()
    c.exec_driver_sql("UPDATE access_sessions SET account_id = ? WHERE account_id IS NULL", (admin_id,))
    c.exec_driver_sql("DELETE FROM settings WHERE key IN ('access_password_salt', 'access_password_hash')")


def _rotation_columns(c):
    _add_column(c, "displays", "rotation_enabled", "BOOLEAN DEFAULT 0")
    _add_column(c, "displays", "rotation_views_json", "TEXT")
    _add_column(c, "displays", "rotation_seconds", "INTEGER DEFAULT 15")


def _display_pubblico(c):
    # Display pubblico da abilitare nei parametri (spento per le gare nuove): le gare già salvate lo usavano,
    # quindi restano abilitate. Colonna con DEFAULT 0 come nei database nuovi, poi 1 per quelle esistenti.
    _add_column(c, "competitions", "public_display_enabled", "BOOLEAN DEFAULT 0")
    c.exec_driver_sql("UPDATE competitions SET public_display_enabled = 1")
    _add_column(c, "displays", "public_views_json", "TEXT")


MIGRATIONS = [
    lambda c: _add_column(c, "displays", "text_scale", "INTEGER DEFAULT 3"),               # 1
    lambda c: _add_column(c, "competitions", "display_theme", "VARCHAR DEFAULT 'light'"),  # 2
    lambda c: _add_column(c, "submissions", "device_id", "VARCHAR(64)"),                   # 3
    _time_columns,                                                                         # 4
    _backfill_time_adjustments,                                                            # 5
    _final_columns,                                                                        # 6
    _blackout_columns,                                                                     # 7
    lambda c: _add_column(c, "competitions", "starting_score", "INTEGER"),                 # 8
    lambda c: _add_column(c, "competitions", "jolly_reveal", "VARCHAR(10) DEFAULT 'immediate'"),  # 9
    lambda c: _add_column(c, "submissions", "added_by_admin", "BOOLEAN DEFAULT 0"),          # 10
    # 11: accessi per dispositivo (tabella access_sessions, creata da create_all); il vecchio segreto
    # del cookie unico non serve più, e i dispositivi rifanno l'accesso una volta.
    lambda c: c.exec_driver_sql("DELETE FROM settings WHERE key = 'cookie_secret'"),          # 11
    lambda c: _add_column(c, "displays", "internal", "BOOLEAN DEFAULT 0"),                     # 12
    _rotation_columns,                                                                         # 13
    lambda c: _add_column(c, "competitions", "questions_minutes", "INTEGER"),                  # 14
    _archive_column,                                                                           # 15
    # 16: tempo per le domande sul testo, 30 minuti di default anche per le gare già salvate (se durano di più)
    lambda c: c.exec_driver_sql("UPDATE competitions SET questions_minutes = 30 "
                                "WHERE questions_minutes IS NULL AND duration_minutes > 30"),     # 16
    _uid_column,                                                                               # 17
    _message_columns,                                                                          # 18
    _logo_columns,                                                                             # 19
    _accounts,                                                                                 # 20
    _display_pubblico,                                                                         # 21
]
SCHEMA_VERSION = len(MIGRATIONS)


def _get_version(conn) -> int:
    return conn.exec_driver_sql("PRAGMA user_version").scalar()


def _set_version(conn, version: int):
    conn.exec_driver_sql(f"PRAGMA user_version = {int(version)}")


def cartella_backup(db_path: Path) -> Path:
    """Cartella delle copie fatte prima degli aggiornamenti (vedi anche backup.py)."""
    return db_path.parent / "backup" / "aggiornamenti"


def sposta_vecchi_backup(db_path: Path):
    """Le versioni fino alla 1.3 salvavano queste copie accanto al database: vanno nella loro cartella."""
    vecchi = list(db_path.parent.glob("gare-backup-*.db"))
    if not vecchi:
        return
    dest = cartella_backup(db_path)
    dest.mkdir(parents=True, exist_ok=True)
    for f in vecchi:
        try:
            shutil.move(str(f), str(dest / f.name))
        except OSError:
            log.exception("Backup %s non spostato", f)


def backup(db_path: Path, from_version: int) -> Path:
    stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
    cartella = cartella_backup(db_path)
    cartella.mkdir(parents=True, exist_ok=True)
    dest = cartella / f"gare-backup-{stamp}-schema{from_version}.db"
    src = sqlite3.connect(db_path)
    dst = sqlite3.connect(dest)
    try:
        src.backup(dst)
    finally:
        dst.close()
        src.close()
    return dest


def run(engine, db_path: Path, create_tables, fai_backup: bool = True) -> str:
    """Porta il database allo schema corrente. Ritorna "nuovo", "invariato" o "aggiornato".
    fai_backup=False solo per i file da importare (sono già copie)."""
    if fai_backup:
        sposta_vecchi_backup(db_path)
    with engine.connect() as conn:
        existed = conn.exec_driver_sql(
            "SELECT 1 FROM sqlite_master WHERE type = 'table' AND name = 'competitions'"
        ).first() is not None
        version = _get_version(conn)

    if version > SCHEMA_VERSION:
        raise SchemaTooNewError(
            "Le gare salvate sono state create da una versione più recente di Feuerbach.\n\n"
            "Per usarle, installare la versione più recente del programma."
        )

    create_tables()  # crea solo le tabelle mancanti, non tocca quelle esistenti
    if not existed:
        with engine.begin() as conn:
            _set_version(conn, SCHEMA_VERSION)
        return "nuovo"
    if version == SCHEMA_VERSION:
        return "invariato"

    try:
        backup_path = backup(db_path, version) if fai_backup else db_path
    except Exception as e:
        log.exception("Backup del database non riuscito")
        raise MigrationError(
            "Non è stato possibile salvare una copia di sicurezza delle gare prima di aggiornarle, "
            "quindi non sono state modificate.\n\n"
            "Controllare che ci sia spazio libero sul disco e riaprire Feuerbach."
        ) from e
    log.info("Migrazione schema %s -> %s (backup: %s)", version, SCHEMA_VERSION, backup_path)

    for target in range(version + 1, SCHEMA_VERSION + 1):
        try:
            with engine.begin() as conn:
                MIGRATIONS[target - 1](conn)
                _set_version(conn, target)
        except Exception as e:
            log.exception("Migrazione al passaggio %s non riuscita", target)
            raise MigrationError(
                "Non è stato possibile adattare le gare salvate alla nuova versione.\n\n"
                f"Nessun dato è andato perso: la copia di sicurezza è nel file\n{backup_path}"
            ) from e
    return "aggiornato"
