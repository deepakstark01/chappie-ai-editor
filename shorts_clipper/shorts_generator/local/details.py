"""Details in a talking-head short: specs of the product or game that is named, a sound meter, points, a badge.
Gemma only chooses what is said where; the drawings are finished ones (motion/src/edit/Detail.tsx) in the look of the video.

Specs come from the user's own data (LONG_FACTS), else from the maker's page (linked under the official videos on YouTube) or Wikipedia.
A figure that does not stand there is never shown; without a source there is no spec card."""
import hashlib
import html
import json
import os
import re
import subprocess
from typing import Dict, List, Optional, Tuple
from urllib.parse import urlparse

from .signs import FPS
from .video_edit import MOTION_DIR, SMALL, _ask, _bare, _int, _remember, look_history

HEIGHT = {"spec": 700, "meter": 560, "points": 620, "badge": 430}
AGENT = {"User-Agent": "Mozilla/5.0 (compatible; video-editor)", "Accept-Language": "en"}
SHOPS = r"amazon|amzn|flipkart|ebay|walmart|bestbuy|aliexpress|youtube|youtu\.be|instagram|facebook|twitter|x\.com|discord|twitch|tiktok|reddit"
ICONS = {k.lower(): k for k in ("Headphones Mic Volume2 VolumeX Speaker AudioLines Music Feather Weight Battery BatteryCharging Zap Cpu MemoryStick HardDrive Monitor Smartphone Tablet Laptop "
         "Gamepad2 Joystick Keyboard Mouse Camera Video Tv Wifi Bluetooth Cable Plug Usb Ruler Gauge Timer Clock Calendar IndianRupee DollarSign Tag Gift Heart Star Trophy Crown Shield ShieldCheck Lock "
         "Eye EyeOff Users User House Footprints Ear EarOff Megaphone Target Swords Skull Car Map Globe Flame Snowflake Droplets Sun Moon Lightbulb Check X ThumbsUp ThumbsDown TriangleAlert Package "
         "ShoppingCart Percent TrendingUp TrendingDown Rocket Palette Wrench Layers Download MessageCircle Sparkles BadgeCheck Film Building2 Hand KeyRound").split()}

WHAT = """Words of a short video by an Indian creator: {text}
Footage found for it: {labels}
Which ONE product, game, film, app or device is the video about? Write its full proper name as the maker writes it (e.g. "Sony WH-1000XM5", "Grand Theft Auto VI").
Return JSON: {{"name": "", or "" when it is about nothing of that kind}}"""

SPECS = """What the maker or an encyclopedia writes about {name}:
{text}

The creator says about it: {spoken}

Choose the 3 facts a viewer of this video wants to know most, best those that fit what the creator says. Use only what stands in the text above, nothing of your own knowledge.
- "value": the figure or key word exactly as in the text, at most 10 characters ("50 mm", "240g", "7.1"); figures are better than words
- "label": what it is, 1-3 short English words ("Drivers", "Weight", "Surround sound")
- "icon": one of {icons}
Return JSON: {{"name": "short proper name", "items": [{{"value": "", "label": "", "icon": ""}}]}}"""

MOMENTS = """You edit a vertical short of an Indian creator (Hinglish). The spoken words with their numbers:
{words}

A graphic comes in above the speaker at up to {count} moments. Choose the moments where a graphic makes it clearer or funnier; between word {first} and word {last}, spread out.{taken}
Three kinds:
- "meter": two THINGS that are heard or felt differently, one loud or strong, one quiet or weak. Exactly 2 items; the weak or quiet one has "low": true.
  Example: "traffic ka shor nahi, sirf music sunai dega" -> "Traffic" (low) and "Music". The moment goes from the first thing to the second.
- "points": exactly 3 good or bad sides, or steps, only when the speaker really lists them one after the other. "title": 1-3 words.
- "badge": one surprising or important fact. "title": 1-3 words, 1 item with a "label" of 2-5 words.
One thought is one moment: never cut a sentence into two moments. A label names a thing or says something ("Footsteps", "Bhai ka gift"), never only "tumhein", "yeh", "mujhe".
Every text is Hinglish in Roman letters, short (at most 18 letters for a title or a label), correctly spelled and says only what the speaker says: no new facts, no emoji, no "follow", "subscribe" or "tag".
"a" and "b": numbers of the first and last word of the moment. "word" of an item: number of the word at which it appears.
"icon": the one that really shows the thing, from: {icons}
Return JSON: {{"moments": [{{"kind": "", "a": 0, "b": 0, "title": "", "items": [{{"label": "", "icon": "", "word": 0, "low": false}}]}}]}}"""


