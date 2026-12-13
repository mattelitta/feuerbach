"""Pagine admin: squadre e problemi in "Modifica parametri", bonus o penalizzazioni, città facoltativa,
gara non ancora iniziata vista dagli inseritori, host riconosciuto anche dal suo IP di rete."""
import json
import re

from _util import APP, BASE, PORT, check, db, finish, lan_ip, req

# --- creazione e gestione di squadre e problemi ---
from datetime import datetime  # noqa: E402
check("modulo di creazione: l'esempio di nome ha l'anno di oggi, non uno fisso",
      f'placeholder="Gara a squadre {datetime.now().year}"' in req("/admin/crea")[2])
st, h, _ = req("/admin/crea", {"name": "Prova layout", "date": "2026-12-01", "threshold_minute": "60", "blackout_minute": "80"})
loc = h.get("location", "")
check("dopo la creazione si va a 'Modifica parametri' sulle squadre", st == 303 and loc.endswith("/modifica#squadre"))
cid = re.search(r"/gara/(\d+)/", loc).group(1)
G, M = f"/admin/gara/{cid}", f"/admin/gara/{cid}/modifica"
st, _, b = req(M)
check("modifica: sezioni squadre e problemi", 'id="squadre"' in b and 'id="problemi"' in b and f"{G}/squadre/aggiungi" in b)
check("modifica: tema chiaro predefinito", re.search(r'value="light"\s+selected>Chiaro \(default', b) is not None)
st, h, _ = req(f"{G}/squadre/aggiungi", {"number": "1", "name": "Alfa", "city": "Roma"})
check("aggiungi squadra -> torna alle squadre", h["location"] == f"{M}#squadre")
req(f"{G}/squadre/aggiungi", {"number": "2", "name": "Beta"})
st, h, _ = req(f"{G}/problemi/aggiungi", {"number": "1", "name": "Primo", "answer": "0042"})
check("aggiungi problema -> torna ai problemi", h["location"] == f"{M}#problemi")
b = req(M)[2]
team_ids = re.findall(rf"{G}/squadre/(\d+)/elimina", b)
prob_ids = re.findall(rf"{G}/problemi/(\d+)/elimina", b)
st, h, _ = req(f"{G}/squadre/{team_ids[0]}/modifica", {"number": "1", "name": "Alfa 2", "city": ""})
check("modifica squadra -> torna alle squadre", h["location"] == f"{M}#squadre")
st, h, _ = req(f"{G}/problemi/{prob_ids[0]}/modifica", {"number": "1", "name": "Primo", "answer": "0043"})
check("modifica problema -> torna ai problemi", h["location"] == f"{M}#problemi")
st, _, b = req(G)
check("gara: squadre e problemi solo in lettura",
      "/squadre/aggiungi" not in b and "/problemi/aggiungi" not in b and "Alfa 2" in b and "[0043]" in b)
check("gara: sezione 'Bonus o penalizzazioni'", "Bonus o penalizzazioni" in b and ">Penalizzazioni<" not in b)
st, h, _ = req(f"{G}/penalizzazioni/aggiungi", {"team_id": team_ids[0], "value": "15", "note": "fair play"})
check("bonus positivo aggiunto e mostrato (+15)", st == 303 and "+15" in req(G)[2])
req(f"{G}/avvia", {})
check("modifica a gara iniziata: avviso presente", "La gara è già iniziata" in req(M)[2])

# --- città facoltativa ---
req(f"{G}/squadre/aggiungi", {"number": "9", "name": "Senza Citta", "city": "   "})
check("città fatta di spazi salvata vuota", db("SELECT city FROM teams WHERE name='Senza Citta'")[0][0] == "")
squadre = req(G)[2].split('font-semibold">Squadre (')[1].split('font-semibold">Problemi (')[0]
check("nessuna '()' vuota nell'elenco squadre", "()" not in squadre and "Senza Citta" in squadre)
check("campi città non obbligatori", not re.search(r'name="city"[^>]*required', req(M)[2]))

# --- gara di prova (setup_test) non ancora iniziata, vista dall'inserimento ---
st, _, b = req("/inserimento/")
check("l'inserimento elenca la gara non iniziata", 'href="/inserimento/1"' in b)
st, _, b = req("/inserimento/1")
check("pagina inserimento con avviso e invio disattivato",
      st == 200 and "La gara non è ancora iniziata" in b and b.count(" disabled") >= 2)
