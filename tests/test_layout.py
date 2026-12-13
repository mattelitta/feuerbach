"""Impaginazione: nessun testo sovrapposto ad altro testo o che esce dal suo riquadro, nessuno scorrimento di
lato, a 375 (telefono), 768 (tablet) e 1280 px; in tutte le pagine, nelle viste dei display e nelle finestre di
dialogo, prima dell'inizio, a gara in corso e a gara terminata. Misura le posizioni vere dei testi in un
browser (Playwright con Chromium, requirements-dev.txt): se manca, il gruppo viene saltato. Solo nella suite
completa: impiega un paio di minuti."""
import re

from _util import APP, BASE, check, db, finish, req, skip

try:
    from playwright.sync_api import Error as PlaywrightError, sync_playwright
except ImportError:
    skip("Playwright non installato: py -m pip install -r requirements-dev.txt e py -m playwright install chromium")
    finish()

LARGHEZZE = (375, 768, 1280)
VISTE = ["test", "ranking", "team_list", "problem_values", "competition_status", "matrix", "final_ranking", "message"]
VISTE_ADMIN = ["ranking", "problem_values", "competition_status", "matrix"]

# Riceve il selettore della parte da controllare (null = la pagina intera) e ritorna i problemi trovati.
# I riquadri dei testi sono ritagliati dai contenitori che scorrono o tagliano (overflow): un elenco che scorre
# dentro un riquadro o un titolo troncato con i puntini non contano come sovrapposizioni.
RILEVA = r"""(radiceSel) => {
  const out = [];
  const radice = radiceSel ? document.querySelector(radiceSel) : document.body;
  if (!radice) return ['parte non trovata: ' + radiceSel];
  const stile = e => getComputedStyle(e);
  const visibile = el => {
    for (let e = el; e && e.nodeType === 1; e = e.parentElement) {
      const cs = stile(e);
      if (cs.display === 'none' || cs.visibility === 'hidden' || cs.opacity === '0') return false;
      if (e.tagName === 'DIALOG' && !e.open) return false;
      // contenuto di un <details> chiuso (tranne il suo <summary>): non si vede
      if (e.parentElement && e.parentElement.tagName === 'DETAILS' && !e.parentElement.open && e.tagName !== 'SUMMARY') return false;
    }
    return true;
  };
  const ritaglia = (el, q) => {
    let l = q.left, t = q.top, r = q.right, b = q.bottom;
    for (let e = el; e && e !== document.documentElement; e = e.parentElement) {
      const cs = stile(e);
      if (cs.overflowX !== 'visible' || cs.overflowY !== 'visible') {
        const c = e.getBoundingClientRect();
        l = Math.max(l, c.left); t = Math.max(t, c.top); r = Math.min(r, c.right); b = Math.min(b, c.bottom);
      }
    }
    return {left: l, top: t, right: r, bottom: b, width: r - l, height: b - t};
  };
  const pezzi = [];
  const walker = document.createTreeWalker(radice, NodeFilter.SHOW_TEXT);
  for (let n; (n = walker.nextNode());) {
    const testo = n.textContent.trim(), el = n.parentElement;
    if (!testo || !el || ['SCRIPT', 'STYLE', 'OPTION', 'TEXTAREA', 'TEMPLATE'].includes(el.tagName) || !visibile(el)) continue;
    const range = document.createRange();
    range.selectNodeContents(n);
    for (const q0 of range.getClientRects()) {
      const q = ritaglia(el, q0);
      if (q.width > 1 && q.height > 1) pezzi.push({n, el, q, t: testo.replace(/\s+/g, ' ').slice(0, 40)});
    }
  }
  for (let i = 0; i < pezzi.length; i++) for (let j = i + 1; j < pezzi.length; j++) {
    const a = pezzi[i], b = pezzi[j];
    if (a.n === b.n) continue;
    const ox = Math.min(a.q.right, b.q.right) - Math.max(a.q.left, b.q.left);
    const oy = Math.min(a.q.bottom, b.q.bottom) - Math.max(a.q.top, b.q.top);
    if (ox > 2 && oy > Math.min(a.q.height, b.q.height) * 0.3) out.push(`«${a.t}» sopra «${b.t}»`);
  }
  for (const p of pezzi) {
    for (let c = p.el; c && c !== document.body; c = c.parentElement) {
      const cs = stile(c);
      if (cs.overflowX !== 'visible') break;
      if (cs.display === 'inline' || cs.display === 'contents') continue;
      const r = c.getBoundingClientRect();
      if (p.q.right > r.right + 2 || p.q.left < r.left - 2) out.push(`«${p.t}» esce da <${c.tagName.toLowerCase()}>`);
      break;
    }
  }
  if (!radiceSel) {
    const de = document.documentElement;
    if (de.scrollWidth > de.clientWidth + 1) out.push(`scorre di lato (${de.scrollWidth} > ${de.clientWidth} px)`);
  }
  return [...new Set(out)];
}"""

