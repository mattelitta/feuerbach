"""Genera LICENZE-TERZE-PARTI.txt: le licenze dei componenti di altri autori inclusi nell'installer.

Raccoglie, dall'ambiente Python con cui si compila:
- le librerie di requirements.txt e tutte quelle da cui dipendono, più quelle che PyInstaller ha messo
  nell'eseguibile pur non essendo richieste (es. greenlet, setuptools: lette da build/Feuerbach/PYZ-00.toc);
  le licenze sono lette dai pacchetti installati, quindi allineate alle versioni effettivamente incluse;
- Python stesso (con le librerie che include: OpenSSL, SQLite, Tcl/Tk, ...) e il bootloader di PyInstaller;
- i file statici: Alpine.js, lo stile compilato con Tailwind CSS e il carattere Inter.

Lo esegue build_installer.bat dopo PyInstaller e prima di Inno Setup; il file va anche nel repository.
Uso: py packaging/licenze.py
"""
import importlib.metadata as md
import re
import sys
from pathlib import Path

from packaging.markers import default_environment
from packaging.requirements import Requirement

ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / "LICENZE-TERZE-PARTI.txt"
LINEA = "=" * 78

ALPINE_MIT = """MIT License

Copyright © 2019-2021 Caleb Porzio and contributors

Permission is hereby granted, free of charge, to any person obtaining a copy
of this software and associated documentation files (the "Software"), to deal
in the Software without restriction, including without limitation the rights
to use, copy, modify, merge, publish, distribute, sublicense, and/or sell
copies of the Software, and to permit persons to whom the Software is
furnished to do so, subject to the following conditions:

The above copyright notice and this permission notice shall be included in all
copies or substantial portions of the Software.

THE SOFTWARE IS PROVIDED "AS IS", WITHOUT WARRANTY OF ANY KIND, EXPRESS OR
IMPLIED, INCLUDING BUT NOT LIMITED TO THE WARRANTIES OF MERCHANTABILITY,
FITNESS FOR A PARTICULAR PURPOSE AND NONINFRINGEMENT. IN NO EVENT SHALL THE
AUTHORS OR COPYRIGHT HOLDERS BE LIABLE FOR ANY CLAIM, DAMAGES OR OTHER
LIABILITY, WHETHER IN AN ACTION OF CONTRACT, TORT OR OTHERWISE, ARISING FROM,
OUT OF OR IN CONNECTION WITH THE SOFTWARE OR THE USE OR OTHER DEALINGS IN THE
SOFTWARE.
"""


def norm(nome: str) -> str:
    return re.sub(r"[-_.]+", "-", nome).lower()


def dipendenze() -> list[md.Distribution]:
    """Le distribuzioni di requirements.txt e, ricorsivamente, quelle da cui dipendono (per Windows)."""
    env = default_environment() | {"sys_platform": "win32", "platform_system": "Windows", "os_name": "nt"}
    viste: dict[str, md.Distribution] = {}
    coda = []
    for riga in (ROOT / "requirements.txt").read_text(encoding="utf-8").splitlines():
        riga = riga.split("#", 1)[0].strip()
        if riga:
            coda.append(Requirement(riga))
    while coda:
        req = coda.pop()
        chiave = norm(req.name)
        if chiave in viste:
            continue
        try:
            dist = md.distribution(req.name)
        except md.PackageNotFoundError:
            sys.exit(f"Libreria non installata: {req.name} (pip install -r requirements.txt)")
        viste[chiave] = dist
        for r in dist.requires or []:
            dip = Requirement(r)
            if dip.marker is None or any(dip.marker.evaluate(env | {"extra": e}) for e in (req.extras or {""})):
                coda.append(dip)
    # moduli che PyInstaller ha incluso nell'ultimo eseguibile creato
    toc = ROOT / "build" / "Feuerbach" / "PYZ-00.toc"
    if toc.exists():
        moduli = set(re.findall(r"\('([A-Za-z0-9_]+)(?:\.[^']*)?',", toc.read_text(encoding="utf-8", errors="replace")))
        da_moduli = md.packages_distributions()
        for nome in {d for m in moduli for d in da_moduli.get(m, [])}:
            viste.setdefault(norm(nome), md.distribution(nome))
    return sorted(viste.values(), key=lambda d: norm(d.metadata["Name"]))