check("stato: created", json.loads(req("/inserimento/1/stato")[2])["status"] == "created")
st, h, _ = req("/inserimento/1/soluzione", {"team_number": "01", "problem_number": "01", "answer": "0042"})
check("soluzione rifiutata prima della partenza, con avviso", st == 303 and "errore=" in h["location"])
st, h, _ = req("/inserimento/1/jolly", {"team_number": "01", "problem_number": "01"})
check("jolly rifiutato prima della partenza, con avviso", st == 303 and "errore=" in h["location"])
check("nulla registrato prima della partenza",
      db("SELECT COUNT(*) FROM submissions")[0][0] == 0 and db("SELECT COUNT(*) FROM jolly_choices")[0][0] == 0)
req("/admin/gara/1/avvia", {})
check("dopo l'avvio lo stato è running", json.loads(req("/inserimento/1/stato")[2])["status"] == "running")
st, _, _ = req("/inserimento/1/soluzione", {"team_number": "01", "problem_number": "01", "answer": "0042"})
check("soluzione accettata dopo la partenza", st == 303)
sid = re.findall(r"/consegne/(\d+)/modifica", req("/inserimento/1/consegne")[2])[0]
testo = re.sub(r"<[^>]+>", " ", re.sub(r"<script.*?</script>", "", req(f"/inserimento/1/consegne/{sid}/modifica")[2], flags=re.S))
check("modifica consegna: nessuna '()' vuota nel testo", "()" not in testo)

# --- finestre di conferma: "Annulla" selezionato per le azioni pericolose, "Conferma" per le consegne ---
import pathlib
radice = pathlib.Path(__file__).resolve().parent.parent / "gdm" / "templates"
con_confirm = [str(p.relative_to(radice)) for p in radice.rglob("*.html")
               if "confirm(" in re.sub(r"\{#.*?#\}", "", p.read_text(encoding="utf-8"), flags=re.S)]
check("nessun confirm() del browser (seleziona sempre OK)", not con_confirm, ", ".join(con_confirm))
home = req("/admin/")[2]
check("finestra di conferma comune: parte su Annulla",
      'id="dialogo-conferma"' in home and "getElementById('dialogo-conferma-no').focus()" in home)
g = req("/admin/gara/1")[2]
check("termina gara chiede conferma (gara in corso)",
      re.search(r'action="/admin/gara/1/termina"\s+data-conferma="Terminare definitivamente', g) is not None)
check("elimina gara chiede conferma", 'data-conferma="Eliminare la gara' in home)
# avvio in due passi: "Prepara l'avvio…" apre il riepilogo, la gara parte solo con "Avvia ora"
st, h, _ = req("/admin/crea", {"name": "Avvio", "threshold_minute": "60", "blackout_minute": "80"})
av = re.search(r"/gara/(\d+)/", h["location"]).group(1)
pagina = req(f"/admin/gara/{av}")[2]
check("gara vuota: avviso nel riepilogo di avvio", "non ci sono né squadre né problemi" in pagina)
req(f"/admin/gara/{av}/squadre/aggiungi", {"number": "1", "name": "A"})
req(f"/admin/gara/{av}/squadre/aggiungi", {"number": "2", "name": "B", "is_guest": "on"})
req(f"/admin/gara/{av}/problemi/aggiungi", {"number": "1", "name": "P", "answer": "0001"})
pagina = req(f"/admin/gara/{av}")[2]
riepilogo = pagina.split('id="dialogo-avvio"')[1].split("</dialog>")[0] if 'id="dialogo-avvio"' in pagina else ""
check("tasto 'Prepara l'avvio…' che apre il riepilogo (non invia nulla)",
      "Prepara l'avvio…" in pagina and 'type="button" onclick="apriAvvio()"' in pagina)
check("riepilogo: squadre (con ospiti), problemi, durata, n e k, ora attuale, nessun avviso",
      re.search(r"Squadre</span>\s*<span[^>]*>2 <span[^>]*>\(di cui 1 ospite\)", riepilogo) is not None
      and re.search(r"Problemi</span>\s*<span[^>]*>1<", riepilogo) is not None
      and "90 min" in riepilogo and "n = 2, k = 1" in riepilogo and 'id="avvio-ora"' in riepilogo and "non ci sono" not in riepilogo)
check("riepilogo: la gara parte solo con 'Avvia ora', cursore su Annulla",
      f'action="/admin/gara/{av}/avvia"' in riepilogo and "Avvia ora</button>" in riepilogo
      and "getElementById('avvio-annulla').focus()" in pagina)
check("ancora da avviare dopo aver aperto la pagina", db(f"SELECT status FROM competitions WHERE id={av}")[0][0] == "created")
req(f"/admin/gara/{av}/avvia", {})
check("dopo l'avvio niente più riepilogo di avvio", 'id="dialogo-avvio"' not in req(f"/admin/gara/{av}")[2])

