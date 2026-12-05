"""Genera il logo del programma usando solo la libreria standard.

Il logo è un triangolo acutangolo con la sua circonferenza di Feuerbach (dei nove punti), che passa per i punti
medi dei lati, i piedi delle altezze e i punti medi dei segmenti tra l'ortocentro e i vertici. Gli angoli
(78°, 66°, 36°) sono molto diversi tra loro perché la circonferenza esca bene dal triangolo e non si confonda con
quella inscritta: su ogni lato la distanza tra punto medio e piede dell'altezza, divisa per il diametro, vale
|sin(B - C)|. Con un angolo più vicino a 90° tre dei nove punti si ammasserebbero vicino a un vertice.

Due disegni, entrambi bianchi su quadrato blu arrotondato:
- COMPLETO: con i nove punti, che hanno un bordo blu per staccarsi dalle linee. Per le dimensioni grandi.
- PICCOLO: solo triangolo e circonferenza, più spessi e un po' ingranditi: sotto i 64 px i nove punti diventano
  una macchia di trattini.

File generati:
- packaging/icon.ico                      icona dell'exe e dell'installer: 256 px completo, 48/32/16 px piccolo
- gdm/static/favicon.ico                  copia di icon.ico, per GET /favicon.ico
- gdm/static/favicon.svg                  PICCOLO: favicon e logo della barra superiore
- gdm/static/favicon-32.png               PICCOLO
- gdm/static/logo.svg                     COMPLETO: logo predefinito dei display
- gdm/static/apple-touch-icon.png         COMPLETO, 180 px (schermata Home del telefono)
"""
import math
import struct
import zlib
from pathlib import Path

BLU = (29, 78, 216)        # #1d4ed8
BIANCO = (255, 255, 255)
SS = 4                     # campioni per lato di ogni pixel (antialiasing)

# Coordinate nel quadrato 0-100 (y verso il basso), come nel viewBox degli SVG
TRIANGOLO = ((13.0, 68.2), (87.0, 77.2), (28.6, 22.8))
QUADRATO = (3, 20)         # margine e raggio degli angoli del quadrato di sfondo

# lato e cerchio: spessori; punto e bordo: raggio dei nove punti e bordo blu (0 = niente punti);
# scala: ingrandimento attorno al centro del disegno
COMPLETO = dict(lato=4.2, cerchio=3.4, punto=4.4, bordo=2.2, scala=1.0)
PICCOLO = dict(lato=6.5, cerchio=5.5, punto=0, bordo=0, scala=1.1)


def geometria(A, B, C):
    """Centro e raggio della circonferenza dei nove punti, e i nove punti."""
    (ax, ay), (bx, by), (cx, cy) = A, B, C
    d = 2 * (ax * (by - cy) + bx * (cy - ay) + cx * (ay - by))
    ox = ((ax**2 + ay**2) * (by - cy) + (bx**2 + by**2) * (cy - ay) + (cx**2 + cy**2) * (ay - by)) / d
    oy = ((ax**2 + ay**2) * (cx - bx) + (bx**2 + by**2) * (ax - cx) + (cx**2 + cy**2) * (bx - ax)) / d
    H = (ax + bx + cx - 2 * ox, ay + by + cy - 2 * oy)      # ortocentro: H = A + B + C - 2O
    centro = ((ox + H[0]) / 2, (oy + H[1]) / 2)
    raggio = math.dist((ox, oy), A) / 2

    def medio(P, Q):
        return ((P[0] + Q[0]) / 2, (P[1] + Q[1]) / 2)

    def piede(P, Q, R):  # piede dell'altezza da P sulla retta QR
        t = (((P[0] - Q[0]) * (R[0] - Q[0]) + (P[1] - Q[1]) * (R[1] - Q[1]))
             / ((R[0] - Q[0]) ** 2 + (R[1] - Q[1]) ** 2))
        return (Q[0] + t * (R[0] - Q[0]), Q[1] + t * (R[1] - Q[1]))

    punti = [medio(A, B), medio(B, C), medio(C, A),
             piede(A, B, C), piede(B, C, A), piede(C, A, B),
             medio(A, H), medio(B, H), medio(C, H)]
    for p in punti:
        assert abs(math.dist(p, centro) - raggio) < 1e-9
    return centro, raggio, punti


def disegno(stile):
    """Triangolo, centro, raggio e nove punti, ingranditi di stile['scala'] attorno al centro del disegno."""
    centro, raggio, punti = geometria(*TRIANGOLO)
    xs = [p[0] for p in TRIANGOLO] + [centro[0] - raggio, centro[0] + raggio]
    ys = [p[1] for p in TRIANGOLO] + [centro[1] - raggio, centro[1] + raggio]
    c = ((min(xs) + max(xs)) / 2, (min(ys) + max(ys)) / 2)
    k = stile["scala"]
    t = lambda p: (c[0] + k * (p[0] - c[0]), c[1] + k * (p[1] - c[1]))
    return [t(p) for p in TRIANGOLO], t(centro), raggio * k, [t(p) for p in punti]


# --- SVG ---

