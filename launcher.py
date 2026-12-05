"""Finestra di avvio di Feuerbach: avvia il server e mostra come collegarsi."""
import logging
import os
import socket
import sys
import threading
import tkinter as tk
import urllib.request
import webbrowser
from logging.handlers import RotatingFileHandler
from tkinter import messagebox

from gdm.paths import DATA_DIR, ROOT_DIR

from gdm import server  # noqa: E402  (porte e avvio dei due server)

PORT = server.HTTP_PORT          # questo computer (Admin, Regia)
HTTPS_PORT = server.HTTPS_PORT   # gli altri dispositivi, cifrata
LOCAL_URL = f"http://localhost:{PORT}"
LOG_PATH = DATA_DIR / "gare-di-mate.log"

LOG_MAX_BYTES = 10 * 1024 * 1024  # poi il file diventa gare-di-mate.log.1 (fino a .5): al massimo ~60 MB
LOG_COPIE = 5


class _VersoIlLog:
    """stdout/stderr dell'eseguibile senza console (che li ha a None) mandati nel log riga per riga. Non scrivono
    direttamente nel file: su Windows un file aperto da un altro punto non si potrebbe rinominare per la rotazione."""
    def __init__(self, livello: int):
        self.livello, self._resto = livello, ""

    def write(self, testo: str) -> int:
        self._resto += testo
        while "\n" in self._resto:
            riga, self._resto = self._resto.split("\n", 1)
            if riga.strip():
                logging.getLogger("output").log(self.livello, riga)
        return len(testo)

    def flush(self):
        pass


# Log con rotazione: ogni richiesta dei display finisce nel log (uvicorn.access), e durante una gara lunga, o con
# qualcuno che tempesta il server di richieste, un file unico crescerebbe senza limiti fino a riempire il disco.
logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s",
                    handlers=[RotatingFileHandler(LOG_PATH, maxBytes=LOG_MAX_BYTES, backupCount=LOG_COPIE,
                                                  encoding="utf-8")])
if sys.stdout is None:
    sys.stdout = _VersoIlLog(logging.INFO)
if sys.stderr is None:
    sys.stderr = _VersoIlLog(logging.ERROR)

FONT = "Segoe UI"
GREEN, ORANGE, RED = "#15803d", "#c2410c", "#b91c1c"


def app_version() -> str:
    try:
        return (ROOT_DIR / "VERSION").read_text(encoding="utf-8").strip()
    except OSError:
        return ""


def port_is_free(port: int = PORT) -> bool:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        try:
            s.bind(("0.0.0.0", port))
            return True
        except OSError:
            return False


def our_server_responds() -> bool:
    try:
        with urllib.request.urlopen(f"{LOCAL_URL}/accesso", timeout=2) as r:
            pagina = r.read().decode("utf-8", "ignore")
            return "Feuerbach" in pagina or "Gare di Mate" in pagina  # anche la 1.5 e precedenti
    except Exception:
        return False