ins = req("/inserimento/1")[2]
check("consegna: tasto Conferma selezionato all'apertura",
      'x-ref="conferma"' in ins and "this.$refs.conferma.focus()" in ins)

# --- modalità scura locale: nelle pagine di lavoro sì, nei display no ---
for pagina in ("/admin/", "/admin/gara/1", "/inserimento/1", "/inserimento/1/consegne", "/regia/1"):
    b = req(pagina)[2]
    check(f"{pagina}: modalità scura disponibile (tasto e tema letto dal browser)",
          'href="/static/css/scuro.css?v=' in b and 'id="tasto-tema"' in b and "localStorage.getItem('gdm-tema')" in b)
req("/regia/1/display/aggiungi", {"name": "Tema"})
disp = db("SELECT id FROM displays WHERE competition_id=1 ORDER BY id DESC")[0][0]
viewer = req(f"/display/1/schermo/{disp}")[2]
check("schermo del display: nessuna modalità scura delle pagine di lavoro",
      viewer and "scuro.css" not in viewer and "gdm-tema" not in viewer)
check("display: aspetto ufficiale (testata con logo, stato e tempo rimanente, carattere Inter a cifre tabulari)",
      'class="testata ' in viewer and 'id="hdr-logo" src="/static/logo.svg"' in viewer and ">Tempo rimanente<" in viewer
      and "/static/fonts/inter-latin-var.woff2" in viewer and "tabular-nums" in viewer
      and "font-family:monospace" not in viewer and "font-mono" not in viewer)
api_t = json.loads(req(f"/display/api/1/schermo/{disp}/stato")[2])
check("vista di prova: nome dello schermo, indirizzo, tipo (interno o pubblico) e accesso, in evidenza",
      api_t.get("schermo", {}).get("nome") == "Tema" and api_t["schermo"]["ip"] == "127.0.0.1"
      and api_t["schermo"]["interno"] is False and api_t["schermo"]["ruolo"] == "server"
      and all(t in viewer.split("function renderTest()")[1][:1600]
              for t in ("Indirizzo di questo schermo", "Collegato al server", "Tipo di schermo", "Accesso", "escapeHtml(s.nome")))
classifica_js = viewer.split("function renderRanking()")[1][:250]
check("classifica prima dell'inizio (solo schermi non interni): avviso ed elenco delle squadre su più colonne",
      "if (state.status === 'created' && !state.internal) return schermataPrimaDellInizio();" in classifica_js
      and "La gara non è ancora iniziata" in viewer and "column-count:${col}" in viewer)
classifica_js = viewer.split("function renderRanking()")[1].split("// --- TEAM LIST")[0]
check("soglia di qualificazione: linea verticale sottile poco prima della fine della barra dell'ultima qualificata",
      "const fQ = inGara[nq - 1].total / maxScore, fN = inGara[nq].total / maxScore;" in classifica_js
      and "- min(0.5rem," in classifica_js and "width:2px" in classifica_js
      and "nq < inGara.length" in classifica_js and "separator" not in viewer)
check("display: ospiti in grigio (niente arancione) e testata senza sovrapposizioni (riga dei dettagli che va a capo)",
      "orange" not in viewer and ".ospite { color: var(--c-ospite); }" in viewer
      and 'class="flex flex-wrap items-center gap-x-4' in viewer and "overflow-wrap:anywhere" in viewer)
lavoro = "".join((APP / "gdm" / "templates" / f).read_text(encoding="utf-8")
                 for f in ("admin/gara.html", "admin/modifica.html", "inserimento/main.html"))
check("pagine di lavoro: scritta 'ospite' in grigio come nei display (niente arancione)",
      lavoro.count('text-gray-500 ml-1">ospite</span>') == 3 and 'orange-500 ml-1">ospite' not in lavoro
      and 'orange-400 text-xs">ospite' not in lavoro)
T = APP / "gdm" / "templates"
modifica = (T / "admin" / "modifica.html").read_text(encoding="utf-8")
consegne = (T / "inserimento" / "consegne.html").read_text(encoding="utf-8")
check("telefono: moduli 'aggiungi' su più righe, finestre e menu che restano dentro lo schermo",
      modifica.count("grid grid-cols-3 sm:grid-cols-6") == 2 and "w-96" not in modifica
      and consegne.count("text-sm max-w-full") == 2
      and "w-[calc(100%_-_2rem)]" in (T / "base.html").read_text(encoding="utf-8")
      and "w-[calc(100%_-_2rem)]" in (T / "admin" / "gara.html").read_text(encoding="utf-8"))
