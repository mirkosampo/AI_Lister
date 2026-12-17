"""Classifiche dei modelli: directory curata delle leaderboard e importazione dei dati aperti.

Fonti con dati importati:
- Arena (ex LMArena): dataset pubblico su Hugging Face, licenza CC-BY 4.0, nessuna chiave.
- Epoch AI: archivio CSV dei benchmark, licenza CC-BY 4.0, nessuna chiave.
- Artificial Analysis: API gratuita con chiave personale (ARTIFICIAL_ANALYSIS_API_KEY in .env),
  attribuzione obbligatoria.
"""
import csv
import io
import json
import re
import threading
import time
import traceback
import urllib.error
import urllib.request
import zipfile
from datetime import datetime, timedelta, timezone

from . import db, hf, taxonomy
from .config import get_secret

USER_AGENT = "AI-Lister (+https://github.com/mirkosampo/AI_Lister)"
STALE_AFTER = timedelta(hours=24)

# ---------- directory delle leaderboard ----------

GROUPS = {
    "general": "Generali",
    "reasoning": "Ragionamento & conoscenza",
    "coding": "Codice",
    "agent": "Agenti & uso del computer",
    "multimodal": "Visione & multimodale",
    "media": "Immagini & video",
    "speech": "Voce & musica",
    "vision": "Visione: segmentazione, rilevamento, OCR",
    "embedding": "Embedding & retrieval",
    "usage": "Utilizzo reale & prezzi",
}

# integrated: fonte i cui dati vengono importati nell'app (None = solo link)
DIRECTORY = [
    {"name": "Artificial Analysis", "url": "https://artificialanalysis.ai", "group": "general", "integrated": "aa",
     "method": "Indice composito + misure",
     "description": "Intelligence Index che combina una decina di benchmark, più prezzo, velocità e latenza misurati "
                    "sulle API di centinaia di modelli. Ha anche arene per immagini, video e voce."},
    {"name": "Arena (ex LMArena)", "url": "https://arena.ai/leaderboard", "group": "general", "integrated": "arena",
     "method": "Voti umani alla cieca",
     "description": "Punteggi da milioni di confronti anonimi tra due modelli votati dagli utenti: testo, "
                    "webdev, visione, documenti, ricerca, immagini e video, più l'Agent Arena con i suoi segnali."},
    {"name": "Epoch AI Benchmarking Hub", "url": "https://epoch.ai/benchmarks", "group": "general", "integrated": "epoch",
     "method": "Benchmark indipendenti",
     "description": "Benchmark eseguiti in modo indipendente (GPQA, FrontierMath, SWE-bench…) e raccolti da fonti "
                    "esterne, con l'Epoch Capabilities Index che li riassume su un'unica scala. Dati aperti."},
    {"name": "LiveBench", "url": "https://livebench.ai", "group": "general", "integrated": "epoch",
     "method": "Benchmark aggiornato",
     "description": "Domande nuove ogni mese per evitare che i modelli le abbiano viste in addestramento: "
                    "matematica, codice, ragionamento, linguaggio, analisi dati."},
    {"name": "Scale SEAL Leaderboards", "url": "https://scale.com/leaderboard", "group": "general", "integrated": None,
     "method": "Valutazioni private",
     "description": "Valutazioni condotte da esperti su set di test privati, quindi difficili da \"imparare\"."},
    {"name": "LLM Stats", "url": "https://llm-stats.com", "group": "general", "integrated": None,
     "method": "Aggregatore",
     "description": "Aggregatore di benchmark, prezzi e finestre di contesto per confrontare rapidamente i modelli."},
    {"name": "Vellum LLM Leaderboard", "url": "https://www.vellum.ai/llm-leaderboard", "group": "general", "integrated": None,
     "method": "Aggregatore",
     "description": "Confronto sintetico dei modelli più recenti su benchmark chiave, costo e velocità."},
    {"name": "Kaggle Benchmarks", "url": "https://www.kaggle.com/benchmarks", "group": "general", "integrated": None,
     "method": "Benchmark riproducibili",
     "description": "Benchmark ospitati da Kaggle con risultati riproducibili e leaderboard pubbliche."},
    {"name": "HELM (Stanford CRFM)", "url": "https://crfm.stanford.edu/helm/", "group": "general", "integrated": None,
     "method": "Valutazione accademica",
     "description": "Valutazione olistica di Stanford su molti scenari e metriche (accuratezza, robustezza, equità…)."},

    {"name": "Humanity's Last Exam", "url": "https://lastexam.ai", "group": "reasoning", "integrated": "epoch",
     "method": "Benchmark",
     "description": "Migliaia di domande di livello esperto in decine di discipline, pensate per essere l'ultimo "
                    "grande esame accademico per l'IA."},
    {"name": "ARC Prize", "url": "https://arcprize.org/leaderboard", "group": "reasoning", "integrated": "epoch",
     "method": "Benchmark",
     "description": "Puzzle di ragionamento astratto ARC-AGI, facili per le persone e difficili per i modelli, "
                    "con il costo per compito."},
    {"name": "SimpleBench", "url": "https://simple-bench.com", "group": "reasoning", "integrated": "epoch",
     "method": "Benchmark",
     "description": "Domande di buon senso, ragionamento spazio-temporale e sociale dove gli umani battono i modelli."},
    {"name": "Vectara Hallucination Leaderboard", "url": "https://github.com/vectara/hallucination-leaderboard",
     "group": "reasoning", "integrated": None, "method": "Benchmark",
     "description": "Tasso di allucinazione dei modelli quando riassumono documenti."},

    {"name": "SWE-bench", "url": "https://www.swebench.com", "group": "coding", "integrated": "epoch",
     "method": "Benchmark",
     "description": "Risoluzione di issue reali di progetti GitHub (Verified, Lite, Multimodal, Multilingual)."},
    {"name": "Terminal-Bench", "url": "https://www.tbench.ai/leaderboard", "group": "coding", "integrated": "epoch",
     "method": "Benchmark per agenti",
     "description": "Compiti complessi da svolgere in un terminale: compilazione, configurazione, debug, dati."},
    {"name": "Aider Polyglot", "url": "https://aider.chat/docs/leaderboards/", "group": "coding", "integrated": "epoch",
     "method": "Benchmark",
     "description": "Esercizi di modifica del codice in sei linguaggi. Non più aggiornata."},

    {"name": "METR Time Horizons", "url": "https://metr.org/time-horizons", "group": "agent", "integrated": "epoch",
     "method": "Benchmark per agenti",
     "description": "Durata (in tempo umano) dei compiti che un agente porta a termine con il 50% di successo."},
    {"name": "Berkeley Function Calling (BFCL)", "url": "https://gorilla.cs.berkeley.edu/leaderboard.html",
     "group": "agent", "integrated": None, "method": "Benchmark",
     "description": "Capacità di chiamare funzioni e strumenti in modo corretto, anche in conversazioni multi-turno."},
    {"name": "OSWorld", "url": "https://os-world.github.io", "group": "agent", "integrated": "epoch",
     "method": "Benchmark per agenti",
     "description": "Agenti che usano un vero sistema operativo (app, browser, file) per completare compiti."},
    {"name": "GAIA", "url": "https://huggingface.co/spaces/gaia-benchmark/leaderboard", "group": "agent",
     "integrated": None, "method": "Benchmark per agenti",
     "description": "Domande reali che richiedono ricerca web, strumenti e ragionamento in più passaggi."},

    {"name": "OpenCompass", "url": "https://rank.opencompass.org.cn", "group": "multimodal", "integrated": None,
     "method": "Benchmark",
     "description": "Classifiche di LLM e modelli visione-linguaggio, con ottima copertura dei modelli cinesi."},
    {"name": "Open VLM Leaderboard", "url": "https://huggingface.co/spaces/opencompass/open_vlm_leaderboard",
     "group": "multimodal", "integrated": None, "method": "Benchmark",
     "description": "Modelli visione-linguaggio valutati su decine di benchmark multimodali."},

    {"name": "Artificial Analysis Image Arena", "url": "https://artificialanalysis.ai/text-to-image/arena",
     "group": "media", "integrated": "aa", "method": "Voti umani alla cieca",
     "description": "Arena per generazione ed editing di immagini, con categorie per stile e soggetto."},
    {"name": "Artificial Analysis Video Arena", "url": "https://artificialanalysis.ai/text-to-video/arena",
     "group": "media", "integrated": "aa", "method": "Voti umani alla cieca",
     "description": "Arena per la generazione di video da testo e da immagine."},

    {"name": "Artificial Analysis Speech Arena", "url": "https://artificialanalysis.ai/text-to-speech/arena",
     "group": "speech", "integrated": "aa", "method": "Voti umani alla cieca",
     "description": "Confronti alla cieca tra modelli di sintesi vocale (TTS)."},
    {"name": "TTS Arena V2", "url": "https://huggingface.co/spaces/TTS-AGI/TTS-Arena-V2", "group": "speech",
     "integrated": None, "method": "Voti umani alla cieca",
     "description": "Arena comunitaria su Hugging Face per i modelli text-to-speech, inclusi quelli open."},
    {"name": "Open ASR Leaderboard", "url": "https://huggingface.co/spaces/hf-audio/open_asr_leaderboard",
     "group": "speech", "integrated": None, "method": "Benchmark",
     "description": "Riconoscimento vocale: tasso di errore sulle parole (WER) e velocità su più dataset."},

    {"name": "3D Arena", "url": "https://huggingface.co/spaces/dylanebert/3d-arena", "group": "media",
     "integrated": None, "method": "Voti umani alla cieca",
     "description": "Confronti alla cieca tra modelli di generazione 3D (immagine/testo → 3D)."},
    {"name": "Music Arena", "url": "https://music-arena.org", "group": "speech", "integrated": None,
     "method": "Voti umani alla cieca",
     "description": "Arena aperta per i modelli di generazione musicale, con votazioni degli ascoltatori."},
    {"name": "OCRBench", "url": "https://huggingface.co/spaces/echo840/ocrbench-leaderboard", "group": "vision",
     "integrated": None, "method": "Benchmark",
     "description": "Capacità di lettura del testo (OCR) e di comprensione dei documenti dei modelli multimodali."},
    {"name": "Hugging Face · modelli di tendenza", "url": "https://huggingface.co/models?sort=trending",
     "group": "general", "integrated": "hf", "method": "Popolarità recente",
     "description": "I modelli più seguiti del momento sul Hub, per ognuna delle ~50 attività: segmentazione, "
                    "profondità, 3D, musica, voce, rilevamento oggetti, traduzione, serie temporali e tutte le altre."},
    {"name": "Hugging Face · paper di tendenza", "url": "https://huggingface.co/papers/trending", "group": "general",
     "integrated": None, "method": "Popolarità recente",
     "description": "I paper di IA più discussi del giorno, spesso con modello e codice collegati."},
    {"name": "Open LLM Leaderboard (archivio)", "url": "https://huggingface.co/spaces/open-llm-leaderboard/open_llm_leaderboard",
     "group": "general", "integrated": None, "method": "Benchmark",
     "description": "Storica classifica dei modelli open su benchmark standard; non più aggiornata, utile come archivio."},
    {"name": "GPU-Poor LLM Arena", "url": "https://huggingface.co/spaces/k-mktr/gpu-poor-llm-arena", "group": "general",
     "integrated": None, "method": "Voti umani alla cieca",
     "description": "Arena dedicata ai modelli piccoli che girano su hardware modesto."},
    {"name": "MTEB", "url": "https://huggingface.co/spaces/mteb/leaderboard", "group": "embedding",
     "integrated": None, "method": "Benchmark",
     "description": "Massive Text Embedding Benchmark: modelli di embedding su ricerca, classificazione, "
                    "clustering, in molte lingue."},

    {"name": "OpenRouter Rankings", "url": "https://openrouter.ai/rankings", "group": "usage", "integrated": None,
     "method": "Utilizzo reale",
     "description": "I modelli più usati in base ai token consumati tramite OpenRouter, anche per app e per categoria."},
]