def licenza(dist: md.Distribution) -> str:
    m = dist.metadata
    if m.get("License-Expression"):
        return m["License-Expression"]
    classi = [c.split("::")[-1].strip() for c in m.get_all("Classifier") or [] if c.startswith("License ::")]
    return "; ".join(classi) or (m.get("License") or "vedi il testo").splitlines()[0]


def testi(dist: md.Distribution) -> list[str]:
    """I file di licenza della distribuzione (LICENSE, COPYING, NOTICE, AUTHORS...)."""
    out = []
    for f in dist.files or []:
        nome = f.name.lower()
        dentro = any(p.endswith(".dist-info") or p in ("licenses", "license_files") for p in f.parts[:-1])
        if dentro and re.match(r"(licen[cs]e|copying|notice|authors)", nome):
            try:
                out.append(f.read_text(encoding="utf-8").strip())
            except (OSError, UnicodeDecodeError):
                pass
    return out


def sezione(titolo: str, riga_licenza: str, corpo: list[str]) -> str:
    testo = "\n\n".join(corpo) if corpo else "(testo della licenza non incluso nel pacchetto: vedi il sito del progetto)"
    return f"{LINEA}\n{titolo}\nLicenza: {riga_licenza}\n{LINEA}\n\n{testo}\n\n"


def main():
    parti = [
        "Feuerbach include componenti di altri autori, distribuiti con le licenze riportate qui sotto.\n"
        "Feuerbach stesso è distribuito con la licenza GNU GPL versione 3 o successiva (file LICENSE).\n"
        "Questo file è generato da packaging/licenze.py.\n\n"
    ]
    dists = dipendenze()
    indice = [f"- {d.metadata['Name']} {d.version}: {licenza(d)}" for d in dists]
    indice += ["- Python " + sys.version.split()[0] + ": PSF-2.0 (con le librerie che include)",
               "- PyInstaller (bootloader): GPL-2.0 con eccezione per il bootloader",
               "- Alpine.js 3.14.9: MIT", "- Tailwind CSS 3.4.17 (stile compilato): MIT", "- Inter (carattere): OFL-1.1"]
    parti.append("Componenti:\n" + "\n".join(indice) + "\n\n")

    for d in dists:
        parti.append(sezione(f"{d.metadata['Name']} {d.version}", licenza(d), testi(d)))

    python_lic = Path(sys.base_prefix) / "LICENSE.txt"
    parti.append(sezione(f"Python {sys.version.split()[0]}", "PSF-2.0",
                         [python_lic.read_text(encoding="utf-8").strip()] if python_lic.exists() else []))
    try:
        pyi = md.distribution("pyinstaller")
        parti.append(sezione(f"PyInstaller {pyi.version} (bootloader incluso nell'eseguibile)",
                             "GPL-2.0 con eccezione per il bootloader", testi(pyi)))
    except md.PackageNotFoundError:
        sys.exit("PyInstaller non installato (serve per creare l'installer)")

    parti.append(sezione("Alpine.js 3.14.9 (gdm/static/vendor/alpine.min.js)", "MIT", [ALPINE_MIT.strip()]))
    tailwind = ROOT / "packaging" / "stile" / "node_modules" / "tailwindcss" / "LICENSE"
    parti.append(sezione("Tailwind CSS 3.4.17 (gdm/static/css/tailwind.css)", "MIT",
                         [tailwind.read_text(encoding="utf-8").strip()] if tailwind.exists() else
                         ["MIT License\n\nCopyright (c) Tailwind Labs, Inc."]))
    parti.append(sezione("Inter (gdm/static/fonts/inter-latin-var.woff2)", "SIL Open Font License 1.1",
                         [(ROOT / "gdm" / "static" / "fonts" / "OFL-Inter.txt").read_text(encoding="utf-8").strip()]))

    OUT.write_text("".join(parti).rstrip() + "\n", encoding="utf-8", newline="\n")
    print(f"Creato {OUT} ({len(dists)} librerie Python)")


if __name__ == "__main__":
    main()