crea = (T / "admin" / "crea.html").read_text(encoding="utf-8")
check("PC: parametri della gara su due colonne (crea e modifica), squadre e problemi affiancati",
      all('max-w-2xl lg:max-w-6xl' in x and 'lg:grid-cols-2 lg:gap-x-10' in x and x.count('<section class="space-y-4') == 3
          and "<hr" not in x for x in (crea, modifica))
      and '<div class="mt-6 grid gap-6 lg:grid-cols-2 items-start">' in modifica)
st, _, api = req(f"/display/api/1/schermo/{disp}/stato")
check("l'API del display dice se lo schermo è interno", st == 200 and '"internal":false' in api.replace(" ", ""))
check("display: titoli delle viste uniformi e podio oro/argento/bronzo nella classifica finale",
      viewer.count("titolo-vista") >= 5 and "var(--c-oro)" in viewer and "var(--c-bronzo)" in viewer)
# --- vista "Matrice" ---
check("regia: tasto della vista Matrice", re.search(r'value="matrix"[^>]*>\s*Matrice\s*<', req("/regia/1")[2]) is not None)
req(f"/regia/1/display/{disp}/vista", {"view": "matrix"})
check("vista Matrice impostata sul display", db(f"SELECT current_view FROM displays WHERE id={disp}")[0][0] == "matrix")
matrice = viewer.split("function renderMatrix()")[1].split("// --- FINAL RANKING")[0] if "function renderMatrix()" in viewer else ""
stato_gara = viewer.split("function renderCompStatus()")[1].split("// --- MATRICE")[0]
check("stato gara: squadre in ordine di classifica, numero e nome, punteggio a destra nella stessa colonna",
      "const teams = state.teams;" in stato_gara and ">Punti</th>" not in stato_gara
      and "justify-between" in stato_gara and "Math.round(t.total)" in stato_gara
      and "t.number" in stato_gara and "ri + 1" not in stato_gara)
check("matrice: resta in ordine di numero", "sort((a,b) => a.number - b.number)" in matrice)
check("matrice: nascosta con l'oscuramento, solo numeri, colori e jolly (niente nomi, valori, punti)",
      "if (state.blackout_active) return schermataOscurata();" in matrice
      and "t.name" not in matrice and "p.value" not in matrice and "problem_contributions" not in matrice
      and "text = errors" in matrice
      and "const isJolly = t.jolly_problem_id === p.id;" in matrice and "cella-jolly" in matrice)
check("matrice: disegnata sia al cambio di vista sia negli aggiornamenti",
      viewer.count("case 'matrix':") == 2)

css = req("/static/css/scuro.css")[2]
check("foglio scuro: sfondo pagina scuro anche con la classe bg-gray-100 del body",
      "html.scuro body.bg-gray-100" in css and "color-scheme: dark" in css)

# --- aggiornamento automatico delle pagine (firma dello stato) ---
def firma_pagina(html):
    m = re.search(r'const URL_FIRMA = "([^"]+)", FIRMA = "([0-9a-f]+)"', html)
    return m.groups() if m else (None, None)


for pagina in ("/admin/", "/admin/gara/1", "/regia/", "/regia/1", "/inserimento/"):
    url, valore = firma_pagina(req(pagina)[2])
    check(f"{pagina}: si aggiorna da sola (firma uguale a quella del server finché nulla cambia)",
          url is not None and req(url)[2] == valore and req(url)[2] == valore)
check("la pagina di inserimento di una gara non usa la firma (si aggiorna già via /stato)",
      "URL_FIRMA" not in req("/inserimento/1")[2])
url_gara, prima = firma_pagina(req("/admin/gara/1")[2])
url_regia, prima_regia = firma_pagina(req("/regia/1")[2])
url_elenco, prima_elenco = firma_pagina(req("/inserimento/")[2])
stato = db("SELECT status FROM competitions WHERE id=1")[0][0]
req("/admin/gara/1/" + ("pausa" if stato == "running" else "avvia"), {})
check("cambio di stato della gara: cambiano le firme di pagina gara, regia ed elenco",
      req(url_gara)[2] != prima and req(url_regia)[2] != prima_regia and req(url_elenco)[2] != prima_elenco)
url_regia, prima_regia = firma_pagina(req("/regia/1")[2])
d = db("SELECT id FROM displays WHERE competition_id=1 AND is_public=0")[0][0]  # vista e scala: non il pubblico
req(f"/regia/1/display/{d}/scala", {"scale": "4"})
check("regia: cambia anche con le impostazioni dei display", req(url_regia)[2] != prima_regia)