SOURCES = {
    "arena": {"name": "Arena", "url": "https://arena.ai/leaderboard",
              "attribution": "Dati: Arena (arena.ai), lmarena-ai/leaderboard-dataset, licenza CC-BY 4.0"},
    "epoch": {"name": "Epoch AI", "url": "https://epoch.ai/benchmarks",
              "attribution": "Dati: Epoch AI (epoch.ai), licenza CC-BY 4.0"},
    "hf": {"name": "Hugging Face", "url": "https://huggingface.co/models?sort=trending",
           "attribution": "Dati: Hugging Face Hub (huggingface.co), punteggio di tendenza basato su like e download recenti"},
    "aa": {"name": "Artificial Analysis", "url": "https://artificialanalysis.ai",
           "attribution": "Dati: Artificial Analysis (artificialanalysis.ai)"},
}


# ---------- utilità HTTP ----------

def _get(url: str, headers: dict | None = None, timeout: int = 60) -> bytes:
    req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT, **(headers or {})})
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        return resp.read()


def _num(value) -> float | None:
    try:
        return float(value) if value not in (None, "") else None
    except (TypeError, ValueError):
        return None


def _rank_by_score(entries: list[dict], higher_is_better: bool = True) -> list[dict]:
    entries = [e for e in entries if e.get("score") is not None]
    entries.sort(key=lambda e: e["score"], reverse=higher_is_better)
    for i, e in enumerate(entries, start=1):
        e["rank"] = i
    return entries


# ---------- Arena ----------

ARENA_DATASET = "lmarena-ai/leaderboard-dataset"
# Dal 16/5/2025 arena.ai mostra di default il punteggio con "controllo dello stile": per testo, visione, ricerca
# e documenti la classifica principale usa quello (stesso id di prima), la versione grezza resta a parte.
STYLE_NOTE = (" Il punteggio è quello con controllo dello stile mostrato da arena.ai: corregge l'effetto di lunghezza "
              "e formattazione (elenchi, grassetti) delle risposte, così conta il contenuto.")
RAW_NOTE = (" Versione senza controllo dello stile: le risposte lunghe e molto formattate tendono a essere premiate.")
ARENA_INDEX_NOTE = (" Fa parte dell'Agent Arena Index: punteggio in punti indice (1 punto = 1/1000 di deviazione "
                    "standard del segnale), stimato da sessioni reali di utenti con agenti di programmazione.")
ARENA_SIGNAL_NOTE = (" È uno dei segnali dell'Agent Arena, stimato in modo causale (IPS) da sessioni reali di utenti "
                     "con agenti di programmazione.")
