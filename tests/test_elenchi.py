"""Squadre e problemi incollati da un foglio di calcolo: lettura delle righe (separatori, intestazione, numeri
liberi, ospiti, errori), anteprima e applicazione (tutto o niente, aggiornamento delle righe con numero già usato)."""
import json
from urllib.parse import unquote

from _util import check, db, finish, req
from gdm.elenchi import analizza_problemi, analizza_squadre

# --- lettura delle righe ---
r = analizza_squadre("N°\tNome\tCittà\tOspite\n1\tPitagora\tBologna\n\tEulero\tMilano\t\n7\tGauss\tRoma\tsì\n"
                     "Liceo Galilei; Pisa\n12 Fermi\n3) Volta", {})
check("squadre da Excel (tabulazioni), con «;», «12 Nome» e «3) Nome»; intestazione saltata",
      [(x.numero, x.nome, x.citta, x.ospite, x.azione) for x in r] == [
          (1, "Pitagora", "Bologna", None, "aggiungi"), (2, "Eulero", "Milano", None, "aggiungi"),
          (7, "Gauss", "Roma", True, "aggiungi"), (4, "Liceo Galilei", "Pisa", None, "aggiungi"),
          (12, "Fermi", None, None, "aggiungi"), (3, "Volta", None, None, "aggiungi")], str(r))
r = analizza_squadre("3\tDoppio\n3\tAncora\n9\t\n4\tX\tY\tforse\n5\tA\tB\t\textra", {})
check("squadre: numero ripetuto, nome mancante, colonna ospite non chiara, troppe colonne",
      [x.azione for x in r] == ["aggiungi", "errore", "errore", "errore", "errore"]
      and "ripetuto" in r[1].errore and "nome" in r[2].errore and "ospite" in r[3].errore and "colonne" in r[4].errore)
r = analizza_squadre("1\tNuovo nome\n2\tSolo nome\tNuova città\n9\tNuova", {1: ("Pitagora", "Bologna", True), 2: ("Eulero", "", False)})
check("squadre: un numero già usato aggiorna la squadra (com'era prima nell'anteprima)",
      [(x.azione, x.prima) for x in r] == [("aggiorna", "Pitagora (Bologna) — ospite"), ("aggiorna", "Eulero"), ("aggiungi", "")])
r = analizza_problemi("Numero;Nome;Risposta\n1;Algebra;42\nGeometria;137\n3 Combinatoria 1024\n\tTeoria\t7\n"
                      "5;Sbagliato;abc\n6;Troppo;10000\n7;Senza risposta", {})
check("problemi: con e senza numero e separatori, risposta a 4 cifre; risposte non valide o mancanti",
      [(x.numero, x.nome, x.risposta, x.azione) for x in r][:4] == [
          (1, "Algebra", "0042", "aggiungi"), (2, "Geometria", "0137", "aggiungi"),
          (3, "Combinatoria", "1024", "aggiungi"), (4, "Teoria", "0007", "aggiungi")]
      and [x.azione for x in r][4:] == ["errore"] * 3 and r[6].numero == 7 and r[6].errore == "manca la risposta", str([(x.numero, x.nome, x.risposta, x.errore) for x in r]))

# --- anteprima e applicazione (gara di prova: squadre 1-4, problemi 1-4) ---
st, _, corpo = req("/admin/gara/1/squadre/anteprima", {"testo": "2\tEulero e Gauss\n\tLiceo Galilei\tPisa\n\tOspiti bis\t\tospite"})
anteprima = json.loads(corpo) if st == 200 else {}
check("anteprima delle squadre: righe, esiti e riepilogo, senza salvare nulla",
      anteprima.get("errori") == 0 and anteprima.get("riepilogo") == "2 squadre aggiunte, 1 squadra aggiornata"
      and [x["numero"] for x in anteprima["righe"]] == [2, 5, 6]
      and db("SELECT COUNT(*) FROM teams WHERE competition_id=1")[0][0] == 4, corpo[:300])
st, h, _ = req("/admin/gara/1/squadre/incolla", {"testo": "2\tEulero e Gauss\n\tLiceo Galilei\tPisa\n\tOspiti bis\t\tospite"})
check("conferma: squadre aggiunte (prime posizioni libere) e aggiornate, città conservata se la colonna manca",
      "esito_squadre" in h.get("location", "")
      and db("SELECT number, name, city, is_guest FROM teams WHERE competition_id=1 AND number IN (2,5,6) ORDER BY number")
      == [(2, "Eulero e Gauss", "Milano", 0), (5, "Liceo Galilei", "Pisa", 0), (6, "Ospiti bis", "", 1)],
      unquote(h.get("location", "")))
st, h, _ = req("/admin/gara/1/squadre/incolla", {"testo": "7\tNuova\n8\t"})
check("con anche una sola riga sbagliata non cambia nulla (messaggio con la riga da correggere)",
      "errore_squadre" in h.get("location", "") and "riga 2" in unquote(h.get("location", ""))
      and h.get("location", "").endswith("#importa-squadre")
      and db("SELECT COUNT(*) FROM teams WHERE competition_id=1")[0][0] == 6)
st, h, _ = req("/admin/gara/1/problemi/incolla", {"testo": "Nome;Risposta\nQuinto;5\n1;Algebra bis;0042"})
check("problemi: aggiunti e aggiornati",
      "esito_problemi" in h.get("location", "")
      and db("SELECT number, name, answer FROM problems WHERE competition_id=1 AND number IN (1, 5) ORDER BY number")
      == [(1, "Algebra bis", "0042"), (5, "Quinto", "0005")])
pagina = req("/admin/gara/1/modifica")[2]
check("pagina Modifica: sezione a tutta larghezza per importare squadre e problemi, link dalle due schede",
      pagina.count('class="link">Incolla un elenco da un foglio di calcolo') == 2 and 'href="#importa-squadre"' in pagina
      and 'href="#importa-problemi"' in pagina and '<section id="importa"' in pagina and "function importa()" in pagina
      and "'/admin/gara/1/' + cosa + '/incolla'" in pagina)
st, _, _ = req("/admin/gara/1/altro/anteprima", {"testo": "x"})
check("solo squadre e problemi", st == 404)
db("UPDATE competitions SET status='ended', ended_at=CURRENT_TIMESTAMP, archived_manual=1 WHERE id=1")
st, h, _ = req("/admin/gara/1/squadre/incolla", {"testo": "9\tTardiva"})
check("gara archiviata: l'elenco non viene applicato",
      "archiviata" in unquote(h.get("location", "")) and not db("SELECT 1 FROM teams WHERE competition_id=1 AND number=9"))
finish()