def svg(stile, nota):
    tri, centro, raggio, punti = disegno(stile)
    f = lambda v: f"{v:.2f}".rstrip("0").rstrip(".")
    m, rx = QUADRATO
    vertici = " ".join(f"{f(x)},{f(y)}" for x, y in tri)
    righe = [f'  <rect x="{m}" y="{m}" width="{100 - 2 * m}" height="{100 - 2 * m}" rx="{rx}" fill="#1d4ed8"/>',
             f'  <polygon points="{vertici}" fill="none" stroke="#fff" stroke-width="{stile["lato"]}" '
             f'stroke-linejoin="round"/>',
             f'  <circle cx="{f(centro[0])}" cy="{f(centro[1])}" r="{f(raggio)}" fill="none" stroke="#fff" '
             f'stroke-width="{stile["cerchio"]}"/>']
    if stile["punto"]:
        righe += [f'  <circle cx="{f(x)}" cy="{f(y)}" r="{stile["punto"]}" fill="#fff" stroke="#1d4ed8" '
                  f'stroke-width="{stile["bordo"]}"/>' for x, y in punti]
    return (f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 100 100">\n'
            f'  <!-- {nota}\n'
            f'       Triangolo con la circonferenza di Feuerbach (dei nove punti). Generato da packaging/make_icon.py. -->\n'
            + "\n".join(righe) + "\n</svg>\n")


# --- immagini raster ---

def seg_dist(px, py, ax, ay, bx, by):
    dx, dy = bx - ax, by - ay
    t = max(0.0, min(1.0, ((px - ax) * dx + (py - ay) * dy) / (dx * dx + dy * dy)))
    return math.hypot(px - ax - t * dx, py - ay - t * dy)


def inside_rounded_rect(x, y):
    m, r = QUADRATO
    if x < m or x > 100 - m or y < m or y > 100 - m:
        return False
    qx = min(x - m, 100 - m - x)
    qy = min(y - m, 100 - m - y)
    if qx >= r or qy >= r:
        return True
    return math.hypot(r - qx, r - qy) <= r


def segno(stile):
    """Funzione (x, y) -> True se il punto (coordinate 0-100) è bianco; stesso ordine di disegno dell'SVG."""
    tri, centro, raggio, punti = disegno(stile)
    lati = [(*tri[i], *tri[(i + 1) % 3]) for i in range(3)]
    punto, bordo = stile["punto"], stile["bordo"]

    def bianco(x, y):
        if punto:  # i punti stanno sopra a tutto: disco bianco con il bordo blu
            for px, py in punti:
                d = math.hypot(x - px, y - py)
                if d <= punto + bordo / 2:
                    return d <= punto - bordo / 2
        if abs(math.hypot(x - centro[0], y - centro[1]) - raggio) <= stile["cerchio"] / 2:
            return True
        return any(seg_dist(x, y, *s) <= stile["lato"] / 2 for s in lati)  # con gli spigoli arrotondati
    return bianco


def render(size, stile):
    bianco = segno(stile)
    rows = []
    for j in range(size):
        row = bytearray([0])  # filtro PNG "None"
        for i in range(size):
            bg = fg = 0
            for sj in range(SS):
                for si in range(SS):
                    x = (i + (si + 0.5) / SS) / size * 100
                    y = (j + (sj + 0.5) / SS) / size * 100
                    if not inside_rounded_rect(x, y):
                        continue
                    bg += 1
                    fg += bianco(x, y)
            if bg == 0:
                row += bytes(4)
                continue
            f = fg / bg
            rgb = [round(BLU[k] * (1 - f) + BIANCO[k] * f) for k in range(3)]
            row += bytes(rgb + [round(255 * bg / (SS * SS))])
        rows.append(bytes(row))
    return png(size, b"".join(rows))


def png(size, raw):
    def chunk(tag, data):
        return struct.pack(">I", len(data)) + tag + data + struct.pack(">I", zlib.crc32(tag + data))
    ihdr = struct.pack(">IIBBBBB", size, size, 8, 6, 0, 0, 0)
    return (b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", ihdr)
            + chunk(b"IDAT", zlib.compress(raw, 9)) + chunk(b"IEND", b""))


def ico(images):
    header = struct.pack("<HHH", 0, 1, len(images))
    offset = 6 + 16 * len(images)
    entries, blobs = b"", b""
    for size, data in images:
        dim = 0 if size >= 256 else size
        entries += struct.pack("<BBBBHHII", dim, dim, 0, 0, 1, 32, len(data), offset)
        blobs += data
        offset += len(data)
    return header + entries + blobs


if __name__ == "__main__":
    packaging = Path(__file__).parent
    static = packaging.parent / "gdm" / "static"
    icona = ico([(256, render(256, COMPLETO))] + [(s, render(s, PICCOLO)) for s in (48, 32, 16)])
    file = {
        packaging / "icon.ico": icona,
        static / "favicon.ico": icona,
        static / "favicon.svg": svg(PICCOLO, "Versione per le dimensioni piccole (favicon, barra superiore): "
                                             "senza i nove punti.").encode(),
        static / "favicon-32.png": render(32, PICCOLO),
        static / "logo.svg": svg(COMPLETO, "Versione completa, per le dimensioni grandi (display).").encode(),
        static / "apple-touch-icon.png": render(180, COMPLETO),
    }
    for percorso, dati in file.items():
        percorso.write_bytes(dati)
        print(f"Creato {percorso}")