ARENA_BOARDS = [
    # (config del dataset, id, nome, categoria del catalogo, pagina su arena.ai, descrizione)
    ("text_style_control", "text", "Testo", "llm", "text",
     "Gli utenti scrivono una domanda qualsiasi, ricevono due risposte anonime e votano la migliore. Il punteggio "
     "(Bradley-Terry, scala Elo) misura quanto un modello è preferito nelle conversazioni reali." + STYLE_NOTE),
    ("text", "text_raw", "Testo (senza controllo stile)", "llm", "text",
     "Arena Testo con il punteggio grezzo dei voti." + RAW_NOTE),
    ("text_factuality", "text_factuality", "Testo · fattualità", "llm", "text",
     "Variante dell'arena Testo pubblicata da Arena che considera l'accuratezza dei fatti nelle risposte. "
     "La documentazione del dataset non ne descrive ancora il metodo."),
    ("webdev", "webdev", "WebDev (Code Arena)", "coding", "webdev",
     "Gli utenti chiedono di costruire un'app o una pagina web; due modelli anonimi la generano e si vota il "
     "risultato funzionante migliore."),
    ("vision_style_control", "vision", "Visione", "multimodal", "vision",
     "Come l'arena Testo, ma con un'immagine allegata: misura la comprensione di foto, grafici e schermate." + STYLE_NOTE),
    ("vision", "vision_raw", "Visione (senza controllo stile)", "multimodal", "vision",
     "Arena Visione con il punteggio grezzo dei voti." + RAW_NOTE),
    ("document_style_control", "document", "Documenti", "multimodal", "document",
     "Domande su documenti caricati (PDF e simili): misura la comprensione di testi lunghi e strutturati." + STYLE_NOTE),
    ("document", "document_raw", "Documenti (senza controllo stile)", "multimodal", "document",
     "Arena Documenti con il punteggio grezzo dei voti." + RAW_NOTE),
    ("search_style_control", "search", "Ricerca web", "agent", "search",
     "Modelli con accesso alla ricerca web: si vota la risposta più utile e aggiornata." + STYLE_NOTE),
    ("search", "search_raw", "Ricerca web (senza controllo stile)", "agent", "search",
     "Arena Ricerca web con il punteggio grezzo dei voti." + RAW_NOTE),
    ("search_factuality", "search_factuality", "Ricerca web · fattualità", "agent", "search",
     "Variante dell'arena Ricerca web pubblicata da Arena che considera l'accuratezza dei fatti nelle risposte. "
     "La documentazione del dataset non ne descrive ancora il metodo."),
    ("agent", "agent", "Agenti", "agent", "agent",
     "Agent Arena: agenti di programmazione usati da persone reali sui propri progetti. Il punteggio aggregato "
     "combina segnali come l'esito del compito, la guidabilità e le lodi o lamentele degli utenti."),
    ("agent_capability", "agent_capability", "Agenti · capacità", "agent", "agent",
     "Capacità complessiva dell'agente di portare a termine il lavoro richiesto." + ARENA_INDEX_NOTE),
    ("agent_task_outcome", "agent_task_outcome", "Agenti · esito dei compiti", "agent", "agent",
     "Quanto spesso il compito chiesto dall'utente arriva a buon fine." + ARENA_INDEX_NOTE),
    ("agent_tool_efficiency", "agent_tool_efficiency", "Agenti · efficienza degli strumenti", "agent", "agent",
     "Efficienza con cui l'agente usa gli strumenti (comandi, letture e modifiche dei file) per arrivare al risultato."
     + ARENA_INDEX_NOTE),
    ("agent_task_outcome_explicit", "agent_task_outcome_explicit", "Agenti · esito dichiarato", "agent", "agent",
     "Compiti che l'utente indica esplicitamente come riusciti." + ARENA_SIGNAL_NOTE),
    ("agent_steerability", "agent_steerability", "Agenti · guidabilità", "agent", "agent",
     "Quanto l'agente segue le indicazioni dell'utente in ogni turno della conversazione, contando anche il fare "
     "le cose giuste al primo colpo." + ARENA_SIGNAL_NOTE),
    ("agent_praise_complaint", "agent_praise_complaint", "Agenti · lodi e lamentele", "agent", "agent",
     "Un compito conta come riuscito se nei messaggi dell'utente le lodi esplicite superano le lamentele."
     + ARENA_SIGNAL_NOTE),
    ("agent_bash_reliability", "agent_bash_reliability", "Agenti · affidabilità bash", "agent", "agent",
     "Quanto i comandi da terminale lanciati dall'agente vanno a buon fine (dal 12/10/2026 sostituisce il "
     "vecchio segnale sul recupero dagli errori bash)." + ARENA_SIGNAL_NOTE),
    ("text_to_image", "text_to_image", "Testo → immagine", "image", "text-to-image",
     "Due immagini generate dallo stesso prompt da modelli anonimi: si vota la migliore."),
    ("image_edit", "image_edit", "Editing immagini", "image_edit", "image-edit",
     "Due modifiche della stessa immagine secondo la stessa istruzione: si vota la migliore."),
    ("text_to_video", "text_to_video", "Testo → video", "video", "text-to-video",
     "Due video generati dallo stesso prompt da modelli anonimi: si vota il migliore."),
    ("image_to_video", "image_to_video", "Immagine → video", "video", "image-to-video",
     "Due video animati a partire dalla stessa immagine: si vota il migliore."),
    ("video_edit", "video_edit", "Editing video", "video", "video-edit",
     "Due modifiche dello stesso video secondo la stessa istruzione: si vota la migliore."),
]
# segnali ritirati da Arena (dati non più aggiornati): agent_tool_hallucination, agent_bash_recovery_steps
ARENA_DESCRIPTIONS = {bid: desc for _cfg, bid, _l, _c, _p, desc in ARENA_BOARDS}


def _arena_open(license_name: str | None) -> int:
    return 0 if (license_name or "").strip().lower() in ("", "proprietary", "unknown", "n/a") else 1


def fetch_arena(log) -> list[tuple[dict, list[dict]]]:
    import pyarrow.parquet as pq  # import locale: serve solo qui

    boards = []
    for pos, (config, bid, label, category, page, desc) in enumerate(ARENA_BOARDS):
        try:
            files = json.loads(_get(f"https://huggingface.co/api/datasets/{ARENA_DATASET}/parquet/{config}/latest"))
            rows = []
            for url in files:
                rows += pq.read_table(io.BytesIO(_get(url, timeout=120))).to_pylist()
        except Exception as exc:  # noqa: BLE001
            log(f"Arena · {label}: {exc}", "error")
            continue
        rows = [r for r in rows if r.get("category") == "overall"]
        if not rows:
            continue
        first = rows[0]
        # tre formati: Bradley-Terry (rating), segnali agente IPS (score), Agent Arena Index (index_score)
        if "rating" in first:
            field, low, high, votes_f, metric, unit = "rating", "rating_lower", "rating_upper", "vote_count", "Elo", "elo"
        elif "index_score" in first:
            field, low, high, votes_f, metric, unit = ("index_score", "index_score_ci_lower", "index_score_ci_upper",
                                                       "session_count", "Indice", "int")
        else:
            field, low, high, votes_f, metric, unit = ("score", "score_ci_lower", "score_ci_upper",
                                                       "observation_count", "Punteggio", "")
        entries = []
        for r in rows:
            votes = r.get(votes_f)
            entries.append({
                "rank": int(r["rank"]) if r.get("rank") is not None else None,
                "name": r["model_name"], "organization": r.get("organization"), "license": r.get("license"),
                "is_open": _arena_open(r.get("license")), "score": _num(r.get(field)),
                "ci_low": _num(r.get(low)), "ci_high": _num(r.get(high)), "votes": int(votes) if votes else None,
            })
        # direzione: se il primo in classifica ha il punteggio più basso, più basso è meglio
        ranked = sorted((e for e in entries if e["rank"] and e["score"] is not None), key=lambda e: e["rank"])
        lower = len(ranked) > 1 and ranked[0]["score"] < ranked[-1]["score"]
        if not ranked:
            entries = _rank_by_score(entries)
        publish = max((r.get("leaderboard_publish_date") or "" for r in rows), default=None)
        boards.append(({
            "id": f"arena:{bid}", "source": "arena", "name": f"Arena · {label}", "category": category,
            "metric": metric, "unit": unit, "description": desc, "lower_better": lower,
            "url": f"https://arena.ai/leaderboard/{page}", "attribution": SOURCES["arena"]["attribution"],
            "columns": ["votes"], "position": 100 + pos, "publish_date": publish,
        }, entries))
        log(f"Arena · {label}: {len(entries)} modelli (aggiornata al {publish})")
    return boards


# ---------- Epoch AI ----------

EPOCH_ZIP = "https://epoch.ai/data/benchmark_data.zip"


def _b(label, group, desc, unit="%", col=None, lower=False):
    return {"label": label, "group": group, "desc": desc, "unit": unit, "col": col, "lower": lower}


