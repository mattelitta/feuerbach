"""Squadre e problemi incollati da un foglio di calcolo (o scritti a mano), una riga per elemento.

Colonne separate da tabulazione (copia e incolla da Excel/LibreOffice), punto e virgola o virgola; senza
separatori basta "12 Nome". Il numero è facoltativo: chi non ce l'ha prende il primo numero libero.
  squadre:  [numero] nome [città] [ospite]       (ospite: "ospite", "sì", "x", "1"...)
  problemi: [numero] nome risposta               (risposta: un intero da 0 a 9999, scritto con 4 cifre)
Una prima riga di intestazione ("Numero; Nome; Città") viene saltata. Una riga con un numero già usato
aggiorna l'elemento esistente invece di aggiungerne uno nuovo; nulla viene mai cancellato.
`analizza_*` non tocca il database: serve sia per l'anteprima sia per l'applicazione vera, così le due
non possono dare risultati diversi.
"""
import re
from dataclasses import asdict, dataclass

from gdm.formato import solo_cifre

MAX_RIGHE = 500
NOME_MAX = 200
SI = {"ospite", "ospiti", "si", "sì", "s", "x", "1", "yes", "y", "true", "vero"}
NO = {"", "no", "n", "0", "false", "falso", "in gara"}
INTESTAZIONI = {"numero", "n", "n.", "nr", "num", "id", "nome", "squadra", "squadre", "città", "citta", "ospite",
                "problema", "problemi", "risposta", "soluzione"}


@dataclass
class Riga:
    riga: int                    # numero della riga nel testo incollato (per i messaggi)
    numero: int | None
    nome: str
    citta: str | None = None     # None = colonna assente: per le squadre già presenti resta com'è
    ospite: bool | None = None   # idem
    risposta: str = ""
    azione: str = "aggiungi"     # aggiungi | aggiorna | errore
    errore: str = ""
    prima: str = ""              # per "aggiorna": com'era prima (da mostrare nell'anteprima)

    def dict(self) -> dict:
        return asdict(self)


def _celle(linea: str) -> list[str]:
    """Colonne della riga; una sola se non ci sono separatori (la interpreta chi la usa)."""
    for sep in ("\t", ";", ","):
        if sep in linea:
            return [c.strip().strip('"').strip() for c in linea.split(sep)]
    return [linea.strip()]


def _intestazione(celle: list[str]) -> bool:
    parole = {c.lower().strip(" .:°") for c in celle if c}
    return bool(parole) and parole <= INTESTAZIONI | {"n°", "nº"} and not any(c.isdigit() for c in celle)


def _righe_testo(testo: str) -> list[tuple[int, list[str]]]:
    righe = []
    for i, linea in enumerate(testo.replace("\r\n", "\n").replace("\r", "\n").split("\n"), start=1):
        if not linea.strip():
            continue
        celle = _celle(linea)
        while celle and not celle[-1]:
            celle.pop()  # colonne vuote in fondo (celle vuote copiate dal foglio)
        if not celle:
            continue
        if not righe and _intestazione(celle):
            continue
        righe.append((i, celle))
    return righe


def _numero(cella: str) -> int | None:
    cella = cella.strip().rstrip(".")
    return int(cella) if solo_cifre(cella) else None


def _numera(righe: list[Riga], usati: set[int]):
    """Numeri ai senza numero (il primo libero) e controllo dei numeri ripetuti nell'elenco."""
    visti: dict[int, int] = {}
    for r in righe:
        if r.numero is not None and r.azione != "errore":
            if r.numero in visti:
                r.azione, r.errore = "errore", f"numero {r.numero:02d} ripetuto (anche alla riga {visti[r.numero]})"
            else:
                visti[r.numero] = r.riga
    occupati = set(usati) | set(visti)
    prossimo = 1
    for r in righe:
        if r.numero is None and r.azione != "errore":
            while prossimo in occupati:
                prossimo += 1
            r.numero = prossimo
            occupati.add(prossimo)


