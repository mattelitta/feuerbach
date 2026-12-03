"""Logo personalizzato di una gara (es. quello dell'ente organizzatore), mostrato solo sui display.

Le immagini raster (PNG, JPEG, WebP, GIF) vengono controllate e riscritte in PNG con Pillow (già presente
per il PDF), rimpicciolite se più grandi di LATO_MAX: nel database finisce un file piccolo e sicuro. Gli SVG
restano come sono: si mostrano solo dentro <img> (gli script non partono) e vengono serviti con una
Content-Security-Policy che vieta tutto (vedi routers/display.py).
"""
import hashlib
from io import BytesIO

MAX_BYTES = 5 * 1024 * 1024
LATO_MAX = 1200
# Pixel al massimo prima di decodificare (es. 6000×4000): un PNG di pochi centinaia di KB può dichiarare 13000×13000
# pixel e occupare più di un GB di memoria (Pillow blocca da solo solo oltre ~179 milioni di pixel).
MAX_PIXEL = 25_000_000
TIPI = ("image/png", "image/svg+xml")  # gli unici che prepara() salva: un altro tipo (es. da un file importato) non si serve


class LogoNonValido(Exception):
    """Messaggio già adatto all'Admin."""


def _svg(dati: bytes) -> bool:
    try:
        testo = dati[:4096].decode("utf-8-sig", errors="strict").lstrip().lower()
    except UnicodeDecodeError:
        return False
    return testo.startswith(("<svg", "<?xml", "<!--", "<!doctype svg")) and "<svg" in dati.decode("utf-8-sig", "ignore").lower()


def prepara(dati: bytes) -> tuple[bytes, str]:
    """Controlla il file caricato; ritorna (contenuto da salvare, tipo MIME). Solleva LogoNonValido."""
    if not dati:
        raise LogoNonValido("Scegliere un file con il logo.")
    if len(dati) > MAX_BYTES:
        raise LogoNonValido("Il file è troppo grande: al massimo 5 MB.")
    if _svg(dati):
        return dati, "image/svg+xml"
    from PIL import Image, ImageOps
    try:
        img = Image.open(BytesIO(dati))  # legge solo l'intestazione: formato e dimensioni
        formato = img.format
    except Exception:
        raise LogoNonValido("Formato non riconosciuto: usare un'immagine PNG, JPEG, WebP o SVG.")
    if formato not in ("PNG", "JPEG", "WEBP", "GIF"):
        raise LogoNonValido("Formato non supportato: usare un'immagine PNG, JPEG, WebP o SVG.")
    if formato == "JPEG":
        img.draft(None, (LATO_MAX, LATO_MAX))  # foto grandi decodificate già rimpicciolite (1/2, 1/4, 1/8)
    if img.size[0] * img.size[1] > MAX_PIXEL:
        raise LogoNonValido(f"L'immagine è troppo grande ({img.size[0]}×{img.size[1]} pixel): usarne una più piccola "
                            f"(il logo viene comunque ridotto a {LATO_MAX} pixel di lato).")
    try:
        img.load()
    except Exception:
        raise LogoNonValido("Formato non riconosciuto: usare un'immagine PNG, JPEG, WebP o SVG.")
    img = ImageOps.exif_transpose(img)  # foto ruotate dal telefono
    if max(img.size) > LATO_MAX:
        img.thumbnail((LATO_MAX, LATO_MAX))
    if img.mode not in ("RGB", "RGBA", "L", "LA"):
        img = img.convert("RGBA")
    out = BytesIO()
    img.save(out, "PNG", optimize=True)
    return out.getvalue(), "image/png"


def versione(dati: bytes) -> str:
    """Impronta breve del logo, nell'indirizzo dell'immagine: un logo nuovo ha un indirizzo nuovo."""
    return hashlib.sha256(dati).hexdigest()[:12]