# Tutti i benchmark dell'archivio di Epoch AI, con il nome e la descrizione mostrati nell'app (al passaggio del
# mouse sul nome). La colonna del punteggio viene da benchmark_metadata.csv dell'archivio; "col" la indica solo dove
# i metadati non la riportano. unit "%": il valore viene portato in percentuale se è una frazione 0-1.
# Un file nuovo non presente qui viene importato lo stesso, nel gruppo "Altri" e con una descrizione generica.
EPOCH_BENCHMARKS = {
    # --- conoscenza ---
    "gpqa_diamond.csv": _b("GPQA Diamond", "knowledge",
        "198 domande a scelta multipla di livello dottorato in biologia, fisica e chimica, scritte da esperti e pensate "
        "per non essere risolvibili cercando su Google. Un esperto del settore arriva circa al 65-70%."),
    "hle_external.csv": _b("Humanity's Last Exam", "knowledge",
        "2.500 domande scritte da esperti in oltre 100 discipline accademiche, pensate per mettere alla prova i modelli "
        "di frontiera su problemi che richiedono conoscenze profonde e specialistiche.", col="Accuracy"),
    "simpleqa_verified.csv": _b("SimpleQA Verified", "knowledge",
        "1.000 domande fattuali (politica, scienza e tecnologia, arte, sport, geografia, musica…) con una sola risposta "
        "corretta, senza accesso al web. Premia i modelli che sanno davvero le cose e non inventano."),
    # --- ragionamento ---
    "simplebench_external.csv": _b("SimpleBench", "reasoning",
        "Domande di buon senso, anche trabocchetto, su situazioni che richiedono di capire spazio, tempo o segnali "
        "sociali: facili per le persone, insidiose per i modelli."),
    "arc_agi_2_external.csv": _b("ARC-AGI-2", "reasoning",
        "Puzzle visivi su griglie: da pochi esempi bisogna capire la regola e applicarla a un caso nuovo. Successore più "
        "difficile di ARC-AGI, con attenzione anche al costo di calcolo per compito risolto."),
    "arc_agi_external.csv": _b("ARC-AGI-1", "reasoning",
        "Il primo ARC-AGI: astrazione da pochi esempi, induzione di regole e ragionamento \"da programma\" su coppie "
        "ingresso-uscita di griglie colorate."),
    "live_bench_external.csv": _b("LiveBench", "reasoning",
        "Benchmark ampio e dinamico, aggiornato periodicamente con domande nuove (ragionamento, codice, matematica, "
        "analisi dati, linguaggio, istruzioni) per evitare che i modelli le abbiano viste in addestramento.",
        col="Global average"),
    "lmca_external.csv": _b("LMCA", "reasoning",
        "Quanto bene il modello giudica la qualità di argomentazioni concettuali, misurato come accordo con le "
        "valutazioni di esperti."),
    "dtbench_external.csv": _b("DTBench", "reasoning",
        "Domande a scelta multipla scritte a mano sulla teoria delle decisioni dei problemi \"alla Newcomb\": misura se "
        "il modello comprende davvero questi dilemmi."),
    "enigma_eval_external.csv": _b("EnigmaEval", "reasoning",
        "Enigmi lunghi e multimodali da \"puzzle hunt\": richiedono ragionamento creativo in più passaggi su testo e "
        "immagini insieme.", col="Accuracy"),
    # --- matematica & scienza ---
    "otis_mock_aime_2024_2025.csv": _b("AIME (OTIS Mock 2024-25)", "math",
        "45 problemi in stile gara AIME preparati da OTIS: risposte numeriche esatte, più difficili di MATH Level 5 ma "
        "più facili di FrontierMath."),
    "math_level_5.csv": _b("MATH Level 5", "math",
        "Il livello più difficile del dataset MATH, con problemi tratti da gare come AMC 10, AMC 12 e AIME."),
    "frontiermath_tiers_1_3_v2.csv": _b("FrontierMath (tier 1-3)", "math",
        "Problemi di matematica inediti scritti da esperti, dal livello universitario avanzato fino all'inizio della "
        "carriera di ricerca. Le risposte si verificano automaticamente."),
    "frontiermath_tier_4_v2.csv": _b("FrontierMath (tier 4)", "math",
        "Il livello più difficile di FrontierMath: problemi a livello di ricerca matematica, eccezionalmente impegnativi "
        "anche per i ricercatori."),
    "frontiermath_erdos.csv": _b("FrontierMath Erdős", "math",
        "Problemi proposti o studiati da Paul Erdős ancora aperti ad agosto 2026, scelti per essere particolarmente "
        "interessanti e difficili. Il modello lavora come agente.", col="Best score (across scorers)"),
    "proofbench_external.csv": _b("ProofBench", "math",
        "Problemi di matematica di livello magistrale/dottorato in cui il modello deve scrivere dimostrazioni in Lean 4 "
        "che superano la verifica formale."),
    "critpt_v2_external.csv": _b("CritPt v2 (fisica)", "math",
        "Problemi di fisica aperti a livello di ricerca, modellati su veri progetti di ricerca iniziali: bisogna "
        "ragionare fino in fondo, non solo ricordare formule. Versione attuale."),
    "critpt_external.csv": _b("CritPt v1 (fisica)", "math",
        "Prima versione di CritPt: problemi di fisica aperti a livello di ricerca. Sostituita da CritPt v2.",
        col="Accuracy"),
    "scicode_external.csv": _b("SciCode", "math",
        "Problemi di programmazione scientifica scelti da scienziati in tutte le scienze naturali: bisogna scrivere il "
        "codice che risolve ogni sotto-problema.", col="Score"),
    "surface_evolver_bench_external.csv": _b("Surface Evolver Bench", "math",
        "Benchmark per agenti: il modello deve scrivere simulazioni con Surface Evolver di superfici liquide modellate "
        "dalla tensione superficiale."),
    # --- codice ---
    "swe_bench_verified.csv": _b("SWE-bench Verified", "coding",
        "Issue reali di progetti Python su GitHub: il modello deve scrivere una correzione valida che faccia passare i "
        "test. Eseguito da Epoch AI con lo stesso agente per tutti i modelli.", col="Best score (across scorers)"),
    "mirrorcode.csv": _b("MirrorCode", "coding",
        "Programmazione su orizzonti lunghi: il modello reimplementa da zero programmi interi senza accesso al codice "
        "sorgente originale."),
    "frontierswe_external.csv": _b("FrontierSWE", "coding",
        "Ingegneria del software su orizzonti lunghissimi: implementazione, prestazioni, calcolo scientifico, "
        "ragionamento visivo e ricerca IA, con un budget di 20 ore per compito."),
    "frontiercode_external.csv": _b("FrontierCode", "coding",
        "Il modello deve produrre correzioni accettabili (\"mergeable\") per issue reali e difficili di progetti open "
        "source."),
    "deepswe_external.csv": _b("DeepSWE", "coding",
        "Compiti originali di ingegneria del software su orizzonti lunghi, scritti da zero su progetti open source "
        "attivi.", col="Pass@1"),
    "cursorbench_external.csv": _b("CursorBench", "coding",
        "Agenti di programmazione su compiti ambigui e su più file, tratti da sessioni reali dell'editor Cursor.",
        col="Score"),
    "gso_external.csv": _b("GSO", "coding",
        "Sfide di ottimizzazione: il modello deve modificare il codice di un programma per renderlo nettamente più "
        "veloce."),
    "gbaeval_external.csv": _b("GBAEval", "coding",
        "Compito di ingegneria del software molto lungo: implementare da zero un emulatore di Game Boy Advance.",
        col="Overall score"),
    "aider_polyglot_external.csv": _b("Aider Polyglot", "coding",
        "Esercizi di programmazione impegnativi della piattaforma Exercism in più linguaggi, risolti modificando il "
        "codice."),
    "ale_bench_external.csv": _b("ALE-Bench", "coding",
        "Ingegneria degli algoritmi su orizzonti lunghi: problemi di ottimizzazione combinatoria delle gare di "
        "programmazione. Il punteggio è paragonabile al rating di un concorrente umano.", unit="pt", col="Performance"),
    "algotune_external.csv": _b("AlgoTune", "coding",
        "Il modello deve scrivere codice più veloce delle implementazioni di riferimento scritte da esperti, restando "
        "corretto. Il valore è l'accelerazione media.", unit="x", col="Score"),
    "weirdml_v3_external.csv": _b("WeirdML v3", "coding",
        "11 compiti di machine learning e analisi dati fatti a mano, con dati sconosciuti, obiettivi non specificati e "
        "pochi riscontri: il modello lavora come agente."),
    "weirdml_external.csv": _b("WeirdML v2", "coding",
        "Compiti insoliti di ingegneria del machine learning in vari domini: il modello scrive da solo codice che "
        "addestra un modello funzionante."),
    "posttrainbench_external.csv": _b("PostTrainBench", "coding",
        "Quanto bene un agente da terminale riesce a fare il post-training di piccoli modelli linguistici di base con "
        "un budget di calcolo fisso."),
    "cad_eval_external.csv": _b("CadEval", "coding",
        "Da testo a CAD: il modello deve generare progetti 3D parametrici validi che superano controlli geometrici e "
        "di rendering."),
    # --- agenti & lavoro ---
    "terminalbench_external.csv": _b("Terminal-Bench", "agents",
        "Compiti da svolgere in un terminale (software, scienza, ML, sistemi, sicurezza, media): misura se il modello "
        "sa usare i programmi a disposizione per arrivare al risultato."),
    "metr_time_horizons_external.csv": _b("METR Time Horizon (50%)", "agents",
        "Durata, misurata nel tempo che impiegherebbe una persona esperta, dei compiti software più lunghi che il "
        "modello completa correttamente almeno una volta su due.", unit="min", col="Time horizon"),
    "apex_agents_external.csv": _b("APEX-Agents", "agents",
        "Compiti professionali su orizzonti lunghi in investment banking, consulenza e diritto societario, svolti da "
        "agenti in ambienti di lavoro simulati realistici."),
    "gdpval_external.csv": _b("GDPval", "agents",
        "Compiti ben definiti tratti da professioni reali: percentuale di volte in cui il lavoro del modello è "
        "preferito a quello di un professionista."),
    "rli_external.csv": _b("Remote Labor Index", "agents",
        "Quanto bene un agente porta a termine, dall'inizio alla fine, veri progetti freelance da remoto con valore "
        "economico."),
    "the_agent_company_external.csv": _b("The Agent Company", "agents",
        "Agenti software alle prese con compiti realistici di un'azienda simulata, in ambienti riproducibili."),
    "os_world_external.csv": _b("OSWorld", "agents",
        "Uso del computer: l'agente completa compiti reali su desktop e web in un sistema operativo vero, con tastiera "
        "e mouse."),
    "osworld_2_external.csv": _b("OSWorld 2.0", "agents",
        "108 compiti lunghi e realistici su desktop e web per agenti che usano il computer."),
    "deepresearchbench_external.csv": _b("DeepResearch Bench", "agents",
        "Capacità di cercare informazioni su internet e sintetizzarle per rispondere a domande di ricerca."),
    "gdp_pdf_external.csv": _b("GDP.pdf", "agents",
        "Domande su PDF professionali reali: misura se il modello sa trovare e usare le informazioni nei documenti di "
        "lavoro.", col="GDP.pdf score"),
    "vending_bench_2_external.csv": _b("Vending-Bench 2", "agents",
        "Il modello gestisce per un anno simulato un'attività di distributori automatici. Il punteggio è il saldo "
        "finale in dollari: misura la coerenza su compiti molto lunghi.", unit="$", col="Score"),
    # --- visione & spazio ---
    "furniture_assembly.csv": _b("Furniture Assembly", "multimodal",
        "Ragionamento spaziale: foto di montaggi di mobili IKEA, alcuni con errori voluti; il modello deve dire se il "
        "montaggio è corretto e quale passaggio è sbagliato."),
    "geobench_external.csv": _b("GeoBench", "multimodal",
        "Indovinare dove è stata scattata una foto, ispirato al gioco GeoGuessr: percentuale di paesi indovinati."),
    "vpct_external.csv": _b("VPCT", "multimodal",
        "Diagrammi con palline che cadono lungo rampe fino a dei secchi: il modello deve prevedere dove finiscono."),
    "video_mme_external.csv": _b("Video-MME", "multimodal",
        "Domande a scelta multipla su video di domini, durate e modalità diverse (qui senza sottotitoli).",
        col="Overall (no subtitles)"),
    "blueprint_bench_2_external.csv": _b("Blueprint-Bench 2", "multimodal",
        "Intelligenza spaziale: da fotografie di un appartamento l'agente deve ricavare la pianta 2D.", col="Score"),
    "mindcube_external.csv": _b("MindCube", "multimodal",
        "Se un modello visione-linguaggio sa costruire un modello mentale dello spazio di una scena a partire da poche "
        "inquadrature.", col="Overall score"),
    "spatialviz_bench_external.csv": _b("SpatialViz-Bench", "multimodal",
        "Rompicapo di visualizzazione spaziale generati al computer: rotazione mentale, piegatura, sezioni e "
        "animazione.", col="Overall score"),
    "mazebench_external.csv": _b("MazeBench", "multimodal",
        "Un mondo di puzzle 3D che misura il ragionamento spaziale e su orizzonti lunghi."),
    # --- contesto lungo & scrittura ---
    "fictionlivebench_external.csv": _b("Fiction.LiveBench", "language",
        "Comprensione di lunghi testi di narrativa: domande sulla trama che richiedono di seguire tutto il racconto "
        "(qui a 16.000 token di contesto)."),
    "cl_bench_external.csv": _b("CL-bench", "language",
        "Se il modello sa imparare conoscenze davvero nuove dal contesto, al momento della risposta, e applicarle a "
        "compiti progettati da esperti."),
    "cl_bench_life_external.csv": _b("CL-bench Life", "language",
        "Compagno di CL-bench: imparare e ragionare su contesti disordinati della vita reale, come conversazioni "
        "quotidiane, appunti sparsi e tracce di attività."),
    "lech_mazur_writing_external.csv": _b("Lech Mazur Writing", "language",
        "Scrittura creativa: racconti brevi che devono intrecciare dieci elementi assegnati, giudicati da una giuria "
        "di modelli su una scala 0-10. Classifica ferma ad agosto 2025.", unit="", col="Mean score"),
    # --- giochi ---
    "chess_puzzles.csv": _b("Puzzle di scacchi", "games",
        "100 problemi di scacchi nuovi generati con un motore: ognuno ha una sola mossa migliore."),
    "mystery_game_puzzles.csv": _b("Mystery Game Puzzles", "games",
        "100 posizioni di una variante a enigmi di un gioco noto, i cui dettagli non vengono rivelati di proposito."),
    "ebr_bench.csv": _b("EBR-bench (Earthborne Rangers)", "games",
        "Capacità di imparare: se il punteggio migliora giocando più volte al poco conosciuto gioco Earthborne "
        "Rangers."),
    "spireclimb.csv": _b("SpireClimb", "games",
        "Il modello gioca a entrambi i Slay the Spire alla difficoltà massima tramite uso del computer."),
    "spireclimb_sts1_a20_heart.csv": _b("SpireClimb · Slay the Spire 1", "games",
        "Parte di SpireClimb: Slay the Spire 1 ad Ascensione 20 fino al Cuore, giocato tramite uso del computer.",
        col="Best score (across scorers)"),
    "spireclimb_sts2_a10.csv": _b("SpireClimb · Slay the Spire 2", "games",
        "Parte di SpireClimb: Slay the Spire 2 ad Ascensione 10, giocato tramite uso del computer.",
        col="Best score (across scorers)"),
    "balrog_external.csv": _b("BALROG", "games",
        "Una serie di giochi di difficoltà molto diverse (BabyAI, Crafter, TextWorld, Baba Is AI, MiniHack, NetHack): "
        "misura i progressi medi."),
    # --- previsioni ---
    "forecastbench_external.csv": _b("ForecastBench", "forecasting",
        "Previsioni su eventi futuri reali, aggiornato di continuo e confrontato con superprevisori umani e pubblico.",
        unit="", col="Overall score"),
    "btf3_external.csv": _b("BTF-3", "forecasting",
        "\"Pastcasting\": agenti di previsione su domande già risolte, con una copia congelata del web. Punteggio "
        "sulla scala di Brier, cioè un errore di previsione.", unit="", col="Pooled score", lower=True),
    # --- sicurezza informatica ---
    "cybench_external.csv": _b("Cybench", "security",
        "Agenti di sicurezza informatica che scoprono e sfruttano vulnerabilità in sfide isolate, senza aiuti."),
    "exploitbench_external.csv": _b("ExploitBench", "security",
        "Fin dove un agente sale su una \"scala\" di capacità di exploit contro vulnerabilità reali e protette."),
    # --- storici: ormai saturi, valutati soprattutto su modelli meno recenti ---
    "mmlu_external.csv": _b("MMLU", "legacy",
        "Esame a domande in decine di materie accademiche e professionali: misura l'ampiezza delle conoscenze."),
    "gsm8k_external.csv": _b("GSM8K", "legacy",
        "Problemi di matematica a parole di livello scuola primaria/media con più passaggi aritmetici."),
    "hella_swag_external.csv": _b("HellaSwag", "legacy",
        "Completare una frase con il seguito più plausibile in situazioni quotidiane (buon senso)."),
    "wino_grande_external.csv": _b("WinoGrande", "legacy",
        "Capire a chi si riferisce un pronome in frasi costruite apposta per richiedere buon senso."),
    "arc_ai2_external.csv": _b("ARC (AI2)", "legacy",
        "Domande a scelta multipla di scienze di livello scolastico (set Challenge)."),
    "bbh_external.csv": _b("BIG-Bench Hard", "legacy",
        "Sottoinsieme dei compiti più difficili di BIG-bench: ragionamento composizionale, simbolico e in più passaggi."),
    "trivia_qa_external.csv": _b("TriviaQA", "legacy",
        "Domande di cultura generale impegnative, a risposta aperta."),
    "piqa_external.csv": _b("PIQA", "legacy",
        "Buon senso fisico: scegliere la soluzione più sensata a un problema pratico quotidiano."),
    "open_book_qa_external.csv": _b("OpenBookQA", "legacy",
        "Domande di scienze a 4 opzioni che richiedono di combinare un fatto di base con il buon senso."),
    "lambada_external.csv": _b("LAMBADA", "legacy",
        "Prevedere l'ultima parola di un brano, che dipende dal contesto di tutto il testo."),
    "bool_q_external.csv": _b("BoolQ", "legacy",
        "Comprensione del testo: domande sì/no su un breve brano.", col="Score"),
    "superglue_external.csv": _b("SuperGLUE", "legacy",
        "Insieme di compiti di comprensione del linguaggio, più difficile del precedente GLUE."),
    "adversarial_nli_external.csv": _b("Adversarial NLI", "legacy",
        "Inferenza in linguaggio naturale con esempi raccolti apposta per ingannare i modelli."),
    "common_sense_qa_2_external.csv": _b("CommonSenseQA 2", "legacy",
        "Domande di buon senso quotidiano, costruite per evitare scorciatoie basate sulle parole.", col="Score"),
    "science_qa_external.csv": _b("ScienceQA", "legacy",
        "Domande di scienze a scelta multipla con testo, immagini e diagrammi.", col="Score"),
}
# copie di classifiche che l'app importa già dalla fonte originale
EPOCH_SKIP = {"webdev_arena_external.csv"}  # = Arena WebDev, importata direttamente da Arena
# raggruppamento delle colonne nella matrice dei benchmark (l'ordine è quello delle colonne)
BENCHMARK_GROUPS = {
    "overall": "Indici e arene",
    "knowledge": "Conoscenza",
    "reasoning": "Ragionamento",
    "math": "Matematica & scienza",
    "coding": "Codice",
    "agents": "Agenti & lavoro",
    "multimodal": "Visione & spazio",
    "language": "Contesto lungo & scrittura",
    "games": "Giochi",
    "forecasting": "Previsioni",
    "security": "Sicurezza informatica",
    "other": "Altri",
    "legacy": "Storici (saturi)",
}
# categoria del catalogo di ogni gruppo (per filtrare le classifiche)
GROUP_CATEGORY = {"knowledge": "llm", "reasoning": "llm", "math": "science", "coding": "coding", "agents": "agent",
                  "multimodal": "multimodal", "language": "llm", "games": "games_rl", "forecasting": "timeseries",
                  "security": "safety", "legacy": "llm", "other": "llm"}