# --- scala del testo: 1 … 7 (6 e 7 per gare con poche squadre) ---
req(f"/regia/1/display/{d}/scala", {"scale": "7"})
check("regia: scala 7 salvata", db(f"SELECT text_scale FROM displays WHERE id={d}")[0][0] == 7)
req(f"/regia/1/display/{d}/scala", {"scale": "9"})
check("regia: oltre 7 si resta a 7", db(f"SELECT text_scale FROM displays WHERE id={d}")[0][0] == 7)
check("regia: a scala 7 il tasto '+' è disattivato",
      re.search(r'value="8" title="Testo più grande"[^>]*>', req("/regia/1")[2]) is not None
      and 'disabled>+</button>' in req("/regia/1")[2])
viewer = req(f"/display/1/schermo/{d}")[2]
check("display: preset di scala 6 e 7", "  6: { rankW:" in viewer and "  7: { rankW:" in viewer)
req(f"/regia/1/display/{d}/scala", {"scale": "3"})

# --- più viste che si alternano ---
import time as _time
R = f"/regia/1/display/{d}/rotazione"
check("regia: interruttore 'Alterna più viste' e scelta delle viste con i secondi",
      "Alterna più viste" in req("/regia/1")[2] and f'action="{R}"' in req("/regia/1")[2])
st, h, _ = req(R, {"rotazione": "1", "viste": "ranking", "secondi": "10"})
check("una sola vista scelta: rifiutata con avviso", "errore=" in h["location"]
      and db(f"SELECT rotation_enabled FROM displays WHERE id={d}")[0][0] == 0)
st, h, _ = req(R, {"rotazione": "1", "viste": ["ranking", "matrix"], "secondi": "2"})
check("secondi fuori dai limiti (3–3600): rifiutati", "errore=" in h["location"])
req(R, {"rotazione": "1", "viste": ["matrix", "ranking", "test"], "secondi": "5"})
check("rotazione salvata (nell'ordine delle viste, senza la vista di test)",
      db(f"SELECT rotation_enabled, rotation_views_json, rotation_seconds FROM displays WHERE id={d}")[0]
      == (1, '["ranking", "matrix"]', 5))
check("regia: etichetta con le viste che si alternano e i secondi", "ogni 5 s" in req("/regia/1")[2])
def vista():
    return json.loads(req(f"/display/api/1/schermo/{d}/stato")[2])["view"]
attesa = 5 - (_time.time() % 5)
if attesa < 0.5:
    _time.sleep(attesa + 0.1)
prima = vista()
_time.sleep(5)
check("il display alterna le viste ogni 5 secondi", {prima, vista()} == {"ranking", "matrix"})
req(R, {})
check("tolta la spunta: torna alla vista singola scelta prima",
      db(f"SELECT rotation_enabled FROM displays WHERE id={d}")[0][0] == 0
      and vista() == db(f"SELECT current_view FROM displays WHERE id={d}")[0][0])

# --- viste dei display in finestre dell'Admin (non display della regia, sempre interne) ---
n_display = db("SELECT COUNT(*) FROM displays")[0][0]
g = req("/admin/gara/1")[2]
check("pagina gara: sezione 'Viste' con Classifica, Valori problemi, Stato gara, Matrice",
      all(f"/admin/gara/1/vista/{v}" in g for v in ("ranking", "problem_values", "competition_status", "matrix")))
check("le finestre si aprono (pagina del viewer)", all(req(f"/admin/gara/1/vista/{v}")[0] == 200
                                                       for v in ("ranking", "problem_values", "competition_status", "matrix")))
check("niente finestre per le altre viste (test, classifica finale…)", req("/admin/gara/1/vista/final_ranking")[0] == 404)
req("/admin/gara/1/oscuramento", {"oscurata": "1"})
v = json.loads(req("/admin/api/gara/1/vista/ranking/stato")[2])
check("sempre interne: con l'oscuramento la finestra vede comunque la classifica",
      v["internal"] is True and v["blackout_active"] is False and v["teams"] and v["view"] == "ranking")
req("/admin/gara/1/oscuramento", {})
check("non creano display della regia", db("SELECT COUNT(*) FROM displays")[0][0] == n_display)

# --- stato delle gare in italiano negli elenchi ---
ETICHETTE = {"created": "Non iniziata", "running": "In corso", "paused": "In pausa", "ended": "Terminata"}
stato1 = db("SELECT status FROM competitions WHERE id=1")[0][0]
for elenco in ("/admin/", "/regia/", "/inserimento/", "/display/"):
    b = req(elenco)[2]
    check(f"{elenco}: stato in italiano ({ETICHETTE[stato1]}), non '{stato1}'",
          ETICHETTE[stato1] in b and re.search(rf">\s*{stato1}\s*<", b) is None)