SENSE = """An Indian creator says in a short video: {text}
Info cards planned for it:
{list}
Read each card on its own, like a viewer with the sound off. Which cards must go: made of pieces of a sentence that mean nothing ("Aisi Fun / Aur Karni"), a comparison of two
things that are no opposites, or not about what the video is about? Good cards stay. Return JSON: {{"remove": [numbers]}}"""


# ---------------------------------------------------------------- where the facts come from
def _plain(page: str) -> str:
    page = re.sub(r"(?is)<(script|style|noscript|svg|nav|footer)\b.*?</\1>", " ", page)
    return re.sub(r"\s+", " ", html.unescape(re.sub(r"<[^>]+>", " ", page))).strip()


def _slug(text: str) -> str:
    return "-".join(re.findall(r"[a-z0-9]+", text.lower()))


def _get(url: str, limit: int = 6_000_000) -> Tuple[bytes, str]:
    import requests

    host = urlparse(url).hostname or ""
    if not url.startswith("https://") or "." not in host or re.fullmatch(r"[\d.:]+", host) or host.endswith((".local", ".internal")):
        raise ValueError("no public address")
    with requests.get(url, headers=AGENT, timeout=12, stream=True) as r:
        r.raise_for_status()
        return r.raw.read(limit, decode_content=True), r.encoding or "utf-8"


def _maker_page(name: str) -> Optional[Dict]:
    """The page of exactly this product, linked under a video about it (never the page of a sister model, never a shop)."""
    from concurrent.futures import ThreadPoolExecutor

    from .downloader import _import_ytdlp, _js_opts

    yt, opts = _import_ytdlp(), dict(_js_opts(), quiet=True, no_warnings=True, skip_download=True)

    def about(vid: str) -> str:
        try:
            with yt.YoutubeDL(dict(opts, ignore_no_formats_error=True)) as y:
                return str((y.extract_info(f"https://www.youtube.com/watch?v={vid}", download=False, process=False) or {}).get("description") or "")
        except Exception:  # noqa: BLE001 - one video less
            return ""
    want, found = _slug(name), []
    name = " ".join(w.capitalize() if w.isupper() and len(w) > 3 else w for w in name.split())
    family = " ".join(name.split()[:-1]) if len(name.split()) > 2 else name  # the maker's own films are often about the sister model

    def search(query: str) -> List[Dict]:
        with yt.YoutubeDL(dict(opts, extract_flat=True)) as y:
            return [e for e in (y.extract_info(f"ytsearch6:{query}", download=False) or {}).get("entries") or [] if e and e.get("id")]
    with ThreadPoolExecutor(3) as pool:
        lists = list(pool.map(search, (f"{name} official", f"{family} official", f"{name} review")))
    ids = [x[k]["id"] for k in range(6) for x in lists if k < len(x)]
    maker = lambda u: any(len(w) > 2 and w in (urlparse(u).hostname or "") for w in want.split("-"))  # noqa: E731
    with ThreadPoolExecutor(4) as pool:
        for text in pool.map(about, list(dict.fromkeys(ids))[:12]):
            for link in re.findall(r"https?://[^\s)\"'<>]+", text):
                host, parts = urlparse(link).hostname or "", [_slug(x) for x in urlparse(link).path.split("/") if x]
                if want in parts and not re.search(SHOPS, host):
                    found.append(re.sub(r"^http:", "https:", link))
                elif maker(link) and len(parts) > 1 and parts[-1].split("-")[0] == want.split("-")[0]:  # the page of a sister model: this one's stands beside it
                    found.append(re.sub(r"^http:", "https:", link.split("?")[0].rstrip("/")).rsplit("/", 1)[0] + "/" + want)
    for link in sorted(dict.fromkeys(found), key=lambda u: not maker(u))[:3]:
        try:
            raw, enc = _get(link)
            page = raw.decode(enc, "replace")
        except Exception as e:  # noqa: BLE001
            print(f"[details] {link}: {str(e)[:80]}", flush=True)
            continue
        text = _plain(page)
        if len(text) > 800 and _slug(name) in _slug(text):
            tag = next((m for m in re.findall(r"<meta[^>]+>", page) if "og:image" in m and "content" in m), "")
            pic = re.search(r'content=["\']([^"\']+)', tag)
            return {"text": text, "from": urlparse(link).hostname, "picture": html.unescape(pic[1]) if pic else ""}
    return None