def analizza_squadre(testo: str, esistenti: dict[int, tuple[str, str, bool]]) -> list[Riga]:
    """esistenti: numero -> (nome, città, ospite) delle squadre già nella gara."""
    righe = []
    for n, celle in _righe_testo(testo)[:MAX_RIGHE]:
        if len(celle) == 1:  # senza separatori: "12 Nome", "12. Nome", "12) Nome" oppure solo "Nome"
            m = re.fullmatch(r"(\d+)(?:[\s.)\-:]+(.*))?", celle[0])
            celle = [m.group(1), (m.group(2) or "").strip()] if m else celle
        numero = _numero(celle[0])
        # prima colonna vuota (numero non indicato) o con il numero: il nome è nella colonna dopo
        resto = celle[1:] if numero is not None or (celle[0] == "" and len(celle) > 1) else celle
        nome = resto[0] if resto else ""
        citta = resto[1] if len(resto) > 1 else None
        segno = resto[2].lower().strip() if len(resto) > 2 else ""
        r = Riga(riga=n, numero=numero, nome=nome, citta=citta, ospite=(segno in SI) if len(resto) > 2 else None)
        if not nome:
            r.azione, r.errore = "errore", "manca il nome"
        elif len(nome) > NOME_MAX or len(citta or "") > NOME_MAX:
            r.azione, r.errore = "errore", f"nome o città troppo lunghi (al massimo {NOME_MAX} caratteri)"
        elif numero == 0:
            r.azione, r.errore = "errore", "il numero deve essere almeno 1"
        elif segno not in SI and segno not in NO:
            r.azione, r.errore = "errore", f"colonna ospite non chiara («{resto[2]}»): usare «ospite» oppure lasciarla vuota"
        elif len(resto) > 3 and any(resto[3:]):
            r.azione, r.errore = "errore", "troppe colonne (numero, nome, città, ospite)"
        righe.append(r)
    _numera(righe, set(esistenti))
    for r in righe:
        if r.azione != "errore" and r.numero in esistenti:
            nome, citta, ospite = esistenti[r.numero]
            r.azione = "aggiorna"
            r.prima = nome + (f" ({citta})" if citta else "") + (" — ospite" if ospite else "")
    return righe


def analizza_problemi(testo: str, esistenti: dict[int, tuple[str, str]]) -> list[Riga]:
    """esistenti: numero -> (nome, risposta) dei problemi già nella gara."""
    righe = []
    for n, celle in _righe_testo(testo)[:MAX_RIGHE]:
        if len(celle) == 1:  # "3 Geometria 137" senza separatori: numero, nome, risposta
            m = re.fullmatch(r"\s*(?:(\d+)[\s.)\-:]+)?(.+?)\s+(\S+)\s*", celle[0])
            celle = [x for x in (m.group(1), m.group(2), m.group(3)) if x is not None] if m else celle
        # numero solo con tre colonne, o con due se la seconda non è una risposta ("7; Nome": manca la risposta)
        numero = _numero(celle[0]) if len(celle) >= 3 or (len(celle) == 2 and not solo_cifre(celle[1].strip())) else None
        resto = celle[1:] if numero is not None or (celle[0] == "" and len(celle) >= 3) else celle
        nome = resto[0] if resto else ""
        risposta = resto[1].strip() if len(resto) > 1 else ""
        r = Riga(riga=n, numero=numero, nome=nome)
        if not nome:
            r.azione, r.errore = "errore", "manca il nome"
        elif len(nome) > NOME_MAX:
            r.azione, r.errore = "errore", f"nome troppo lungo (al massimo {NOME_MAX} caratteri)"
        elif not risposta:
            r.azione, r.errore = "errore", "manca la risposta"
        elif not solo_cifre(risposta, 4):
            r.azione, r.errore = "errore", f"risposta non valida («{risposta}»): un intero da 0 a 9999"
        elif numero == 0:
            r.azione, r.errore = "errore", "il numero deve essere almeno 1"
        elif len(resto) > 2 and any(resto[2:]):
            r.azione, r.errore = "errore", "troppe colonne (numero, nome, risposta)"
        else:
            r.risposta = f"{int(risposta):04d}"
        righe.append(r)
    _numera(righe, set(esistenti))
    for r in righe:
        if r.azione != "errore" and r.numero in esistenti:
            nome, risposta = esistenti[r.numero]
            r.azione = "aggiorna"
            r.prima = f"{nome} [{risposta}]"
    return righe


def riepilogo(righe: list[Riga], cosa: tuple[str, str]) -> str:
    """Es. "3 squadre aggiunte, 1 aggiornata" (cosa = ("squadra", "squadre"))."""
    def conta(n, verbo):
        if not n:
            return ""
        return f"{n} {cosa[0] if n == 1 else cosa[1]} {verbo + ('a' if n == 1 else 'e')}"
    parti = [conta(sum(r.azione == "aggiungi" for r in righe), "aggiunt"),
             conta(sum(r.azione == "aggiorna" for r in righe), "aggiornat")]
    return ", ".join(p for p in parti if p)
