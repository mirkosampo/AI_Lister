"""Post social e pagine web come fonte: Instagram, TikTok, X, Threads, LinkedIn, Facebook, blog, articoli…

Si legge il contenuto pubblico senza login: testo (didascalia, post o pagina), link a GitHub e Hugging Face e le
immagini di anteprima. Claude identifica i repository e i modelli citati, anche quando sono solo nominati o scritti
nelle immagini, e li cerca sul web (vedi Scanner._run_post). In alternativa si può incollare direttamente il testo
del post, utile quando la piattaforma nasconde i contenuti a chi non ha effettuato il login.
"""
import hashlib
import html
import json
import re
import urllib.parse
import urllib.request
from pathlib import Path

from .config import CLAUDE_WORKDIR

# L'app si identifica in modo trasparente e usa solo ciò che la piattaforma rende pubblico: niente user agent
# contraffatti per aggirare login o restrizioni. Se il contenuto non è leggibile si incolla il testo del post.
BROWSER_UA = "Mozilla/5.0 (compatible; AI-Lister/1.0; +https://github.com/mirkosampo/AI_Lister)"
MAX_TEXT = 30000
MAX_IMAGES = 6

PLATFORMS = {
    "instagram.com": "Instagram", "tiktok.com": "TikTok", "x.com": "X", "twitter.com": "X",
    "threads.net": "Threads", "threads.com": "Threads", "linkedin.com": "LinkedIn", "facebook.com": "Facebook",
    "reddit.com": "Reddit", "bsky.app": "Bluesky", "medium.com": "Medium",
}


def platform_of(url: str) -> str:
    host = urllib.parse.urlparse(url).netloc.lower().removeprefix("www.").removeprefix("m.")
    return next((name for dom, name in PLATFORMS.items() if host == dom or host.endswith("." + dom)), host or "testo")


def post_id(url: str, text: str = "") -> str:
    """Id stabile della fonte nel catalogo (tabella videos): 'post:' + hash dell'URL senza parametri."""
    if url:
        u = urllib.parse.urlparse(url)
        key = f"{u.netloc.lower().removeprefix('www.')}{u.path.rstrip('/')}"
    else:
        key = text.strip()[:2000]
    return "post:" + hashlib.sha1(key.encode()).hexdigest()[:16]


def _get(url: str, timeout: int = 30) -> bytes:
    req = urllib.request.Request(url, headers={"User-Agent": BROWSER_UA, "Accept-Language": "en,it;q=0.8"})
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        return resp.read()


def _meta(page: str, name: str) -> str | None:
    for pattern in (rf'<meta[^>]+(?:property|name)="{re.escape(name)}"[^>]+content="([^"]*)"',
                    rf'<meta[^>]+content="([^"]*)"[^>]+(?:property|name)="{re.escape(name)}"'):
        m = re.search(pattern, page, re.I)
        if m:
            return html.unescape(m.group(1))
    return None


def _visible_text(page: str) -> str:
    page = re.sub(r"(?is)<(script|style|noscript|svg|head)[^>]*>.*?</\1>", " ", page)
    page = re.sub(r"(?i)<br\s*/?>|</p>|</div>|</li>|</h\d>", "\n", page)
    text = html.unescape(re.sub(r"<[^>]+>", " ", page))
    return re.sub(r"[ \t]+", " ", re.sub(r"\n\s*\n+", "\n\n", text)).strip()


def _oembed(url: str, platform: str) -> dict:
    """Testo dei post di X e TikTok tramite i loro endpoint oEmbed pubblici (le pagine richiedono JavaScript)."""
    endpoint = {"X": "https://publish.twitter.com/oembed?omit_script=1&url=",
                "TikTok": "https://www.tiktok.com/oembed?url="}.get(platform)
    if not endpoint:
        return {}
    try:
        data = json.loads(_get(endpoint + urllib.parse.quote(url, safe="")))
    except Exception:  # noqa: BLE001
        return {}
    text = _visible_text(data.get("html") or "") or data.get("title") or ""
    return {"text": text, "author": data.get("author_name"), "image": data.get("thumbnail_url")}


def fetch(url: str) -> dict:
    """Contenuto pubblico di un post o di una pagina. Non solleva eccezioni: in caso di problemi ritorna ciò che ha."""
    platform = platform_of(url)
    out = {"url": url, "platform": platform, "title": None, "author": None, "text": "", "images": [], "error": None}
    page = ""
    try:
        page = _get(url).decode("utf-8", "replace")
    except Exception as exc:  # noqa: BLE001
        out["error"] = f"pagina non raggiungibile: {exc}"
    if page:
        og_title = _meta(page, "og:title") or ""
        og_desc = _meta(page, "og:description") or _meta(page, "description") or ""
        if platform == "Instagram" and ' on Instagram: "' in og_title:
            # og:title = 'Autore on Instagram: "didascalia completa"'
            author, caption = og_title.split(' on Instagram: "', 1)
            out.update(author=author.strip(), text=caption.rstrip().removesuffix('"'))
        else:
            body = _visible_text(page) if platform not in ("Instagram", "Facebook", "LinkedIn", "Threads") else ""
            out["text"] = "\n\n".join(x for x in (og_title, og_desc, body) if x)
            out["author"] = _meta(page, "author") or _meta(page, "og:site_name")
        m = re.search(r"<title[^>]*>(.*?)</title>", page, re.I | re.S)
        out["title"] = (og_title or (html.unescape(m.group(1)).strip() if m else "") or url)[:300]
        for name in ("og:image", "twitter:image", "og:image:url"):
            img = _meta(page, name)
            if img and img not in out["images"]:
                out["images"].append(img)
    extra = _oembed(url, platform)
    if extra.get("text") and len(extra["text"]) > len(out["text"]):
        out["text"] = extra["text"]
        out["author"] = out["author"] or extra.get("author")
    if extra.get("image") and extra["image"] not in out["images"]:
        out["images"].append(extra["image"])
    out["text"] = out["text"][:MAX_TEXT]
    out["links"] = sorted(set(re.findall(r"(?:https?://)?(?:github\.com|huggingface\.co)/[\w.-]+/[\w.-]+",
                                         out["text"] + " " + page)))[:50]
    if not out["title"]:
        out["title"] = (out["text"].strip().split("\n")[0] or url)[:300]
    return out


def save_images(images: list[str], key: str) -> list[Path]:
    """Scarica le immagini nella cartella di lavoro di Claude, così può leggerle (testo nelle slide, nomi, link)."""
    folder = CLAUDE_WORKDIR / "posts" / key.replace(":", "_")
    folder.mkdir(parents=True, exist_ok=True)
    saved = []
    for i, url in enumerate(images[:MAX_IMAGES], start=1):
        try:
            data = _get(url, timeout=30)
        except Exception:  # noqa: BLE001
            continue
        ext = ".png" if data[:4] == b"\x89PNG" else ".webp" if data[8:12] == b"WEBP" else ".jpg"
        path = folder / f"immagine_{i}{ext}"
        path.write_bytes(data)
        saved.append(path)
    return saved
