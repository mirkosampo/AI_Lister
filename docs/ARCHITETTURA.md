# Architettura di AI Lister

Documento tecnico per chi vuole capire o modificare il codice. Per installazione e uso vedi il [README](../README.md).

## Panoramica

```
┌────────────── browser ──────────────┐        ┌──────────────────── server (FastAPI) ─────────────────────┐
│ static/index.html · app.js · css    │  HTTP  │ main.py ── API REST                                       │
│  - filtri e ricerca lato client     │◄──────►│ scanner.py ── thread in background                        │
│  - polling di /api/scan/status      │        │    ├─ youtube.py ── yt-dlp, youtube-transcript-api        │
└─────────────────────────────────────┘        │    ├─ analyzer.py ── subprocess `claude -p`               │
                                               │    └─ db.py ── SQLite (data/ai_lister.db)                 │
                                               │ leaderboards.py ── thread di aggiornamento classifiche    │
                                               │    └─ Arena (HF parquet) · Epoch AI (CSV) · AA (API)      │
                                               └───────────────────────────────────────────────────────────┘
```

- **Nessuna build**: il frontend è JavaScript puro servito come file statici.
- **Filtri lato client**: `/api/models` restituisce l'intero catalogo (anche migliaia di voci pesano poco) e la ricerca avviene nel browser, all'istante.
- **Un solo job alla volta**: `Scanner` esegue un thread; una seconda richiesta di ricerca riceve `409`.

## Flusso di una ricerca (`app/scanner.py`)

1. `_discover()`: per ogni canale attivo, `youtube.list_channel_videos()` legge `/<canale>/videos` con `extract_flat` (veloce, senza scaricare le pagine dei video).
   I video vengono inseriti nella tabella `videos`; quelli con stato `new` o `error` (o tutti, con `force`) entrano in coda, dal più vecchio al più recente.
2. `_process()` per ogni video:
   - `youtube.get_video_details()`: data, descrizione, capitoli;
   - `youtube.get_transcript()`: trascrizione inglese (o la prima disponibile) in blocchi da 30 s con prefisso `[mm:ss]`;
   - `analyzer.build_prompt()` + `analyzer.run_analysis()` tramite `_analyze_with_retry()`;
   - `db.upsert_model()` per ogni modello restituito, poi `db.checkpoint()`.