class Launcher:
    def __init__(self, root: tk.Tk):
        self.root = root
        self.servers = None
        self.thread = None
        self.browser_opened = False
        self.closing = False
        self.fatal_error = None

        root.title("Feuerbach")
        root.resizable(False, False)
        icon = ROOT_DIR / "icon.ico"
        if not icon.exists():  # da sorgente l'icona sta in packaging/
            icon = ROOT_DIR / "packaging" / "icon.ico"
        if icon.exists():
            root.iconbitmap(default=str(icon))
        root.protocol("WM_DELETE_WINDOW", self.on_close)

        pad = {"padx": 24}
        tk.Label(root, text="Feuerbach", font=(FONT, 22, "bold")).pack(pady=(20, 0), **pad)
        tk.Label(root, text="Gare di matematica a squadre", fg="#475569").pack(pady=(0, 4), **pad)

        self.status = tk.Label(root, text="● Avvio in corso…", font=(FONT, 14, "bold"), fg=ORANGE)
        self.status.pack(pady=(0, 16), **pad)

        tk.Label(root, font=(FONT, 12), justify="center",
                 text="Per collegare gli altri dispositivi (tablet, computer dei display),\n"
                      "aprire nel loro browser questo indirizzo:").pack(**pad)
        row = tk.Frame(root)
        row.pack(pady=(6, 18), **pad)
        self.url_var = tk.StringVar(value="…")
        tk.Label(row, textvariable=self.url_var, font=("Consolas", 18, "bold")).pack(side="left")
        tk.Button(row, text="Copia", font=(FONT, 11), command=self.copy_url).pack(side="left", padx=(8, 0))
        tk.Label(root, font=(FONT, 10), fg="#555555", justify="center",
                 text="Collegamento cifrato: alla prima apertura il browser mostra un avviso\n"
                      "di sicurezza. È normale: accettarlo una volta per dispositivo.").pack(**pad)
        self.fp_var = tk.StringVar(value="")
        tk.Label(root, textvariable=self.fp_var, font=("Consolas", 9), fg="#888888").pack(pady=(2, 14), **pad)

        btn = {"font": (FONT, 13), "width": 28, "pady": 6}
        self.admin_btn = tk.Button(root, text="Apri pannello Admin", state="disabled",
                                   command=self.open_admin, **btn)
        self.admin_btn.pack(pady=4, **pad)
        tk.Button(root, text="Apri cartella dei dati (backup)", command=self.open_data, **btn).pack(pady=4, **pad)

        tk.Label(root, font=(FONT, 11), fg="#555555", justify="center",
                 text="Tenere aperta questa finestra per tutta la gara:\n"
                      "chiudendola il server si ferma.").pack(pady=(16, 8), **pad)
        tk.Button(root, text="Chiudi Feuerbach", command=self.on_close, **btn).pack(pady=(0, 8), **pad)
        version = app_version()
        tk.Label(root, text=f"Versione {version}" if version else "", font=(FONT, 9),
                 fg="#888888").pack(pady=(0, 10))

        self.refresh_ip()
        root.after(100, self.start_server)

    def set_status(self, text: str, color: str):
        self.status.config(text=f"● {text}", fg=color)

    def refresh_ip(self):
        from gdm.auth import get_local_ip
        ip = get_local_ip()
        self.url_var.set(f"https://{ip}:{HTTPS_PORT}" if ip != "N/D" else "rete non disponibile")
        self.root.after(10_000, self.refresh_ip)

    def copy_url(self):
        self.root.clipboard_clear()
        self.root.clipboard_append(self.url_var.get())

    def open_admin(self):
        webbrowser.open(f"{LOCAL_URL}/admin/")

    def open_data(self):
        os.startfile(DATA_DIR)

    def start_server(self):
        self.thread = threading.Thread(target=self.run_server, daemon=True)
        self.thread.start()
        self.root.after(300, self.check_ready)

    def run_server(self):
        try:
            from gdm.database import init_db
            from gdm.migrations import MigrationError, SchemaTooNewError
            try:
                init_db()
            except (MigrationError, SchemaTooNewError) as e:
                logging.exception("Database non utilizzabile")
                self.fatal_error = str(e)
                return
            from gdm import tls
            from gdm.main import app
            self.servers = server.create_servers(app, log_config=None)
            fp = tls.fingerprint()
            self.fp_var.set(f"Impronta del certificato: {fp[:23]}…" if fp else "")
            server.run(self.servers)
        except Exception:
            logging.exception("Errore del server")

    def check_ready(self):
        if self.closing:
            return
        if self.thread and not self.thread.is_alive():
            self.set_status("Il server non è attivo", RED)
            messagebox.showerror("Feuerbach", self.fatal_error or
                                 "Il server si è fermato per un errore.\n\n"
                                 f"Dettagli nel file:\n{LOG_PATH}")
            return
        if self.servers is not None and server.started(self.servers):
            self.set_status("Il server è attivo", GREEN)
            self.admin_btn.config(state="normal")
            if not self.browser_opened:
                self.browser_opened = True
                self.open_admin()
            self.root.after(2000, self.check_ready)
            return
        self.root.after(300, self.check_ready)

    def on_close(self):
        if self.servers is not None and server.started(self.servers):
            if not messagebox.askyesno("Chiudere Feuerbach?",
                                       "Chiudendo, il server si ferma e i dispositivi collegati "
                                       "non riceveranno più aggiornamenti.\n\nChiudere?"):
                return
            self.closing = True
            self.set_status("Chiusura in corso…", ORANGE)
            self.root.update()
            server.stop(self.servers)
            self.thread.join(timeout=10)
        self.root.destroy()


def migrate_only() -> int:
    """Modalità --migra, usata dall'installer: aggiorna il database e termina.
    Codici di uscita: 0 = ok, 1 = errore, 2 = database di una versione più recente."""
    from gdm.database import init_db
    from gdm.migrations import SchemaTooNewError
    try:
        logging.info("--migra: database %s", init_db())
        return 0
    except SchemaTooNewError:
        logging.exception("--migra: database di una versione più recente")
        return 2
    except Exception:
        logging.exception("--migra: errore")
        return 1


def main():
    if "--migra" in sys.argv[1:]:
        sys.exit(migrate_only())
    try:
        import ctypes
        ctypes.windll.shcore.SetProcessDpiAwareness(1)
    except Exception:
        pass
    root = tk.Tk()
    if not port_is_free(PORT) or not port_is_free(HTTPS_PORT):
        root.withdraw()
        if our_server_responds():
            messagebox.showinfo("Feuerbach", "Feuerbach è già aperto.\nApro il pannello Admin nel browser.")
            webbrowser.open(f"{LOCAL_URL}/admin/")
        else:
            messagebox.showerror("Feuerbach",
                                 f"La porta {PORT} o la {HTTPS_PORT} è usata da un altro programma, "
                                 "quindi Feuerbach non può partire.\n\n"
                                 "Provare a riavviare il computer e poi riaprire Feuerbach.")
        root.destroy()
        return
    Launcher(root)
    root.mainloop()


if __name__ == "__main__":
    main()