# Il riquadro visibile di una finestra deve restare dentro lo schermo con un po' di margine.
DENTRO = r"""(sel) => { const r = document.querySelector(sel).getBoundingClientRect();
  return r.left >= 8 && r.right <= document.documentElement.clientWidth - 8 ? '' :
         `finestra da ${Math.round(r.left)} a ${Math.round(r.right)} px su ${document.documentElement.clientWidth}`; }"""

# --- dati: un nome lungo, 30 squadre (elenchi che scorrono, colonne nei display), un display ---
db("UPDATE teams SET name='Istituto di Istruzione Superiore Galileo Galilei' WHERE competition_id=1 AND number=2")
for numero in range(5, 31):
    db("INSERT INTO teams (competition_id, number, name, city, is_guest) VALUES (1, ?, ?, 'Città', 0)",
       (numero, f"Liceo Scientifico {numero}"))
req("/regia/1/display/aggiungi", {"name": "Proiettore"})
# Logo dell'ente largo e basso (il caso più scomodo per la testata dei display)
from io import BytesIO  # noqa: E402
from PIL import Image  # noqa: E402
_logo = BytesIO()
Image.new("RGBA", (1200, 200), (16, 72, 140, 255)).save(_logo, "PNG")
db("UPDATE competitions SET logo=?, logo_type='image/png', logo_version='prova' WHERE id=1", (_logo.getvalue(),))
req("/regia/1/messaggio", {"titolo": "Premiazione nell'aula magna dell'Istituto Superiore Galileo Galilei",
                           "testo": "Si riprende alle 15:30.\nLe squadre sono pregate di restare ai loro tavoli."})
DISPLAY = db("SELECT id FROM displays WHERE competition_id=1")[0][0]
errori_js = []


def apri(pagina, url):
    pagina.goto(BASE + url, wait_until="networkidle", timeout=20000)
    pagina.wait_for_timeout(400)  # ultime classi del Tailwind runtime e primo disegno dei display


def verifica(pagine, stato, url, nome=None):
    problemi = []
    for larghezza, pagina in pagine.items():
        apri(pagina, url)
        problemi += [f"{larghezza} px: {p}" for p in pagina.evaluate(RILEVA, None)]
    check(f"{stato}: {nome or url}", not problemi, "; ".join(problemi[:6]))


def verifica_display(pagine, stato, viste):
    for vista in viste:
        req(f"/regia/1/display/{DISPLAY}/vista", {"view": vista})
        verifica(pagine, stato, f"/display/1/schermo/{DISPLAY}", f"display, vista {vista}")


def verifica_finestra(pagine, stato, url, nome, apri_js, radice, riquadro, attesa=150):
    problemi = []
    for larghezza, pagina in pagine.items():
        apri(pagina, url)
        pagina.evaluate(apri_js)
        pagina.wait_for_timeout(attesa)
        problemi += [f"{larghezza} px: {p}" for p in pagina.evaluate(RILEVA, radice)]
        fuori = pagina.evaluate(DENTRO, riquadro)
        if fuori:
            problemi.append(f"{larghezza} px: {fuori}")
    check(f"{stato}: finestra {nome}", not problemi, "; ".join(problemi[:6]))