def _wikipedia(name: str) -> Optional[Dict]:
    """The article of exactly this name (or that redirects from it)."""
    import requests

    r = requests.get("https://en.wikipedia.org/w/api.php", headers=AGENT, timeout=12, params={
        "action": "query", "prop": "extracts|pageprops", "explaintext": 1, "redirects": 1, "titles": name, "format": "json"})
    page = next(iter(r.json()["query"]["pages"].values()))
    text = str(page.get("extract") or "")
    return {"text": text, "from": "wikipedia.org", "picture": ""} if len(text) > 600 and "disambiguation" not in (page.get("pageprops") or {}) else None


def source(name: str) -> Optional[Dict]:
    """{"text", "from", "picture"} about `name`; the user's own data comes first."""
    own = os.getenv("LONG_FACTS", "").strip()
    if own:
        try:
            page = _maker_page(name) or {}
        except Exception:  # noqa: BLE001 - only for the picture
            page = {}
        return {"text": own[:12000], "from": "your data", "picture": page.get("picture") or ""}
    for look in (_maker_page, _wikipedia):
        try:
            hit = look(name)
        except Exception as e:  # noqa: BLE001 - no source, no spec card
            print(f"[details] {look.__name__}: {str(e)[:100]}", flush=True)
            continue
        if hit:
            return hit
    return None


# ---------------------------------------------------------------- what is shown
TALK = set("main mein hoon hun ho rahe raha rahi chahiye karo karna bataati batati batata bataungi bataunga bataoongi jao ruk kaun kya kahan dekho suno bolo".split())  # half a sentence is no point


def _icon(name) -> Optional[str]:
    return ICONS.get(re.sub(r"[^a-z0-9]", "", str(name or "").lower()))


def _short(text, most: int) -> str:
    text = " ".join(re.sub(r"[^\w\s%+.,'&?!:/₹$-]", "", str(text or "")).split())
    return text if len(text) <= most and text.isascii() | ("₹" in text) else ""


def stands_in(value: str, text: str) -> bool:
    """The value stands in the text as a whole: "240g" matches "240 g", never the 240 of "1240"."""
    parts = re.findall(r"\d+(?:\.\d+)?|[a-z%]+", value.lower())
    return bool(parts) and re.search(r"(?<![\d.])" + r"[\s,\-]*".join(map(re.escape, parts)) + r"(?![\d])", text.lower()) is not None


def together(value: str, label: str, text: str) -> bool:
    """The label belongs to the value: one of its words stands near the figure. "36 Likes" of a stream once became a fact about a game, as its page has a 36 somewhere."""
    figure = re.search(r"\d+(?:\.\d+)?", value)
    asked = [q[:5] for q in re.findall(r"[a-z]{3,}", (label + " " + re.sub(r"[\d.]+", " ", value)).lower())]
    low = text.lower()
    if not figure or not asked:
        return True
    return any(any(q in low[max(0, m.start() - 120):m.end() + 120] for q in asked) for m in re.finditer(r"(?<![\d.])" + re.escape(figure[0]) + r"(?![\d])", low))


def specs(name: str, spoken: str) -> Optional[Dict]:
    src = source(name)
    if not src:
        print(f"[details] no page with data about {name}: no spec card", flush=True)
        return None
    items: List[Dict] = []
    for _ in range(2):
        got = _ask(SPECS.format(name=name, text=src["text"][:9000], spoken=spoken, icons=" ".join(ICONS.values())))
        for x in got.get("items") or []:
            if not isinstance(x, dict):
                continue
            value, label = _short(x.get("value"), 12), _short(x.get("label"), 22)
            if not value or not label or not stands_in(value, src["text"]) or not together(value, label, src["text"]):
                print(f"[details] left out, not in the source: {x.get('value')} {x.get('label')}", flush=True)
            elif not any(_bare(value) == _bare(i["value"]) or _bare(label) == _bare(i["label"]) for i in items):
                items.append({"value": value, "label": label, "icon": _icon(x.get("icon")) or "BadgeCheck"})
        if len(items) >= 3:
            break
    items = items[:3]
    print(f"[details] {name} ({src['from']}): " + ", ".join(f"{i['value']} {i['label']}" for i in items), flush=True)
    real = re.search(r"[\s\-]+".join(map(re.escape, name.split())), src["text"], re.I)  # written as the maker writes it
    return {"title": real[0] if real else name, "items": items, "picture": src["picture"], "from": src["from"]} if len(items) >= 2 else None


