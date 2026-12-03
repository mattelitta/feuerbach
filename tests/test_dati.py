"""Esportazione dei dati della gara in Excel (.xlsx scritto a mano) e CSV: fogli, valori, classifica con ospiti e
qualificate, caratteri speciali, niente formule, CSV per Excel in italiano. Se c'è LibreOffice, il file Excel viene
anche aperto davvero (convertito in CSV, foglio per foglio)."""
import csv
import io
import shutil
import subprocess
import tempfile
import urllib.request
import zipfile
from pathlib import Path
from xml.etree import ElementTree as ET

from _util import BASE, check, db, finish, req, skip

NS = {"m": "http://schemas.openxmlformats.org/spreadsheetml/2006/main"}

# --- una gara con un po' di tutto ---
db("UPDATE teams SET name=? WHERE competition_id=1 AND number=2", ('Eulero; "il grande" <&>',))
db("UPDATE teams SET name='=1+1' WHERE competition_id=1 AND number=3")
db("UPDATE competitions SET num_qualified=2 WHERE id=1")
req("/admin/gara/1/avvia", {})
for squadra, problema, risposta in (("01", "01", "0042"), ("02", "01", "0042"), ("02", "02", "1111"), ("04", "01", "0042")):
    req("/inserimento/1/soluzione", {"team_number": squadra, "problem_number": problema, "answer": risposta})
req("/inserimento/1/jolly", {"team_number": "01", "problem_number": "01"})
team3 = db("SELECT id FROM teams WHERE competition_id=1 AND number=3")[0][0]
req("/admin/gara/1/penalizzazioni/aggiungi", {"team_id": str(team3), "value": "-5", "note": "comportamento"})
req("/admin/gara/1/termina", {})


def scarica(percorso):
    with urllib.request.urlopen(BASE + percorso, timeout=15) as r:
        return r.headers, r.read()


h, contenuto = scarica("/admin/gara/1/dati.xlsx")
z = zipfile.ZipFile(io.BytesIO(contenuto))
parti_ok = all(ET.fromstring(z.read(n)) is not None for n in z.namelist())
fogli = [s.get("name") for s in ET.fromstring(z.read("xl/workbook.xml")).iter(f"{{{NS['m']}}}sheet")]
check("Excel: file valido (tutte le parti XML ben formate), un foglio per tabella, nome del file dalla gara",
      parti_ok and fogli == ["Gara", "Classifica", "Stato gara", "Problemi", "Consegne", "Jolly", "Bonus e penalità"]
      and "spreadsheetml" in h["Content-Type"] and "dati.xlsx" in h["Content-Disposition"], str(fogli))


def righe_foglio(n: int) -> list[list]:
    radice = ET.fromstring(z.read(f"xl/worksheets/sheet{n}.xml"))
    out = []
    for row in radice.iter(f"{{{NS['m']}}}row"):
        riga = {}
        for c in row.findall("m:c", NS):
            col = "".join(ch for ch in c.get("r") if ch.isalpha())
            t = c.find("m:is/m:t", NS)
            v = c.find("m:v", NS)
            riga[col] = t.text if t is not None else (v.text if v is not None else None)
        out.append(riga)
    return out


classifica = righe_foglio(2)
nomi = [r.get("C") for r in classifica[1:]]
ospite = next(r for r in classifica[1:] if r.get("C") == "Ospiti")
check("Excel, classifica: intestazione, nomi con caratteri speciali intatti, ospite senza posizione, qualificate",
      classifica[0]["A"] == "Posizione" and classifica[0]["G"] == "Qualificata"
      and 'Eulero; "il grande" <&>' in nomi and ospite.get("A") is None and ospite["E"] == "sì"
      and classifica[1]["A"] == "1" and classifica[1]["G"] == "sì", str(classifica[:3]))
check("Excel: un testo che comincia con = resta testo (nessuna formula)",
      "=1+1" in nomi and b"<f>" not in z.read("xl/worksheets/sheet2.xml"))
consegne = righe_foglio(5)
check("Excel, consegne: una riga per consegna con tempo, squadra, problema, esito",
      len(consegne) == 5 and consegne[0]["B"] == "Tempo di gara" and {r["I"] for r in consegne[1:]} == {"corretta", "errata"})
check("Excel, jolly e bonus", righe_foglio(6)[1]["B"] == "Pitagora" and righe_foglio(7)[1]["C"] == "-5"
      and righe_foglio(7)[1]["D"] == "comportamento")

h, dati_csv = scarica("/admin/gara/1/dati/classifica.csv")
testo = dati_csv.decode("utf-8")
righe = list(csv.reader(io.StringIO(testo.lstrip("\ufeff")), delimiter=";"))
check("CSV per Excel in italiano: UTF-8 con BOM, separatore «;», caratteri speciali intatti",
      dati_csv.startswith(b"\xef\xbb\xbf") and righe[0][:3] == ["Posizione", "Numero", "Squadra"]
      and any(r[2] == 'Eulero; "il grande" <&>' for r in righe[1:]) and "text/csv" in h["Content-Type"])
check("CSV: un testo che comincia con = prende un apostrofo (Excel non lo esegue)", any(r[2] == "'=1+1" for r in righe))
h, c = scarica("/admin/gara/1/dati/consegne.csv")
check("CSV delle consegne: una riga per consegna", len(list(csv.reader(io.StringIO(c.decode("utf-8-sig")), delimiter=";"))) == 5)
check("tabella inesistente: 404", req("/admin/gara/1/dati/altro.csv")[0] == 404)
pagina = req("/admin/gara/1")[2]
check("pagina della gara: Excel e un CSV per ogni tabella",
      'href="/admin/gara/1/dati.xlsx"' in pagina and pagina.count('/admin/gara/1/dati/') == 7)

# --- aperto davvero da LibreOffice, se c'è ---
soffice = next((p for p in (shutil.which("soffice"), r"C:\Program Files\LibreOffice\program\soffice.exe",
                            r"C:\Program Files (x86)\LibreOffice\program\soffice.exe", "/usr/bin/soffice") if p and Path(p).exists()), None)
if soffice is None:
    skip("LibreOffice non installato: il file Excel non è stato aperto davvero")
else:
    with tempfile.TemporaryDirectory() as tmp:
        f = Path(tmp) / "dati.xlsx"
        f.write_bytes(contenuto)
        profilo = Path(tmp) / "profilo"
        subprocess.run([soffice, f"-env:UserInstallation=file:///{profilo.as_posix()}", "--headless", "--convert-to",
                        "csv:Text - txt - csv (StarCalc):59,34,76,1,,0,false,true,false,false,false,-1",
                        "--outdir", tmp, str(f)], capture_output=True, timeout=120)
        letti = sorted(p.name for p in Path(tmp).glob("*.csv"))
        classifica_lo = next((p for p in Path(tmp).glob("*Classifica*.csv")), None)
        prima = classifica_lo.read_text(encoding="utf-8").splitlines()[0] if classifica_lo else ""
    check("LibreOffice apre il file Excel e legge tutti i fogli", len(letti) == 7 and prima.startswith("Posizione;Numero;Squadra"),
          str(letti))
finish()