# --- aspetto: niente emoji in nessuna pagina, favicon ---
EMOJI = re.compile("[\U0001F000-\U0001FAFF☀-➿⬀-⯿⏩-⏺⌚⌛▶◀]")
radice_t = pathlib.Path(__file__).resolve().parent.parent / "gdm" / "templates"
con_emoji = {str(f.relative_to(radice_t)): sorted(set(c for c in EMOJI.findall(f.read_text(encoding="utf-8")) if c not in "✓✗✕"))
             for f in radice_t.rglob("*.html")}
con_emoji = {k: v for k, v in con_emoji.items() if v}
check("nessuna emoji nelle pagine (amministrazione, regia, inserimento, display)", not con_emoji, str(con_emoji))
home = req("/admin/")[2]
check("favicon indicata nelle pagine (SVG, PNG, icona per il telefono) e logo nella barra",
      'rel="icon" href="/static/favicon.svg"' in home and "apple-touch-icon" in home
      and '<img src="/static/favicon.svg"' in home)
import urllib.request as _ur  # noqa: E402  (l'icona è binaria: niente req(), che decodifica il testo)
with _ur.urlopen(BASE + "/favicon.ico", timeout=10) as ico:
    check("/favicon.ico servita (per i browser che la chiedono da soli)",
          ico.status == 200 and ico.headers["content-type"] == "image/x-icon" and ico.read(4) == b"\x00\x00\x01\x00")

# --- aspetto sobrio: pulsanti a classi comuni, niente pulsanti a colori pieni, schede piatte, Inter incluso ---
st, _, tema = req("/static/css/tema.css")
check("foglio dello stile comune servito e collegato prima di quello scuro",
      st == 200 and ".btn-primario" in tema and "html.scuro .btn-secondario" in tema
      and home.index("/static/css/tema.css") < home.index("/static/css/scuro.css"))
versione = (APP / "VERSION").read_text(encoding="utf-8").strip()
check("CSS e script con la versione nell'indirizzo (dopo un aggiornamento i browser non usano quelli vecchi)",
      f'tema.css?v={versione}"' in home and f'scuro.css?v={versione}"' in home and f'alpine.min.js?v={versione}"' in home
      and f'tailwind.css?v={versione}"' in home)
check("tema chiaro: grigio chiaro più leggibile per suggerimenti e numeri (contrasto 4,3:1 invece di 2,5:1)",
      ":root .text-gray-400 { color: #737a86; }" in tema)
with _ur.urlopen(BASE + "/static/fonts/inter-latin-var.woff2", timeout=10) as fnt:
    check("carattere Inter incluso nel programma (funziona senza Internet)", fnt.status == 200 and fnt.read(4) == b"wOF2")
check("barra superiore ardesia, con la sezione corrente evidenziata",
      'class="barra ' in home and 'barra-link text-sm attivo">Admin<' in home and "bg-blue-700" not in home)
PIENI = re.compile(r'(?<![:\w])class="[^"]*\bbg-(blue|green|purple|orange|yellow)-(500|600|700)\b[^"]*"')
pieni = {str(f.relative_to(radice_t)): len(PIENI.findall(f.read_text(encoding="utf-8")))
         for f in radice_t.rglob("*.html") if f.parent.name != "display"}
pieni = {k: v for k, v in pieni.items() if v}
check("nessun pulsante a colori pieni nelle pagine di lavoro (solo .btn-primario per l'azione principale)", not pieni, str(pieni))
OMBRA = re.compile(r'class="[^"]*(?<![\w:-])shadow(?![\w-])[^"]*"')
ombre = [str(f.relative_to(radice_t)) for f in radice_t.rglob("*.html")
         if f.parent.name != "display" and OMBRA.search(f.read_text(encoding="utf-8"))]
check("schede piatte: bordo sottile al posto dell'ombra (l'ombra resta solo alle finestre modali)", not ombre, str(ombre))

# --- il computer server è riconosciuto solo da 127.0.0.1 ---
st, _, home = req("/", base=BASE)
check("127.0.0.1: barra completa e Admin raggiungibile",
      'href="/regia/"' in home and 'href="/esci"' not in home and req("/admin/", base=BASE)[0] == 200)