3. Gestione errori (`AnalysisError.kind`):
   - `transient` (rinnovo OAuth conteso, sovraccarico, rete): nuovi tentativi dopo 30, 60 e 120 s;
   - `auth` / `limit` (login scaduto, limite d'uso): il video torna `new` e la ricerca si ferma, così non si sprecano gli altri video;
   - `other`: il video passa a `error` con il messaggio, e verrà ritentato alla ricerca successiva.
4. Annullamento: `cancel()` imposta un evento e termina il processo `claude` in corso; il video torna `new`.

Lo stato (fase, avanzamento, contatori, log) vive in memoria e il frontend lo legge ogni 1,5 s con `GET /api/scan/status?since=N`,
che restituisce solo le righe di log nuove.

## Invocazione di Claude (`app/analyzer.py`)

```
claude -p --output-format stream-json --verbose
       --model <modello> --effort <effort>
       --tools WebSearch,WebFetch --allowedTools WebSearch,WebFetch   # oppure --tools "" senza verifica web
       --permission-mode dontAsk --no-session-persistence
       --json-schema '<OUTPUT_SCHEMA>'
```

- Il prompt viene passato su **stdin**: la trascrizione supera facilmente il limite di 32 767 caratteri della riga di comando di Windows.
- Il processo gira in `data/claude_work/`, una cartella vuota, così non carica `CLAUDE.md` o impostazioni di altri progetti.
- `--permission-mode dontAsk` con una lista esplicita di strumenti consentiti fa sì che Claude possa solo cercare e leggere pagine web: niente shell, niente scrittura di file.
- Con `stream-json` ogni chiamata a WebSearch/WebFetch compare nel log in tempo reale. L'evento finale `result` contiene `structured_output`, già validato rispetto allo schema; se mancasse, il JSON viene estratto dal testo di `result`.
- `_env()` ripulisce le variabili di sessione (`CLAUDECODE`, `CLAUDE_CODE_*`, `ANTHROPIC_BASE_URL`) quando il server è stato avviato da dentro Claude Code, e aggiunge `CLAUDE_CODE_OAUTH_TOKEN` letto da `.env` se presente.
- Il percorso della CLI si risolve con `find_claude()`: impostazione esplicita, `PATH`, `~/.local/bin`, CLI inclusa nell'app desktop (la versione più recente).

### Schema di output

Per ogni modello lo schema (`OUTPUT_SCHEMA`) richiede `name`, `category`, `license_type`, `summary`, `description` e `links`,
e accetta facoltativamente `existing_slug`, `aliases`, `developer`, `tags`, `modalities_in/out`, `license_name`, `parameters`,
`parameters_b` (numerico, per ordinare), `active_parameters`, `size_on_disk`, `vram`, `context_length`, `architecture`,
`release_date`, `key_features`, `availability` e `timestamp_sec`. Categorie, licenze, modalità, disponibilità e tipi di link
sono enum presi da `app/taxonomy.py`, quindi aggiungere una categoria lì la rende subito disponibile sia a Claude sia alla GUI.

## Classifiche (`app/leaderboards.py`)

Il modulo contiene la directory curata (`DIRECTORY`, raggruppata per `GROUPS`) e un importatore per ogni fonte
con dati aperti. Ogni importatore restituisce una lista di coppie `(board, entries)` con un formato comune:

- **board**: `id` (es. `arena:text`, `epoch:gpqa_diamond`, `aa:intelligence_index`), `source`, `name`, `category` (chiave di `taxonomy.CATEGORIES`),
  `metric`, `unit` (`elo`, `%`, `min`, `$`, `x`, `int` o vuoto, per la formattazione), `description`, `url`, `attribution`, `columns` (colonne extra da mostrare), `position`, `publish_date`, `group` (gruppo nella matrice, salvato in `lb_boards.grp`), `lower_better` (1 se un punteggio più basso è migliore);
- **entry**: `rank`, `name`, `organization`, `license`, `is_open` (1/0/None), `score`, `ci_low`, `ci_high`, `votes`, `extra` (dizionario libero: prezzo, velocità, data di rilascio…).

| Fonte | Come vengono letti i dati |
|---|---|
| `fetch_arena` | per ogni arena, `huggingface.co/api/datasets/lmarena-ai/leaderboard-dataset/parquet/<config>/latest` restituisce gli URL dei file Parquet, letti con `pyarrow`; si tiene solo `category == "overall"`. Le arene in `ARENA_BOARDS` usano la versione con controllo dello stile (`*_style_control`, quella mostrata da arena.ai) come classifica principale e la versione grezza come `*_raw`. Tre formati di punteggio: `rating` (Bradley-Terry), `score` (segnali IPS dell'Agent Arena) e `index_score` (Agent Arena Index). La direzione (più alto o più basso è meglio) si ricava dal campo `rank`. I segnali ritirati da Arena (tool hallucination, bash recovery) non vengono importati. |
| `fetch_epoch` | scarica `epoch.ai/data/benchmark_data.zip` e legge `eci_scores.csv` e **tutti** i CSV dell'archivio: `benchmark_metadata.csv` indica la colonna del punteggio e le versioni sostituite (`superseded_by`, saltate); `EPOCH_BENCHMARKS` dà a ogni file nome, gruppo, unità e descrizione in italiano. Un file nuovo non ancora in `EPOCH_BENCHMARKS` viene importato comunque nel gruppo «Altri» con una descrizione generica e un avviso nel log. `edi_scores.csv` aggiunge alla descrizione la difficoltà stimata da Epoch. I nomi leggibili e l'accessibilità (open weights) arrivano da `model_metadata.csv` e `processed_data_for_eci.csv`; per ogni nome si tiene il punteggio migliore, poi si calcola il rango. |
| `fetch_aa` | `GET /api/v2/language/models` (endpoint Pro, con ripiego su `/free` se la chiave non lo copre, paginato) e `/api/v2/media/<tipo>/models[/free]` con l'header `x-api-key`, solo se `ARTIFICIAL_ANALYSIS_API_KEY` è impostata. Le classifiche `aa:*` non vengono pubblicate su Firebase, per la licenza del piano gratuito. |

`Refresher` esegue gli importatori in un thread: l'errore di una fonte viene registrato nel log e non blocca le altre.
Ogni classifica viene sostituita per intero (`db.replace_board`), poi `db.delete_boards` rimuove quelle sparite dalla fonte.
All'avvio del server l'aggiornamento parte da solo se l'ultimo ha più di 24 ore (`STALE_AFTER`).

Per aggiungere una fonte: scrivi una funzione `fetch_<nome>(log)` che restituisca `(board, entries)` nel formato sopra,
registrala in `FETCHERS` e `SOURCES` e, se vuoi, segnala `integrated` nella voce della directory.

### Collegamento con il catalogo

`db.norm_model_name()` produce una chiave senza separatori, togliendo il prefisso dell'organizzazione (`org/`), il testo tra parentesi,
il suffisso `_variante` di Epoch, le date e i token finali di configurazione (`high`, `max`, `thinking`, `preview`…):
`Claude Opus 5.5 (High)` → `claudeopus55`. `db.match_leaderboards()` ricalcola le chiavi e collega le voci con chiave uguale a quella
del nome o di un alias di un modello del catalogo. Ai modelli senza corrispondenza esatta assegna poi le voci `chiave + taglio`
(`pro`, `flash`, `mini`, `plus`…). Viene eseguita dopo ogni aggiornamento delle classifiche, alla fine di ogni ricerca e quando si rinomina un modello.

`db.model_rankings()` restituisce per ogni modello la miglior posizione in ogni classifica; `/api/models` la include nel campo `rankings`.

## Repository GitHub (`app/github.py`)

- **Dai video**: `OUTPUT_SCHEMA` dell'analisi ha un campo `repos` (`url`, `category`, `kind`, `summary`, `details`, `tags`,
  `timestamp_sec`); lo scanner li salva con `db.upsert_repo(..., "video", video_id)`.
- **Tendenze**: `trending()` esegue per ogni argomento di `github_topics` la ricerca
  `topic:X created:>=OGGI-github_days stars:>=github_min_stars` ordinata per stelle (`github_per_topic` risultati).
  I candidati già noti aggiornano solo i numeri; quelli nuovi vanno a Claude a blocchi di 40 con `TRENDING_SCHEMA`
  (`relevant`, categoria, tipo, testi). La chiamata non usa il web e ha effort basso. I non pertinenti finiscono in `app_state.github_ignored`
  e non vengono rivalutati.
- **Arricchimento**: `enrich()` legge `GET /repos/{owner}/{repo}` per i repo mai letti o con dati più vecchi di 24 ore,
  fermandosi quando restano poche richieste orarie (`X-RateLimit-Remaining`). `db.update_repo_github()` aggiunge un
  punto al giorno a `stars_history`, da cui `db.stars_per_day()` calcola la crescita: ultimi 7 giorni, oppure stelle/età
  per i repo con meno di 60 giorni.
- **Quando**: alla fine di ogni ricerca sui canali (`github.update()`: arricchimento e, se sono passate 12 ore, tendenze);
  dopo un'analisi di video specifici solo l'arricchimento; a mano con `POST /api/github/refresh` (`github.refresher`,
  oppure il lavoro `github` dal sito). Una ricerca e un aggiornamento GitHub non girano mai insieme.
- **Collegamento ai modelli**: `db.list_repos()` associa a ogni repo i modelli che lo hanno tra i propri `links`
  (`db.parse_repo` normalizza gli URL in `owner/repo`), e `list_models()` restituisce il collegamento inverso in `repos`.

## Ricerca online (`Scanner._run_lookup`)

`POST /api/lookup {query, kind}` (o il lavoro `lookup` dal sito) avvia lo scanner in modalità ricerca:

- se `query` è un repository (`owner/repo` o link GitHub) si leggono i dati da GitHub e Claude scrive solo testi e
  categoria (`github._classify`, senza web);
- altrimenti `analyzer.build_lookup_prompt` + `LOOKUP_SCHEMA` (`found`, `message`, `models`, `repos`) con WebSearch e
  WebFetch sempre attivi. I modelli vengono salvati con `origin = "lookup"` e `origin_detail = query`, i repo con
  `from_lookup = 1`.

Il risultato (`lookup_result`: id dei modelli e repo, messaggio) resta nello stato dello scanner. Sul sito finisce in
`jobs/{id}.result`, così l'interfaccia apre la scheda trovata.

## Hugging Face (`app/hf.py`)

- `hf.models(**params)` chiama `https://huggingface.co/api/models` chiedendo solo i campi utili (`expand[]=…`).
- Classifiche: `leaderboards.fetch_hf` crea una classifica `hf:<pipeline_tag>` per ogni voce di `taxonomy.HF_TASKS`
  (attività → etichetta, categoria) con i 50 modelli a `trendingScore` più alto.
- Scoperta: `hf.discover()` raccoglie i candidati (i 100 più di tendenza in assoluto più `hf_per_task` per attività),
  filtra per età (`hf_days`), like (`hf_min_likes`) e derivati (tag `base_model:quantized|adapter|merge`, GGUF, MLX…),
  esclude quelli già in catalogo (link Hugging Face o nome normalizzato) e quelli già scartati (`app_state.hf_ignored`),
  e li manda a Claude a blocchi di 25 con `HF_SCHEMA`. I modelli rilevanti hanno `origin = "hf_trending"`.
  Viene eseguito durante la ricerca, al massimo ogni 12 ore (`hf_trending_at`).

## Altre fonti (`app/sources.py`)

`sources.discover()` è un passo della ricerca: viene eseguito al massimo ogni 12 ore (`app_state.sources_at`)
e ognuna delle tre fonti si attiva separatamente:

- `papers()`: `https://huggingface.co/api/daily_papers?date=…` degli ultimi 7 giorni, con almeno `papers_min_upvotes` voti;
- `openrouter()`: `https://openrouter.ai/api/v1/models` creati negli ultimi `openrouter_days` giorni, non già in catalogo;
- `hackernews()`: ricerca Algolia di HN sulle storie della settimana, con almeno `hn_min_points` punti e URL su
  github.com o huggingface.co. I dati dei repo vengono letti da GitHub, quelli dei modelli da Hugging Face.

Ogni fonte passa i candidati a Claude in un'unica chiamata (`LOOKUP_SCHEMA`, senza web, effort basso). Gli elementi
valutati finiscono in `app_state.seen_papers`, `seen_openrouter` e `seen_hn`. I modelli hanno `origin` uguale a
`hf_papers`, `openrouter` o `hackernews`; i repo sono salvati come tendenze con `trending_topic` `hf-papers` o
`hackernews`.

## Novità e riepilogo

La vista Novità è calcolata nel browser da `first_seen` di modelli e repository. Il riepilogo è una modalità dello
scanner (`POST /api/digest {days}` oppure il lavoro `digest` dal sito): `analyzer.build_digest_prompt` + `DIGEST_SCHEMA`
(`title`, `intro`, `highlights`, `sections`), senza web. Il risultato è salvato in `app_state.digest`, con gli id degli
elementi in evidenza, e pubblicato su Firestore in `meta/digest`.

## Uso di Claude solo con l'abbonamento

`analyzer._env()` rimuove sempre le variabili della fatturazione a consumo (`_PAY_PER_USE_VARS`).
`analyzer.require_subscription()`, chiamata da `run_analysis`, legge `claude auth status` (con una cache di 5 minuti)
e solleva un `AnalysisError` di tipo `limit` se il login non è quello dell'abbonamento. Così la ricerca si ferma come
al raggiungimento del limite d'uso.

## Post e pagine web (`app/posts.py`, `Scanner._run_post`)

`POST /api/scan/post {"items": [{"url", "text"}]}` (o il lavoro `post` dal sito) avvia lo scanner in modalità post.
Per ogni elemento:

- **link YouTube**: percorso normale dei video;
- **altri link**: `posts.fetch()` legge i metadati pubblici (`og:title`/`og:description`; per Instagram la didascalia è
  in `og:title`), il testo visibile delle pagine generiche e, per X e TikTok, gli endpoint oEmbed. Usa uno user agent
  trasparente e nessun accesso con login. Il testo incollato ha la precedenza;
- le immagini (fino a 6) vengono salvate in `data/claude_work/posts/<id>/` e Claude le apre con lo strumento `Read`
  (`run_analysis(read_files=True)`), insieme a WebSearch e WebFetch;
- `analyzer.build_post_prompt` + `LOOKUP_SCHEMA`. Ogni repository restituito viene verificato con `GET /repos/{owner}/{repo}`
  e salvato solo se esiste (con il nome attuale, anche dopo uno spostamento), come `from_lookup`. I modelli hanno
  `origin = "post"`;
- il post è una riga della tabella `videos` con id `post:<hash>`, così fa da fonte (`repo_sources`, `model_sources`).

## Matrice dei benchmark

`leaderboards.build_benchmark_matrix(include_aa)` costruisce le colonne con `benchmark_columns()` a partire dalle classifiche salvate: ECI, le arene di `ARENA_MATRIX`
(testo, WebDev, visione, documenti, ricerca, agenti) e, solo se `include_aa`, l'Intelligence Index di AA; poi ogni
benchmark di Epoch, nel suo gruppo (`BENCHMARK_GROUPS`). Le colonne con `lower_better` tengono il punteggio più basso,
hanno la scala di colore invertita e al primo clic si ordinano dal più basso.
Per ogni colonna tiene il punteggio migliore per nome normalizzato (`lb_entries.norm`). Le righe con almeno 3 punteggi,
o collegate al catalogo, sono ordinate per ECI (prima chi ce l'ha) e poi per numero di benchmark. Risponde a `GET /api/benchmarks`.
Sul sito la versione senza AA viene pubblicata in `leaderboards/_benchmarks`.

Le descrizioni stanno in `EPOCH_BENCHMARKS`, `ARENA_BOARDS`, `ECI_DESCRIPTION`, `AA_INDICES` e `AA_MEDIA_DESCRIPTIONS`. Nel browser
qualsiasi elemento con l'attributo `data-tip` mostra un riquadro di descrizione al passaggio del mouse o al focus.

## Formato di esportazione

`db.export_catalog()` e `db.import_catalog()` definiscono il formato portabile usato da *Esporta*/*Importa*
(in locale e sul sito) e dalla sincronizzazione con Firebase:

```json
{
  "format": "ai-lister-catalog", "version": 1, "origin": "local | cloud", "exported_at": "…",
  "models":   [{ "slug": "…", "name": "…", "starred": 0, "notes": "…", "first_seen": "…", "updated_at": "…",
                 "category": "…", "license_type": "…", "…": "tutti i campi del modello",
                 "sources": [{ "video_id": "…", "timestamp_sec": 125 }] }],
  "videos":   [{ "id": "…", "channel_handle": "@…", "title": "…", "status": "done", "…": "…" }],
  "channels": [{ "handle": "@…", "name": "…", "url": "…", "enabled": true }],
  "deleted":  { "slug": "data di eliminazione" },
  "repos":    [{ "full_name": "owner/repo", "name": "Owner/Repo", "url": "…", "summary": "…", "category": "…",
                 "kind": "tool", "stars": 1234, "stars_history": [["data", 1200], ["data", 1234]],
                 "from_video": 1, "from_trending": 0, "starred": 0, "notes": "…", "updated_at": "…",
                 "gh_fetched_at": "…", "sources": [{ "video_id": "…", "timestamp_sec": 60 }], "…": "…" }],
  "deleted_repos": { "owner/repo": "data di eliminazione" }
}
```

`repos` e `deleted_repos` sono facoltativi, quindi i file esportati prima dei repository restano validi. Per i repository
valgono le stesse regole dei modelli; in più i dati di GitHub vengono presi dalla copia con `gh_fetched_at` più recente
e gli storici delle stelle si uniscono giorno per giorno.

Regole di unione, identiche in Python (`import_catalog`) e in JavaScript (`importCatalog` in `static/cloud.js`):

- i modelli si riconoscono per `slug`; in locale anche per nome o alias;
- campi singoli: vince la versione con `updated_at` più recente, ma un campo vuoto viene sempre riempito;
  per preferito e note vince la versione più recente anche se il valore è "vuoto" (preferito tolto, nota cancellata);
- liste, link (per URL) e fonti (per video) vengono uniti; `first_seen` diventa la data più vecchia;
- `deleted`: un modello viene rimosso solo se è stato eliminato dopo la sua ultima modifica, e un file vecchio
  non lo fa ricomparire. Se un modello eliminato riappare in un video nuovo, torna nel catalogo;
- video e canali mancanti vengono aggiunti; un video già analizzato altrove non viene rianalizzato.

I timestamp di Python (`…+00:00`) e di JavaScript (`…Z`) si confrontano dopo la conversione in data (`db.parse_ts`).

## Firebase (`app/cloud.py`, `static/cloud.js`)

Descritto in [FIREBASE.md](FIREBASE.md). In sintesi:

- `CloudAgent` si attiva se trova la chiave dell'account di servizio. Sincronizza il catalogo, pubblica metadati
  e classifiche, scrive il battito e prende i lavori dalla collezione `jobs`. Si aggancia a `scanner.on_finish`
  e `refresher.on_finish` per sincronizzare al termine di ogni lavoro.
- Sul sito `index.html` carica `/firebase-config.js`, generato dallo script di pubblicazione; in locale il server
  restituisce un file vuoto. Se c'è la configurazione, `app.js` importa `static/cloud.js`, che risponde alle stesse
  chiamate `/api/…` leggendo Firestore con ascolto in tempo reale: l'interfaccia è unica per entrambe le modalità.
  Le azioni del proprietario diventano scritture su Firestore (modifiche, importazione) o lavori in coda (ricerche,
  classifiche, canali).
- Classi sul `body`: `cloud`, più `owner` oppure `viewer`. Gli elementi con classe `owner-only` sono nascosti ai visitatori.

## Database (`app/db.py`)

SQLite in modalità WAL; tutte le scritture passano da un `RLock`, perché la connessione è condivisa tra il thread della ricerca e le richieste HTTP.

| Tabella | Contenuto |
|---|---|
| `channels` | `handle` (es. `@theAIsearch`), nome, URL, `enabled`, ultima ricerca |
| `videos` | id YouTube, canale, titolo, data, miniatura, `status` (`new`/`processing`/`done`/`error`), errore, riassunto, numero di modelli |
| `models` | una riga per modello; i campi lista (`aliases`, `tags`, `modalities_*`, `key_features`, `availability`, `links`) sono JSON |
| `model_sources` | relazione modello ↔ video con `timestamp_sec` |
| `lb_boards` | una riga per classifica: fonte, nome, categoria, metrica, unità, attribuzione, data dei dati, numero di voci |
| `lb_entries` | voci delle classifiche con `norm` (nome normalizzato) e `model_id` (collegamento al catalogo, `NULL` se assente) |
| `deleted_models` | slug e data dei modelli eliminati, per propagare le eliminazioni a importazioni e sincronizzazione |
| `repos` | repository GitHub: chiave `full_name` (`owner/repo` minuscolo), testi di Claude, dati GitHub, `stars_history`, fonti (`from_video`, `from_trending`), preferito e note |
| `repo_sources` | relazione repository ↔ video con `timestamp_sec` |
| `deleted_repos` | repository eliminati |
| `app_state` | stato interno in JSON: `github_trending_at`, `github_ignored`, `hf_trending_at`, `hf_ignored`, `sources_at`, `seen_papers`, `seen_openrouter`, `seen_hn`, `digest` |

Le colonne aggiunte dopo la prima versione (`models.origin`, `models.origin_detail`, `repos.from_lookup`) vengono create
da `db._migrate()` all'avvio.

Al primo avvio viene creato il canale `@theAIsearch`; al riavvio i video rimasti `processing` tornano `new`.

### Regole di unione (`upsert_model`)

1. Ricerca della voce esistente: `existing_slug` suggerito da Claude, poi lo slug del nome, poi i nomi degli alias.
2. **Nuovo modello**: inserito; se lo slug è già occupato da un altro modello viene aggiunto lo sviluppatore.
3. **Modello esistente**:
   - i campi scalari vengono sovrascritti solo con valori non vuoti e diversi da `unknown`;
   - `summary` e `description` vengono sostituiti solo se il nuovo testo è più lungo;
   - le liste vengono unite senza duplicati, i link per URL normalizzato;
   - un nome diverso viene aggiunto agli alias;
   - `starred` e `notes` non vengono mai toccati dall'analisi.

## API REST

| Metodo | Percorso | Descrizione |
|---|---|---|
| GET | `/api/meta` | categorie, licenze, disponibilità, tipi di link, statistiche |
| GET | `/api/models` | tutti i modelli con le fonti (video) |
| PATCH | `/api/models/{id}` | modifica campi (`starred`, `notes`, `category`, `license_type`, …) |
| DELETE | `/api/models/{id}` | elimina un modello |
| GET | `/api/export` | catalogo completo nel [formato di esportazione](#formato-di-esportazione) (download) |
| POST | `/api/import` | unisce un catalogo esportato; restituisce `added`, `updated`, `unchanged`, `deleted`, `skipped_deleted`, `videos`, `channels` |
| GET | `/api/repos` | tutti i repository con fonti, modelli collegati e `stars_per_day` |
| PATCH / DELETE | `/api/repos/{id}` | modifica (`starred`, `notes`, `category`, `kind`, …) / elimina |
| POST | `/api/github/refresh` | tendenze e dati GitHub subito (`409` se c'è una ricerca in corso) |
| GET | `/api/github/status` | stato e log dell'aggiornamento GitHub, data delle ultime tendenze |
| GET | `/api/cloud/status` | collegamento a Firebase: progetto, ultima sincronizzazione, errori, lavoro in corso |
| POST | `/api/cloud/sync` | sincronizza subito con Firestore |
| GET / POST | `/api/channels` | elenco / aggiunta (`{"value": "@canale"}` o URL) |
| PATCH / DELETE | `/api/channels/{id}` | attiva/disattiva, rinomina / rimuove |
| GET | `/api/channels/{id}/latest?limit=20` | ultimi caricamenti del canale (yt-dlp, date dal feed RSS di YouTube) con lo stato di analisi |
| GET / POST | `/api/digest` | riepilogo salvato / ne scrive uno nuovo: `{"days": 7}` |
| GET | `/api/sources/suggested` | canali YouTube consigliati non ancora aggiunti |
| POST | `/api/scan/post` | post o pagine web (o testo incollato): `{"items": [{"url": "…", "text": "…"}]}`, massimo 10 |
| POST | `/api/lookup` | ricerca online di un modello o repository: `{"query": "…", "kind": "model" \| "repo"}` |
| GET | `/api/videos` | video scoperti con stato |
| POST | `/api/scan` | avvia una ricerca: `{"channel_ids"?: [..], "limit"?: n, "force"?: bool}` |
| POST | `/api/scan/videos` | analizza video specifici: `{"urls": ["https://youtu.be/…"]}` |
| POST | `/api/scan/cancel` | annulla la ricerca in corso |
| GET | `/api/scan/status?since=N` | stato e righe di log a partire dall'indice N |
| GET | `/api/leaderboards` | classifiche (senza voci), directory, gruppi, fonti, stato dell'aggiornamento, `aa_key_set` |
| GET | `/api/leaderboards/{id}` | voci di una classifica, con `model_id` e `model_name` se collegate al catalogo |
| POST | `/api/leaderboards/refresh` | avvia l'aggiornamento di tutte le fonti (`409` se già in corso) |
| GET | `/api/leaderboards/status` | stato e log dell'aggiornamento, data dell'ultimo scaricamento |
| GET / PUT | `/api/settings` | impostazioni; `artificial_analysis_api_key` in PUT salva la chiave in `.env` (stringa vuota = rimuovi), in GET compare solo `aa_key_set` |
| GET | `/api/health` | CLI trovata, autenticata, token di lunga durata attivo |

La documentazione interattiva generata da FastAPI è su <http://localhost:8765/docs>.

## Estendere

- **Nuove leaderboard**: per una sola voce nella directory basta aggiungerla a `DIRECTORY`; per importarne i dati vedi [Classifiche](#classifiche-appleaderboardspy). I benchmark nuovi di Epoch entrano da soli nel gruppo «Altri»: per dargli nome, gruppo e descrizione basta una voce in `EPOCH_BENCHMARKS`.
- **Nuove categorie o tipi di link**: aggiungili in `app/taxonomy.py` (etichetta italiana e suggerimento per Claude). Per il colore della categoria aggiungi una tonalità in `CAT_HUES` in `static/app.js`.
- **Altre fonti oltre a YouTube** (blog, newsletter, feed RSS di Hugging Face o arXiv): basta produrre un dizionario con `title`, `description`, `url` e un testo al posto della trascrizione, e passarlo a `build_prompt()` e `run_analysis()`; il resto della pipeline non cambia.
- **Usare l'API Anthropic invece della CLI**: sostituisci `run_analysis()` con una chiamata alla Messages API usando lo stesso `OUTPUT_SCHEMA` come strumento o formato di output strutturato.