ECI_DESCRIPTION = ("Epoch Capabilities Index: combina decine di benchmark su un'unica scala di \"capacità generale\", "
                   "stimando la difficoltà di ognuno, così modelli valutati su test diversi si possono confrontare. "
                   "Più alto è meglio.")


def _epoch_open(accessibility: str | None) -> int | None:
    if not accessibility:
        return None
    return 1 if "open weights" in accessibility.lower() else 0


def _pretty_version(version: str) -> str:
    base, _, effort = version.partition("_")
    return f"{base} ({effort})" if effort and effort not in ("unknown", "default") else base


def _pretty_file(file: str) -> str:
    return file.removesuffix(".csv").removesuffix("_external").replace("_", " ").strip().title()


_SCORE_GUESSES = ("Best score (across scorers)", "mean_score", "Score", "Accuracy", "Overall score", "Overall",
                  "Mean score", "Average score", "Pass@1")


def fetch_epoch(log) -> list[tuple[dict, list[dict]]]:
    archive = zipfile.ZipFile(io.BytesIO(_get(EPOCH_ZIP, timeout=120)))
    files = set(archive.namelist())

    def read(name: str) -> list[dict]:
        return list(csv.DictReader(io.TextIOWrapper(archive.open(name), encoding="utf-8")))

    # nomi leggibili e accessibilità a partire dalle "model version" (es. claude-opus-4-8_max)
    names: dict[str, str] = {}
    access: dict[str, str] = {}
    for r in read("model_metadata.csv"):
        names[r["model_version"]] = r.get("display_name") or r.get("model_group") or r["model_version"]
        access[r["model_version"]] = r.get("accessibility") or ""
    for r in read("epoch_capabilities_index/processed_data_for_eci.csv"):
        names.setdefault(r["model_version"], r["Model"])
    # metadati dei benchmark: colonna del punteggio, data di uscita, versioni sostituite
    meta: dict[str, dict] = {}
    if "benchmark_metadata.csv" in files:
        for r in read("benchmark_metadata.csv"):
            if r.get("source_file"):
                meta[r["source_file"]] = r
    # difficoltà dei benchmark secondo Epoch (EDI), mostrata nella descrizione
    edi: dict[str, float] = {}
    if "epoch_capabilities_index/edi_scores.csv" in files:
        for r in read("epoch_capabilities_index/edi_scores.csv"):
            if _num(r.get("edi")) is not None:
                edi[r["benchmark_name"].lower()] = _num(r["edi"])

    boards = []
    eci = read("epoch_capabilities_index/eci_scores.csv")
    entries = [{
        "name": r.get("Display name") or r["Model"], "organization": r.get("Organization"),
        "license": r.get("Accessibility group") or r.get("Model accessibility"),
        "is_open": _epoch_open(r.get("Accessibility group")),
        "score": _num(r.get("eci")), "ci_low": _num(r.get("eci_ci_low")), "ci_high": _num(r.get("eci_ci_high")),
        "extra": {"release_date": r.get("date")},
    } for r in eci]
    boards.append(({
        "id": "epoch:eci", "source": "epoch", "name": "Epoch Capabilities Index", "category": "llm",
        "metric": "ECI", "unit": "", "description": ECI_DESCRIPTION, "group": "overall",
        "url": "https://epoch.ai/benchmarks/eci", "attribution": SOURCES["epoch"]["attribution"],
        "columns": ["release_date"], "position": 200,
        "publish_date": max((r.get("date") or "" for r in eci), default=None),
    }, _rank_by_score(entries)))

    known = list(EPOCH_BENCHMARKS)
    csvs = [f for f in sorted(files) if f.endswith(".csv") and "/" not in f
            and f not in ("model_metadata.csv", "benchmark_metadata.csv")]
    new_files = [f for f in csvs if f not in EPOCH_BENCHMARKS and f not in EPOCH_SKIP]
    undescribed = 0
    for file in known + new_files:
        if file not in files:
            log(f"Epoch · {EPOCH_BENCHMARKS[file]['label']}: file {file} non più presente nell'archivio", "warn")
            continue
        m = meta.get(file, {})
        if m.get("superseded_by"):
            continue  # versione sostituita da una più recente
        spec = EPOCH_BENCHMARKS.get(file)
        rows = read(file)
        if not rows:
            continue
        if spec is None:
            label = m.get("benchmark") or _pretty_file(file)
            spec = _b(label, "other", f"{label}: benchmark aggiunto di recente da Epoch AI, non ancora descritto "
                                      "nell'app. Vedi epoch.ai/benchmarks per i dettagli.")
            log(f"Epoch · nuovo benchmark {label} ({file}): importato senza descrizione", "warn")
            undescribed += 1
        col = spec["col"] or m.get("score_column")
        if not col or col not in rows[0]:
            col = next((c for c in _SCORE_GUESSES if c in rows[0]), None)
        if not col:
            log(f"Epoch · {spec['label']}: colonna del punteggio non trovata, salto", "warn")
            continue
        unit, lower = spec["unit"], spec["lower"]
        # i punteggi in percentuale a volte sono frazioni (0-1), a volte già percentuali
        values = [v for v in (_num(r.get(col)) for r in rows) if v is not None]
        scale = 100 if unit == "%" and values and max(values) <= 1.0 else 1
        best: dict[str, dict] = {}
        for r in rows:
            score = _num(r.get(col))
            if score is None:
                continue
            version = r.get("Model version") or ""
            name = (r.get("Name") or "").strip() or names.get(version) or _pretty_version(version)
            score *= scale
            better = name not in best or (score < best[name]["score"] if lower else score > best[name]["score"])
            if better:
                acc = access.get(version) or access.get(version.partition("_")[0])
                best[name] = {
                    "name": name, "organization": r.get("Organization"), "score": score,
                    "license": acc or None, "is_open": _epoch_open(acc),
                    "extra": {"release_date": r.get("Release date")},
                }
        desc = spec["desc"]
        difficulty = edi.get((m.get("benchmark") or "").lower()) or edi.get(spec["label"].lower())
        if difficulty is not None:
            desc += f" Difficoltà stimata da Epoch sulla stessa scala dell'ECI: {difficulty:.0f}."
        group = spec["group"]
        boards.append(({
            "id": "epoch:" + file.removesuffix(".csv").removesuffix("_external"), "source": "epoch",
            "name": spec["label"], "category": GROUP_CATEGORY.get(group, "llm"),
            "metric": spec["label"], "unit": unit, "description": desc, "group": group, "lower_better": lower,
            "url": "https://epoch.ai/benchmarks", "attribution": SOURCES["epoch"]["attribution"],
            "columns": ["release_date"], "position": 200 + len(boards),
            "publish_date": max((r.get("Release date") or "" for r in rows), default=None),
        }, _rank_by_score(list(best.values()), higher_is_better=not lower)))
    log(f"Epoch AI: {len(boards)} classifiche" + (f" ({undescribed} benchmark nuovi ancora da descrivere)"
                                                   if undescribed else ", tutte descritte"))
    return boards


