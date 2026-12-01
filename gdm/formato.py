"""Formattazione di tempi e durate per i template (registrata come globali Jinja)."""
from datetime import datetime

from gdm.paths import ROOT_DIR


def _versione() -> str:
    try:
        return (ROOT_DIR / "VERSION").read_text(encoding="utf-8").strip()
    except OSError:
        return ""


# Aggiunta agli indirizzi di CSS e script ("?v=1.4.0"): dopo un aggiornamento del programma i browser di
# tablet e display li scaricano di nuovo invece di usare quelli vecchi che hanno in memoria.
VERSIONE = _versione()


def mmss(seconds: float) -> str:
    s = int(max(0, seconds))
    return f"{s // 60:02d}:{s % 60:02d}"


def durata(seconds: float) -> str:
    """Es. "45 s", "6 min 20 s", "2 h 5 min"."""
    s = int(round(max(0, seconds)))
    h, rest = divmod(s, 3600)
    m, s = divmod(rest, 60)
    if h:
        return f"{h} h {m} min"
    if m:
        return f"{m} min {s} s" if s else f"{m} min"
    return f"{s} s"


def ora_locale(utc: datetime) -> str:
    return (utc + (datetime.now() - datetime.utcnow())).strftime("%H:%M")


def data_ora_locale(utc: datetime) -> str:
    return (utc + (datetime.now() - datetime.utcnow())).strftime("%d/%m alle %H:%M")


ETICHETTE_STATO = {"created": "Non iniziata", "running": "In corso", "paused": "In pausa", "ended": "Terminata"}


def etichetta_stato(status: str) -> str:
    """Stato della gara in italiano, per le pagine (nel database resta in inglese)."""
    return ETICHETTE_STATO.get(status, status)


def registra(templates):
    templates.env.globals.update(mmss=mmss, durata=durata, ora_locale=ora_locale, data_ora_locale=data_ora_locale,
                                 etichetta_stato=etichetta_stato, ver=VERSIONE)