st, h, _ = req("/admin/", base=f"http://{lan_ip()}:{PORT}")
check("dal suo IP di rete il server è un dispositivo come gli altri: rimandato all'indirizzo HTTPS",
      st == 301 and h["location"].startswith(f"https://{lan_ip()}:"))

# --- Regia: display richiudibili (solo la riga del nome), ricordati in un cookie ---
_disp_r = db("SELECT id FROM displays WHERE competition_id=1 ORDER BY id")[0][0]
regia_aperta = req("/regia/1")[2]
with _ur.urlopen(_ur.Request(BASE + "/regia/1", headers={"Cookie": f"gdm_regia_1={_disp_r}"}), timeout=10) as _r:
    regia_chiusa = _r.read().decode()
check("Regia: ogni display si apre e si chiude (Apri tutti / Chiudi tutti); i chiusi, letti dal cookie, sono già chiusi nella pagina",
      'regiaTutti(true)' in regia_aperta and regia_aperta.count('@click="aperto = !aperto') >= 2
      and 'style="display: none"' not in regia_aperta and regia_chiusa.count('style="display: none"') == 1
      and "path=/regia" in regia_aperta)

_st, _h, _ = req(f"/regia/1/display/{_disp_r}/rinomina", {"name": "  Proiettore   aula magna "})
_vuoto = req(f"/regia/1/display/{_disp_r}/rinomina", {"name": "   "})[1].get("location", "")
check("Regia: rinominare un display (spazi compattati); un nome vuoto è rifiutato",
      db(f"SELECT name FROM displays WHERE id={_disp_r}") == [("Proiettore aula magna",)] and "errore" in _vuoto
      and f'/display/{_disp_r}/rinomina' in req("/regia/1")[2])

# --- vista "Messaggio" dei display ---
req("/regia/1/display/aggiungi", {"name": "Messaggi"})
disp_m = db("SELECT id FROM displays WHERE name='Messaggi'")[0][0]
db(f"UPDATE displays SET rotation_enabled=1, rotation_views_json='[\"ranking\", \"matrix\"]' WHERE id={disp_m}")
req("/regia/1/display/aggiungi", {"name": "Staff"})
disp_staff = db("SELECT id FROM displays WHERE name='Staff'")[0][0]
req(f"/regia/1/display/{disp_staff}/vista", {"view": "ranking"})
req(f"/regia/1/display/{disp_staff}/interno", {"interno": "1"})
st, h, _ = req("/regia/1/messaggio", {"titolo": "  Pausa   <b>pranzo</b> ", "testo": "Si riprende\r\nalle 15:30  \r\n\r\n",
                                      "mostra": "pubblici"})
api = json.loads(req(f"/display/api/1/schermo/{disp_m}/stato")[2])
check("regia: messaggio salvato (spazi tolti, a capo conservati) e mostrato sui display pubblici",
      api["view"] == "message" and api["message_title"] == "Pausa <b>pranzo</b>"
      and api["message_text"] == "Si riprende\nalle 15:30"
      and db(f"SELECT current_view, rotation_enabled FROM displays WHERE id={disp_m}") == [("message", 0)], str(api.get("view")))
check("«mostra sui display pubblici»: gli schermi interni restano sulla loro vista",
      db(f"SELECT current_view FROM displays WHERE id={disp_staff}") == [("ranking",)])
viewer_m = req(f"/display/1/schermo/{disp_m}")[2]
regia_m = req("/regia/1")[2]
check("display: vista Messaggio con il testo disinnescato (niente HTML della regia) e il nome della gara se vuoto",
      "function renderMessage()" in viewer_m and "escapeHtml(titolo)" in viewer_m and "escapeHtml(testo)" in viewer_m
      and "case 'message':" in viewer_m and "state.comp_name" in viewer_m.split("function renderMessage()")[1][:200])
check("regia: riquadro del messaggio e vista Messaggio tra quelle sceglibili e alternabili",
      'action="/regia/1/messaggio"' in regia_m and 'value="message"' in regia_m and ">Messaggio</" in regia_m
      and 'name="viste" value="message"' in regia_m and 'value="pubblici"' in regia_m and "display pubblici<" in regia_m)
req("/regia/1/messaggio", {"titolo": "", "testo": ""})
check("messaggio cancellato: campi vuoti", json.loads(req(f"/display/api/1/schermo/{disp_m}/stato")[2])["message_title"] == ""
      and db("SELECT message_title, message_text FROM competitions WHERE id=1") == [(None, None)])
# --- logo della gara: solo sui display (e nel PDF dei risultati) ---
import urllib.error  # noqa: E402
import uuid  # noqa: E402
from io import BytesIO  # noqa: E402

from PIL import Image  # noqa: E402
from _util import opener  # noqa: E402