def _picture(url: str, footage: Optional[str], assets: str) -> str:
    """The maker's picture, else a frame of the footage; "" when there is none."""
    os.makedirs(assets, exist_ok=True)
    name = f"detail_{hashlib.md5((url or footage or '').encode()).hexdigest()[:8]}.jpg"
    out = os.path.join(assets, name)
    if url:
        try:
            raw = os.path.join(assets, "detail_raw")
            with open(raw, "wb") as f:
                f.write(_get(url)[0])
            subprocess.run(["ffmpeg", "-y", "-v", "error", "-i", raw, "-frames:v", "1", "-q:v", "2", out], capture_output=True, check=True)
            import cv2

            pic = cv2.imread(out)
            if pic is not None and pic.shape[1] >= 600 and 1.2 <= pic.shape[1] / pic.shape[0] <= 2.6:
                return name
        except Exception as e:  # noqa: BLE001
            print(f"[details] picture not usable: {str(e)[:100]}", flush=True)
    if footage and subprocess.run(["ffmpeg", "-y", "-v", "error", "-ss", "0.8", "-i", footage, "-frames:v", "1", "-vf", "crop=iw:iw*0.5:0:(ih-iw*0.5)/2", "-q:v", "2", out],
                                  capture_output=True).returncode == 0 and os.path.isfile(out):
        return name
    return ""


def _said(label: str, words: List[Dict], a: int, b: int) -> Optional[int]:
    """Number of the word in this moment that the label is about; None when nothing of it is said there."""
    import difflib

    for q in (_bare(x) for x in label.split()):
        for i in range(max(0, a - 1), min(len(words), b + 2)) if len(q) > 2 and q not in SMALL else ():
            w = _bare(words[i]["text"])
            if w == q or len(w) > 3 and len(q) > 3 and (w.startswith(q) or q.startswith(w)) or difflib.SequenceMatcher(None, w, q).ratio() >= 0.8:
                return i
    return None


def _fits(t: float, d: float, taken: List[Tuple[float, float]], gap: float) -> bool:
    return all(t >= b + gap or t + d <= a - gap for a, b in taken)


DESIGNS = ("panel", "chalk", "pills", "note", "tiles", "type")


def pick_design() -> str:
    """The design of the finished cards: the one closest to the reference, else one the last three videos did not have."""
    import random

    wanted = os.getenv("STYLE_CARDS", "").strip().lower()
    recent = look_history("detail_designs.json")[-3:]
    return wanted if wanted in DESIGNS else random.choice([d for d in DESIGNS if d not in recent])


TENS = {"paanch": 5, "chhah": 6, "saat": 7, "aath": 8, "nau": 9, "das": 10, "gyarah": 11, "barah": 12, "pandrah": 15, "bees": 20, "pachees": 25, "tees": 30, "chalis": 40, "pachas": 50, "sau": 100}


def figures(label: str) -> str:
    """"Das Subs" is read faster as "10 Subs"."""
    first, _, rest = label.partition(" ")
    return f"{TENS[first.lower()]} {rest}" if rest and first.lower() in TENS else label


def brief(x: Dict) -> str:
    """What a card must say, for the model that designs it itself."""
    p, rows = x["props"], [i["label"] for i in x["props"]["items"] if i["label"]]
    if p["kind"] == "meter":
        low = next(i["label"] for i in p["items"] if i["low"])
        high = next(i["label"] for i in p["items"] if not i["low"])
        return f'a comparison of two sides: "{high}" has more / is high, "{low}" has less / is low; both names stand there'
    if p["kind"] == "points":
        return f'a list that fills, title "{p["title"]}", exactly these rows, each coming in when it is said: ' + ", ".join(f'"{r}"' for r in rows)
    return f'one thing presented big: "{p["title"]}"' + (f' with the small line "{rows[0]}"' if rows else "")


