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
     "description": "Punteggi Elo da milioni di confronti anonimi tra due modelli votati dagli utenti: testo, "
                    "webdev, visione, documenti, ricerca, agenti, immagini e video."},
    {"name": "Epoch AI Benchmarking Hub", "url": "https://epoch.ai/benchmarks", "group": "general", "integrated": "epoch",
     "method": "Benchmark indipendenti",
     "description": "Benchmark eseguiti in modo indipendente (GPQA, FrontierMath, SWE-bench…) e raccolti da fonti "
                    "esterne, con l'Epoch Capabilities Index che li riassume su un'unica scala. Dati aperti."},
    {"name": "LiveBench", "url": "https://livebench.ai", "group": "general", "integrated": None,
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
    {"name": "SimpleBench", "url": "https://simple-bench.com", "group": "reasoning", "integrated": None,
     "method": "Benchmark",
     "description": "Domande di buon senso, ragionamento spazio-temporale e sociale dove gli umani battono i modelli."},
    {"name": "Vectara Hallucination Leaderboard", "url": "https://github.com/vectara/hallucination-leaderboard",
     "group": "reasoning", "integrated": None, "method": "Benchmark",
     "description": "Tasso di allucinazione dei modelli quando riassumono documenti."},

    {"name": "SWE-bench", "url": "https://www.swebench.com", "group": "coding", "integrated": "epoch",
     "method": "Benchmark",
     "description": "Risoluzione di issue reali di progetti GitHub (Verified, Lite, Multimodal, Multilingual)."},
    {"name": "Terminal-Bench", "url": "https://www.tbench.ai/leaderboard", "group": "coding", "integrated": None,
     "method": "Benchmark per agenti",
     "description": "Compiti complessi da svolgere in un terminale: compilazione, configurazione, debug, dati."},
    {"name": "Aider Polyglot", "url": "https://aider.chat/docs/leaderboards/", "group": "coding", "integrated": None,
     "method": "Benchmark",
     "description": "Esercizi di modifica del codice in sei linguaggi. Aggiornata di rado."},

    {"name": "METR Time Horizons", "url": "https://metr.org/time-horizons", "group": "agent", "integrated": "epoch",
     "method": "Benchmark per agenti",
     "description": "Durata (in tempo umano) dei compiti che un agente porta a termine con il 50% di successo."},
    {"name": "Berkeley Function Calling (BFCL)", "url": "https://gorilla.cs.berkeley.edu/leaderboard.html",
     "group": "agent", "integrated": None, "method": "Benchmark",
     "description": "Capacità di chiamare funzioni e strumenti in modo corretto, anche in conversazioni multi-turno."},
    {"name": "OSWorld", "url": "https://os-world.github.io", "group": "agent", "integrated": None,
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
ARENA_BOARDS = [
    # config del dataset, nome, categoria del catalogo, url della pagina
    ("text", "Testo", "llm", "text"),
    ("webdev", "WebDev", "coding", "webdev"),
    ("vision", "Visione", "multimodal", "vision"),
    ("document", "Documenti", "multimodal", "document"),
    ("search", "Ricerca web", "agent", "search"),
    ("agent", "Agenti", "agent", "agent"),
    ("text_to_image", "Testo → immagine", "image", "text-to-image"),
    ("image_edit", "Editing immagini", "image_edit", "image-edit"),
    ("text_to_video", "Testo → video", "video", "text-to-video"),
    ("image_to_video", "Immagine → video", "video", "image-to-video"),
    ("video_edit", "Editing video", "video", "video-edit"),
]
ARENA_DESCRIPTIONS = {
    "text": "Gli utenti scrivono una domanda qualsiasi, ricevono due risposte anonime e votano la migliore. "
            "Il punteggio Elo misura quanto un modello è preferito nelle conversazioni reali.",
    "webdev": "Gli utenti chiedono di costruire un'app o una pagina web; due modelli anonimi la generano e si vota "
              "il risultato funzionante migliore.",
    "vision": "Come l'arena Testo, ma con un'immagine allegata: misura la comprensione di foto, grafici e schermate.",
    "document": "Domande su documenti caricati (PDF e simili): misura la comprensione di testi lunghi e strutturati.",
    "search": "Modelli con accesso alla ricerca web: si vota la risposta più utile e aggiornata.",
    "agent": "Agenti che svolgono compiti in più passaggi: il punteggio riflette quanto spesso gli utenti li preferiscono.",
    "text_to_image": "Due immagini generate dallo stesso prompt da modelli anonimi: si vota la migliore.",
    "image_edit": "Due modifiche della stessa immagine secondo la stessa istruzione: si vota la migliore.",
    "text_to_video": "Due video generati dallo stesso prompt da modelli anonimi: si vota il migliore.",
    "image_to_video": "Due video animati a partire dalla stessa immagine: si vota il migliore.",
    "video_edit": "Due modifiche dello stesso video secondo la stessa istruzione: si vota la migliore.",
}


def _arena_open(license_name: str | None) -> int:
    return 0 if (license_name or "").strip().lower() in ("", "proprietary", "unknown", "n/a") else 1


def fetch_arena(log) -> list[tuple[dict, list[dict]]]:
    import pyarrow.parquet as pq  # import locale: serve solo qui

    boards = []
    for pos, (config, label, category, page) in enumerate(ARENA_BOARDS):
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
        is_agent = "score" in rows[0] and "rating" not in rows[0]
        entries = []
        for r in rows:
            score = r.get("score") if is_agent else r.get("rating")
            votes = r.get("observation_count") if is_agent else r.get("vote_count")
            entries.append({
                "rank": int(r["rank"]) if r.get("rank") is not None else None,
                "name": r["model_name"],
                "organization": r.get("organization"),
                "license": r.get("license"),
                "is_open": _arena_open(r.get("license")),
                "score": _num(score),
                "ci_low": _num(r.get("score_ci_lower") if is_agent else r.get("rating_lower")),
                "ci_high": _num(r.get("score_ci_upper") if is_agent else r.get("rating_upper")),
                "votes": int(votes) if votes else None,
            })
        publish = max((r.get("leaderboard_publish_date") or "" for r in rows), default=None)
        boards.append(({
            "id": f"arena:{config}", "source": "arena", "name": f"Arena · {label}", "category": category,
            "metric": "Punteggio" if is_agent else "Elo", "unit": "" if is_agent else "elo",
            "description": ARENA_DESCRIPTIONS.get(config, "Classifica basata sui voti degli utenti in confronti alla cieca tra due modelli."),
            "url": f"https://arena.ai/leaderboard/{page}", "attribution": SOURCES["arena"]["attribution"],
            "columns": ["votes"], "position": 100 + pos, "publish_date": publish,
        }, entries))
        log(f"Arena · {label}: {len(entries)} modelli (aggiornata al {publish})")
    return boards


# ---------- Epoch AI ----------

EPOCH_ZIP = "https://epoch.ai/data/benchmark_data.zip"
# file, colonna del punteggio, nome, categoria del catalogo, unità ("%" se il valore è una frazione 0-1),
# gruppo nella matrice dei benchmark, descrizione (mostrata al passaggio del mouse sul nome del benchmark)
EPOCH_BENCHMARKS = [
    ("gpqa_diamond.csv", "mean_score", "GPQA Diamond", "llm", "%", "knowledge",
     "198 domande a scelta multipla di livello dottorato in biologia, fisica e chimica, scritte da esperti e pensate "
     "per non essere risolvibili cercando su Google. Un esperto del settore arriva circa al 65-70%."),
    ("hle_external.csv", "Accuracy", "Humanity's Last Exam", "knowledge", "%", "knowledge",
     "Migliaia di domande di frontiera in decine di discipline (matematica, scienze, discipline umanistiche), "
     "raccolte da esperti di tutto il mondo e scelte perché i modelli migliori sbagliavano."),
    ("simpleqa_verified.csv", "mean_score", "SimpleQA Verified", "knowledge", "%", "knowledge",
     "Fattualità: domande brevi con una sola risposta corretta verificabile, senza accesso al web. Premia i modelli "
     "che sanno davvero le cose e non inventano."),
    ("simplebench_external.csv", "Score (AVG@5)", "SimpleBench", "reasoning", "%", "reasoning",
     "Domande a scelta multipla di buon senso, ragionamento spazio-temporale e sociale e domande trabocchetto, "
     "facili per le persone ma insidiose per i modelli."),
    ("arc_agi_2_external.csv", "Score", "ARC-AGI-2", "reasoning", "%", "reasoning",
     "Puzzle visivi su griglie colorate: dagli esempi bisogna capire la regola e applicarla a un caso nuovo. Misura il "
     "ragionamento astratto su problemi mai visti; le persone li risolvono quasi tutti."),
    ("chess_puzzles.csv", "mean_score", "Puzzle di scacchi", "reasoning", "%", "reasoning",
     "Problemi di scacchi in cui trovare la mossa migliore, eseguiti da Epoch AI: misura il calcolo e la pianificazione "
     "di più mosse in avanti."),
    ("otis_mock_aime_2024_2025.csv", "mean_score", "AIME (OTIS Mock)", "science", "%", "math",
     "Problemi in stile AIME, la gara di matematica statunitense per studenti delle superiori: risposte numeriche "
     "esatte, molto ragionamento, nessuna scelta multipla."),
    ("frontiermath_tiers_1_3_v2.csv", "mean_score", "FrontierMath (tier 1-3)", "science", "%", "math",
     "Centinaia di problemi di matematica originali e inediti, scritti da matematici professionisti, che richiedono "
     "ore o giorni a un esperto. Le risposte si verificano automaticamente."),
    ("frontiermath_tier_4_v2.csv", "mean_score", "FrontierMath (tier 4)", "science", "%", "math",
     "Il livello più difficile di FrontierMath: problemi a livello di ricerca matematica, impegnativi anche per "
     "i ricercatori del settore."),
    ("critpt_external.csv", "Accuracy", "CritPt (fisica)", "science", "%", "math",
     "Problemi di fisica a livello di ricerca, scritti da fisici in attività, che richiedono di portare a termine "
     "un vero calcolo di ricerca e non solo di ricordare formule."),
    ("scicode_external.csv", "Score", "SciCode", "science", "%", "math",
     "Problemi di programmazione scientifica tratti da articoli di ricerca (fisica, chimica, biologia, matematica): "
     "bisogna scrivere il codice che risolve ogni sotto-problema."),
    ("swe_bench_verified.csv", "mean_score", "SWE-bench Verified", "coding", "%", "coding",
     "Issue reali di progetti Python su GitHub: il modello deve modificare il codice finché i test passano. 500 casi "
     "verificati a mano; eseguito da Epoch AI con lo stesso agente per tutti i modelli."),
    ("cursorbench_external.csv", "Score", "CursorBench", "coding", "%", "coding",
     "Compiti di programmazione reali raccolti dall'uso dell'editor Cursor, valutati su quanto il modello completa "
     "correttamente la richiesta dello sviluppatore."),
    ("ale_bench_external.csv", "Performance", "ALE-Bench", "coding", "pt", "coding",
     "Problemi di ottimizzazione delle gare AtCoder Heuristic Contest: il modello scrive e migliora un algoritmo per "
     "ore. Il punteggio è paragonabile al rating di un concorrente umano."),
    ("weirdml_v3_external.csv", "Score", "WeirdML v3", "coding", "%", "coding",
     "Compiti di machine learning insoliti: il modello deve scrivere da solo codice PyTorch che addestri un modello "
     "funzionante su dati e vincoli nuovi."),
    ("terminalbench_external.csv", "Accuracy mean", "Terminal-Bench", "agent", "%", "agents",
     "Compiti complessi da svolgere in un terminale Linux (compilare, configurare server, analizzare dati, fare debug), "
     "verificati da test automatici."),
    ("apex_agents_external.csv", "Pass@1 score", "APEX-Agents", "agent", "%", "agents",
     "Compiti professionali in più passaggi, come quelli di analisti finanziari, consulenti e avvocati, svolti da agenti "
     "con strumenti e valutati con criteri scritti da professionisti."),
    ("metr_time_horizons_external.csv", "Time horizon", "METR Time Horizon (50%)", "agent", "min", "agents",
     "Quanto possono essere lunghi, misurati nel tempo che impiegherebbe una persona esperta, i compiti software "
     "che il modello completa con il 50% di successo. Raddoppia circa ogni 7 mesi."),
    ("vending_bench_2_external.csv", "Score", "Vending-Bench 2", "agent", "$", "agents",
     "Il modello gestisce per un anno simulato un'attività di distributori automatici: ordini, prezzi, fornitori. "
     "Il punteggio è il saldo finale in dollari, misura la coerenza su compiti molto lunghi."),
]
# raggruppamento delle colonne nella matrice dei benchmark
BENCHMARK_GROUPS = {
    "overall": "Indici e arene",
    "knowledge": "Conoscenza",
    "reasoning": "Ragionamento",
    "math": "Matematica & scienza",
    "coding": "Codice",
    "agents": "Agenti",
}
ECI_DESCRIPTION = ("Epoch Capabilities Index: combina decine di benchmark su un'unica scala, stimando la difficoltà di "
                   "ognuno, così modelli valutati su test diversi si possono confrontare. Più alto è meglio.")


def _epoch_open(accessibility: str | None) -> int | None:
    if not accessibility:
        return None
    return 1 if "open weights" in accessibility.lower() else 0


def _pretty_version(version: str) -> str:
    base, _, effort = version.partition("_")
    return f"{base} ({effort})" if effort and effort not in ("unknown", "default") else base


def fetch_epoch(log) -> list[tuple[dict, list[dict]]]:
    archive = zipfile.ZipFile(io.BytesIO(_get(EPOCH_ZIP, timeout=120)))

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
        "metric": "ECI", "unit": "",
        "description": ECI_DESCRIPTION,
        "url": "https://epoch.ai/benchmarks/eci", "attribution": SOURCES["epoch"]["attribution"],
        "columns": ["release_date"], "position": 200,
        "publish_date": max((r.get("date") or "" for r in eci), default=None),
    }, _rank_by_score(entries)))

    for pos, (file, col, label, category, unit, group, desc) in enumerate(EPOCH_BENCHMARKS, start=1):
        try:
            rows = read(file)
        except KeyError:
            log(f"Epoch · {label}: file {file} non più presente nell'archivio", "warn")
            continue
        best: dict[str, dict] = {}
        # i punteggi in percentuale a volte sono frazioni (0-1), a volte già percentuali
        values = [v for v in (_num(r.get(col)) for r in rows) if v is not None]
        scale = 100 if unit == "%" and values and max(values) <= 1.0 else 1
        for r in rows:
            score = _num(r.get(col))
            if score is None:
                continue
            version = r.get("Model version") or ""
            name = r.get("Name") or names.get(version) or _pretty_version(version)
            score *= scale
            if name not in best or score > best[name]["score"]:
                acc = access.get(version) or access.get(version.partition("_")[0])
                best[name] = {
                    "name": name, "organization": r.get("Organization"), "score": score,
                    "license": acc or None, "is_open": _epoch_open(acc),
                    "extra": {"release_date": r.get("Release date")},
                }
        entries = _rank_by_score(list(best.values()))
        boards.append(({
            "id": "epoch:" + file.removesuffix(".csv").removesuffix("_external"), "source": "epoch",
            "name": label, "category": "science" if category == "knowledge" else ("llm" if category == "reasoning" else category),
            "metric": label, "unit": unit, "description": desc, "group": group,
            "url": "https://epoch.ai/benchmarks", "attribution": SOURCES["epoch"]["attribution"],
            "columns": ["release_date"], "position": 200 + pos,
            "publish_date": max((r.get("Release date") or "" for r in rows), default=None),
        }, entries))
    log(f"Epoch AI: {len(boards)} classifiche")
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
     "Indice di Artificial Analysis sui compiti di ingegneria."),
    ("artificial_analysis_finance_and_accounting_index", "Finanza",
     "Indice di Artificial Analysis su finanza e contabilità."),
    ("artificial_analysis_legal_index", "Legale", "Indice di Artificial Analysis sui compiti legali."),
    ("artificial_analysis_healthcare_and_medical_index", "Medicina",
     "Indice di Artificial Analysis su sanità e medicina."),
    ("artificial_analysis_economics_index", "Economia", "Indice di Artificial Analysis sull'economia."),
    ("artificial_analysis_strategy_and_ops_index", "Strategia",
     "Indice di Artificial Analysis su strategia e operazioni aziendali."),
]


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
            "metric": "Elo", "unit": "elo", "description": "Arena di Artificial Analysis: confronti alla cieca votati dagli utenti.",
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
            "description": "I modelli più di tendenza su Hugging Face per questa attività (like e download degli ultimi giorni).",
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