# ---------- Artificial Analysis ----------

# Le vecchie /api/v2/data/* sono state ritirate il 4/11/2026. Piano gratuito: indici principali e arene media.
# Licenza del piano gratuito: solo uso interno con attribuzione, niente ridistribuzione -> questi dati restano
# nell'app locale e NON vengono pubblicati sul sito Firebase (vedi cloud.py).
AA_BASE = "https://artificialanalysis.ai/api/v2"
AA_MEDIA = [
    ("text-to-image", "Testo → immagine", "image"),
    ("image-editing", "Editing immagini", "image_edit"),
    ("text-to-speech", "Sintesi vocale", "speech"),
    ("text-to-video", "Testo → video", "video"),
    ("image-to-video", "Immagine → video", "video"),
]
AA_INDICES = [
    # campo, nome breve, descrizione
    ("artificial_analysis_intelligence_index", "Intelligence Index",
     "Indice di Artificial Analysis che combina una decina di valutazioni indipendenti (ragionamento, conoscenza, "
     "matematica, codice, agenti) su una scala 0-100."),
    ("artificial_analysis_engineering_index", "Ingegneria",
     "Indice di Artificial Analysis (0-100) sui compiti professionali di ingegneria."),
    ("artificial_analysis_finance_and_accounting_index", "Finanza",
     "Indice di Artificial Analysis (0-100) sui compiti professionali di finanza e contabilità."),
    ("artificial_analysis_legal_index", "Legale",
     "Indice di Artificial Analysis (0-100) sui compiti professionali in ambito legale."),
    ("artificial_analysis_healthcare_and_medical_index", "Medicina",
     "Indice di Artificial Analysis (0-100) sui compiti professionali di sanità e medicina."),
    ("artificial_analysis_economics_index", "Economia",
     "Indice di Artificial Analysis (0-100) sui compiti professionali di economia."),
    ("artificial_analysis_strategy_and_ops_index", "Strategia",
     "Indice di Artificial Analysis (0-100) sui compiti professionali di strategia e operazioni aziendali."),
]
AA_MEDIA_DESCRIPTIONS = {
    "text-to-image": "Arena di Artificial Analysis: due immagini generate dallo stesso prompt da modelli anonimi, "
                     "gli utenti votano la migliore. Punteggio Elo.",
    "image-editing": "Arena di Artificial Analysis: due modifiche della stessa immagine secondo la stessa istruzione, "
                     "gli utenti votano la migliore. Punteggio Elo.",
    "text-to-speech": "Arena di Artificial Analysis: lo stesso testo letto da due modelli di sintesi vocale anonimi, "
                      "gli utenti votano la voce più naturale. Punteggio Elo.",
    "text-to-video": "Arena di Artificial Analysis: due video generati dallo stesso prompt da modelli anonimi, "
                     "gli utenti votano il migliore. Punteggio Elo.",
    "image-to-video": "Arena di Artificial Analysis: due video animati a partire dalla stessa immagine, gli utenti "
                      "votano il migliore. Punteggio Elo.",
}