try:
    with sync_playwright() as pw:
        try:
            browser = pw.chromium.launch()
        except PlaywrightError:
            skip("Chromium per Playwright non installato: py -m playwright install chromium")
            finish()
        pagine = {}
        for larghezza in (320, *LARGHEZZE):
            pagina = browser.new_page(viewport={"width": larghezza, "height": 800 if larghezza < 700 else 900})
            pagina.on("pageerror", lambda e, w=larghezza, p=pagina: errori_js.append(f"{w} px {p.url}: {e}"))
            pagine[larghezza] = pagina
        normali = {w: pagine[w] for w in LARGHEZZE}
        finestre = {w: pagine[w] for w in (320, 375, 1280)}

        stato = "prima dell'inizio"
        for url in ["/accesso", "/admin", "/admin/crea", "/admin/archivio", "/admin/gara/1", "/admin/gara/1/modifica",
                    "/inserimento/1", "/inserimento/1/consegne", "/regia/1", "/display", "/display/1", "/admin/backup"]:
            if url == "/admin/gara/1":
                req("/admin/gara/1/accessi/per-squadra", {})  # account delle squadre (30) per la pagina Accessi
            verifica(normali, stato, url)
        verifica_display(normali, stato, ["test", "ranking", "team_list", "message"])
        for url in ["/admin/gara/1/accessi", "/admin/gara/1/accessi/stampa"]:
            verifica(normali, stato, url)
        verifica_finestra(finestre, stato, "/admin/gara/1", "di avvio", "document.getElementById('dialogo-avvio').showModal()",
                          "#dialogo-avvio", "#dialogo-avvio")
        verifica_finestra(finestre, stato, "/admin/gara/1", "di conferma",
                          "document.getElementById('dialogo-conferma').showModal()", "#dialogo-conferma", "#dialogo-conferma")
        # Elenco incollato aperto, con l'anteprima (nomi lunghi, una riga da aggiornare e una sbagliata)
        verifica_finestra(finestre, stato, "/admin/gara/1/modifica", "elenco di squadre incollato (anteprima)",
                          """const d = document.querySelector('#importa'); d.scrollIntoView();
                             const t = d.querySelector('textarea');
                             t.value = 'N°\\tNome\\tCittà\\n2\\tIstituto di Istruzione Superiore Galileo Galilei\\tReggio nell\\'Emilia\\n'
                                     + '\\tLiceo Scientifico Statale Enrico Fermi\\tPisa\\tospite\\n40\\t\\tRoma';
                             t.dispatchEvent(new Event('input'));
                             setTimeout(() => [...d.querySelectorAll('button')].find(b => b.textContent.trim() === 'Anteprima').click(), 100);""",
                          "#importa", "#importa", attesa=900)
        verifica_finestra(finestre, stato, "/admin/gara/1/modifica", "modifica squadra",
                          "document.getElementById('modal-team').classList.remove('hidden')", "#modal-team", "#modal-team > div")
        verifica_finestra(finestre, stato, "/admin/gara/1/modifica", "modifica problema",
                          "openEditProb(1, 1, 'Algebra', '0042')", "#modal-prob", "#modal-prob > div")

        # Aggiunte in serie: dopo Invio il cursore torna sul nome della prossima squadra / del prossimo problema
        # (il browser lo toglieva scorrendo fino a #squadre, se messo durante la lettura della pagina)
        p = pagine[1280]
        apri(p, "/admin/gara/1/modifica")
        p.fill("#nuova-squadra-nome", "Squadra aggiunta con Invio")
        with p.expect_navigation():
            p.press("#nuova-squadra-nome", "Enter")
        p.wait_for_timeout(300)
        attivo = p.evaluate("document.activeElement.id")
        p.keyboard.type("Seconda squadra con Invio")
        with p.expect_navigation():
            p.keyboard.press("Enter")
        check("dopo l'aggiunta di una squadra il cursore è sul nome della prossima (si scrive subito la successiva)",
              attivo == "nuova-squadra-nome" and db("SELECT COUNT(*) FROM teams WHERE name='Seconda squadra con Invio'")[0][0] == 1,
              attivo)
        p.fill("#nuovo-problema-nome", "Problema aggiunto con Invio")
        p.fill("input[name=answer]", "77")
        with p.expect_navigation():
            p.press("input[name=answer]", "Enter")
        p.wait_for_timeout(300)
        attivo = p.evaluate("document.activeElement.id")
        check("dopo l'aggiunta di un problema il cursore è sul nome del prossimo", attivo == "nuovo-problema-nome", attivo)

        stato = "in corso"
        req("/admin/gara/1/avvia", {})
        for squadra in range(1, 13):
            for problema, risposta in ((1, "0042"), (2, "0137" if squadra % 3 else "9999"), (3, "1024" if squadra < 5 else "1")):
                req("/inserimento/1/soluzione", {"team_number": f"{squadra:02d}", "problem_number": f"{problema:02d}",
                                                 "answer": risposta})
        req("/inserimento/1/jolly", {"team_number": "02", "problem_number": "01"})
        consegna = db("SELECT max(id) FROM submissions WHERE competition_id=1")[0][0]
        for url in ["/admin/gara/1", "/inserimento/1", "/inserimento/1/consegne", f"/inserimento/1/consegne/{consegna}/modifica",
                    "/regia/1", *[f"/admin/gara/1/vista/{v}" for v in VISTE_ADMIN]]:
            verifica(normali, stato, url)
        verifica_display(normali, stato, VISTE)
        verifica_finestra(finestre, stato, "/admin/gara/1", "avanzamento del tempo",
                          "document.getElementById('modal-avanzamento').classList.remove('hidden')",
                          "#modal-avanzamento", "#modal-avanzamento > div")
        req("/admin/gara/1/oscuramento", {"oscurata": "1"})
        verifica_display(normali, "in corso, oscurata", ["ranking"])
        req("/admin/gara/1/oscuramento", {})

        stato = "terminata"
        req("/admin/gara/1/termina", {})
        req("/admin/gara/1/calcola-finale", {})
        for _ in range(3):
            req("/regia/1/rivela", {})
        for url in ["/admin", "/admin/archivio", "/admin/gara/1", "/inserimento/1/consegne", "/regia/1",
                    "/admin/gara/1/vista/ranking", "/admin/backup"]:
            verifica(normali, stato, url)
        # Pagina delle scelte dell'importazione: ripristino del backup definitivo (conflitto con la gara presente).
        definitivo = next(p for p in (APP / "dati" / "backup" / "gare").glob("*.db"))
        scelte = req("/admin/backup/ripristina", {"f": f"gare/{definitivo.name}"})[1].get("location", "")
        verifica(normali, stato, scelte, "importazione: scelte con un conflitto")
        verifica_display(normali, stato, ["ranking", "final_ranking"])
        browser.close()
except PlaywrightError as e:
    check("il browser di prova funziona", False, re.sub(r"\s+", " ", str(e))[:300])

check("nessun errore JavaScript nelle pagine", not errori_js, "; ".join(errori_js[:5]))
finish()