def plan(words: List[Dict], broll: List[Dict], end_at: float, look: Dict, work: str) -> Tuple[List[Dict], List[Dict]]:
    """(details, footage that stays). A detail: {"t", "d", "h", "a", "b", "idea", "props"}, in seconds of the short."""
    if len(words) < 12:
        return [], broll
    spoken, out = " ".join(w["text"] for w in words), []
    base = {"accent": look["accent"], "accent2": look["accent2"], "font": look["big"]["family"], "weight": look["big"]["weight"], "italic": look["big"]["italic"]}
    light = int(look["bgInk"].lstrip("#")[:2], 16) < 128  # a look with dark ink has light cards
    recent = look_history("detail_papers.json")[-1:]
    paper = next(p for p in (("light", "solid") if light else ("solid", "dark")) if p not in recent)
    base["paper"] = paper
    base["design"] = pick_design()

    def cut(x: float) -> float:
        return round(x * FPS) / FPS

    # 1. the thing itself: its specs, right after its footage, else where it is named
    name = _short(_ask(WHAT.format(text=spoken, labels=", ".join(str(b.get("label")) for b in broll) or "none")).get("name"), 40)
    title = next((x.strip() for x in os.getenv("LONG_FACTS", "").splitlines() if x.strip()), "")  # the user's data may open with the name
    if title and len(title) <= 40 and ":" not in title and "\t" not in title and "|" not in title:
        name = _short(title, 40) or name
    card = None
    if name:  # the footage often carries the proper name where the speech was heard wrongly
        import difflib

        mine = [w for w in _slug(name).split("-") if len(w) > 3]
        near = [str(b.get("label")) for b in broll if any(difflib.get_close_matches(w, _slug(str(b.get("label"))).split("-"), 1, 0.78) for w in mine)]
        near = [] if name == title else near
        for name in list(dict.fromkeys(_short(n, 40) for n in near[:1] + [name]))[:2]:
            card = specs(name, spoken) if name else None
            if card:
                break
    if card:
        parts = [x for x in _slug(name).split("-") if len(x) > 3] or _slug(name).split("-")
        said = [w["start"] for w in words if any(p in _bare(w["text"]) or _bare(w["text"]) in p for p in parts if len(_bare(w["text"])) > 3)]
        shown = [b for b in broll if any(p in _slug(str(b.get("label"))) for p in parts)]
        t = shown[0]["t"] + shown[0]["d"] if shown else max(1.4, (said or [2.0])[0])
        d = min(4.6, end_at - t)
        if d >= 3.0:
            t, d = cut(t), cut(d)
            stay = [b for b in broll if b["t"] + b["d"] <= t + 0.05 or b["t"] >= t + d + 0.3]
            for b in broll:
                if b not in stay:
                    print(f"[details] footage {b.get('label')} makes room for the specs", flush=True)
            broll = stay
            pic = _picture(card["picture"], shown[0]["file"] if shown else None, os.path.join(work, "assets"))
            h = HEIGHT["spec"] if pic else 560
            out.append({"t": t, "d": d, "h": h, "idea": f"specs of {name}: " + ", ".join(f"{i['value']} {i['label']}" for i in card["items"]),
                        "props": dict(base, kind="spec", title=card["title"], src=pic or None, items=[dict(x, t=round(0.2 + 0.35 * k, 2)) for k, x in enumerate(card["items"])])})

    # 2. what is said: meter, points, badge
    taken = [(b["t"], b["t"] + b["d"]) for b in broll] + [(x["t"], x["t"] + x["d"]) for x in out]
    first = next((i for i, w in enumerate(words) if w["start"] >= 1.2), 0)
    last = max([i for i, w in enumerate(words) if w["start"] <= end_at - 2.2] or [first])
    count = max(2, min(5, round(end_at / 9)))
    busy = [f"{i}" for i, w in enumerate(words) if any(a - 0.4 < w["start"] < b for a, b in taken)]
    note = f"\nAlready taken by footage: words {', '.join(busy)}." if busy else ""
    room = " ".join(f"{i}:{w['text']}" for i, w in enumerate(words))
    kinds: List[str] = []
    graphics = [(x["t"], x["t"] + x["d"]) for x in out]
    for _ in range(2):
        got = _ask(MOMENTS.format(words=room, count=count, first=first, last=last, taken=note, icons=" ".join(ICONS.values()))).get("moments") or []
        for m in got:
            if not isinstance(m, dict) or len(kinds) >= count:
                continue
            kind, a, b = str(m.get("kind")), _int(m.get("a")), _int(m.get("b"))
            if kind not in ("meter", "points", "badge") or a is None or b is None or not first <= a <= b < len(words) or kinds.count(kind) >= 2:
                continue
            title, items = _short(m.get("title"), 22), []
            for x in m.get("items") or []:
                label = _short(x.get("label"), 30 if kind == "badge" else 24) if isinstance(x, dict) else ""
                label = "" if all(_bare(q) in SMALL for q in label.split()) else label
                at = _said(label, words, a, b)
                if label and at is None:
                    print(f"[details] left out, not said there: {label}", flush=True)
                    continue
                if label and _icon(x.get("icon")):
                    items.append({"label": figures(label), "icon": _icon(x.get("icon")), "low": x.get("low") is True, "at": min(b, max(a, at))})
            items = items[:{"meter": 2, "points": 3, "badge": 1}[kind]]
            talk = sum(bool({_bare(q) for q in i["label"].split()} & TALK) for i in items)
            wrong = kind == "points" and talk > 1 or len(items) < {"meter": 2, "points": 3, "badge": 1}[kind] or kind != "meter" and not title or kind == "meter" and sum(i["low"] for i in items) != 1
            t = max(1.2, words[a]["start"] - 0.15)
            for x, y in taken + [(x, y + 0.5) for x, y in graphics]:  # comes a little later, once the picture before it is gone
                if x - 0.4 < t < y + 0.4 and y + 0.45 - t <= 1.3:
                    t = y + 0.45
            t = cut(t)
            d = cut(min(max(2.4, words[b]["end"] + 0.5 - t), 4.0, end_at - t))
            while not wrong and d > 2.4 and not (_fits(t, d, taken, 0.4) and _fits(t, d, graphics, 0.9)):
                d = cut(d - 0.2)
            if wrong or d < 2.2 or not (_fits(t, d, taken, 0.4) and _fits(t, d, graphics, 0.9)):
                print(f"[details] left out: {kind} {title or [i['label'] for i in items]} at {t:.1f}s ({'incomplete' if wrong else 'no room'})", flush=True)
                continue
            if kind == "badge" and len({_bare(q) for q in items[0]["label"].split()} - {_bare(q) for q in title.split()} - SMALL) < 1:
                items[0]["label"] = ""  # says the title once more
            for k, i in enumerate(items):  # each comes when it is said, all of them in time to be read
                said = words[i.pop("at")]["start"] - t
                i["t"] = round(min(max(0.15 + 0.3 * k, said if k else 0.15), d - 1.2), 2)  # the first is there at once: never an empty card
            out.append({"t": t, "d": d, "h": HEIGHT[kind], "a": a, "b": b, "idea": f"{kind} {title}: " + " / ".join(i["label"] or i["icon"] for i in items),
                        "props": dict(base, kind=kind, title=title, items=items)})
            graphics.append((t, t + d))
            kinds.append(kind)
        if len(kinds) >= count:
            break
    out.sort(key=lambda x: x["t"])
    if out:
        try:
            gone = {i for i in _ask(SENSE.format(text=spoken, list="\n".join(f"{i}: {x['idea']}" for i, x in enumerate(out)))).get("remove") or [] if isinstance(i, int)}
        except Exception:  # noqa: BLE001 - then all stay
            gone = set()
        for i in sorted(gone & set(range(len(out)))):
            print(f"[details] left out, says nothing: {out[i]['idea']}", flush=True)
        out = [x for i, x in enumerate(out) if i not in gone]
    if out:
        _remember("detail_papers.json", paper)
        _remember("detail_designs.json", base["design"])
    for x in out:
        print(f"[details] {x['t']:.1f}s +{x['d']:.1f}: {x['idea']}", flush=True)
    return out, broll


def draw(items: List[Dict], work: str) -> List[Dict]:
    """Draws them; what fails is left out."""
    if not items:
        return []
    for k, x in enumerate(items):
        x["file"] = os.path.join(work, f"detail_{k}.mov")
        x["props"].update(d=x["d"], h=x["h"])
    path = os.path.join(work, "details.json")
    with open(path, "w", encoding="utf-8") as f:
        json.dump({"assets": os.path.join(work, "assets"), "stills": False, "items": [{"id": x.get("id", "Detail"), "file": x["file"], "props": x["props"]} for x in items]}, f, ensure_ascii=False)
    os.makedirs(os.path.join(work, "assets"), exist_ok=True)
    p = subprocess.run(["node", "render_long.mjs", path], cwd=MOTION_DIR, capture_output=True, text=True, encoding="utf-8", errors="replace")
    done = [x for x in items if f"DONE {x['file']}" in p.stdout]
    if len(done) < len(items):
        print(f"[details] {len(items) - len(done)} not drawn: {(p.stdout + p.stderr).strip()[-300:]}", flush=True)
    return done