ARENA_MATRIX = [("arena:text", "Arena Testo"), ("arena:webdev", "Arena WebDev"), ("arena:vision", "Arena Visione")]


def benchmark_columns(include_aa: bool) -> list[dict]:
    """Colonne della matrice: indici generali e arene, poi i singoli benchmark di Epoch AI per gruppo.
    Artificial Analysis solo se include_aa (piano gratuito: niente ridistribuzione, quindi mai sul sito)."""
    cols = [{"id": "epoch:eci", "name": "ECI", "group": "overall", "unit": "", "description": ECI_DESCRIPTION,
             "source": "epoch", "url": "https://epoch.ai/benchmarks/eci"}]
    cols += [{"id": bid, "name": name, "group": "overall", "unit": "elo",
              "description": ARENA_DESCRIPTIONS[bid.split(":")[1]], "source": "arena",
              "url": f"https://arena.ai/leaderboard/{bid.split(':')[1]}"} for bid, name in ARENA_MATRIX]
    if include_aa:
        cols.append({"id": "aa:intelligence_index", "name": "AA Intelligence", "group": "overall", "unit": "",
                     "description": AA_INDICES[0][2], "source": "aa",
                     "url": "https://artificialanalysis.ai/leaderboards/models"})
    for file, _col, label, _cat, unit, group, desc in EPOCH_BENCHMARKS:
        cols.append({"id": "epoch:" + file.removesuffix(".csv").removesuffix("_external"), "name": label,
                     "group": group, "unit": unit, "description": desc, "source": "epoch",
                     "url": "https://epoch.ai/benchmarks"})
    order = list(BENCHMARK_GROUPS)
    return sorted(cols, key=lambda c: order.index(c["group"]))