def carica_logo(contenuto: bytes, nome: str = "logo.png") -> str:
    confine = uuid.uuid4().hex
    corpo = (f'--{confine}\r\nContent-Disposition: form-data; name="file"; filename="{nome}"\r\n'
             "Content-Type: application/octet-stream\r\n\r\n").encode() + contenuto + f"\r\n--{confine}--\r\n".encode()
    r = _ur.Request(BASE + "/admin/gara/1/logo", data=corpo, method="POST",
                    headers={"Content-Type": f"multipart/form-data; boundary={confine}"})
    try:
        opener().open(r, timeout=15)
    except urllib.error.HTTPError as e:
        return urllib.parse.unquote(e.headers.get("location", ""))
    return ""


def scarica_logo(url: str):
    try:
        with _ur.urlopen(BASE + url, timeout=10) as r:
            return r.status, r.headers, r.read()
    except urllib.error.HTTPError as e:
        return e.code, e.headers, b""


grande = BytesIO()
Image.new("RGBA", (2400, 600), (30, 58, 138, 255)).save(grande, "PNG")
loc = carica_logo(grande.getvalue())
tipo, versione = db("SELECT logo_type, logo_version FROM competitions WHERE id=1")[0]
url_logo = f"/display/logo/1?v={versione}"
st, hd, dati = scarica_logo(url_logo)
check("logo caricato: riscritto in PNG, rimpicciolito (lato massimo 1200 px), indirizzo con la sua impronta",
      "logo_esito" in loc and tipo == "image/png" and st == 200 and hd["Content-Type"] == "image/png"
      and Image.open(BytesIO(dati)).size == (1200, 300) and "immutable" in hd.get("Cache-Control", ""), loc)
api_l = json.loads(req(f"/display/api/1/schermo/{disp_m}/stato")[2])
viewer_l = req(f"/display/1/schermo/{disp_m}")[2]
modifica_l = req("/admin/gara/1/modifica")[2]
check("display: logo della gara nella testata (con il riquadro bianco sul tema scuro) e nelle schermate grandi",
      api_l["logo_url"] == url_logo and f'src="{url_logo}"' in viewer_l and "logo-testata shrink-0 logo-ente" in viewer_l
      and "function logoGrande(" in viewer_l and viewer_l.count("logoGrande(") >= 4
      and 'body:not([data-theme="light"]) .logo-ente' in viewer_l)
check("modifica: anteprima del logo sui due temi, Sostituisci e Togli",
      modifica_l.count(f'src="{url_logo}"') == 2 and "Sostituisci il logo" in modifica_l and "Togli il logo" in modifica_l)
check("le pagine di lavoro non usano il logo della gara (neanche come icona)",
      url_logo not in req("/admin/gara/1")[2] and url_logo not in req("/inserimento/1")[2] and "logo/1" not in viewer_l.split("<body")[0])
loc = carica_logo(b"questo non e un logo", "logo.png")
check("file che non è un'immagine: rifiutato con un messaggio, logo precedente invariato",
      "logo_errore=Formato non riconosciuto" in loc and db("SELECT logo_version FROM competitions WHERE id=1")[0][0] == versione, loc)
svg = b'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 300 100"><rect width="300" height="100" fill="#1e3a8a"/></svg>'
carica_logo(svg, "logo.svg")
versione_svg = db("SELECT logo_version FROM competitions WHERE id=1")[0][0]
st, hd, dati = scarica_logo(f"/display/logo/1?v={versione_svg}")
check("logo SVG: tenuto com'è, servito con una Content-Security-Policy che vieta script (sandbox)",
      st == 200 and hd["Content-Type"].startswith("image/svg+xml") and dati == svg
      and "sandbox" in hd.get("Content-Security-Policy", "") and "default-src 'none'" in hd.get("Content-Security-Policy", ""))
req("/admin/gara/1/copia", {})
copia_l = db("SELECT max(id) FROM competitions")[0][0]
check("una copia della gara tiene il logo",
      db(f"SELECT logo_version, length(logo) FROM competitions WHERE id={copia_l}") == [(versione_svg, len(svg))])
loc = req("/admin/gara/1/logo/elimina", {})[1].get("location", "")
check("togliere il logo: i display tornano a quello del programma",
      db("SELECT logo_type FROM competitions WHERE id=1") == [(None,)] and scarica_logo(f"/display/logo/1?v={versione_svg}")[0] == 404
      and json.loads(req(f"/display/api/1/schermo/{disp_m}/stato")[2])["logo_url"] == "" and "logo_esito" in loc)
finish()