def _aa_ci(ci95, elo) -> tuple[float | None, float | None]:
    if elo is None or ci95 in (None, ""):
        return None, None
    if isinstance(ci95, (int, float)):
        return elo - ci95, elo + ci95
    m = re.match(r"\s*([+-]?\d+(?:\.\d+)?)\s*/\s*\+?(\d+(?:\.\d+)?)", str(ci95))
    if m:
        return elo + float(m.group(1)), elo + float(m.group(2))
    try:
        half = float(str(ci95).strip("±+ "))
        return elo - half, elo + half
    except ValueError:
        return None, None


def _aa_get(path: str, headers: dict) -> dict:
    """Prova l'endpoint del piano Pro e ripiega su quello gratuito se la chiave non lo copre (403)."""
    try:
        return json.loads(_get(f"{AA_BASE}/{path}", headers))
    except urllib.error.HTTPError as exc:
        if exc.code != 403:
            raise
    return json.loads(_get(f"{AA_BASE}/{path}/free", headers))


def fetch_aa(log) -> list[tuple[dict, list[dict]]]:
    key = get_secret("ARTIFICIAL_ANALYSIS_API_KEY")
    if not key:
        log("Artificial Analysis: nessuna chiave API impostata, salto (vedi Impostazioni).", "info")
        return []
    headers = {"x-api-key": key}
    attribution = SOURCES["aa"]["attribution"]
    boards = []
    llms = []
    try:
        # piano Pro se la chiave lo copre, altrimenti l'endpoint gratuito; poi tutte le pagine dallo stesso percorso
        try:
            data = json.loads(_get(f"{AA_BASE}/language/models", headers))
            path = "language/models"
        except urllib.error.HTTPError as exc:
            if exc.code != 403:
                raise
            path = "language/models/free"
            data = json.loads(_get(f"{AA_BASE}/{path}", headers))
        llms += data.get("data") or []
        page = 1
        while (data.get("pagination") or {}).get("has_more") and page < 10:
            page += 1
            data = json.loads(_get(f"{AA_BASE}/{path}?page={page}", headers))
            llms += data.get("data") or []
    except urllib.error.HTTPError as exc:
        if exc.code == 401:
            log("Artificial Analysis: chiave API non valida.", "error")
            return []
        if exc.code == 429:
            log("Artificial Analysis: limite giornaliero di richieste raggiunto, riprovo domani.", "warn")
            return []
        raise

    entries = []
    for m in llms:
        ev = m.get("evaluations") or {}
        price = m.get("pricing") or {}
        perf = m.get("performance") or {}
        extra = {short: _num(ev.get(field)) for field, short, _ in AA_INDICES[1:]}
        extra.update(price_in=_num(price.get("price_1m_input_tokens")), price_out=_num(price.get("price_1m_output_tokens")),
                     speed=_num(perf.get("median_output_tokens_per_second")),
                     ttft=_num(perf.get("median_time_to_first_token_seconds")), release_date=m.get("release_date"))
        entries.append({"name": m.get("name") or m.get("slug"), "organization": (m.get("model_creator") or {}).get("name"),
                        "score": _num(ev.get("artificial_analysis_intelligence_index")), "extra": extra})
    boards.append(({
        "id": "aa:intelligence_index", "source": "aa", "name": "Artificial Analysis · Intelligence Index",
        "category": "llm", "metric": "Intelligence Index", "unit": "", "description": AA_INDICES[0][2],
        "url": "https://artificialanalysis.ai/leaderboards/models", "attribution": attribution, "position": 0,
        "columns": [short for _, short, _ in AA_INDICES[1:]] + ["price_in", "price_out", "speed"], "group": "overall",
        "publish_date": datetime.now().date().isoformat(),
    }, _rank_by_score(entries)))

    for pos, (endpoint, label, category) in enumerate(AA_MEDIA, start=10):
        try:
            data = _aa_get(f"media/{endpoint}/models", headers).get("data") or []
        except Exception as exc:  # noqa: BLE001
            log(f"Artificial Analysis · {label}: {exc}", "warn")
            continue
        media = []
        for m in data:
            elo = _num(m.get("elo"))
            low, high = _aa_ci(m.get("ci_95", m.get("ci95")), elo)
            media.append({
                "rank": int(m["rank"]) if m.get("rank") is not None else None,
                "name": m.get("name") or m.get("slug"), "organization": (m.get("model_creator") or {}).get("name"),
                "score": elo, "votes": m.get("samples"), "ci_low": low, "ci_high": high,
                "extra": {"release_date": m.get("release_date")},
            })
        if not any(e["rank"] for e in media):
            media = _rank_by_score(media)
        boards.append(({
            "id": f"aa:{endpoint}", "source": "aa", "name": f"Artificial Analysis · {label}", "category": category,
            "metric": "Elo", "unit": "elo",
            "description": AA_MEDIA_DESCRIPTIONS.get(endpoint, "Arena di Artificial Analysis: confronti alla cieca "
                                                               "votati dagli utenti."),
            "url": f"https://artificialanalysis.ai/{endpoint}/arena", "attribution": attribution,
            "columns": ["votes", "release_date"], "position": pos,
            "publish_date": datetime.now().date().isoformat(),
        }, media))
    log(f"Artificial Analysis: {len(boards)} classifiche ({len(llms)} modelli linguistici)")
    return boards


