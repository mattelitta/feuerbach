<img src="gdm/static/logo.svg" alt="Logo di Feuerbach" width="80">

# Feuerbach

**Gare di matematica a squadre**, gestite da un computer in rete locale: inserimento delle risposte da tablet e
telefoni, classifica in tempo reale sui display, regia della sala e classifica finale rivelata posizione per
posizione. Funziona senza internet.

Il nome e il logo vengono dalla circonferenza di Feuerbach di un triangolo, quella che passa per nove suoi
punti notevoli.

**Istruzioni complete: [ISTRUZIONI.md](ISTRUZIONI.md).**

## Cosa fa

- **Admin** (sul computer server): gare, parametri, squadre e problemi (anche incollati da un foglio di
  calcolo), avvio, pausa, avanzamento del tempo, oscuramento, bonus e penalità, classifica finale, archivio.
- **Inserimento** (da tablet e telefoni): risposte e jolly in pochi tasti, scadenze sempre in vista, storico
  delle consegne modificabile.
- **Display**: classifica, valori dei problemi, stato della gara, matrice, messaggi, classifica finale; con
  oscuramento automatico, schermi interni per lo staff, viste che si alternano e logo dell'ente organizzatore.
- **Regia** (sul computer server): cosa mostra ogni display, scala del testo, messaggi in sala, rivelazione
  della classifica finale.
- **Account**: admin per lo staff, account per le squadre, che inseriscono solo per sé, solo nei tempi della gara
  e senza sapere se una risposta è giusta, e (se abilitato) un display pubblico su cui squadre e pubblico scelgono
  da sé cosa guardare, tra le schermate permesse dalla Regia.
- **Risultati**: PDF della classifica e dei valori dei problemi, tutti i dati in Excel o CSV.
- **Affidabilità**: backup automatici a ogni minuto di gara, ripresa dopo un crash, esportazione e
  importazione delle gare, collegamento cifrato (HTTPS) e protezioni contro chi è sulla stessa rete.

## Installazione (Windows)

1. Scaricare `Feuerbach-Setup-<versione>.exe` dalle [Releases](https://github.com/mattelitta/feuerbach/releases)
   ed eseguirlo (Python è incluso). Se Windows mostra «Windows ha protetto il PC»: **Ulteriori informazioni** →
   **Esegui comunque**.
2. Aprire **Feuerbach** dall'icona sul desktop: la finestra avvia il server, mostra l'indirizzo per gli altri
   dispositivi e apre il pannello Admin.
3. Tenere aperta la finestra per tutta la gara.

Per aggiornare si esegue il nuovo installer sopra quello vecchio: le gare restano.
I dati sono in `Documenti\Gare di Mate`.

## Una gara in breve

1. **Admin**: crea la gara, inserisce squadre e problemi, imposta la password di admin (almeno 15 caratteri,
   per esempio tre o quattro parole) e, se servono, gli account delle squadre (pagina **Accessi**).
2. **Dispositivi**: si collegano all'indirizzo mostrato dall'Admin con un account; i display si assegnano in
   **Regia**.
3. **Avvio**: «Prepara l'avvio…» → «Avvia ora».
4. **Gara**: si inseriscono risposte e jolly; oscuramento, soglia e fine arrivano da soli.
5. **Fine**: l'Admin calcola la classifica finale, la Regia la rivela, si scaricano PDF ed Excel.

## Sviluppo

```bash
git clone https://github.com/mattelitta/feuerbach.git
cd feuerbach
pip install -r requirements.txt
python -m gdm.server             # avvio da sorgente (porte 8000 e 8443), oppure avvia.bat / avvia.sh
python tests/run.py              # suite rapida
python tests/run.py --completa   # suite completa, prima di una versione
```

Struttura del progetto, test, stile, logo e creazione dell'installer: [Per chi sviluppa](ISTRUZIONI.md#12-per-chi-sviluppa).
Le versioni in `requirements.txt` correggono problemi di sicurezza noti delle librerie: per l'installer usare
quelle, con Python 3.14.6 o successivo.

## Licenza

Copyright © 2026 mattelitta.

Feuerbach è software libero: si può usare, ridistribuire e modificare secondo i termini della
**GNU General Public License, versione 3 o (a scelta) una successiva** ([LICENSE](LICENSE)).
Chi distribuisce una versione modificata deve renderne disponibile il codice con la stessa licenza. Il programma è distribuito senza alcuna garanzia.

I componenti di altri autori inclusi nell'installer (librerie Python, Alpine.js, Tailwind CSS, il carattere
Inter) hanno le loro licenze, raccolte in [LICENZE-TERZE-PARTI.txt](LICENZE-TERZE-PARTI.txt).
