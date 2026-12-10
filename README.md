# Feuerbach

**Gare di matematica a squadre.** Fino alla versione 1.5 si chiamava *Gare di Mate*. Il nome e il logo vengono dalla circonferenza di Feuerbach (dei nove punti) di un triangolo.

Software di gestione per gare a squadre di matematica. Permette di amministrare gare, inserire soluzioni in tempo reale e mostrare classifiche e statistiche su display distribuiti in rete locale.

## Funzionalità

- **Admin** — creazione e gestione gare; squadre e problemi (nella pagina "Modifica parametri", per non toccarli per sbaglio durante la gara); bonus o penalizzazioni in punti; controllo stato (avvia / pausa / riprendi / termina) e avanzamento manuale del tempo di gara; archivio delle gare concluse; viste dei display (classifica, valori problemi, stato gara, matrice) da aprire in un tab a sé, sempre interne (ignorano l'oscuramento e mostrano i jolly) anche per le gare archiviate; accessibile solo dal dispositivo host
- **Backup, esportazione e importazione** — pagina "Backup" dell'Admin. Backup automatici di ogni gara: uno a ogni minuto di gara (restano gli ultimi 5 e uno per ogni quarto d'ora, cancellati quando la gara viene archiviata) e uno definitivo alla fine, sovrascritto a ogni calcolo della classifica finale e all'archiviazione; una copia di ogni gara prima di eliminarla. Esportazione di una gara o di tutte in un file e importazione su un altro computer: se una gara è già presente (riconosciuta da un codice univoco, non dall'id) si sceglie se sostituirla, tenerle entrambe o saltarla. Ripristinare un backup è importarlo; una gara che era in corso torna in pausa al minuto del backup
- **Importazione di squadre e problemi** — in "Modifica parametri", sezione "Importa da un foglio di calcolo": si incollano le righe copiate da Excel o LibreOffice (o separate da «;» o «,»), si controlla l'anteprima riga per riga (nuove, aggiornate, da correggere) e si conferma; con un errore non viene salvato nulla
- **Logo della gara** — in "Modifica parametri" si può caricare il logo dell'ente organizzatore (PNG, JPEG, WebP o SVG): compare sui display al posto di quello di Feuerbach (sul tema scuro su un riquadro bianco) e in alto a destra nel PDF dei risultati; le pagine di lavoro non lo usano. Viaggia con la gara in copie, esportazioni e backup
- **Dati in Excel e CSV** — dalla pagina della gara, in qualunque momento: un file Excel con un foglio per tabella (gara e parametri, classifica, punti per problema, problemi, consegne, jolly, bonus e penalità), oppure una tabella alla volta in CSV (separatore «;», per Excel in italiano). Per statistiche o per pubblicare i risultati
- **PDF dei risultati** — a gara terminata e classifica calcolata, l'Admin scarica un PDF con la classifica finale e i valori dei problemi come grafici a barre e lo stato della gara
- **Consegne con il tempo** — dallo storico consegne l'Admin può aggiungere una consegna dimenticata indicandone il tempo di gara (non oltre quello attuale); i punteggi si ricalcolano come se fosse stata inserita in quel momento; nello storico dell'Admin (e solo lì) queste consegne sono segnate "aggiunta da Admin"
- **Modalità scura** per le pagine di lavoro (admin, inserimento, regia): tasto in alto a destra, vale solo per il browser su cui si attiva e non tocca i display
- **Ripresa dopo un crash** — se il programma si chiude con una gara in corso, alla riapertura la gara riprende dal minuto raggiunto e un avviso propone di far avanzare il tempo della durata dell'interruzione (modificabile o ignorabile)
- **Inserimento** — registrazione jolly e soluzioni durante e dopo la gara (la pagina si può aprire già prima della partenza: l'invio si attiva da solo quando la gara inizia); stato della gara, tempo alla fine e scadenze (domande sul testo, scelta jolly) sempre visibili in ordine di tempo, in giallo negli ultimi 2 minuti (jolly e domande anche in rosso nel minuto dopo la scadenza); squadre senza jolly evidenziate in giallo negli ultimi 2 minuti e in rosso dopo la scadenza, con un tasto per assegnare loro il jolly sul problema 01; errori di inserimento segnalati nella pagina; storico consegne (più recenti in alto) modificabile e filtrabile per squadra, problema e dispositivo che le ha inserite, con gli avanzamenti del tempo al loro posto; ottimizzato per uso rapido da tablet (il cursore passa da solo al campo successivo: es. `04` `03` Invio)
- **Regia** — controllo dei display in sala (dispositivi collegati a ogni display con i loro indirizzi, aggiornati da soli; scelta della vista, oppure più viste che si alternano ogni tot secondi; scala del testo; schermi interni che ignorano l'oscuramento; ogni display si apre e si chiude per vederli tutti insieme in poco spazio, e si può rinominare), rivelazione progressiva della classifica finale; messaggio per i display (vista "Messaggio": testo in grande, con "Salva e mostra sui display pubblici", che lascia gli schermi interni sulla loro vista)
- **Pagine sempre aggiornate** — le pagine di Admin e Regia e l'elenco delle gare dell'Inserimento si ricaricano da sole quando cambia lo stato della gara (avvio, pausa, oscuramento automatico, fine allo scadere del tempo, classifica finale calcolata, modifiche fatte da un'altra finestra); mai mentre si sta scrivendo in un campo o è aperta una finestra di conferma
- **Display** — viste in tempo reale aggiornate via polling: classifica, elenco squadre, valori problemi, stato gara, classifica finale

## Requisiti

Solo per l'installazione da sorgente (l'installer Windows include già tutto):

- Python 3.11+ (con Python 3.14 serve SQLAlchemy 2.1, già indicato in `requirements.txt`)
- Dipendenze in `requirements.txt`: `fastapi`, `uvicorn[standard]`, `sqlalchemy`, `jinja2`, `python-multipart`, `itsdangerous`, `fpdf2` (esportazione PDF), `cryptography` (certificato HTTPS)

## Installazione su Windows (consigliata)

1. Scaricare ed eseguire `Feuerbach-Setup-<versione>.exe` e seguire la procedura guidata.
   Python non serve: è già incluso.
2. Aprire **Feuerbach** dall'icona sul desktop. Si apre una finestra che avvia il server,
   mostra l'indirizzo per gli altri dispositivi e apre il pannello Admin nel browser.
3. Tenere aperta la finestra per tutta la gara: chiudendola il server si ferma.

L'installer configura da solo il firewall di Windows (solo per Feuerbach, porte 8000 e 8443,
dispositivi della rete locale). I dati sono salvati in `Documenti\Gare di Mate` (la cartella ha tenuto il nome di prima) e restano
anche disinstallando il programma.

Al primo avvio Windows può mostrare "Windows ha protetto il PC" (l'eseguibile non è firmato
digitalmente): cliccare **Ulteriori informazioni** → **Esegui comunque**.

L'app funziona completamente offline: non serve una connessione a internet.

**Aggiornare**: scaricare il nuovo installer dalla pagina
[Releases](https://github.com/mattelitta/gare-di-mate/releases) ed eseguirlo. Riconosce la versione
già installata e la aggiorna (anche quelle che si chiamavano ancora Gare di Mate: toglie il vecchio eseguibile, i vecchi collegamenti e la vecchia regola del firewall); se Feuerbach è aperto propone di chiuderlo. Le gare salvate restano.
La versione installata è scritta in basso nella finestra di Feuerbach.
Se la nuova versione cambia la struttura del database, le gare salvate vengono adattate in automatico
già durante l'installazione; prima viene salvata una copia di sicurezza (`gare-backup-….db`) nella
cartella `Documenti\Gare di Mate\backup\aggiornamenti`.

**Backup**: in `Documenti\Gare di Mate\backup`. `aggiornamenti` contiene le copie dell'intero database
fatte prima degli aggiornamenti; `gare` il backup definitivo di ogni gara terminata, con le sottocartelle
`durante la gara` (backup a ogni minuto, cancellati all'archiviazione) ed `eliminate` (copie delle gare
eliminate o sostituite). Si scaricano e si ripristinano dalla pagina **Backup** dell'Admin.

**Disinstallare**: menu Start → cartella *Feuerbach* → *Disinstalla Feuerbach*
(oppure Impostazioni → App). Le gare salvate in `Documenti\Gare di Mate` non vengono eliminate.

### Stile delle pagine

Lo stile è Tailwind 3.4.17 compilato in `gdm/static/css/tailwind.css` (solo le classi usate, circa 25 KB):
il programma non lo calcola nel browser. Dopo aver usato in un template una classe di Tailwind che prima non
c'era, va ricompilato (serve Node.js solo sul computer di sviluppo; la prima volta scarica Tailwind):

```bash
packaging\stile\compila_stile.bat
```

Il test "Stile compilato" della suite rapida segnala se ci si è dimenticati di farlo.

### Creare l'installer

Serve un PC Windows con Python, PyInstaller (`py -m pip install pyinstaller`)
e Inno Setup 6 (`winget install JRSoftware.InnoSetup`). Poi:

1. eseguire la suite completa: `python tests/run.py --completa`;
2. aggiornare il numero di versione nel file `VERSION` (es. `1.1.0`);
3. eseguire `build_installer.bat`;
4. pubblicare `dist\Feuerbach-Setup-<versione>.exe` come nuova release su GitHub.

## Installazione da sorgente (sviluppo, Linux, macOS)

```bash
git clone https://github.com/mattelitta/gare-di-mate.git
cd gare-di-mate
pip install -r requirements.txt
```

## Avvio

**Windows** — doppio clic su `avvia.bat`, oppure da terminale:
```bat
avvia.bat
```

**Linux / macOS**:
```bash
./avvia.sh
```

**Manuale** (qualsiasi sistema):
```bash
python -m gdm.server        # dalla cartella del progetto; porte predefinite: 8000 (HTTP) e 8443 (HTTPS)
```

Gli script rilevano automaticamente un eventuale ambiente virtuale nella cartella `venv/`.
Avviato da sorgente, Feuerbach tiene database, backup e certificato nella cartella `dati/`
del progetto (esclusa da git); installato, in `Documenti\Gare di Mate`.

Il server sarà accessibile su:

| Client | URL | Accesso |
|---|---|---|
| Admin | `http://localhost:8000/admin/` | Solo dal computer server |
| Regia | `http://localhost:8000/regia/` | Solo dal computer server |
| Inserimento | `https://<ip-host>:8443/inserimento/` | Computer server + rete locale con un account |
| Display | `https://<ip-host>:8443/display/` | Computer server + rete locale con un account |

La porta 8000 serve il computer server (indirizzo `localhost`, il traffico non esce dal computer).
Un altro dispositivo che la usa viene solo rimandato all'indirizzo HTTPS.

### Accesso dagli altri dispositivi

La home Admin (e la finestra di avvio) mostra l'indirizzo a cui collegarsi. Ogni dispositivo diverso
dal computer server fa l'accesso una volta con **nome utente e password** di un account; Admin e
Regia restano sul computer server. Gli account:

- **admin** (nome utente `admin`, password impostata nella home Admin, almeno 8 caratteri): uno solo,
  apre inserimento e display di tutte le gare, inserisce in qualunque momento (anche dopo la fine) e
  corregge le consegne. Aggiornando dalla versione 1.4, la vecchia password di accesso diventa la sua.
- **Display pubblico**: ogni gara ha un display «Pubblico» e un account che apre solo quello (per il
  PC del proiettore in sala). Il display pubblico non si può eliminare né rendere interno.
- **Squadre**: account di una gara per una o più squadre (si creano nella pagina **Accessi** della
  gara, anche uno per ogni squadra con un clic). Vedono il display pubblico e inseriscono risposte e
  jolly solo per le loro squadre e solo nei tempi della gara: a gara in corso (non in pausa), le
  risposte fino alla fine e i jolly fino alla loro scadenza. Non correggono nulla; lo storico delle
  consegne delle loro squadre lo vedono solo se è permesso nei parametri della gara.
  Non sanno se una risposta è giusta: né la conferma dell'invio né lo storico lo dicono.
  Il jolly lo scelgono una volta sola e non su un problema a cui hanno già risposto; in caso di errore
  lo corregge lo staff (dal computer server o con l'account admin).
  Il jolly vale per tutto il problema, anche per le risposte già consegnate: per questo una squadra
  non può sceglierlo su un problema a cui ha già risposto, né spostarlo da un problema così (dal
  display vedrebbe se i suoi punti sono saliti). Se serve una correzione la fa lo staff.

Le password degli account di gara sono leggibili (pagina **Accessi**, tasto «Mostra»: serve se una
squadra la perde) e si possono stampare su schede da ritagliare; «Nuova password» ne crea una nuova e
scollega i dispositivi di quell'account. Gli account di una gara funzionano solo finché la gara non
viene archiviata. Sono nei backup della gara, non nei file esportati con «Esporta».

- **Collegamento cifrato (HTTPS).** Al primo avvio Feuerbach crea un certificato per gli
  indirizzi di questo computer (cartella `certificato` nei dati; la chiave privata non lascia mai il
  computer). Non essendo rilasciato da un ente pubblico, alla prima apertura il browser mostra un
  avviso di sicurezza: è normale, si accetta una volta per dispositivo (e di nuovo se cambia
  l'indirizzo del computer). Per controllare di essere collegati proprio al computer server,
  l'impronta SHA-256 del certificato, nei dettagli del certificato nel browser, deve coincidere con
  quella mostrata nella home Admin e nella finestra di avvio.
- **Un accesso per dispositivo.** Ogni accesso crea una sessione propria (valida finché il dispositivo
  la usa, scade dopo 30 giorni di inattività). In *Dispositivi collegati* (home Admin) si vedono
  indirizzo, browser, account e ultima attività di ciascuno e si può scollegare un singolo dispositivo
  o tutti. Cambiando la password di un account vengono scollegati i suoi dispositivi.
- **Password di admin cancellata dopo 24 ore di inattività.** Se per 24 ore nessun dispositivo usa
  l'accesso (nessuna pagina aperta, nessun nuovo accesso), la password dell'account admin viene
  cancellata e tutti i dispositivi scollegati, anche se il programma è rimasto spento. La home Admin
  mostra quando succederà; per la gara successiva se ne imposta una nuova. Gli account delle gare
  non cambiano (smettono di funzionare quando la loro gara viene archiviata).
- **Tentativi limitati.** Dopo 5 accessi errati un indirizzo è bloccato per un minuto (poi per
  tempi crescenti); con molti errori da più indirizzi, per un minuto ogni indirizzo che ha sbagliato
  è bloccato al primo errore. I dispositivi da cui si è già entrati e quelli che non hanno sbagliato
  entrano comunque: chi sbaglia apposta non può impedire agli altri di entrare. Durante
  un blocco è rifiutata anche la password giusta. I blocchi e gli eventi recenti compaiono in
  *Dispositivi collegati*, con il tasto per togliere i blocchi.

### Sicurezza della rete

Feuerbach protegge la gara anche da chi è collegato alla stessa rete e conosce il programma:

- il traffico tra il server e gli altri dispositivi è cifrato (HTTPS): non si possono leggere
  password, risposte corrette, consegne o classifiche intercettando i pacchetti;
- senza la password non si apre nulla, e un dispositivo scollegato dall'Admin non rientra;
- Admin e Regia rispondono solo al computer server;
- ciò che i display non mostrano non viene nemmeno inviato: con l'oscuramento nessun punteggio, e
  della classifica finale solo le posizioni già svelate. Il display pubblico (l'unico che aprono gli
  account di gara) riceve solo i dati della vista che sta mostrando: per esempio con la classifica i
  punti totali, ma non il risultato di ogni squadra su ogni problema, e i valori dei problemi solo
  nelle viste che li mostrano. I telefoni delle squadre che guardano il display pubblico non compaiono
  in Regia come dispositivi collegati al display (e non ne cambiano l'ultimo contatto);
- moduli inviati da altri siti, pagine incorporate in altri siti e nomi di server falsi sono rifiutati;
- gli altri dispositivi possono inviare solo richieste piccole (le risposte, l'accesso): una richiesta
  enorme viene rifiutata prima di essere letta, così nessuno può esaurire la memoria del server;
- ogni dispositivo in rete può fare al massimo una ventina di richieste al secondo (una pagina aperta ne
  fa una ogni 1-2 secondi): chi ne manda una raffica, anche con un account valido, viene respinto
  subito, senza rallentare il server per gli altri;
- nomi di squadre, città e problemi sono mostrati sempre come testo, anche se contengono codice
  (per esempio arrivando da un elenco incollato o da un file importato);
- un file da importare può arrivare da chiunque: vengono rifiutati i file che contengono codice che
  il database eseguirebbe (viste, trigger, colonne calcolate), e dal file si importano solo account
  del display pubblico e delle squadre (mai un account con accesso completo) e solo loghi in formato
  immagine;
- i file CSV non contengono formule: un testo che comincia con `=`, `+`, `-`, `@`, una tabulazione o
  un a capo prende un apostrofo davanti;
- un logo con troppi pixel (oltre 25 milioni, per esempio un PNG piccolo che dichiara 13000×13000 pixel)
  viene rifiutato prima di essere aperto; le foto JPEG grandi vanno bene (vengono lette già ridotte);
- l'indirizzo di un dispositivo è sempre quello della connessione: intestazioni come `X-Forwarded-For`
  sono ignorate, qualunque sia la configurazione del computer.

Limiti da conoscere:

- chi è sulla stessa rete può sempre **disturbarla** (per esempio disturbando il Wi-Fi o
  sovraccaricando il server): nessun programma lo impedisce. Il computer server continua comunque
  a funzionare, e da lì si possono inserire le consegne;
- l'avviso del certificato si accetta "sulla fiducia": chi controlla attivamente la rete potrebbe
  presentare un proprio certificato al suo posto. Il confronto dell'impronta (vedi sopra) svela il
  trucco; accettare l'avviso solo al primo collegamento, e insospettirsi se ricompare senza che sia
  cambiato l'indirizzo del computer.

Consigli per il giorno della gara: un router dedicato con una password Wi-Fi nota solo allo staff
(WPA2 o WPA3), il computer server collegato via cavo, e se il router lo permette l'isolamento dei
client Wi-Fi (i tablet raggiungono il server ma non si vedono tra loro). Una password di accesso
lunga, diversa da quella del Wi-Fi, comunicata solo a chi inserisce.

## Flusso di una gara

1. L'**Admin** crea la gara con i parametri, poi aggiunge squadre e problemi in "Modifica parametri"
2. L'**Admin** preme "Prepara l'avvio…", controlla il riepilogo (squadre, problemi, durata, ora attuale) e preme "Avvia ora" nel momento esatto — il timer parte
3. La **Regia** assegna le viste ai display e regola la scala del testo; gli **inseritori** possono
   già aprire la pagina di inserimento (anche prima della partenza)
4. L'**Inserimento** registra jolly (entro il tempo jolly) e soluzioni
5. I **Display** mostrano classifica, valori e stato in tempo reale
6. Al minuto di oscuramento la classifica (con elenco squadre e stato gara) viene nascosta al pubblico;
   (non sugli schermi segnati come interni dalla Regia);
   l'Admin può anche oscurarla o mostrarla a mano in qualsiasi momento, e vede il tempo mancante
   alle scadenze (domande sul testo, chiusura jolly, congelamento valori, oscuramento, fine gara), in ordine di tempo
7. Al minuto soglia i valori dei problemi si congelano
8. Allo scadere del tempo la gara termina da sola (l'**Admin** può anche terminarla prima);
   l'**Inserimento** può continuare per consegne in ritardo, registrate alla fine della gara
9. L'**Admin** calcola la classifica finale (si può ricalcolare quante volte serve, per esempio dopo
   consegne in ritardo)
10. La **Regia** rivela la classifica dal basso verso l'alto: le ultime posizioni tutte insieme al primo clic, le prime (quante lo dice il parametro) una alla volta
11. 24 ore dopo la fine la gara si **archivia** da sola (l'Admin può archiviarla prima o de-archiviarla):
    è in sola lettura (niente inserimenti né modifiche a parametri, squadre, problemi, bonus e classifica
    finale), non compare negli elenchi di inseritori, display e regia e nella home Admin
    passa nella pagina **Archivio**, linkata in fondo

## Parametri di una gara

| Parametro | Descrizione |
|---|---|
| `valore_iniziale` | Valore di partenza di ogni problema |
| `punteggio_iniziale` | Punteggio di partenza delle squadre (facoltativo: se vuoto, 10 × numero di problemi) |
| `n` | Squadre non-ospiti che devono risolvere per bloccare il `+1/min` |
| `k` | Max errori per squadra non-ospite che contribuiscono al valore |
| `bonus_prima_consegna` | Lista di bonus per le prime squadre a risolvere ogni problema |
| `bonus_full` | Lista di bonus per le prime squadre a completare tutti i problemi |
| `durata_minuti` | Durata della gara |
| `tempo_jolly` | Minuti disponibili per scegliere il jolly (default 30) |
| `tempo domande sul testo` | Minuti dalla partenza entro cui si possono fare domande sul testo (default 30, si può lasciare vuoto). Non cambia nulla nella gara; il tempo rimanente si vede nella pagina Admin e in quella degli inseritori |
| `jolly nei display` | Visibili appena inseriti (default) o tutti insieme alla chiusura dei jolly; nel secondo caso fino ad allora i display contano i punti senza raddoppio |
| `minuto_soglia` | Dopo questo minuto i valori si congelano (`≤ durata`) |
| `minuto_oscuramento` | Dopo questo minuto la classifica è nascosta al pubblico (`≤ durata`) |
| `gara a qualificazione` | Interruttore: se attivo si indica quante squadre si qualificano (linea separatrice in classifica); se spento nessuna linea |
| `posizioni_finale` | Prime posizioni della classifica finale rivelate una alla volta; le altre compaiono insieme al primo clic. 0 = tutta la classifica insieme |
| `tema_display` | Chiaro (default, adatto alla proiezione) o scuro |

## Display — viste disponibili

| Vista | Contenuto |
|---|---|
| `test` | Schermo di prova: nome del display, indirizzo di questo schermo e del server, tipo (interno o pubblico) e accesso con cui è collegato |
| `ranking` | Classifica con barre, linea qualificate, oscurabile |
| `team_list` | Elenco squadre per numero |
| `problem_values` | Valori correnti dei problemi con barre |
| `competition_status` | Griglia squadre × problemi con contributi e jolly; squadre in ordine di classifica con numero, nome e punteggio sulla destra (linea rossa sotto l'ultima qualificata) |
| `matrix` | "Matrice": la stessa griglia con soli numeri di squadra e problema; casella verde se risolto, rossa con il numero di errori se solo sbagliato, bordo giallo spesso sul jolly (visibile come nello stato gara) |
| `final_ranking` | Rivelazione progressiva gestita dalla Regia |
| `message` | Messaggio scritto dalla Regia (es. "Pausa", "Premiazione alle 16"), in grande al centro; senza messaggio il nome della gara |

La **scala del testo** di ogni display (1–7) è regolabile dalla Regia in tempo reale: scala 1 per 30+ squadre, scala 5 per 5–10 squadre, scale 6 e 7 per gare con pochissime squadre.
Il **tema** (chiaro, predefinito e adatto alla proiezione, oppure scuro) si sceglie nei parametri della gara.
Spuntando **Alterna più viste** la Regia sceglie per uno schermo più viste e ogni quanti secondi cambiarle
(da 3 a 3600): gli schermi con le stesse impostazioni cambiano insieme, anche a Regia chiusa.
Togliendo la spunta lo schermo torna subito alla vista singola.
Un display può essere segnato dalla Regia come **interno** (es. lo schermo nella sala dello staff):
ignora l'oscuramento e mostra sempre classifica, punteggi e jolly (anche quando i jolly sono nascosti
fino alla chiusura), con un avviso arancione nell'intestazione mentre l'oscuramento è attivo. Da non usare per schermi visibili al pubblico.

## Struttura del progetto

```
gare-di-mate/
├── gdm/                 # Il programma (pacchetto Python)
│   ├── main.py          # Applicazione FastAPI, controlli di sicurezza e di accesso, ciclo al secondo
│   ├── server.py        # Avvio dei due server (HTTP per il computer server, HTTPS per la rete)
│   ├── tls.py           # Certificato HTTPS autofirmato per gli indirizzi del computer
│   ├── auth.py          # Password, sessioni per dispositivo e permessi, limite ai tentativi
│   ├── firma.py         # Firma dello stato di una pagina, per l'aggiornamento automatico
│   ├── paths.py         # Percorsi di template, file statici e dati
│   ├── database.py      # Setup SQLite / SQLAlchemy, eager loading
│   ├── migrations.py    # Aggiornamento automatico della struttura del database (con backup)
│   ├── models.py        # Modelli dati (Competition, Team, Problem, ...)
│   ├── engine.py        # Motore di calcolo punteggi (nessun punteggio salvato)
│   ├── tempo.py         # Tempo di gara: fine allo scadere, ripresa dopo un crash, avanzamenti
│   ├── cache.py         # Cache in memoria con invalidazione esplicita
│   ├── formato.py       # Tempi, date e stati in italiano per le pagine; numeri scritti con le sole cifre 0-9
│   ├── esporta_pdf.py   # PDF dei risultati
│   ├── routers/         # admin, inserimento, regia, display
│   ├── templates/       # pagine (base.html, admin/, inserimento/, regia/, display/)
│   └── static/          # Stile compilato (Tailwind), Alpine.js e carattere Inter in locale (funzionamento offline), stile, modalità scura, favicon
├── launcher.py          # Finestra di avvio (eseguibile Windows); log in gare-di-mate.log con rotazione (10 MB × 5)
├── tests/               # Test automatici (run.py: suite rapida e completa) e i loro script:
│                        #   setup_test.py (gara di prova), test_data.py, test_live.py, test_layout.py
├── packaging/           # Configurazione PyInstaller e Inno Setup, logo e icona (make_icon.py); stile/ per compilare lo stile delle pagine
├── dati/                # (da sorgente, esclusa da git) database, backup, certificato
├── VERSION              # Numero di versione usato dall'installer
├── build_installer.bat  # Crea l'installer Windows
├── avvia.bat, avvia.sh  # Avvio da sorgente (Windows, Linux/macOS)
├── requirements.txt
└── requirements-dev.txt # Playwright, solo per il controllo dell'impaginazione nei test
```

## Test

I test girano su una copia temporanea del progetto con una porta libera: la cartella `dati/`
(con il `gare.db` vero) non viene copiata né toccata e non serve avere il server acceso.

```bash
# Suite rapida (meno di un minuto): da usare durante lo sviluppo
python tests/run.py

# Suite completa (qualche minuto): prima di compilare una versione definitiva.
# Aggiunge i test di sicurezza in rete, gli attacchi simulati, la scadenza dopo 24 ore di inattività,
# crash veri con riavvio, la modalità --migra dell'installer, una gara di 2 minuti, i backup
# e il controllo dell'impaginazione in un browser.
python tests/run.py --completa

# Dettaglio di ogni controllo
python tests/run.py -v

# Solo i gruppi il cui nome contiene un testo (anche tra quelli lenti), es. i crash
python tests/run.py -k crash
```

Per simulare un dispositivo in rete serve un secondo indirizzo IPv4 del computer (per esempio
una VPN come ZeroTier); se manca, quei controlli vengono segnalati come saltati.

Il controllo dell'impaginazione (`tests/test_layout.py`, circa 2 minuti) apre tutte le pagine, le viste
dei display e le finestre di dialogo in un browser a 375, 768 e 1280 px di larghezza e segnala testi
sovrapposti, testi che escono dal loro riquadro e pagine che scorrono di lato. Usa Playwright con
Chromium, da installare una volta sola (servono solo per i test, non all'installer):

```bash
python -m pip install -r requirements-dev.txt
python -m playwright install chromium
```

Se mancano, il gruppo viene segnalato come saltato.

## Script di utilità

```bash
# Crea una gara di prova (3 squadre + 1 ospite, 4 problemi, 10 minuti) nel database di dati/
python tests/setup_test.py
```