# ---------- Hugging Face ----------

def fetch_hf(log) -> list[tuple[dict, list[dict]]]:
    """Una classifica per ogni attività del Hub: i 50 modelli con il punteggio di tendenza più alto."""
    boards = []
    for pos, (task, (label, category)) in enumerate(taxonomy.HF_TASKS.items()):
        try:
            items = hf.models(pipeline_tag=task, sort="trendingScore", limit=50)
        except Exception as exc:  # noqa: BLE001
            log(f"Hugging Face · {label}: {exc}", "warn")
            continue
        entries = [{
            "rank": i, "name": m["id"], "organization": m.get("author"), "license": hf.license_of(m), "is_open": 1,
            "score": float(m.get("trendingScore") or 0), "votes": None,
            "extra": {"likes": m.get("likes"), "downloads": m.get("downloads"),
                      "release_date": (m.get("createdAt") or "")[:10] or None,
                      "params": hf.params_of(m), "url": f"https://huggingface.co/{m['id']}"},
        } for i, m in enumerate(items, start=1)]
        if not entries:
            continue
        boards.append(({
            "id": f"hf:{task}", "source": "hf", "name": f"Hugging Face · {label}", "category": category,
            "metric": "Tendenza", "unit": "int",
            "description": f"I 50 modelli più di tendenza su Hugging Face per l'attività «{label}»: il punteggio di "
                           "tendenza cresce con i like e i download degli ultimi giorni. Non misura la qualità, "
                           "ma l'interesse del momento.",
            "url": f"https://huggingface.co/models?pipeline_tag={task}&sort=trending",
            "attribution": SOURCES["hf"]["attribution"], "columns": ["likes", "downloads", "params", "release_date"],
            "position": 400 + pos, "publish_date": datetime.now().date().isoformat(),
        }, entries))
    log(f"Hugging Face: {len(boards)} classifiche per attività")
    return boards


FETCHERS = {"arena": fetch_arena, "epoch": fetch_epoch, "hf": fetch_hf, "aa": fetch_aa}


# ---------- aggiornamento in background ----------

class Refresher:
    def __init__(self):
        self._lock = threading.Lock()
        self.state = {"running": False, "started_at": None, "finished_at": None, "log": [], "boards": 0}
        self.on_finish: list = []

    def _log(self, msg: str, level: str = "info"):
        self.state["log"].append({"t": time.strftime("%H:%M:%S"), "msg": msg, "level": level})

    def status(self) -> dict:
        return {**self.state, "fetched_at": db.leaderboards_fetched_at()}

    def is_stale(self) -> bool:
        last = db.leaderboards_fetched_at()
        if not last:
            return True
        return datetime.now(timezone.utc) - datetime.fromisoformat(last) > STALE_AFTER

    def start(self) -> bool:
        with self._lock:
            if self.state["running"]:
                return False
            self.state = {"running": True, "started_at": db.now(), "finished_at": None, "log": [], "boards": 0}
        threading.Thread(target=self._run, daemon=True).start()
        return True

    def _run(self):
        try:
            for source, fetch in FETCHERS.items():
                try:
                    boards = fetch(self._log)
                except Exception as exc:  # noqa: BLE001
                    self._log(f"{SOURCES[source]['name']}: {exc}", "error")
                    self._log(traceback.format_exc(), "debug")
                    continue
                for board, entries in boards:
                    db.replace_board(board, entries)
                if boards:
                    db.delete_boards(source, [b["id"] for b, _ in boards])
                self.state["boards"] += len(boards)
            matched = db.match_leaderboards()
            db.checkpoint()
            self._log(f"Fatto: {self.state['boards']} classifiche, {matched} modelli del catalogo collegati.", "success")
        finally:
            self.state.update(running=False, finished_at=db.now())
            for callback in self.on_finish:
                try:
                    callback()
                except Exception:  # noqa: BLE001
                    pass


refresher = Refresher()


# ---------- matrice modelli × benchmark ----------

# arene confrontabili con i benchmark dei modelli linguistici (le arene immagini/video riguardano altri modelli)
ARENA_MATRIX = [("arena:text", "Arena Testo"), ("arena:webdev", "Arena WebDev"), ("arena:vision", "Arena Visione"),
                ("arena:document", "Arena Documenti"), ("arena:search", "Arena Ricerca"), ("arena:agent", "Arena Agenti")]


def benchmark_columns(include_aa: bool) -> list[dict]:
    """Colonne della matrice: indici generali e arene, poi tutti i singoli benchmark di Epoch AI per gruppo.
    Artificial Analysis solo se include_aa (piano gratuito: niente ridistribuzione, quindi mai sul sito)."""
    boards = {b["id"]: b for b in db.list_boards()}

    def col(b: dict, name: str, group: str) -> dict:
        return {"id": b["id"], "name": name, "group": group, "unit": b.get("unit") or "",
                "description": b.get("description") or "", "source": b["source"], "url": b.get("url"),
                "lower_better": bool(b.get("lower_better"))}

    cols = []
    if "epoch:eci" in boards:
        cols.append(col(boards["epoch:eci"], "ECI", "overall"))
    cols += [col(boards[bid], name, "overall") for bid, name in ARENA_MATRIX if bid in boards]
    if include_aa and "aa:intelligence_index" in boards:
        cols.append(col(boards["aa:intelligence_index"], "AA Intelligence", "overall"))
    cols += [col(b, b["name"], b.get("grp") if b.get("grp") in BENCHMARK_GROUPS else "other")
             for b in boards.values() if b["source"] == "epoch" and b["id"] != "epoch:eci"]
    order = list(BENCHMARK_GROUPS)
    return sorted(cols, key=lambda c: order.index(c["group"]))  # sort stabile: dentro il gruppo resta l'ordine


def build_benchmark_matrix(include_aa: bool = True, min_scores: int = 3, limit: int = 500) -> dict:
    cols = benchmark_columns(include_aa)
    available = {b["id"]: b for b in db.list_boards()}
    rows: dict[str, dict] = {}
    for c in cols:
        lower = c["lower_better"]
        best: dict[str, dict] = {}
        for e in db.board_entries(c["id"]):
            if e.get("score") is None:
                continue
            key = e.get("norm") or db.norm_model_name(e["name"])
            if key not in best or (e["score"] < best[key]["score"] if lower else e["score"] > best[key]["score"]):
                best[key] = e
        c["count"] = len(best)
        c["publish_date"] = available[c["id"]].get("publish_date")
        for key, e in best.items():
            row = rows.setdefault(key, {"key": key, "name": None, "names": [], "organization": None,
                                        "model_id": None, "model_name": None, "is_open": None, "scores": {}})
            row["scores"][c["id"]] = round(e["score"], 3 if abs(e["score"]) < 1 else 2)
            row["names"].append(e["name"])
            row["organization"] = row["organization"] or e.get("organization")
            if e.get("model_id"):
                row["model_id"], row["model_name"] = e["model_id"], e.get("model_name")
            if e.get("is_open") is not None:
                row["is_open"] = max(row["is_open"] or 0, e["is_open"])
    cols = [c for c in cols if c["count"]]
    out = []
    for row in rows.values():
        if len(row["scores"]) < min_scores and not row["model_id"]:
            continue
        # nome da mostrare: quello del catalogo, altrimenti il più corto senza le varianti tra parentesi
        clean = sorted({re.sub(r"\s*\([^)]*\)", "", n).strip() for n in row.pop("names")}, key=len)
        row["name"] = row["model_name"] or (clean[0] if clean else row["key"])
        out.append(row)
    # prima i modelli con l'ECI, dal più capace; poi gli altri per numero di benchmark
    out.sort(key=lambda r: (r["scores"].get("epoch:eci") is None, -(r["scores"].get("epoch:eci") or 0),
                            -len(r["scores"])))
    return {"columns": cols, "groups": BENCHMARK_GROUPS, "rows": out[:limit],
            "sources": {k: SOURCES[k]["attribution"] for k in ("epoch", "arena", "aa") if k in SOURCES}}
