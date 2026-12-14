# Feuerbach — Istruzioni

Guida completa al programma, nell'ordine in cui serve: installazione, preparazione della gara, collegamento
dei dispositivi, svolgimento, fine gara. Il [README](README.md) ne è il riassunto.

## Indice

1. [Come è fatto](#1-come-è-fatto)
2. [Installazione e aggiornamento](#2-installazione-e-aggiornamento)
3. [Preparare una gara](#3-preparare-una-gara)
4. [Collegare i dispositivi](#4-collegare-i-dispositivi)
5. [Durante la gara](#5-durante-la-gara)
6. [Dopo la gara](#6-dopo-la-gara)
7. [Display](#7-display)
8. [Regole di punteggio](#8-regole-di-punteggio)
9. [Backup, esportazione e importazione](#9-backup-esportazione-e-importazione)
10. [Sicurezza](#10-sicurezza)
11. [Problemi frequenti](#11-problemi-frequenti)
12. [Per chi sviluppa](#12-per-chi-sviluppa)
13. [Licenza](#13-licenza)

---

## 1. Come è fatto

Feuerbach gira su un **computer server** (quello dello staff) e serve delle pagine web agli altri dispositivi
della stessa rete locale. Non serve internet.

| Parte | A cosa serve | Da dove si apre | Indirizzo |
|---|---|---|---|
| **Admin** | Crea e gestisce le gare: parametri, squadre, problemi, avvio, pausa, fine, classifica finale, backup | Solo dal computer server | `http://localhost:8000/admin/` |
| **Regia** | Decide cosa mostra ogni display, scrive messaggi, rivela la classifica finale | Solo dal computer server | `http://localhost:8000/regia/` |
| **Inserimento** | Registra risposte e jolly delle squadre (pensato per tablet e telefoni) | Computer server, oppure in rete con un account | `https://<ip-del-server>:8443/inserimento/` |
| **Display** | Mostra classifica, valori dei problemi, stato della gara su schermi e proiettori | Computer server, oppure in rete con un account | `https://<ip-del-server>:8443/display/` |

- La porta 8000 serve solo il computer server (il traffico non esce dal computer). Un altro dispositivo che
  la usa viene rimandato all'indirizzo HTTPS sulla porta 8443.
- Anche scrivendo l'indirizzo senza `https://` (es. `192.168.1.10:8443`) si arriva alla pagina giusta: il
  browser prova in chiaro e la porta 8443 lo rimanda subito alla versione cifrata.
- L'indirizzo da usare sugli altri dispositivi è scritto nella home Admin e nella finestra di avvio.
- Le pagine di Admin e Regia e l'elenco delle gare dell'Inserimento si aggiornano da sole quando cambia lo
  stato della gara (avvio, pausa, oscuramento, fine, classifica finale, modifiche da un'altra finestra), mai
  mentre si sta scrivendo in un campo o è aperta una finestra di conferma.
- Le pagine di lavoro (Admin, Inserimento, Regia) hanno una **modalità scura** (tasto in alto a destra): vale
  solo per il browser in cui la si attiva e non tocca i display.

---

## 2. Installazione e aggiornamento

### Installare (Windows)

1. Scaricare `Feuerbach-Setup-<versione>.exe` dalla pagina
   [Releases](https://github.com/mattelitta/feuerbach/releases) ed eseguirlo. Python non serve: è incluso.
2. Al primo avvio Windows può mostrare «Windows ha protetto il PC» (l'eseguibile non è firmato digitalmente):
   **Ulteriori informazioni** → **Esegui comunque**.
3. Aprire **Feuerbach** dall'icona sul desktop. Si apre una finestra che avvia il server, mostra l'indirizzo
   per gli altri dispositivi e apre il pannello Admin nel browser.
4. **Tenere aperta la finestra per tutta la gara**: chiudendola il server si ferma.

L'installer configura da solo il firewall di Windows: solo per Feuerbach, porte 8000 e 8443, solo
dispositivi della rete locale.

### Dove sono i dati

Tutto (gare, backup, certificato HTTPS, file di log) è in `Documenti\Gare di Mate`.
Disinstallando il programma i dati restano.

### Aggiornare

Scaricare il nuovo installer ed eseguirlo sopra la versione installata:

- riconosce la versione installata (scritta in basso nella finestra di avvio) e la aggiorna;
- se il programma è aperto propone di chiuderlo;
- se la nuova versione cambia la struttura del database, adatta le gare già durante l'installazione, dopo
  averne salvato una copia (`gare-backup-….db` in `Documenti\Gare di Mate\backup\aggiornamenti`).

Dopo l'aggiornamento conviene ricaricare una volta le pagine già aperte su tablet e display.

### Disinstallare

Menu Start → cartella *Feuerbach* → *Disinstalla Feuerbach* (oppure Impostazioni → App). Le gare in
`Documenti\Gare di Mate` non vengono eliminate.

### Linux, macOS o da sorgente

Vedi [Per chi sviluppa](#12-per-chi-sviluppa).

---

## 3. Preparare una gara

### 3.1 Creare la gara

Nella home Admin: **Nuova gara**, con nome, data e parametri. I parametri si possono cambiare in seguito da
**Modifica parametri**.

| Parametro | Significato |
|---|---|
| Valore iniziale | Valore di partenza di ogni problema |
| Punteggio iniziale | Punteggio di partenza delle squadre (se vuoto: 10 × numero di problemi) |
| `n` | Quante squadre (non ospiti) devono risolvere un problema perché il suo valore smetta di crescere di 1 al minuto |
| `k` | Quanti errori al massimo per squadra (non ospite) fanno crescere il valore del problema |
| Bonus prima consegna | Bonus per le prime squadre che risolvono ogni problema (es. `20, 15, 10, 5`) |
| Bonus full | Bonus per le prime squadre che risolvono tutti i problemi (es. `50, 30, 20`) |
| Durata | Durata della gara in minuti |
| Tempo jolly | Minuti dalla partenza entro cui scegliere il jolly (predefinito 30) |
| Domande sul testo | Minuti dalla partenza entro cui si possono fare domande sul testo (predefinito 30, si può lasciare vuoto). Solo informativo: la scadenza compare nelle pagine di Admin e Inserimento |
| Jolly nei display | Visibili appena inseriti (predefinito), oppure tutti insieme alla chiusura dei jolly: fino ad allora i display contano i punti senza raddoppio |
| Minuto soglia | Da questo minuto i valori dei problemi si congelano (non oltre la durata) |
| Minuto oscuramento | Da questo minuto la classifica è nascosta al pubblico (non oltre la durata) |
| Gara a qualificazione | Se attivo, si indica quante squadre si qualificano: in classifica compare una linea sotto l'ultima |
| Posizioni da rivelare una alla volta | Prime posizioni della classifica finale che la Regia scopre una alla volta; le altre compaiono tutte insieme al primo clic. 0 = tutta la classifica insieme |
| Storico per le squadre | Se attivo, gli account delle squadre vedono lo storico delle proprie consegne |
| Display pubblico abilitato | Se attivo, l'account del display pubblico e le squadre aprono il display pubblico e scelgono da sé una delle schermate permesse in Regia. Spento (predefinito per le gare nuove): l'account del display pubblico non entra e le squadre vedono solo l'inserimento |
| Tema dei display | Chiaro (predefinito, adatto alla proiezione) o scuro |

### 3.2 Squadre e problemi

Si inseriscono in **Modifica parametri** (non nella pagina della gara, per non toccarli per sbaglio durante la
gara). Una squadra può essere **ospite**: gareggia ma sta in fondo alla classifica e non influenza le altre
(vedi [Ospiti](#ospiti)).

Per inserirle una alla volta: il numero è già compilato con il successivo libero; si scrive il nome (e la città
o la risposta) e si preme **Invio**. Dopo ogni aggiunta il cursore torna sul nome della voce successiva, così si
può continuare a scrivere senza usare il mouse.

Per inserirne molte insieme c'è la sezione **Importa da un foglio di calcolo**: si incollano le righe copiate
da Excel o LibreOffice (o separate da «;» o «,»), si controlla l'anteprima riga per riga (nuove, aggiornate,
da correggere) e si conferma. Se c'è un errore non viene salvato nulla.

### 3.3 Logo dell'ente organizzatore

In **Modifica parametri** si può caricare un logo (PNG, JPEG, WebP o SVG). Compare sui display al posto di
quello di Feuerbach (sul tema scuro dentro un riquadro bianco) e in alto a destra nel PDF dei risultati; le
pagine di lavoro non lo usano. Viaggia con la gara in copie, esportazioni e backup.

### 3.4 Account e display

- **Password di admin**: si imposta nella home Admin. Serve ai dispositivi dello staff e apre tutto: almeno 8
  caratteri (meglio se più lunga, per esempio due o tre parole separate da spazi: «gatto lampada 7»), non troppo
  ripetitiva (almeno 6 caratteri diversi) e senza «feuerbach», «admin», «password», «qwerty» o «12345». Le password
  già impostate con una versione precedente continuano a valere finché non si cambiano.
- **Account delle squadre**: nella pagina **Accessi** della gara, anche uno per ogni squadra con un clic; si
  possono stampare le credenziali su schede da ritagliare. Vedi [Account](#42-account).
- **Display**: ogni gara ha già un display **Pubblico** (da abilitare nei parametri, vedi
  [Display pubblico](#display-pubblico)); gli schermi in sala, proiettore compreso, si aggiungono in **Regia**.
  Vedi [Display](#7-display).

---

## 4. Collegare i dispositivi

### 4.1 Primo collegamento

1. Sul dispositivo aprire il browser all'indirizzo mostrato nella home Admin (es. `https://192.168.1.10:8443`).
2. Il browser mostra un **avviso di sicurezza** sul certificato: è normale, perché il certificato lo crea
   Feuerbach e non un ente pubblico. Si accetta una volta per dispositivo (e di nuovo se cambia l'indirizzo
   del computer server).
3. Accedere con **nome utente e password** di un account (il tasto «Mostra» nel campo della password fa
   leggere quello che si è scritto).

Per essere sicuri di essere collegati proprio al computer server: l'impronta SHA-256 del certificato (nei
dettagli del certificato nel browser) deve coincidere con quella mostrata nella home Admin e nella finestra
di avvio.

### 4.2 Account

| Account | Chi lo usa | Cosa può fare |
|---|---|---|
| **admin** (nome utente `admin`) | Staff | Inserimento e display di tutte le gare, in qualunque momento (anche dopo la fine), correzioni comprese |
| **Display pubblico** (uno per gara) | Chi deve solo guardare (pubblico, accompagnatori) | Solo il display «Pubblico» di quella gara, se abilitato, scegliendo da sé la schermata |
| **Squadre** (creati in **Accessi**) | Le squadre, una o più per account | Il display pubblico (se abilitato), e risposte e jolly solo per le proprie squadre e solo nei tempi della gara |

Gli account delle squadre:

- inseriscono solo a gara in corso (non in pausa): le risposte fino alla fine, i jolly fino alla scadenza;
- **non sanno se una risposta è giusta**: né la conferma dell'invio né lo storico lo dicono;
- scelgono il jolly **una volta sola** e non su un problema a cui hanno già risposto (il jolly vale anche per
  le risposte già date, e dal display vedrebbero se i loro punti sono saliti); in caso di errore lo corregge
  lo staff;
- non correggono nulla; lo storico delle loro consegne lo vedono solo se è permesso nei parametri.

Le password degli account di gara sono leggibili nella pagina **Accessi** (tasto «Mostra», se una squadra la
perde); «Nuova password» ne crea una nuova e scollega i dispositivi di quell'account. Gli account di una gara
smettono di funzionare quando la gara viene archiviata. Sono nei backup della gara, non nei file esportati.

### 4.3 Dispositivi collegati

- Ogni accesso crea una sessione per quel dispositivo, che scade dopo 30 giorni senza uso.
- In **Dispositivi collegati** (home Admin) si vedono indirizzo, browser, account e ultima attività di ognuno;
  si può scollegare un dispositivo o tutti. Cambiando la password di un account si scollegano i suoi.
- **Bloccare un dispositivo**: «Blocca» accanto a un dispositivo collegato lo scollega e da quel momento il suo
  indirizzo non apre nessuna pagina, nemmeno quella di accesso (vede «Dispositivo bloccato»). Il blocco resta anche
  riavviando il programma e si toglie con «Sblocca» nell'elenco **Dispositivi bloccati**, dove compaiono anche gli
  indirizzi bloccati in automatico per troppi tentativi errati. Con la pulizia dopo 24 ore senza attività i blocchi
  dell'Admin si azzerano (alla gara successiva il router può dare quell'indirizzo a un altro dispositivo).
- **Blocco automatico delle richieste costruite apposta**: un dispositivo viene bloccato subito, come con «Blocca»,
  se manda richieste che un browser usando le pagine del programma non manda mai: indirizzi con «\» o caratteri di
  controllo, percorsi di rete, un nome di server costruito male, dalla rete moduli con file, con «;», con decine di
  campi o più grandi di 16 KB. Viene bloccato anche chi cerca pagine che non esistono (20 in 5 minuti: sono
  programmi che esplorano). Nell'elenco dei bloccati compare il motivo; si sblocca con «Sblocca». Password
  sbagliate, nomi di server sconosciuti e moduli inviati da altri siti invece non bloccano il dispositivo: possono
  capitare anche a chi è in buona fede.
- **Dopo 24 ore senza attività** dei dispositivi la password di admin viene cancellata e tutti vengono
  scollegati, anche se il programma è rimasto spento. La home Admin mostra quando succederà; per la gara
  successiva se ne imposta una nuova. Gli account delle gare non cambiano.
- **Tentativi limitati**: dopo 5 accessi errati un indirizzo è bloccato per un minuto (poi per tempi
  crescenti); durante il blocco è rifiutata anche la password giusta. I dispositivi già entrati e quelli che
  non hanno sbagliato entrano comunque. I blocchi si vedono e si tolgono in *Dispositivi collegati*.

---

## 5. Durante la gara

### 5.1 Avvio

L'Admin preme **Prepara l'avvio…**, controlla il riepilogo (squadre, problemi, durata, ora attuale) e preme
**Avvia ora** nel momento esatto: il cronometro parte. La pagina di Inserimento si può aprire già prima: l'invio
si attiva da solo alla partenza.

### 5.2 Inserire risposte e jolly

La pagina di Inserimento è fatta per l'uso rapido da tablet: in alto (a sinistra sugli schermi larghi) la
consegna delle risposte, sotto (a destra) il jolly. Il cursore parte dalla consegna e passa da solo al campo
successivo (es. `04` `03` Invio per squadra 4, problema 3); dopo un jolly torna sul jolly.

- In alto, sempre visibili: stato della gara, tempo alla fine e scadenze (domande sul testo, scelta del
  jolly), in ordine di tempo; gialle negli ultimi 2 minuti, jolly e domande rossi nel minuto dopo la scadenza.
- Le squadre senza jolly sono evidenziate in giallo negli ultimi 2 minuti e in rosso dopo la scadenza, con
  un tasto che assegna loro il jolly sul problema 01.
- Gli errori di inserimento sono segnalati nella pagina.
- Lo **storico delle consegne** (più recenti in alto) si può modificare e filtrare per squadra, problema e
  dispositivo che le ha inserite; mostra anche gli avanzamenti del tempo al loro posto.

### 5.3 Scadenze automatiche

| Momento | Cosa succede |
|---|---|
| Fine del tempo jolly | Le squadre non possono più scegliere il jolly (lo staff sì) |
| Minuto di oscuramento | La classifica, l'elenco squadre e lo stato della gara spariscono dai display pubblici (non da quelli interni) |
| Minuto soglia | I valori dei problemi si congelano |
| Fine della gara | La gara termina da sola |

L'Admin vede quanto manca a ogni scadenza e può **oscurare o mostrare** la classifica a mano in qualunque
momento.

### 5.4 Interventi dell'Admin

- **Pausa e ripresa**: il tempo di gara si ferma durante la pausa.
- **Avanzare il tempo**: dal riquadro «Tempo di gara», di minuti e secondi, mai oltre la fine. Ogni
  avanzamento si può correggere o eliminare.
- **Consegne dimenticate**: dallo storico l'Admin aggiunge una consegna indicandone il tempo di gara (non
  oltre quello attuale); i punti si ricalcolano come se fosse stata inserita in quel momento. Nello storico
  dell'Admin queste consegne sono segnate «aggiunta da Admin».
- **Bonus o penalizzazioni** in punti, con una nota.
- **Terminare** la gara in anticipo.

### 5.5 Regia

- Per ogni display: vista da mostrare, oppure più viste che si alternano; scala del testo; schermo interno o
  pubblico; nome. Ogni display si apre e si chiude per vederli tutti insieme. Vedi [Display](#7-display).
- **Messaggio per i display**: un titolo e dei dettagli (es. «Pausa», «Premiazione alle 16») mostrati in grande
  con la vista «Messaggio». «Salva e mostra sui display pubblici» lo mette su tutti i display non interni.

### 5.6 Se il programma si chiude

Se il programma si chiude con una gara in corso, alla riapertura la gara riprende dal minuto raggiunto e un
avviso propone di far avanzare il tempo della durata dell'interruzione (la durata si può modificare, o
ignorare l'avviso). Le consegne già salvate non si perdono.

---

## 6. Dopo la gara

1. **Consegne in ritardo**: l'Inserimento resta aperto dopo la fine (per l'account admin e il computer
   server); le consegne arrivate dopo contano come fatte all'ultimo istante di gara.
2. **Classifica finale**: l'Admin preme **Calcola classifica finale**. È una fotografia: non cambia da sola con
   le consegne in ritardo; si può **ricalcolare** quante volte serve (la rivelazione riparte da capo).
3. **Rivelazione** in Regia, dal basso verso l'alto: il primo clic scopre insieme tutte le posizioni dopo le
   prime N (N = «Posizioni da rivelare una alla volta»), poi le prime N una alla volta. «Annulla ultima»
   torna indietro di un clic; «Reset» ricomincia. Le squadre non ancora svelate sono solo segnaposto vuoti,
   anche nei dati inviati ai display.
4. **Risultati**:
   - **PDF** (a classifica calcolata): classifica finale, valori dei problemi come grafici a barre, stato
     della gara;
   - **Excel**: un foglio per tabella (gara e parametri, classifica, punti per problema, problemi, consegne,
     jolly, bonus e penalità); oppure una tabella alla volta in **CSV** (separatore «;», per Excel in
     italiano). Disponibili in qualunque momento dalla pagina della gara.
5. **Archiviazione**: 24 ore dopo la fine la gara si archivia da sola (l'Admin può farlo prima o annullarlo).
   Una gara archiviata è in sola lettura, sparisce dagli elenchi di Inserimento, Display e Regia e passa nella
   pagina **Archivio** (link in fondo alla home Admin); i suoi account smettono di funzionare. Restano possibili
   PDF, dati, rivelazione e de-archiviazione.

---

## 7. Display

### Viste

| Vista | Contenuto |
|---|---|
| Test | Schermo di prova: nome del display, indirizzo dello schermo e del server, tipo (interno o pubblico) e account con cui è collegato |
| Classifica | Classifica con barre e linea delle qualificate; oscurabile |
| Elenco squadre | Squadre in ordine di numero |
| Valori problemi | Valori correnti dei problemi, con barre |
| Stato gara | Griglia squadre × problemi con punti e jolly; squadre in ordine di classifica con numero, nome e punteggio |
| Matrice | La stessa griglia con soli numeri: casella verde se risolto, rossa con il numero di errori se solo sbagliato, bordo giallo sul jolly |
| Classifica finale | La rivelazione gestita dalla Regia |
| Messaggio | Il messaggio scritto dalla Regia; senza messaggio, nome e data della gara |

### Impostazioni (in Regia)

- **Scala del testo** (1–7), in tempo reale: 1 per 30 e più squadre, 5 per 5–10 squadre, 6 e 7 per
  pochissime squadre. Cresce tutto il contenuto della vista e, un po' meno, il tempo rimanente in alto.
- **Alterna più viste**: si scelgono le viste e ogni quanti secondi cambiarle (da 3 a 3600). Gli schermi con le
  stesse impostazioni cambiano insieme, anche a Regia chiusa.
- **Interno**: per gli schermi dello staff. Ignora l'oscuramento e mostra sempre classifica, punteggi e jolly,
  con un avviso arancione mentre l'oscuramento è attivo. **Da non usare per schermi visibili al pubblico.** Il
  display «Pubblico» non si può rendere interno né eliminare.
- **Nome** del display, modificabile.

Il **tema** (chiaro o scuro) si sceglie nei parametri della gara. Per ogni display la Regia mostra i
dispositivi collegati, con il loro indirizzo.

### Display pubblico

Il display «Pubblico» non lo comanda la Regia: ogni dispositivo che lo apre (le squadre dai loro telefoni,
l'account del display pubblico) **sceglie da sé la schermata e la scala del testo**, con la barra in basso. La
barra sparisce dopo qualche secondo e ricompare toccando lo schermo o muovendo il mouse; la scelta resta
memorizzata nel browser. La scala parte **automatica** in base alla larghezza dello schermo (1 sui telefoni, 2 sui
tablet, 3 su computer e proiettori, e cambia se si gira il telefono); con − e + si sceglie a mano, «Auto» torna a
quella automatica.

Gli account delle squadre hanno nella stessa barra il tasto **«← Torna all'inserimento»**.

- Va **abilitato** nei parametri della gara («Display pubblico abilitato»). Spento, l'account del display
  pubblico non entra (e i suoi dispositivi vengono scollegati) e le squadre vedono solo l'inserimento.
- In **Regia** si scelgono le schermate tra cui si può scegliere (predefinite: classifica, valori dei problemi,
  classifica finale, messaggio). Senza nessuna schermata si vede solo il messaggio.
- Valgono le stesse regole degli altri display pubblici: oscuramento, jolly nascosti fino alla chiusura se così
  impostato, classifica finale solo nelle posizioni già rivelate. Ogni dispositivo riceve solo i dati della
  schermata che ha scelto.
- Per il **proiettore in sala** conviene un display normale, comandato dalla Regia e aperto con l'account admin.

---

## 8. Regole di punteggio

Tutti i valori e i punteggi sono numeri interi.

### Valore di un problema

**valore = valore iniziale + bonus di tempo + bonus di errore**

- **Bonus di tempo**: +1 per ogni minuto intero di gara, finché meno di `n` squadre (non ospiti) hanno risolto
  il problema, e comunque non oltre il minuto soglia.
- **Bonus di errore**: +2 per ogni risposta sbagliata data prima del minuto soglia, contando al massimo `k`
  errori per squadra (non ospite).
- Dal minuto soglia il valore è congelato.
- Per i punti delle squadre conta sempre il valore **attuale** del problema, non quello del momento della
  consegna.

### Punti di una squadra su un problema

- **Risolto**: valore del problema + bonus prima consegna − 10 per ogni errore.
- **Non risolto**: −10 per ogni errore.
- Ogni risposta sbagliata vale −10, anche dopo aver risolto e anche dopo la soglia.
- Sul problema **jolly** tutto è raddoppiato: valore, bonus prima consegna e penalità.

### Bonus

- **Prima consegna**: alle prime squadre che risolvono ogni problema, nell'ordine delle risposte giuste.
- **Full**: alle prime squadre che risolvono tutti i problemi.
- **Bonus o penalizzazioni**: punti aggiunti o tolti dall'Admin, con una nota.

### Classifica e spareggi

1. Le squadre ospiti sono sempre in fondo (ordinate tra loro per punteggio).
2. Le altre per punteggio totale.
3. A parità di punteggio: chi ha fatto più punti sul problema jolly.
4. Poi: chi ha la risposta giusta di valore più alto, poi la seconda, e così via.

### Ospiti

| | Squadre ospiti |
|---|---|
| I loro errori fanno crescere il valore dei problemi | No |
| Contano tra le `n` squadre che fermano il bonus di tempo | No |
| Bonus prima consegna e full | Sì, secondo la loro posizione, ma senza togliere posti alle altre squadre |
| Punteggio proprio | Calcolato normalmente |
| Classifica | Sempre in fondo |

---

## 9. Backup, esportazione e importazione

Tutto dalla pagina **Backup** dell'Admin.

### Backup automatici

In `Documenti\Gare di Mate\backup`:

| Cartella | Contenuto |
|---|---|
| `gare` | Il backup **definitivo** di ogni gara terminata, rifatto a ogni calcolo della classifica finale e all'archiviazione |
| `gare\durante la gara` | Un backup a ogni minuto di gara: restano gli ultimi 5 e uno per quarto d'ora; cancellati all'archiviazione |
| `gare\eliminate` | Una copia di ogni gara prima di eliminarla o sostituirla |
| `aggiornamenti` | Copie dell'intero database fatte prima di ogni aggiornamento del programma |

### Esportare e importare

- Si esporta una gara o tutte in un file, da importare su un altro computer.
- Se una gara è già presente (riconosciuta da un codice univoco, non dal numero) si sceglie se sostituirla,
  tenerle entrambe o saltarla.
- **Ripristinare un backup** = importarlo. Una gara che era in corso torna in pausa al minuto del backup.
- Gli account delle squadre sono nei backup, non nei file esportati.

---

## 10. Sicurezza

Feuerbach protegge la gara anche da chi è collegato alla stessa rete e conosce il programma.

### Cosa è protetto

- Il traffico tra il server e gli altri dispositivi è **cifrato** (HTTPS): password, risposte, consegne e
  classifiche non si leggono intercettando la rete.
- Senza un account non si apre nulla; un dispositivo scollegato dall'Admin non rientra.
- Admin e Regia rispondono solo al computer server.
- **Ciò che i display non mostrano non viene nemmeno inviato**: con l'oscuramento nessun punteggio; della
  classifica finale solo le posizioni già svelate; al display pubblico solo i dati della schermata scelta,
  e solo tra quelle permesse dalla Regia. I telefoni delle squadre che guardano il display pubblico non compaiono in Regia.
- Sono rifiutati: moduli inviati da altri siti, pagine incorporate in altri siti, nomi di server falsi o con
  caratteri in più, richieste enormi (anche solo nelle intestazioni: oltre 16 KB), moduli con molti campi o con
  file (dagli altri dispositivi arrivano solo moduli piccoli), raffiche di richieste (più di una ventina al secondo
  da un dispositivo, anche per i file delle pagine), indirizzi con «\» o con percorsi di rete Windows.
- Una richiesta deve arrivare intera entro 20 secondi e ogni dispositivo può tenere aperte al massimo 50
  connessioni insieme: chi apre connessioni e le lascia a metà non esaurisce le risorse del server.
- La password di admin è salvata solo come impronta (PBKDF2-SHA256 con 600000 iterazioni, il valore consigliato da
  OWASP); il controllo delle password avviene fuori dal ciclo del server, così i tentativi di accesso non lo
  rallentano. Il registro degli eventi non si può falsificare con nomi utente che contengono un «a capo».
- Nomi di squadre, città e problemi sono sempre mostrati come testo, anche se contengono codice.
- I file da importare possono arrivare da chiunque: sono rifiutati quelli con codice eseguibile dal database,
  e si importano solo account di gara (mai uno con accesso completo) e loghi in formato immagine. Il database li
  apre con le protezioni consigliate da SQLite per i file sconosciuti (nessun valore oltre 32 MB, schema non
  fidato): un file con un vincolo che occuperebbe un GB di memoria viene rifiutato. Un logo con troppi pixel
  (oltre 25 milioni) è rifiutato prima di essere aperto.
- I file CSV non contengono formule (un testo che comincia con `=`, `+`, `-`, `@` prende un apostrofo davanti).
- L'indirizzo di un dispositivo è sempre quello della connessione (intestazioni come `X-Forwarded-For` sono
  ignorate).

### Limiti

- Chi è sulla stessa rete può sempre **disturbarla** (per esempio il Wi-Fi): nessun programma lo impedisce. Il
  computer server continua comunque a funzionare, e da lì si possono inserire le consegne.
- L'avviso del certificato si accetta sulla fiducia: chi controlla la rete potrebbe presentare un proprio
  certificato. Il confronto dell'impronta (vedi [Primo collegamento](#41-primo-collegamento)) lo svela;
  insospettirsi se l'avviso ricompare senza che sia cambiato l'indirizzo del computer.
- La sicurezza dipende anche dalle librerie e da Python con cui è costruito l'installer: vanno tenuti
  aggiornati (vedi [Per chi sviluppa](#12-per-chi-sviluppa)).

### Consigli per il giorno della gara

- Un router dedicato, con una password Wi-Fi (WPA2 o WPA3) nota solo allo staff.
- Il computer server collegato via cavo.
- Se il router lo permette, l'isolamento dei client Wi-Fi (i tablet raggiungono il server ma non si vedono tra
  loro).
- Una password di admin lunga, diversa da quella del Wi-Fi, data solo a chi inserisce.
- Se si può, bloccare sul computer server le connessioni SMB in uscita (porta 445) nel firewall di Windows: il
  programma non ne fa, e così nessun errore futuro potrebbe far uscire l'impronta della password di Windows.

---

## 11. Problemi frequenti

| Problema | Cosa fare |
|---|---|
| Il browser dice che il sito non è sicuro | È l'avviso del certificato: va accettato una volta per dispositivo ([4.1](#41-primo-collegamento)) |
| L'avviso del certificato ricompare | Succede se è cambiato l'indirizzo del computer server; altrimenti controllare l'impronta |
| Un dispositivo non si collega | Stessa rete del server? Indirizzo e porta (`8443`) giusti? Account e password giusti? Dopo 5 errori l'indirizzo è bloccato per un minuto |
| La password di admin non funziona più | Dopo 24 ore senza attività viene cancellata: impostarne una nuova nella home Admin |
| Una squadra ha perso la password | Pagina **Accessi** della gara, tasto «Mostra» (o «Nuova password») |
| L'account del display pubblico non entra, le squadre non vedono il display | Il display pubblico va abilitato nei parametri della gara ([Display pubblico](#display-pubblico)) |
| Una squadra ha sbagliato jolly | Lo corregge lo staff, dal computer server o con l'account admin |
| Il programma si è chiuso durante la gara | Riaprirlo: la gara riprende e l'Admin propone di recuperare il tempo perso ([5.6](#56-se-il-programma-si-chiude)) |
| «La porta 8000 o 8443 è usata da un altro programma» | Un altro programma occupa la porta: riavviare il computer e riaprire Feuerbach |
| Il display non mostra la classifica | Probabilmente è attivo l'oscuramento (il display pubblico la nasconde, quelli interni no) |

---

## 12. Per chi sviluppa

### Avvio da sorgente

Serve Python 3.11 o successivo.

```bash
git clone https://github.com/mattelitta/feuerbach.git
cd feuerbach
pip install -r requirements.txt
```

- Windows: `avvia.bat`; Linux e macOS: `./avvia.sh`; qualunque sistema: `python -m gdm.server` (porte 8000 e
  8443). Gli script usano l'ambiente virtuale in `venv/`, se c'è.
- Da sorgente database, backup e certificato stanno nella cartella `dati/` del progetto (esclusa da git).
- Dipendenze: `fastapi` e `starlette`, `uvicorn` (con h11, senza le estensioni «standard»), `sqlalchemy` (2.1 con
  Python 3.14), `jinja2`, `python-multipart`, `itsdangerous`, `fpdf2` (PDF), `pillow` (loghi), `cryptography`
  (certificato HTTPS). Le versioni in `requirements.txt` sono quelle che correggono i problemi di sicurezza noti
  (Starlette ≥ 1.3, python-multipart ≥ 0.0.27, Jinja2 3.1.6, Pillow 13): aggiornarle con
  `python -m pip install -r requirements.txt` prima di costruire l'installer.
- Per l'installer usare Python 3.14.6 o successivo: dalla 3.14.6 include OpenSSL 3.5 (la 3.0 non riceve più
  correzioni dal 7 settembre 2026). Con il Python install manager: `py install 3.14` installa l'ultima 3.14 (che
  diventa quella di `py`), poi `py -m pip install -r requirements.txt -r requirements-dev.txt pyinstaller`.
  SQLite resta la 3.50.4 anche nella 3.14.11: le difese del programma sui file importati (vedi
  [Sicurezza](#10-sicurezza)) restano necessarie.
- `python tests/setup_test.py` crea una gara di prova (3 squadre + 1 ospite, 4 problemi, 10 minuti) in `dati/`.

### Struttura

```
feuerbach/
├── gdm/                 # Il programma (pacchetto Python)
│   ├── main.py          # Applicazione FastAPI, controlli di sicurezza e di accesso, ciclo al secondo
│   ├── server.py        # Avvio dei due server (HTTP per il computer server, HTTPS per la rete)
│   ├── tls.py           # Certificato HTTPS autofirmato per gli indirizzi del computer
│   ├── auth.py          # Password, sessioni per dispositivo e permessi, limite ai tentativi
│   ├── account.py       # Account delle gare (display pubblico, squadre)
│   ├── models.py        # Modelli dati (Competition, Team, Problem, ...)
│   ├── engine.py        # Calcolo dei punteggi (nessun punteggio salvato)
│   ├── tempo.py         # Tempo di gara: fine allo scadere, ripresa dopo un crash, avanzamenti
│   ├── migrations.py    # Aggiornamento automatico della struttura del database (con backup)
│   ├── backup.py        # Backup, esportazione e importazione
│   ├── esporta_pdf.py   # PDF dei risultati; dati.py e foglio.py per Excel e CSV
│   ├── routers/         # admin, inserimento, regia, display, accessi, backup
│   ├── templates/       # Pagine (Jinja2 + Alpine.js)
│   └── static/          # Stile compilato, Alpine.js, carattere Inter, logo e icone
├── launcher.py          # Finestra di avvio dell'eseguibile Windows
├── tests/               # Test automatici (run.py)
├── packaging/           # PyInstaller, Inno Setup, logo e icone (make_icon.py), stile/ per lo stile
├── VERSION              # Numero di versione
├── build_installer.bat  # Crea l'installer Windows
└── avvia.bat, avvia.sh  # Avvio da sorgente
```

### Test

I test girano su una copia temporanea del progetto con porte libere: la cartella `dati/` non viene copiata né
toccata e non serve avere il server acceso.

```bash
python tests/run.py              # suite rapida (circa un minuto e mezzo): durante lo sviluppo
python tests/run.py --completa   # suite completa (qualche minuto): prima di una versione
python tests/run.py -v           # dettaglio di ogni controllo
python tests/run.py -k crash     # solo i gruppi il cui nome contiene un testo, anche tra i lenti
```

- La suite completa aggiunge: sicurezza in rete, attacchi simulati (due gruppi: il secondo prova i problemi
  noti delle librerie, TLS, password, connessioni lasciate a metà), scadenza dopo 24 ore di inattività, crash
  veri con riavvio, modalità `--migra` dell'installer, una gara di 2 minuti, backup e controllo
  dell'impaginazione in un browser.
- Per simulare un dispositivo in rete serve un secondo indirizzo IPv4 del computer (es. una VPN come
  ZeroTier); se manca, quei controlli sono segnalati come saltati.
- Il controllo dell'impaginazione apre tutte le pagine e le viste in un browser a 375, 768 e 1280 px e segnala
  testi sovrapposti o che escono dal loro riquadro. Serve Playwright (solo per i test):
  `python -m pip install -r requirements-dev.txt` e `python -m playwright install chromium`.

### Stile delle pagine

Lo stile è Tailwind 3.4.17 compilato in `gdm/static/css/tailwind.css` (solo le classi usate). Dopo aver usato
in un template una classe che prima non c'era, ricompilarlo con `packaging\stile\compila_stile.bat` (serve
Node.js sul computer di sviluppo). Il test «Stile compilato» segnala se ci si è dimenticati.

### Logo

Tutti i file del logo (favicon, icone, `logo.svg`, `icon.ico`) li genera `packaging/make_icon.py`, che usa solo
la libreria standard: per cambiare il disegno si modificano le costanti in cima allo script e lo si rilancia.

### Creare una versione

Serve Windows con Python, PyInstaller (`py -m pip install pyinstaller`) e Inno Setup 6
(`winget install JRSoftware.InnoSetup`).

1. Eseguire la suite completa: `python tests/run.py --completa`.
2. Aggiornare il numero nel file `VERSION`.
3. Eseguire `build_installer.bat`: crea l'eseguibile, rigenera `LICENZE-TERZE-PARTI.txt` (licenze delle
   librerie effettivamente incluse, con `packaging/licenze.py`) e crea l'installer, che installa anche
   `LICENSE.txt` e `LICENZE-TERZE-PARTI.txt` nella cartella del programma.
4. Se `LICENZE-TERZE-PARTI.txt` è cambiato (librerie aggiornate), committarlo.
5. Pubblicare `dist\Feuerbach-Setup-<versione>.exe` come nuova release su GitHub.

---

## 13. Licenza

Copyright © 2026 mattelitta.

Feuerbach è software libero: si può usare, ridistribuire e modificare secondo i termini della
**GNU General Public License, versione 3 o (a scelta) una successiva** ([LICENSE](LICENSE)).
Chi distribuisce una versione modificata deve renderne disponibile il codice con la stessa licenza. Il programma è distribuito senza alcuna garanzia.

I componenti di altri autori inclusi nell'installer (librerie Python, Alpine.js, Tailwind CSS, il carattere
Inter) hanno le loro licenze, raccolte in [LICENZE-TERZE-PARTI.txt](LICENZE-TERZE-PARTI.txt).
