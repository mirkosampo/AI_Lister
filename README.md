# AI Lister

**Catalogo locale dei modelli di intelligenza artificiale, aggiornato automaticamente analizzando i video dei canali YouTube che segui.**

*A local web app that keeps a searchable catalog of AI models up to date by having Claude analyze new videos from the YouTube channels you follow (descriptions, chapters and transcripts), and links each model to public leaderboards (Arena, Epoch AI, Artificial Analysis).*

![AI Lister](docs/screenshot.jpg)

Escono nuovi modelli ogni settimana: AI Lister li raccoglie in un unico posto, divisi per categoria, con licenza
(open source / open weights / chiuso), parametri, requisiti, link per scaricarli, paper e i video in cui sono stati presentati.

Premi **Cerca nuovi modelli**: l'app trova i video nuovi dei canali in lista, ne scarica descrizione, capitoli e
trascrizione e li fa analizzare a Claude tramite [Claude Code CLI](https://docs.claude.com/en/docs/claude-code/overview).
Claude estrae ogni modello presentato, lo classifica e, se vuoi, verifica i dati con ricerche web.

## Funzionalità

- **Novità**: tutto ciò che è entrato nel catalogo negli ultimi 7, 30 o 90 giorni, giorno per giorno e filtrabile per
  tipo e fonte, con un **riepilogo** scritto da Claude sulle uscite più importanti. Vedi [Novità](#novità).
- **Molte fonti**: canali YouTube (con 15 canali consigliati), modelli e paper di tendenza su Hugging Face, nuovi modelli
  su OpenRouter, repository di tendenza su GitHub e post di Hacker News. Vedi [Fonti](#fonti).

- **Catalogo ricercabile**: ricerca istantanea su nome, sviluppatore, descrizione e tag (tasto `/`), vista a schede o tabella, vari ordinamenti.
- **Ricerca online dalla barra**: se un modello o un repository non è in catalogo, un clic (o Invio) e Claude lo cerca
  sul web, verifica i dati e lo aggiunge. Vedi [Ricerca online](#ricerca-online-dalla-barra).
- **Tutti i tipi di modello**: 31 categorie, tra cui LLM, immagini, video, musica, audio, voce, 3D, profondità,
  segmentazione, rilevamento oggetti e pose, OCR, traduzione, serie temporali, dati tabellari, biologia, medicina,
  robotica e sicurezza. Si filtrano anche per licenza, disponibilità e preferiti.
- **Modelli di tendenza su Hugging Face**: ogni 12 ore i modelli nuovi più seguiti per ognuna delle ~50 attività del Hub
  vengono valutati da Claude e aggiunti al catalogo.
- **Scheda dettagliata** per ogni modello: parametri (anche attivi per i MoE), contesto, architettura, dimensione su disco, VRAM,
  modalità di input/output, caratteristiche principali, link (Hugging Face, GitHub, paper, demo, sito…) e video in cui appare con link al minuto esatto.
- **Repository GitHub**: i repo citati nei video (tool, app, framework, agenti, server MCP, codice dei modelli) e
  i repo di IA in tendenza su GitHub, con stelle, crescita giornaliera, linguaggio, licenza e ultimo aggiornamento.
  Vedi [Repository GitHub](#repository-github).
- **Classifiche**: oltre 100 leaderboard importate automaticamente da [Arena](https://arena.ai/leaderboard) ed [Epoch AI](https://epoch.ai/benchmarks)
  (più 7 da [Artificial Analysis](https://artificialanalysis.ai) con una chiave gratuita), collegate ai modelli del catalogo,
  e una directory di altre ~30 leaderboard da consultare. Vedi [Classifiche](#classifiche).
- **Aggiornamento incrementale**: i video già analizzati vengono saltati; se un modello riappare in un altro video la sua scheda viene arricchita, non duplicata.
- **Più canali**: aggiungi, disattiva o rimuovi canali dalla scheda *Canali*. **Ultimi video** apre l'elenco cronologico
  dei caricamenti di un canale, con lo stato di analisi e un pulsante per analizzarli uno per uno; con **＋ Video** analizzi
  singoli video di qualsiasi canale.
- **Correzioni manuali**: cambia categoria e licenza, aggiungi note personali, segna i preferiti, elimina voci.
- **Log in tempo reale** durante la ricerca, con possibilità di annullare; nuovi tentativi automatici sugli errori temporanei.
- **Esporta / Importa** l'intero catalogo (modelli, fonti, video, canali, preferiti, note, eliminazioni) in un file JSON,
  con unione intelligente: per ogni modello vince la versione modificata più di recente.
- **Versione online su Firebase**: catalogo e classifiche consultabili da qualsiasi dispositivo. Dopo il login con Google
  puoi avviare ricerche dal sito, che le esegue il tuo PC. Vedi [Versione online](#versione-online-firebase).
- Tema chiaro/scuro, layout responsive.

## Requisiti

- **Windows** (testato su Windows 11; il codice è Python standard e gira anche su macOS/Linux avviando uvicorn a mano)
- **Python 3.11+** oppure [uv](https://docs.astral.sh/uv/)
- **Claude Code CLI** con un account Claude (abbonamento Pro/Max o API)

## Installazione e avvio

```bash
git clone https://github.com/mirkosampo/AI_Lister.git
cd AI_Lister
```

Su Windows basta un doppio clic su **`start.bat`**: la prima volta crea l'ambiente virtuale e installa le dipendenze,
poi avvia il server e apre <http://localhost:8765>.

Avvio manuale (qualsiasi sistema):

```bash
python -m venv .venv
.venv/Scripts/pip install -r requirements.txt      # macOS/Linux: .venv/bin/pip
.venv/Scripts/python -m uvicorn app.main:app --host 127.0.0.1 --port 8765
```

### Claude: solo con l'abbonamento, mai a consumo

AI Lister usa Claude **esclusivamente tramite l'abbonamento** (Pro/Max) collegato alla Claude CLI: ogni analisi
consuma i limiti d'uso inclusi nel piano e **non genera addebiti a consumo**. Per garantirlo:

- le variabili d'ambiente che farebbero passare la CLI alla fatturazione API (`ANTHROPIC_API_KEY`, `ANTHROPIC_AUTH_TOKEN`,
  Bedrock, Vertex, Foundry) vengono **rimosse** prima di avviarla;
- prima di ogni uso l'app verifica con `claude auth status` che il login sia quello dell'abbonamento (`claude.ai`, con
  tipo di piano), oppure il token di `claude setup-token` che richiede un abbonamento. In caso contrario non usa Claude;
- quando si raggiunge il limite d'uso la ricerca si ferma e i video restano in coda per la volta successiva.

I dollari che compaiono nel log ("valore equivalente") indicano solo quanto costerebbe la stessa richiesta via API:
con l'abbonamento non vengono addebitati. **Consiglio:** nelle impostazioni del tuo account su claude.ai lascia
disattivato l'eventuale utilizzo extra a pagamento oltre i limiti del piano. Così, al raggiungimento del limite,
Claude si ferma invece di proseguire a consumo.

Le altre fonti di dati (YouTube, GitHub, Hugging Face, OpenRouter, Hacker News, Arena, Epoch AI) e Firebase (piano
gratuito Spark) non hanno costi.

### Configurare Claude Code CLI

L'analisi usa `claude -p` (modalità non interattiva). Installa la CLI e fai il login una volta:

```bash
# Windows (PowerShell)
irm https://claude.ai/install.ps1 | iex
# macOS / Linux
curl -fsSL https://claude.ai/install.sh | bash

claude auth login
```

L'app cerca la CLI nel `PATH`, poi in `~/.local/bin` e infine tra quelle incluse nell'app desktop di Claude.
Puoi anche indicare un percorso preciso nelle impostazioni (⚙). Se la CLI non è pronta, la pagina mostra un avviso con il comando da eseguire.

#### Token di lunga durata (consigliato se usi anche l'app desktop di Claude)

La CLI e l'app desktop condividono lo stesso login OAuth. Quando il token scade, più processi possono provare a rinnovarlo
nello stesso istante e uno fallisce con:

```
Failed to refresh OAuth token: another Claude Code process is refreshing it or exited mid-refresh
```

AI Lister ritenta automaticamente (dopo 30, 60 e 120 secondi), ma la soluzione definitiva è un token dedicato che non ha bisogno di rinnovi:

```bash
claude setup-token
```

Copia `.env.example` in `.env` e incolla il token:

```
CLAUDE_CODE_OAUTH_TOKEN=...
```

Il file `.env` è escluso da git. In alternativa puoi impostare `CLAUDE_CODE_OAUTH_TOKEN` come variabile d'ambiente.
Nelle impostazioni dell'app trovi l'indicazione se il token di lunga durata è attivo.

## Come funziona

```
 Canali YouTube ──► yt-dlp: ultimi N video ──► video nuovi o in errore
                                                     │
              descrizione (con i link) + capitoli + trascrizione con [mm:ss]
                                                     │
                                                     ▼
          claude -p  ── prompt + JSON Schema + elenco modelli già in catalogo
                     ── (opzionale) WebSearch / WebFetch per verificare i dati
                                                     │
                                                     ▼
                     JSON validato ──► unione nel database SQLite ──► GUI
```

1. **Scoperta**: per ogni canale attivo `yt-dlp` legge gli ultimi N video (esclusi gli Short). Vengono analizzati solo quelli nuovi o finiti in errore, dal più vecchio al più recente.
2. **Raccolta**: descrizione (nei video di news contiene il link di ogni progetto), capitoli e trascrizione raggruppata in blocchi da 30 secondi con timestamp.
3. **Analisi**: Claude riceve tutto, più l'elenco dei modelli già presenti per riconoscere i doppioni, e risponde con JSON validato da uno schema.
   Le regole del prompt: niente sponsor né notizie che non riguardano modelli, nessun URL inventato, campi sconosciuti lasciati vuoti, testi descrittivi in italiano.
4. **Unione**: un modello già noto viene aggiornato (campi vuoti riempiti, link e tag uniti, descrizione sostituita solo se più ricca); una nuova versione (es. v2 dopo v1) diventa una voce separata.

Dettagli tecnici, schema del database e API: [docs/ARCHITETTURA.md](docs/ARCHITETTURA.md).

## Classificazione

| Licenza | Significato |
|---|---|
| **Open source** | pesi e codice rilasciati con licenza permissiva (MIT, Apache-2.0…) |
| **Open weights** | pesi scaricabili ma con licenza personalizzata/restrittiva, o codice non rilasciato |
| **Chiuso** | utilizzabile solo via API, app o prodotto |
| **Non rilasciato** | progetto o paper annunciato, codice e pesi non (ancora) disponibili |
| **Sconosciuto** | non determinabile |

Categorie: Linguaggio (LLM), Codice, Agenti & Computer use, Multimodale / Visione, Generazione immagini, Editing immagini,
Generazione video, Musica & Audio, Voce (TTS / STT), 3D & Scene, World model, Avatar & Animazione, Robotica,
Upscaling & Restauro, Embedding & Retrieval, Scienza & Ricerca, Altro. Si modificano in [`app/taxonomy.py`](app/taxonomy.py).

## Novità

La scheda **Novità** mostra in ordine cronologico, raggruppati per giorno, i modelli e i repository entrati nel catalogo.
- **Periodo**: 7, 30 o 90 giorni. **Tipo**: tutto, solo modelli o solo repository.
- **Filtri per fonte**: 📺 video, 🔎 ricerca online, 🤗 Hugging Face, 📄 paper HF, 🔀 OpenRouter, 🟧 Hacker News,
  🔥 GitHub, 📥 importazione.
- **Riepilogo**: il pulsante *Scrivi il riepilogo* fa scrivere a Claude, senza ricerca web, una sintesi del periodo con
  titolo, quadro generale, le 5-10 uscite più importanti (cliccabili) e un paragrafo per area. Resta salvato ed è visibile
  anche sul sito; lo aggiorni quando vuoi.

## Fonti

Il pulsante **Cerca nuovi modelli** passa in rassegna tutte le fonti attive. Le fonti diverse dai video vengono
consultate al massimo ogni 12 ore, e ogni elemento viene valutato da Claude una sola volta.

| Fonte | Cosa porta | Come |
|---|---|---|
| Canali YouTube | modelli e repo presentati nei video | analisi di descrizione, capitoli e trascrizione; nella scheda *Canali* ci sono 15 canali consigliati da aggiungere con un clic |
| Hugging Face: modelli di tendenza | modelli open nuovi, per tutte le attività | metadati del Hub, valutazione di Claude senza web |
| Hugging Face: paper di tendenza | modelli e codice dai paper più votati della settimana | titolo, riassunto, link al codice |
| OpenRouter | modelli appena arrivati via API, anche quelli chiusi | nome, descrizione, contesto, prezzo |
| GitHub: tendenze | repo nuovi di IA, sviluppo web, design, addon e tool | API di ricerca per argomento |
| Hacker News | repo GitHub e modelli Hugging Face arrivati in prima pagina | post della settimana sopra una soglia di punti |

Ogni fonte si attiva o disattiva in ⚙ Impostazioni → *Scoperta*, con le relative soglie. Reddit non è incluso:
blocca l'accesso anonimo alla sua API.

## Post social e pagine web

Con **＋ Video / post** puoi incollare, oltre ai video YouTube, il link di un **post** o di una **pagina**: Instagram
(anche i caroselli), TikTok, X, Threads, LinkedIn, blog e articoli. Puoi anche incollare direttamente il **testo** del post.

1. L'app legge il contenuto pubblico: didascalia o testo, link a GitHub e Hugging Face, immagine di anteprima.
   Si identifica in modo trasparente e non aggira login o restrizioni delle piattaforme: se un post non è leggibile
   senza account, incolla il suo testo nel campo apposito.
2. Claude legge testo e immagini e individua i repository e i modelli citati. Quelli solo **nominati**
   ("Handy: voice to text offline") o con link troncati vengono cercati sul web fino al repository ufficiale.
3. Ogni repository viene **verificato sull'API di GitHub** prima di entrare nel catalogo: quelli inesistenti
   vengono scartati. Il post diventa una fonte, visibile in *Video* e come "📱 Post" nelle *Novità* e nei dettagli.

Esempio: un carosello Instagram con "5 free AI tools" (OpenMontage, Humanizer, OpenScreen, Handy, Hallmark, senza
link) ha prodotto i 5 repository verificati in circa 40 secondi. Dal sito Firebase la funzione è riservata al
proprietario e la esegue il PC.

## Ricerca online dalla barra

Scrivi nella barra di ricerca. Se ciò che cerchi non è nel catalogo, compare il riquadro **Cerca «…» online**:
cliccalo o premi **Invio**.

- **Nella scheda Modelli**: Claude usa la ricerca web per identificare il modello, anche se il nome è scritto in modo
  approssimativo, e ne verifica i dati sulle fonti ufficiali (model card, blog, paper). Aggiunge il modello,
  eventualmente con le varianti strettamente collegate, e il suo repository GitHub. Alla fine si apre la scheda trovata.
- **Nella scheda Repository**: incolla `owner/repo` o il link GitHub per aggiungerlo direttamente, con i dati di
  GitHub e un riassunto di Claude; oppure descrivilo a parole e Claude lo cercherà.

Il dettaglio indica "Aggiunto con la ricerca online «…»". Ogni ricerca consuma l'utilizzo di Claude, circa un minuto.
**Sul sito Firebase** la ricerca online è disponibile solo con il login del proprietario: crea un lavoro che esegue
l'app sul tuo PC. I visitatori possono cercare solo nel catalogo esistente.

## Hugging Face

Hugging Face è usato in due modi:

- **Classifiche**: per ognuna delle 49 attività (segmentazione, image-to-3d, text-to-audio, profondità, rilevamento oggetti,
  OCR, traduzione, serie temporali, reinforcement learning…) una classifica dei 50 modelli più di tendenza, con like,
  download e parametri. Sono nella scheda *Classifiche*, raggruppate per categoria.
- **Scoperta**: durante la ricerca, al massimo ogni 12 ore, l'app prende i modelli di tendenza creati negli ultimi
  45 giorni con almeno 30 like (2 per attività, più i più seguiti in assoluto). Scarta copie quantizzate, adattatori e
  fusioni, e fa valutare il resto a Claude, senza web, sui metadati del Hub: arrivano solo quelli rilevanti, con
  scheda in italiano e link al paper. Parametri modificabili nelle impostazioni.

## Repository GitHub

La scheda **Repository** elenca i progetti GitHub legati all'IA. Hanno le stesse funzioni dei modelli: ricerca,
filtri per categoria, tipo (app, strumento, framework, codice di un modello, agente, server MCP, dataset, raccolta) e fonte,
preferiti, note, correzioni, esporta/importa e sincronizzazione con il sito. Oltre alle categorie dei modelli
hanno categorie proprie: sviluppo web, web design e UI, grafica e design, strumenti per sviluppatori, produttività.

Arrivano da due fonti, entrambe comprese nel pulsante **Cerca nuovi modelli**:

1. **Video**: durante l'analisi Claude estrae anche ogni repository linkato nella descrizione o presentato nel video.
2. **Tendenze GitHub**: al massimo ogni 12 ore l'app cerca, per ogni argomento impostato, i repository creati negli
   ultimi 14 giorni con almeno 100 stelle. Gli argomenti coprono IA (`llm`, `ai-agents`, `generative-ai`, `diffusion-models`,
   `text-to-speech`, `text-to-video`, `mcp`, `rag`, `comfyui`, `computer-vision`, `ai-tools`), sviluppo web (`nextjs`,
   `react`, `tailwindcss`), design (`web-design`, `design-system`, `ui-components`, `graphic-design`), addon
   (`figma-plugin`, `blender-addon`, `vscode-extension`, `chrome-extension`) e strumenti (`developer-tools`). Usa l'[API di ricerca ufficiale](https://docs.github.com/en/rest/search/search),
   perché GitHub non offre un'API per la pagina Trending. I candidati nuovi vengono valutati da Claude in un'unica
   chiamata, senza ricerca web: scarta quelli non pertinenti (non verranno rivalutati) e scrive riassunto e categoria.
   Il pulsante **⟳ GitHub** nella scheda Repository la avvia subito.

I dati di GitHub (stelle, fork, issue, linguaggio, licenza, argomenti, ultimo commit) vengono letti per i repo nuovi
e aggiornati ogni 24 ore. Lo storico delle stelle permette l'ordinamento **In crescita**, in stelle al giorno, e un
piccolo grafico nel dettaglio. Un repository viene collegato ai modelli che lo hanno tra i propri link: lo vedi nel
dettaglio di entrambi.

Un repository eliminato non ricompare dalle tendenze; torna solo se viene citato in un nuovo video.

**Limiti di GitHub**: senza token 10 ricerche al minuto e 60 richieste all'ora, e l'app si regola da sola. Con un
[token a grana fine](https://github.com/settings/personal-access-tokens/new) senza alcun permesso (⚙ Impostazioni →
*Token GitHub*, salvato in `.env`) il limite sale a 5000 richieste all'ora. Argomenti, giorni e stelle minime si
cambiano nelle impostazioni.

## Classifiche

![Classifiche](docs/classifiche.jpg)

La scheda **Classifiche** riunisce le principali leaderboard dei modelli di IA. Le classifiche vengono scaricate
all'avvio se hanno più di 24 ore (circa 15 secondi) oppure con il pulsante **Aggiorna**.

### Fonti importate

| Fonte | Classifiche | Accesso |
|---|---|---|
| [Arena](https://arena.ai/leaderboard) (ex LMArena) | 24 classifiche da voti umani alla cieca: Testo, Visione, Documenti e Ricerca web (con il controllo dello stile mostrato su arena.ai, più la versione grezza), fattualità di Testo e Ricerca, WebDev, Agent Arena con l'indice e i suoi segnali (capacità, esito dei compiti, efficienza, guidabilità, lodi e lamentele, affidabilità bash), Testo → immagine, Editing immagini, Testo → video, Immagine → video, Editing video | libero ([dataset su Hugging Face](https://huggingface.co/datasets/lmarena-ai/leaderboard-dataset), CC-BY 4.0) |
| [Epoch AI](https://epoch.ai/benchmarks) | Epoch Capabilities Index e **tutti gli 84 benchmark** dell'archivio dati (GPQA Diamond, Humanity's Last Exam, ARC-AGI, FrontierMath, SWE-bench Verified, Terminal-Bench, METR Time Horizon, OSWorld, LiveBench, giochi, previsioni, sicurezza informatica, benchmark storici come MMLU e GSM8K…); quelli nuovi entrano da soli | libero ([archivio dati](https://epoch.ai/data), CC-BY 4.0) |
| [Artificial Analysis](https://artificialanalysis.ai) | Intelligence Index (con coding/math index, prezzo, velocità, latenza), Coding Index, arene Testo → immagine, Editing immagini, Sintesi vocale, Testo → video, Immagine → video | chiave API gratuita, 1000 richieste/giorno |

**Artificial Analysis**: crea una chiave gratuita seguendo la [documentazione](https://artificialanalysis.ai/data-api/docs)
e incollala in ⚙ Impostazioni → *Chiave API Artificial Analysis*. L'app usa le API attuali (`/api/v2/language/models`
e `/api/v2/media/…`, dal 5 novembre 2026). Il piano gratuito dà l'Intelligence Index, gli indici per dominio (ingegneria,
finanza, legale, medicina, economia, strategia) e le arene media, con 100 richieste al giorno. **La sua licenza permette
solo l'uso interno con attribuzione, non la ripubblicazione**: per questo i dati di Artificial Analysis restano
nell'app sul PC e non vengono pubblicati sul sito Firebase. La chiave viene salvata in `.env` (escluso da git)
e non viene mai inviata al browser. In alternativa scrivila tu in `.env`:

```
ARTIFICIAL_ANALYSIS_API_KEY=...
```

### Benchmark: tutti i punteggi affiancati

La sotto-scheda **Benchmark** è una matrice con una riga per modello e una colonna per benchmark, così vedi i punteggi
sui singoli test affiancati. **Passa il mouse sul nome di un benchmark** (o toccalo) per leggere una breve descrizione
di cosa misura e quanti modelli sono stati valutati. Le stesse descrizioni compaiono sui nomi delle classifiche,
sull'intestazione del punteggio e nel dettaglio del modello.

- **Colonne** (oltre 90) in gruppi filtrabili: indici e arene (Epoch Capabilities Index; Arena testo, WebDev, visione,
  documenti, ricerca e agenti; in locale l'Intelligence Index di Artificial Analysis), conoscenza, ragionamento,
  matematica e scienza, codice, agenti e lavoro, visione e spazio, contesto lungo e scrittura, giochi, previsioni,
  sicurezza informatica e benchmark storici ormai saturi (MMLU, GSM8K, HellaSwag…). Ogni benchmark ha una descrizione
  in italiano; per quelli di Epoch c'è anche la difficoltà stimata sulla scala dell'ECI e la data del modello più recente valutato.
- Per alcuni benchmark **più basso è meglio** (es. BTF-3, un errore sulla scala di Brier): il tooltip lo segnala, il colore
  è invertito e il primo clic ordina dal più basso.
- Le righe partono dai modelli con l'ECI, dal più capace.
- Le varianti di uno stesso modello ("High", "Max"…) sono unite e si mostra il punteggio migliore. Le celle sono
  colorate in base alla posizione nella colonna. Un clic sull'intestazione ordina, e il filtro *Solo nel mio catalogo*
  mostra solo i tuoi modelli, che si aprono con un clic.
- I singoli benchmark vengono da **Epoch AI** (dati aperti CC-BY): il piano gratuito di Artificial Analysis non include
  i punteggi per benchmark, solo gli indici.

### Collegamento con il catalogo

Ogni voce delle classifiche viene confrontata con i modelli del catalogo tramite un nome normalizzato che ignora
maiuscole, separatori, date e varianti di configurazione, per cui `Claude Opus 5.5 (High)`, `claude-opus-5.5-high`
e `Claude Opus 5.5` sono lo stesso modello. Se non c'è corrispondenza esatta vengono collegati i tagli della stessa famiglia
(`MiMo V2.6` → `mimo-v2.6-pro`, `MiMo-V2.6-Flash`). Il collegamento viene rifatto dopo ogni ricerca e ogni aggiornamento.

Nell'app trovi le posizioni:
- sulle schede, con un badge 🏆 per la miglior posizione (tra le prime 20);
- nel dettaglio del modello, con la posizione in ogni classifica (un clic apre la classifica evidenziando il modello);
- nell'ordinamento *Miglior posizione in classifica*;
- nelle tabelle, dove i modelli del tuo catalogo sono evidenziati. Ci sono anche i filtri *Solo nel mio catalogo* e *Solo open weights*.

Molti modelli presentati nei video (progetti di ricerca, modelli vocali, robotica) non compaiono in nessuna classifica:
è normale che restino senza posizione.

### Altre leaderboard

Nella sotto-scheda **Tutte le leaderboard** c'è una directory curata, con descrizione e link, anche delle classifiche
che non offrono dati scaricabili: Scale SEAL, LLM Stats, Vellum, Kaggle Benchmarks, HELM, Vectara Hallucination,
BFCL, GAIA, OpenCompass, Open VLM, TTS Arena, Open ASR, MTEB, OpenRouter Rankings. Le voci con il segno *● dati nell'app*
(LiveBench, SimpleBench, Terminal-Bench, Aider Polyglot, METR, OSWorld, ARC Prize, SWE-bench…) hanno anche i dati
nell'app, tramite Epoch AI o Arena. Alcuni benchmark elencati da Epoch sul suo sito (ARC-AGI-3, BFCL v4, GraphWalks,
TextQuests…) non sono nel suo archivio scaricabile e quindi non hanno punteggi nell'app.
L'elenco si modifica in [`app/leaderboards.py`](app/leaderboards.py).

## Versione online (Firebase)

Il catalogo si può pubblicare su **Firebase Hosting** (piano gratuito):

- **chiunque abbia il link** consulta catalogo, classifiche e video ed esporta i dati;
- **il proprietario**, dopo il login con Google, avvia ricerche, aggiorna le classifiche, gestisce i canali, importa
  cataloghi, segna preferiti, scrive note (visibili solo a lui) e corregge o elimina modelli;
- **le ricerche le esegue l'app sul tuo PC**, che fa da motore: il sito le mette in coda, l'app le prende in pochi secondi
  e il log compare in tempo reale anche sul sito. Accanto al titolo un indicatore mostra se il PC è *online*.
  Se è spento, la ricerca parte alla successiva accensione dell'app;
- catalogo locale e online restano allineati da soli (sincronizzazione in entrambe le direzioni).

Configurazione passo passo, struttura dei dati e regole di sicurezza: **[docs/FIREBASE.md](docs/FIREBASE.md)**.
In breve: crei il database Firestore e un account di servizio, attivi il login Google, imposti il tuo account come
proprietario nell'app e lanci `deploy_firebase.bat`. Puoi scegliere gratis un indirizzo semplice come
`https://lister-ai.web.app` invece di quello con l'ID del progetto (`deploy_firebase.bat --site NOME`).

## Esporta e importa

**Esporta**, nella barra sopra il catalogo, scarica `ai-lister-catalogo-AAAA-MM-GG.json` con tutto il catalogo.
**Importa** unisce un file esportato (dall'app o dal sito) a quello corrente, senza sovrascrivere alla cieca:

- i modelli nuovi vengono aggiunti;
- per quelli già presenti vince la versione modificata più di recente, e i campi vuoti vengono comunque riempiti;
- liste, link e video di provenienza si sommano;
- un modello eliminato non ricompare importando un file più vecchio.

Serve per backup, per spostare il catalogo su un altro PC, o per aggiornare la versione locale con quella online
(e viceversa) anche senza sincronizzazione.

## Impostazioni (icona ⚙)

| Opzione | Default | Note |
|---|---|---|
| Modello Claude | `sonnet` | alias (`sonnet`, `opus`, `fable`) o nome completo; i modelli più grandi classificano meglio ma sono più lenti |
| Effort | `medium` | `low` … `max` |
| Verifica con ricerche web | attiva | controlla licenza, parametri, repository e paper; un video di news con ~20 modelli richiede alcuni minuti |
| Video recenti per canale | 5 | aumentalo per recuperare lo storico di un canale |
| Lingua delle descrizioni | italiano | lingua di riassunto, descrizione e caratteristiche |
| Timeout per video | 1800 s | |
| Percorso Claude CLI | automatico | |
| Chiave API Artificial Analysis | — | facoltativa, salvata in `.env` |
| Account Google proprietario | — | solo per il sito Firebase: chi può modificare e avviare ricerche |
| Repo di tendenza su GitHub | attivo | argomenti, giorni (14) e stelle minime (100) modificabili |
| Token GitHub | — | facoltativo, salvato in `.env` |

Le impostazioni sono salvate in `data/settings.json`, le chiavi in `.env`.

## Dati e backup

Tutto resta sul tuo computer, nella cartella `data/` (esclusa da git):

| File | Contenuto |
|---|---|
| `data/ai_lister.db` | database SQLite: modelli, video, canali, note, preferiti e classifiche scaricate |
| `data/settings.json` | impostazioni |
| `data/claude_work/` | cartella di lavoro vuota in cui gira la CLI |
| `data/firebase-service-account.json` | chiave dell'account di servizio Firebase (solo se usi la versione online) |

Per un backup copia `data/ai_lister.db` ad app chiusa: alla chiusura e dopo ogni video il journal SQLite viene consolidato
nel file principale. In alternativa usa **Esporta** per scaricare il catalogo in JSON.

## Risoluzione dei problemi

| Problema | Soluzione |
|---|---|
| Banner *"Claude CLI non autenticata"* | esegui `claude auth login` (o il comando indicato nel banner) e ricarica la pagina |
| `Failed to refresh OAuth token: another Claude Code process…` | errore temporaneo, l'app ritenta da sola; per eliminarlo usa il [token di lunga durata](#token-di-lunga-durata-consigliato-se-usi-anche-lapp-desktop-di-claude) |
| La ricerca si ferma con *"limite d'uso raggiunto"* | hai esaurito l'utilizzo del piano Claude: riprova più tardi, i video restano in coda |
| Un video resta *Errore* | il messaggio è visibile nella scheda *Video*; usa **Rianalizza**. I video in errore vengono ritentati alla ricerca successiva |
| Trascrizione non disponibile | l'analisi procede comunque con titolo, descrizione e capitoli |
| Porta 8765 occupata | chiudi l'altra istanza o cambia `PORT` in `start.bat` |
| yt-dlp non legge più YouTube | aggiorna le dipendenze: `.venv\Scripts\python -m pip install -U yt-dlp youtube-transcript-api` |
| Classifiche vuote o non aggiornate | premi **Aggiorna** nella scheda *Classifiche*; eventuali errori di una fonte compaiono in un avviso e non bloccano le altre |
| *"Artificial Analysis: chiave API non valida"* | ricontrolla la chiave nelle impostazioni (o rimuovila: le altre fonti funzionano comunque) |
| `No module named 'pyarrow'` | avvia da `start.bat`, che aggiorna le dipendenze, oppure `pip install -r requirements.txt` |

## Struttura del progetto

```
app/
  main.py        API FastAPI e file statici
  scanner.py     job di ricerca in background (log, nuovi tentativi, annullamento)
  youtube.py     elenco video, dettagli, trascrizioni (yt-dlp, youtube-transcript-api)
  analyzer.py    prompt, JSON Schema e invocazione di `claude -p`
  leaderboards.py  directory delle leaderboard e importazione da Arena, Epoch AI, Artificial Analysis
  cloud.py       collegamento con Firebase: sincronizzazione, coda di lavori, stato del PC
  github.py      dati dall'API di GitHub e repository di IA in tendenza
  hf.py          Hugging Face: modelli di tendenza per attività (classifiche e scoperta)
  sources.py     altre fonti: paper HF, OpenRouter, Hacker News, canali YouTube consigliati
  db.py          SQLite e logica di unione dei modelli
  taxonomy.py    categorie, licenze, tipi di link
  config.py      percorsi e impostazioni
static/          interfaccia web (HTML/CSS/JS, nessuna build); cloud.js = modalità sito Firebase
firebase/        regole e indici di Firestore
scripts/         deploy_firebase.py (pubblicazione del sito)
docs/            documentazione tecnica (ARCHITETTURA.md, FIREBASE.md), analisi e proposte (ROADMAP.md), screenshot
start.bat        avvio su Windows
deploy_firebase.bat  pubblica il sito su Firebase
```

## Privacy

- Il server ascolta solo su `127.0.0.1`: non è raggiungibile da altri dispositivi. La versione online è separata:
  pubblica su Firestore solo il catalogo (non le note, che restano private) e le regole di sicurezza permettono
  di modificare soltanto all'account proprietario.
- Le connessioni esterne sono verso YouTube (metadati e trascrizioni), Claude tramite la CLI (con la verifica web attiva Claude visita anche le pagine dei progetti),
  Hugging Face ed Epoch AI per le classifiche e, solo se hai impostato la chiave, Artificial Analysis.
- Nessuna chiave è salvata nel codice: il login resta gestito dalla CLI, e i segreti facoltativi (token di lunga durata, chiave Artificial Analysis) stanno in `.env`, escluso da git.

## Crediti

Costruito con [FastAPI](https://fastapi.tiangolo.com/), [yt-dlp](https://github.com/yt-dlp/yt-dlp),
[youtube-transcript-api](https://github.com/jdepoix/youtube-transcript-api) e [Claude Code](https://docs.claude.com/en/docs/claude-code/overview).
Canale di partenza: [AI Search (@theAIsearch)](https://www.youtube.com/@theAIsearch).

Dati delle classifiche: [Arena](https://arena.ai) (CC-BY 4.0), [Epoch AI](https://epoch.ai) (CC-BY 4.0)
e [Artificial Analysis](https://artificialanalysis.ai), citati nell'app sotto ogni classifica come richiesto dalle rispettive licenze.
