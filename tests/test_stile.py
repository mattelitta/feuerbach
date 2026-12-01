"""Stile compilato: gdm/static/css/tailwind.css deve corrispondere ai template di adesso (chi aggiunge una classe
nuova a un template deve ricompilarlo con packaging\\stile\\compila_stile.bat). Ricompila in un file temporaneo con
lo strumento di Tailwind del progetto originale e confronta. Se lo strumento non è installato il controllo è
saltato. Controlla anche che le pagine usino lo stile compilato e non più Tailwind nel browser."""
import os
import shutil
import subprocess
import tempfile
from pathlib import Path

from _util import APP, check, finish, skip

SORGENTE = Path(os.environ.get("GDM_SORGENTE", APP))  # il progetto vero (la copia di prova non ha node_modules)
CLI = SORGENTE / "packaging" / "stile" / "node_modules" / "tailwindcss" / "lib" / "cli.js"
COMPILATO = APP / "gdm" / "static" / "css" / "tailwind.css"
STILE = APP / "packaging" / "stile"

base = (APP / "gdm" / "templates" / "base.html").read_text(encoding="utf-8")
viewer = (APP / "gdm" / "templates" / "display" / "viewer.html").read_text(encoding="utf-8")
check("pagine e display usano lo stile compilato (niente più Tailwind nel browser)",
      COMPILATO.exists() and "/static/css/tailwind.css?v=" in base and "/static/css/tailwind.css?v=" in viewer
      and "tailwind.js" not in base + viewer and not (APP / "gdm" / "static" / "vendor" / "tailwind.js").exists())
check("lo stile compilato sta prima di tema.css e scuro.css (a parità di specificità vincono quelli del programma)",
      base.index("tailwind.css") < base.index("tema.css") < base.index("scuro.css"))

node = shutil.which("node")
if not node or not CLI.exists():
    skip("strumento di Tailwind non installato: eseguire packaging\\stile\\compila_stile.bat una volta")
else:
    with tempfile.TemporaryDirectory() as tmp:
        uscita = Path(tmp) / "tailwind.css"
        res = subprocess.run([node, str(CLI), "-c", str(STILE / "tailwind.config.js"), "-i", str(STILE / "tailwind.in.css"),
                              "-o", str(uscita), "--minify"], capture_output=True, text=True, encoding="utf-8", errors="replace")
        nuovo = uscita.read_bytes() if uscita.exists() else b""
    # Senza badare agli a capo: con core.autocrlf git li trasforma in \r\n nelle copie scaricate.
    check("stile compilato aggiornato rispetto ai template (altrimenti: packaging\\stile\\compila_stile.bat)",
          res.returncode == 0 and nuovo and nuovo.replace(b"\r\n", b"\n") == COMPILATO.read_bytes().replace(b"\r\n", b"\n"),
          res.stderr.strip()[-300:])
finish()
