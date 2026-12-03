"""Fogli di calcolo senza librerie esterne: Excel (.xlsx, Office Open XML scritto a mano) e CSV.

Ogni tabella è (nome, intestazioni, righe); i valori sono testo, interi, decimali o None (cella vuota).
- xlsx: un foglio per tabella, intestazione in grassetto e bloccata in alto, colonne larghe quanto serve.
  Il testo è sempre testo (celle "inlineStr"): un nome che comincia con "=" non diventa una formula.
- csv: per Excel in italiano, cioè separatore ";" e UTF-8 con BOM (altrimenti accenti e "à" si rompono).
  Un testo che comincia con = + - @ (o con tabulazione o a capo) prende un apostrofo davanti, così Excel non lo
  esegue come formula.
"""
import csv
import io
import re
import zipfile
from xml.sax.saxutils import escape

Tabella = tuple[str, list[str], list[list]]

_NON_XML = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f]")


def _colonna(n: int) -> str:
    """0 -> A, 25 -> Z, 26 -> AA."""
    s = ""
    n += 1
    while n:
        n, r = divmod(n - 1, 26)
        s = chr(65 + r) + s
    return s


def _cella(rif: str, valore, stile: int = 0) -> str:
    s = f' s="{stile}"' if stile else ""
    if valore is None or valore == "":
        return f'<c r="{rif}"{s}/>' if stile else ""
    if isinstance(valore, bool):
        valore = "sì" if valore else "no"
    if isinstance(valore, (int, float)):
        return f'<c r="{rif}"{s}><v>{valore}</v></c>'
    testo = escape(_NON_XML.sub("", str(valore)))
    return f'<c r="{rif}"{s} t="inlineStr"><is><t xml:space="preserve">{testo}</t></is></c>'


def _foglio(intestazioni: list[str], righe: list[list]) -> str:
    larghezze = [len(str(h)) for h in intestazioni]
    for r in righe:
        for i, v in enumerate(r):
            if i < len(larghezze):
                larghezze[i] = max(larghezze[i], len(str(v)) if v is not None else 0)
    cols = "".join(f'<col min="{i + 1}" max="{i + 1}" width="{min(60, max(6, w + 2))}" customWidth="1"/>'
                   for i, w in enumerate(larghezze))
    xml = ['<?xml version="1.0" encoding="UTF-8" standalone="yes"?>',
           '<worksheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main">',
           '<sheetViews><sheetView workbookViewId="0"><pane ySplit="1" topLeftCell="A2" activePane="bottomLeft" '
           'state="frozen"/></sheetView></sheetViews>',
           f"<cols>{cols}</cols>" if cols else "", "<sheetData>"]
    for n, riga in enumerate([intestazioni] + righe, start=1):
        celle = "".join(_cella(f"{_colonna(i)}{n}", v, 1 if n == 1 else 0) for i, v in enumerate(riga))
        xml.append(f'<row r="{n}">{celle}</row>')
    xml.append("</sheetData></worksheet>")
    return "".join(xml)


def _nome_foglio(nome: str, usati: set[str]) -> str:
    nome = re.sub(r"[\[\]:*?/\\]", " ", nome).strip()[:31] or "Foglio"
    base, i = nome, 2
    while nome.lower() in usati:
        suff = f" ({i})"
        nome, i = base[:31 - len(suff)] + suff, i + 1
    usati.add(nome.lower())
    return nome


def xlsx(tabelle: list[Tabella]) -> bytes:
    usati: set[str] = set()
    nomi = [_nome_foglio(t[0], usati) for t in tabelle]
    out = io.BytesIO()
    with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr("[Content_Types].xml",
                   '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
                   '<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">'
                   '<Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/>'
                   '<Default Extension="xml" ContentType="application/xml"/>'
                   '<Override PartName="/xl/workbook.xml" '
                   'ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet.main+xml"/>'
                   '<Override PartName="/xl/styles.xml" '
                   'ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.styles+xml"/>'
                   + "".join(f'<Override PartName="/xl/worksheets/sheet{i}.xml" '
                             'ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.worksheet+xml"/>'
                             for i in range(1, len(tabelle) + 1))
                   + "</Types>")
        z.writestr("_rels/.rels",
                   '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
                   '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
                   '<Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/'
                   'officeDocument" Target="xl/workbook.xml"/></Relationships>')
        z.writestr("xl/workbook.xml",
                   '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
                   '<workbook xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main" '
                   'xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships"><sheets>'
                   + "".join(f'<sheet name="{escape(n, {chr(34): "&quot;"})}" sheetId="{i}" r:id="rId{i}"/>'
                             for i, n in enumerate(nomi, start=1))
                   + "</sheets></workbook>")
        z.writestr("xl/_rels/workbook.xml.rels",
                   '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
                   '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
                   + "".join(f'<Relationship Id="rId{i}" Type="http://schemas.openxmlformats.org/officeDocument/2006/'
                             f'relationships/worksheet" Target="worksheets/sheet{i}.xml"/>' for i in range(1, len(tabelle) + 1))
                   + f'<Relationship Id="rId{len(tabelle) + 1}" Type="http://schemas.openxmlformats.org/officeDocument/'
                     '2006/relationships/styles" Target="styles.xml"/></Relationships>')
        z.writestr("xl/styles.xml",
                   '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
                   '<styleSheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main">'
                   '<fonts count="2"><font><sz val="11"/><name val="Calibri"/></font>'
                   '<font><b/><sz val="11"/><name val="Calibri"/></font></fonts>'
                   '<fills count="2"><fill><patternFill patternType="none"/></fill>'
                   '<fill><patternFill patternType="gray125"/></fill></fills>'
                   '<borders count="1"><border><left/><right/><top/><bottom/><diagonal/></border></borders>'
                   '<cellStyleXfs count="1"><xf numFmtId="0" fontId="0" fillId="0" borderId="0"/></cellStyleXfs>'
                   '<cellXfs count="2"><xf numFmtId="0" fontId="0" fillId="0" borderId="0" xfId="0"/>'
                   '<xf numFmtId="0" fontId="1" fillId="0" borderId="0" xfId="0" applyFont="1"/></cellXfs>'
                   '<cellStyles count="1"><cellStyle name="Normal" xfId="0" builtinId="0"/></cellStyles>'
                   '</styleSheet>')
        for i, (_, intestazioni, righe) in enumerate(tabelle, start=1):
            z.writestr(f"xl/worksheets/sheet{i}.xml", _foglio(intestazioni, righe))
    return out.getvalue()


def _sicuro(valore):
    if isinstance(valore, bool):
        return "sì" if valore else "no"
    # anche tabulazione e a capo: Excel li salta e leggerebbe la formula che segue
    if isinstance(valore, str) and valore[:1] in ("=", "+", "-", "@", "\t", "\r", "\n"):
        return "'" + valore
    return "" if valore is None else valore


def csv_bytes(intestazioni: list[str], righe: list[list]) -> bytes:
    out = io.StringIO()
    w = csv.writer(out, delimiter=";", lineterminator="\r\n")
    w.writerow(intestazioni)
    for r in righe:
        w.writerow([_sicuro(v) for v in r])
    return ("﻿" + out.getvalue()).encode("utf-8")