def build_benchmark_matrix(include_aa: bool = True, min_scores: int = 3, limit: int = 400) -> dict:
    cols = benchmark_columns(include_aa)
    available = {b["id"]: b for b in db.list_boards()}
    cols = [c for c in cols if c["id"] in available]
    rows: dict[str, dict] = {}
    for c in cols:
        best: dict[str, dict] = {}
        for e in db.board_entries(c["id"]):
            if e.get("score") is None:
                continue
            key = e.get("norm") or db.norm_model_name(e["name"])
            if key not in best or e["score"] > best[key]["score"]:
                best[key] = e
        c["count"] = len(best)
        c["publish_date"] = available[c["id"]].get("publish_date")
        for key, e in best.items():
            row = rows.setdefault(key, {"key": key, "name": None, "names": [], "organization": None,
                                        "model_id": None, "model_name": None, "is_open": None, "scores": {}})
            row["scores"][c["id"]] = round(e["score"], 2)
            row["names"].append(e["name"])
            row["organization"] = row["organization"] or e.get("organization")
            if e.get("model_id"):
                row["model_id"], row["model_name"] = e["model_id"], e.get("model_name")
            if e.get("is_open") is not None:
                row["is_open"] = max(row["is_open"] or 0, e["is_open"])
    out = []
    for row in rows.values():
        if len(row["scores"]) < min_scores and not row["model_id"]:
            continue
        # nome da mostrare: quello del catalogo, altrimenti il più corto senza le varianti tra parentesi
        clean = sorted({re.sub(r"\s*\([^)]*\)", "", n).strip() for n in row.pop("names")}, key=len)
        row["name"] = row["model_name"] or (clean[0] if clean else row["key"])
        out.append(row)
    out.sort(key=lambda r: (-len(r["scores"]), -(r["scores"].get("epoch:eci") or 0)))
    return {"columns": cols, "groups": BENCHMARK_GROUPS, "rows": out[:limit],
            "sources": {k: SOURCES[k]["attribution"] for k in ("epoch", "arena", "aa") if k in SOURCES}}
