"""Info cards and captions from finished parts, the same for shorts and long videos (drawn by motion/src/edit/Kit.tsx).

  moments()  Gemma reads what is said and picks what a card should show; every figure must be spoken there (or stand in the user's own data)
  data()     the same from the data the user pasted
  dress()    Gemma chooses the parts: layout, surface, title, movement, colours, font, 3D objects. It is only offered parts the last videos did
             not have, so no two videos look alike. With a reference video only parts in its style, in its colours.
  CAPTIONS   twenty caption builds (with karaoke), in the same form as the ones Gemma invents (design.own_caption)"""
import json
import os
import random
import re
import shutil
from typing import Dict, List, Optional, Tuple

from . import compose as co
from . import design
from .details import ICONS, TALK, _fits, _icon, _said, _short, stands_in, together
from .video_edit import SMALL, _ask, _bare, _int, _remember, look_history

FPS = 30
# layout: what it is for, height in a short
LAYOUTS = {
    "versus": ("two sides against each other, VS between them", 640), "ranking": ("numbered rows, number one stands out", 660), "stats": ("figures in tiles", 620),
    "checklist": ("rows that are ticked off", 640), "hero": ("one big picture with a short text beside it", 540), "wall": ("only very big words", 560),
    "specs": ("picture at the side, figures below each other", 680), "timeline": ("points on a line", 580), "steps": ("numbered boxes with arrows between", 620),
    "map": ("a title that branches into boxes", 680), "notification": ("messages dropping in like on a phone", 620), "hud": ("status bars like in a game", 620),
    "chat": ("speech bubbles", 600), "bignum": ("one gigantic figure", 560), "bars": ("columns that grow", 700), "hbars": ("lying bars that fill", 680),
    "beforeafter": ("the old one is crossed out, an arrow to the new one", 600), "line": ("a graph line that draws itself", 700), "ring": ("a ring that fills to the percentage", 620),
    "pictogram": ("ten people, some light up", 640), "date": ("a calendar sheet", 560), "score": ("stars that fill", 560)}
FOR = {  # what a card says -> layouts that can show it
    "versus": ("versus", "hud", "map", "chat"), "list": ("checklist", "map", "notification", "ranking", "steps"), "steps": ("steps", "timeline", "checklist", "map"),
    "stats": ("stats", "notification", "specs", "map"), "compare": ("bars", "hbars", "ranking", "hud"), "before_after": ("beforeafter", "versus"),
    "timeline": ("timeline", "notification", "map"), "percent": ("ring", "pictogram", "bignum"), "score": ("score", "bignum"), "date": ("date", "bignum"), "number": ("bignum",),
    "fact": ("hero", "wall"), "question": ("chat", "hero", "wall"), "specs": ("specs", "stats", "checklist")}
NEED = {"versus": (2, 2), "list": (2, 4), "steps": (2, 3), "stats": (2, 4), "compare": (2, 4), "before_after": (2, 2), "timeline": (2, 4), "percent": (1, 1), "score": (1, 1), "date": (1, 1),
        "number": (1, 1), "fact": (0, 1), "question": (1, 2), "specs": (2, 4)}
SKINS = {"flat": "one calm colour", "glow": "soft light in two colours", "grid": "technical lines, thin frames", "dots": "comic dots, thick outlines and hard shadows", "paper": "notebook, handwriting",
         "chalk": "black board, handwriting", "glass": "coloured glass", "bold": "one strong colour, blocks", "stripe": "slanting stripes, sporty"}
HEADS = {"big": "strong word coloured", "object": "3D object before it", "marker": "text marker behind it", "underline": "line drawn under it", "ticker": "news strip", "neon": "neon light", "glitch": "digital glitch"}
MOVES = ("rise", "slide", "zoom", "flip", "drop", "blur")
FACES = ["Montserrat", "Archivo Black", "Poppins", "Outfit", "Sora", "Space Grotesk", "Inter Tight", "Bangers", "Luckiest Guy", "Bebas Neue", "Anton", "Kanit", "Baloo 2"]
LOUD = {"Bangers", "Luckiest Guy", "Baloo 2"}  # not for serious topics
# a reference video allows only what looks like it (style_ref.design_of)
LIKE = {"chalk": (("chalk",), ("underline", "marker"), ("checklist", "map", "steps", "versus", "stats", "beforeafter", "bars")), "pills": (("glow", "flat", "glass"), ("ticker", "marker", "big"), ()),
        "note": (("paper",), ("marker", "underline"), ()), "tiles": (("flat", "bold", "dots"), ("big", "object"), ()), "type": (("flat", "bold"), ("big",), ("wall", "bignum")), "panel": (("glow", "flat", "grid"), ("big", "object"), ())}
NUM = {"ek": 1, "do": 2, "teen": 3, "char": 4, "chaar": 4, "paanch": 5, "chhah": 6, "saat": 7, "aath": 8, "nau": 9, "das": 10, "gyarah": 11, "barah": 12, "pandrah": 15, "bees": 20, "bis": 20, "pachees": 25, "tees": 30,
       "chalis": 40, "pachas": 50, "sau": 100}

MOMENTS = """You edit a video of an Indian creator (Hinglish). The spoken words with their numbers:
{words}

An info card comes in at up to {count} moments, spread over words {first} to {last}. Choose the moments where a card makes the thought clearer; what it shows must be understood without sound.{taken}
Kinds:
- "versus": two named things against each other (2 items). "low": true for the weaker, cheaper or smaller one, only if the speaker says so
- "list": 2-4 things of one kind that the speaker names one after the other; "steps": 2-3 things to do in that order (2-3 items)
- "stats": 2-4 different figures; "compare": 2-4 figures of the SAME kind (sales, prices, views); "before_after": an old and a new value (2 items); "timeline": 2-4 years or dates
- "percent", "score" (like 8/10), "date", "number": 1 item with that one figure as "value"
- "fact": one surprising or important statement: "title" 1-3 words, 1 item with a "label" of 2-5 words. "question": a question the speaker asks (1 item), with the answer as second item if it is given at once
Use different kinds. One thought is one moment. Prefer kinds with several items; "fact" only for what matters most.
Every text is Hinglish in Roman letters, correctly spelled, short: "title" 1-4 words that name the topic of the card, "label" 1-3 words that name a thing. Only what the speaker says: no new facts, no emoji,
nothing about follow, like or subscribe. "value": a figure exactly as spoken, in digits ("374", "₹500", "85%", "2026", "19 November"), else "".
"a", "b": first and last word of the moment. "word": number of the word at which the item is said.
"icon": the one that shows the thing, from: {icons}
Return JSON: {{"moments": [{{"kind": "", "a": 0, "b": 0, "title": "", "items": [{{"label": "", "value": "", "icon": "", "word": 0, "low": false}}]}}]}}"""
DATA = """The creator of a video gives this data for its info cards:
{text}

The spoken words of the video with their numbers: {words}

Make 1 to {count} cards ONLY from this data; the figures exactly as they stand there. Kinds: "specs" (2-4 different facts about one thing), "compare" (2-4 figures of the same kind and unit), "timeline"
(2-4 years or dates), "stats" (2-4 figures), "before_after" (2), "percent", "date", "number" (1 item). "a": number of the word at which the topic of the card is spoken about.
"title": 1-4 words, the name of the thing or topic. "label": 1-3 words. "icon": one of {icons}
Return JSON: {{"cards": [{{"kind": "", "a": 0, "title": "", "items": [{{"label": "", "value": "", "icon": ""}}]}}]}}"""
SENSE = """An Indian creator says in a video: {text}

These info cards were made for it:
{list}
Read each card alone, like a viewer with the sound off. Which must go: pieces of a sentence that mean nothing, two things that are no opposites, wrong or doubled content, a title that does not fit its
rows? Good cards stay. If only a title is clumsy, give a better one (1-4 words, Hinglish). Return JSON: {{"remove": [numbers], "titles": {{"0": "better title"}}}}"""
DRESS = """You are the art director of one video of an Indian creator. What it is about: {topic}
Mood: {mood}. It shows: {seen}
{ref}
Its info cards:
{cards}
Choose the look so that it fits THIS topic (a game: its own colours; medicine: clean and trustworthy; money, tech, comedy ... each its own), nothing generic.
- "skin", for all cards: {skins}
- "head", the titles: {heads}
- "move": {moves}. "font": {fonts}
- "bg", "ink", "accent", "accent2": colours as #rrggbb. ink is read easily on bg, accent stands out from bg strongly, accent2 is a second, deeper colour. {colours}
- for every card "layout": one of the layouts listed for it, the one that shows its content best; a different one for each card if possible
- for every card "object": the 3D object for its topic, and "objects": one for every row, or "" where none really shows the thing: {objects}
Return JSON: {{"skin": "", "head": "", "move": "", "font": "", "bg": "#", "ink": "#", "accent": "#", "accent2": "#", "cards": [{{"n": 0, "layout": "", "object": "", "objects": ["", ""]}}]}}"""


def _figure(value: str) -> Optional[float]:
    """The size of a figure, to compare bars: "65M" = 65 000 000."""
    m = re.search(r"\d[\d,]*(?:\.\d+)?", value)
    if not m:
        return None
    rest = value[m.end():].strip().lower()
    for word, k in (("crore", 1e7), ("cr", 1e7), ("lakh", 1e5), ("bn", 1e9), ("billion", 1e9), ("million", 1e6), ("b", 1e9), ("m", 1e6), ("k", 1e3), ("hazaar", 1e3)):
        if re.match(rf"{word}(?![a-z])" if len(word) < 3 else word, rest):
            return float(m[0].replace(",", "")) * k
    return float(m[0].replace(",", ""))


def _unit(value: str) -> str:
    return re.sub(r"[\d.,\s+]|million|billion|lakh|crore|cr\b|[kmb]\b", "", value.lower())


def _spoken(value: str, words: List[Dict], a: int, b: int) -> bool:
    """Every figure of the value is said in (or right beside) this moment."""
    near = " ".join(w["text"] for w in words[max(0, a - 6):b + 7]).lower().replace(",", "")
    said = set(re.findall(r"\d+(?:\.\d+)?", near)) | {str(NUM[w]) for w in re.findall(r"[a-z]+", near) if w in NUM}
    have = re.findall(r"\d+(?:\.\d+)?", value.replace(",", ""))
    letters = [w for w in re.findall(r"[a-z]{4,}", value.lower())]
    unit = "%" not in value or re.search(r"%|percent|pratishat|fisadi", near)
    return bool(have) and all(x in said for x in have) and all(w[:4] in near for w in letters) and bool(unit)


def _card(m: Dict, check, kinds=NEED) -> Optional[Dict]:
    """A checked card, or None. `check(item)` gives the item's word number, or None when it must go."""
    kind = str(m.get("kind") or "")
    if kind not in kinds:
        return None
    title, items = _short(m.get("title"), 26), []
    for x in m.get("items") or []:
        if not isinstance(x, dict):
            continue
        value, label = _short(x.get("value"), 14), _short(x.get("label"), 30)
        if value and not re.search(r"\d", value):
            label, value = label or value, ""
        if label and re.fullmatch(r"\d+", label.split()[0]) and not value and len(label.split()) > 1 and kind in ("stats", "compare"):
            value, label = label.split()[0], " ".join(label.split()[1:])
        if value and label.lower().startswith(value.lower() + " "):
            label = label[len(value):].strip()
        if not label or label == value or all(_bare(q) in SMALL for q in label.split()) or any(_bare(label) == _bare(i["label"]) for i in items):
            continue
        if not value and all(_bare(q) in {_bare(y) for y in title.split()} | SMALL for q in label.split()) and kind in ("steps", "list") or kind in ("steps", "list") and not value and _bare(label) in _bare(title.replace(" ", "")):
            continue  # "Check" in a "Check List"
        at = check(label, value, x)
        if at is None:
            print(f"[kit] left out, not said there: {value} {label}".rstrip(), flush=True)
            continue
        items.append({"label": label, "value": value, "icon": _icon(x.get("icon")) or "", "low": x.get("low") if kind in ("versus", "list") and x.get("low") is True else None, "at": at})
    low, high = kinds[kind]
    items = items[:high]
    if kind in ("stats", "compare", "before_after", "percent", "score", "date", "number", "timeline") and any(not i["value"] for i in items):
        if kind in ("stats", "timeline", "compare") and len(items) >= 2 and not any(i["value"] for i in items):
            kind, low = "list", 2
        else:
            items = [i for i in items if i["value"]]
    if kind == "compare" and len({_unit(i["value"]) for i in items}) > 1:
        kind = "stats"
    if kind == "percent" and items and "%" not in items[0]["value"]:
        kind = "number"
    if kind == "score" and items and not re.search(r"\d\s*(/|out of)\s*\d", items[0]["value"]):
        kind = "number"
    if kind == "versus" and len(items) == 2:
        lows = [i["low"] for i in items]
        for i in items:
            i["low"] = bool(i["low"]) if lows.count(True) == 1 else None
    if len(items) < max(low, 1 if kind == "fact" else low) or kind not in ("versus", "question", "number", "percent") and not title:
        return None
    if kind == "compare":
        for i in items:
            i["share"] = _figure(i["value"])
        if len(items) < 2 or min(i["share"] or 0 for i in items) <= 0:
            kind = "stats"
    talk = sum(bool({_bare(q) for q in i["label"].split()} & TALK) for i in items)
    if kind in ("list", "steps", "versus") and talk > len(items) / 2:
        return None
    return {"kind": kind, "title": title, "items": items}


# a label that ends like this is a piece of a sentence ("Creator Ban" of "creator ban bhi jaaye")
OPEN = set("ban bana kar de do di diya le li liya ho hue hua hui ja aa aaya lage laga lagi rahe raha rahi ki ka ke ko se ne par mein jo jitne itne utne bhi aur ek hai hain the tha thi".split())


VAGUE = {"koi", "kuch", "kuchh", "sab", "sabhi", "yeh", "ye", "woh", "wo", "abhi"}  # "Koi bhi game" is no information


def weak(card: Dict) -> bool:
    """A card of a short that tells the viewer nothing: pieces of sentences, or rows that only repeat the title."""
    if any(i["value"] for i in card["items"]) or card["kind"] not in ("list", "steps", "versus", "fact", "timeline"):
        return False
    title = {_bare(q) for q in card["title"].split()}
    rows = [[_bare(q) for q in i["label"].split()] for i in card["items"]]
    if card["kind"] == "steps" and len(rows) < 3 or any(set(r) & VAGUE for r in rows):
        return True
    return any(r[-1] in OPEN for r in rows) or card["kind"] != "fact" and all(set(r) <= title | SMALL for r in rows)


def moments(words: List[Dict], count: int, taken: List[Tuple[float, float]], first: float, end: float, side: bool = False) -> List[Dict]:
    """Cards about what is said: {"t", "d", "a", "b", "kind", "title", "items"}, none of them over `taken`."""
    ids = [i for i, w in enumerate(words) if first <= w["start"] <= end - 2.2]
    if len(ids) < 8 or count < 1:
        return []
    lo, hi = ids[0], ids[-1]
    busy = [str(i) for i in ids if any(a - 0.4 < words[i]["start"] < b for a, b in taken)]
    prompt = MOMENTS.format(words=" ".join(f"{i}:{words[i]['text']}" for i in range(max(0, lo - 8), min(len(words), hi + 9))), count=count, first=lo, last=hi, icons=" ".join(ICONS.values()),
                            taken=f"\nAlready taken by footage: words {', '.join(busy)}." if busy else "")
    money = set(re.findall(r"\b(\d+)\W+(?:rupe|rupa|rs\b)", " ".join(w["text"] for w in words).lower().replace(",", "")))
    out: List[Dict] = []
    for _ in range(3):
        for m in _ask(prompt).get("moments") or []:
            a, b = (_int(m.get("a")), _int(m.get("b"))) if isinstance(m, dict) else (None, None)
            if a is None or b is None or not lo <= a <= b < len(words) or len(out) >= count:
                continue

            def check(label, value, x):
                if value and not _spoken(value, words, a, b):
                    return None
                at = _said(label, words, a - 3, b + 3)
                w = _int(x.get("word"))
                if at is None and value and w is not None and a - 1 <= w <= b + 2:
                    at = w  # "374 views aaye": the figure itself was checked
                if at is None and not value and m.get("kind") == "versus":
                    at = a if _said(label, words, 0, len(words) - 1) is not None else None  # the two sides are named somewhere in the video
                return None if at is None else min(b, max(a, at))
            card = _card(m, check)
            if card and card["kind"] == "steps" and len(card["items"]) == 2:
                card["kind"] = "list"  # two things to check ("Composition", "Strength") are no steps, but a good list
            if not card or any(x["kind"] == card["kind"] and x["kind"] in ("fact", "question") for x in out):
                continue
            if not side and weak(card):
                print(f"[kit] left out, a piece of a sentence: {say(card)}", flush=True)
                continue
            named = lambda c: {_bare(q) for i in c["items"] for q in i["label"].split()}  # noqa: E731
            if not any(i["value"] for i in card["items"]) and any(named(card) <= named(x) for x in out):
                print(f"[kit] left out: {card['title']} shows only what a card before it showed", flush=True)
                continue
            figures = lambda c: {re.sub(r"[^\d.]", "", i["value"]) for i in c["items"]} - {""}  # noqa: E731
            if len(figures(card)) > 1 and any(figures(card) <= figures(x) for x in out):
                print(f"[kit] left out: {card['title']} shows the figures of a card before it", flush=True)
                continue
            t = max(first, words[a]["start"] - 0.15)
            for x, y in sorted(taken + [(o["t"], o["t"] + o["d"] + 0.5) for o in out]):
                if x - 0.4 < t < y + 0.4 and y + 0.45 - t <= 1.6:
                    t = y + 0.45  # a little later, once the picture before it is gone
            t = round(t * FPS) / FPS
            need = 2.4 + 0.45 * max(0, len(card["items"]) - 1)
            d = min(max(need, words[b]["end"] + 0.7 - t), 6.0, end - t)
            free = lambda q: _fits(t, q, taken, 0.35) and _fits(t, q, [(o["t"], o["t"] + o["d"]) for o in out], 0.9)  # noqa: E731
            while d > need and not free(d):
                d -= 0.2
            if d < need - 0.05 or not free(d):
                print(f"[kit] left out: {card['kind']} {card['title']} at {t:.1f}s (no room)", flush=True)
                continue
            d = round(d * FPS) / FPS
            bare = [i for i in card["items"] if re.fullmatch(r"[\d,]+", i["value"])]
            cash = [i for i in card["items"] if "₹" in i["value"] or i["value"].replace(",", "") in money]
            for i in bare if cash and card["kind"] in ("versus", "compare", "before_after") else [i for i in bare if i in cash]:  # "100 rupe" -> ₹100, and what it is compared with too
                i["value"] = "₹" + i["value"]
            for k, i in enumerate(card["items"]):  # each comes when it is said, all in time to be read
                i["t"] = round(min(max(0.2 + 0.3 * k, words[i.pop("at")]["start"] - t if k else 0.2), d - 1.4 + 0.12 * k, (0.7 if card["kind"] in ("versus", "before_after") else 0.2 + 1.2 * k) if k else 9), 2)
            out.append({"t": t, "d": d, "a": a, "b": b, **card})
        fresh = [x for x in out if not x.get("read")]
        kept = sense(sorted(fresh, key=lambda x: x["t"]), words)
        kept = [x for x in kept if side or not weak(x)]  # the title may be a new one
        for x in kept:
            x["read"] = True
        out = [x for x in out if x.get("read")]
        if len(out) >= count * 0.75:
            break
        full = taken + [(o["t"] - 1.2, o["t"] + o["d"] + 1.2) for o in out]
        empty, run = [], []
        for i in ids + [10 ** 9]:  # stretches of words that still have nothing
            if i < 10 ** 9 and not any(x < words[i]["start"] < y for x, y in full):
                run.append(i)
            elif run:
                empty += [f"{run[0]} to {run[-1]}"] if words[run[-1]]["end"] - words[run[0]]["start"] > 3.2 else []
                run = []
        if not empty:
            break
        prompt = MOMENTS.format(words=" ".join(f"{i}:{words[i]['text']}" for i in range(max(0, lo - 8), min(len(words), hi + 9))), count=count - len(out), first=lo, last=hi, icons=" ".join(ICONS.values()),
                                taken=f"\nOnly in these stretches, everything else has a picture already: words {', '.join(empty)}. Take exact words of the speaker for the labels.")
    for x in out:
        x.pop("read", None)
    return sorted(out, key=lambda x: x["t"])


def say(x: Dict) -> str:
    return f'{x["kind"]} "{x["title"]}": ' + " / ".join(f"{i['value']} {i['label']}".strip() + (" (less)" if i.get("low") else "") for i in x["items"])


def sense(cards: List[Dict], words: List[Dict]) -> List[Dict]:
    if not cards:
        return cards
    try:
        d = _ask(SENSE.format(text=" ".join(w["text"] for w in words[max(0, cards[0]["a"] - 40):cards[-1]["b"] + 40]), list="\n".join(f"{n}: {say(x)}" for n, x in enumerate(cards))))
    except Exception:  # noqa: BLE001 - then all stay
        return cards
    gone = {i for i in d.get("remove") or [] if isinstance(i, int)}
    better = d.get("titles") if isinstance(d.get("titles"), dict) else {}
    for n, x in enumerate(cards):
        new = _short(better.get(str(n)), 26)
        if new and not re.search(r"\d", new) and x["title"]:
            x["title"] = new
        if n in gone:
            print(f"[kit] left out, says nothing: {say(x)}", flush=True)
    return [x for n, x in enumerate(cards) if n not in gone]


def data(text: str, words: List[Dict], count: int, first: float, end: float) -> List[Dict]:
    """Cards from the user's own data; a figure that does not stand there is never shown."""
    text = (text or "").strip()[:12000]
    if not text:
        return []
    out: List[Dict] = []
    for m in _ask(DATA.format(text=text, words=" ".join(f"{i}:{w['text']}" for i, w in enumerate(words))[:9000], count=count, icons=" ".join(ICONS.values()))).get("cards") or []:
        a = _int(m.get("a")) if isinstance(m, dict) else None
        if a is None or not 0 <= a < len(words):
            continue
        card = _card(m, lambda label, value, x: a if not value or stands_in(value, text) and together(value, label, text) else None)
        if not card or not any(i["value"] for i in card["items"]):
            continue
        d = 3.4 + 0.5 * len(card["items"])
        t = max(first, words[a]["start"] - 0.1)
        for o in sorted(out, key=lambda x: x["t"]):
            if not _fits(t, d, [(o["t"], o["t"] + o["d"])], 0.8):
                t = o["t"] + o["d"] + 0.8
        if t + d > end:
            continue
        for k, i in enumerate(card["items"]):
            i.pop("at")
            i["t"] = round(0.2 + 0.4 * k, 2)
        out.append({"t": round(t * FPS) / FPS, "d": round(d * FPS) / FPS, "a": a, "b": min(len(words) - 1, a + 12), "own": True, **card})
        print(f"[kit] from the user's data: {say(out[-1])}", flush=True)
    return out


def from_fact(x: Dict, t: float, d: float, a: int) -> Dict:
    """A data card of long_prep.cards() in the form of this module."""
    rows = x.get("bars") or x.get("rows") or []
    big = x.get("big") or (f"{x['to']}{x.get('unit') or ''}" if x.get("to") is not None else "")
    if len(rows) >= 2 and all(r[1] and r[1] > 0 for r in rows):
        kind, items = "compare", [{"label": str(r[0]), "value": str(r[2]), "share": float(r[1])} for r in rows[:4]]
        if len({_unit(i["value"]) for i in items}) > 1:
            kind = "stats"
    else:
        kind, items = ("percent" if "%" in big else "number"), [{"label": x["label"], "value": big}]
        if x.get("date") and big:
            kind, items = "specs", items + [{"label": "Release", "value": str(x["date"]), "icon": "Calendar"}]
    for k, i in enumerate(items):
        i.update(t=round(0.3 + 0.4 * k, 2), icon=i.get("icon", ""), low=None)
    return {"t": t, "d": d, "a": a, "b": a, "kind": kind, "title": x["name"], "items": items, "own": True, "note": str(x.get("date") or "") if kind != "specs" else ""}


def reference() -> str:
    return os.getenv("STYLE_REFERENCE", "").strip()


def _fresh(have: List[str], history: List[str], least: int) -> List[str]:
    """What was not used lately; the longest unused come back when too few are left."""
    left = [x for x in have if x not in history]
    for x in dict.fromkeys(history):
        if len(left) >= min(least, len(have)):
            break
        if x in have and x not in left:
            left.append(x)
    return left


def dress(cards: List[Dict], words: List[Dict], mood: str, seen: str, assets: str, place: str = "top", ref: str = "") -> List[Dict]:
    """The parts of every card, chosen by Gemma from what the last videos did not have; gives each its "props" (Kit.tsx) and "h"."""
    if not cards:
        return cards
    said = reference()
    like = LIKE.get(os.getenv("STYLE_CARDS", "").strip().lower()) if said else None
    moves = _fresh(list(MOVES), look_history("kit_moves.json")[-2:], 3)
    skins = list(like[0]) if like else random.sample(_fresh(list(SKINS), look_history("kit_skins.json")[-4:], 4), 4)
    heads = list(like[1]) if like else random.sample(_fresh(list(HEADS), look_history("kit_heads.json")[-3:], 4), 4)
    serious = re.search(r"serious|calm|sad|clean|premium", mood or "") is not None or re.search(r"\b(dawa|dawai|medicine|doctor|health|pharma|bimari|loan|paisa|invest)", " ".join(w["text"] for w in words).lower()) is not None
    if serious and not like:
        heads = [h for h in heads if h not in ("glitch", "neon")] or ["big"]
    faces = [f for f in _fresh(FACES, look_history("kit_fonts.json")[-4:], 6) if not (serious and f in LOUD)]
    faces = random.sample(faces, min(5, len(faces)))
    old = [] if like else look_history("kit_layouts.json")[-7:]
    offer = []
    for x in cards:
        can = [q for q in FOR[x["kind"]] if q != "hud" or x["kind"] != "versus" or any(i.get("low") for i in x["items"])]
        can = [q for q in can if q != "ranking" or x["kind"] == "compare" or re.search(r"\b(top|best|number|rank)", (x["title"] + " " + " ".join(w["text"] for w in words[x["a"]:x["b"] + 1])).lower())]
        can = [q for q in can if q not in ("steps", "map", "specs") or len(x["items"]) <= 3]
        if x["kind"] == "compare" and all(re.fullmatch(r"(19|20)\d\d|[A-Z][a-z]{2,8}", i["label"]) for i in x["items"]) and len(x["items"]) > 2:
            can = ["line", "bars"]
        if like and like[2]:
            can = [q for q in can if q in like[2]] or can
        offer.append(_fresh(can, old, 1) if len(can) > 1 else can)
    have = [n for n in co.names() if not n.lower().startswith("big ")]
    topic = " ".join(w["text"] for w in words)[:1500]
    hexes = [c for c in re.findall(r"#[0-9a-fA-F]{6}", said)]
    try:
        g = _ask(DRESS.format(topic=topic, mood=mood or "clean", seen=(seen or "a person speaking")[:300], ref=ref, moves=", ".join(moves), fonts=", ".join(faces), objects=", ".join(have),
                              cards="\n".join(f"{n}: {say(x)}  -> layouts: " + "; ".join(f"{q} ({LAYOUTS[q][0]})" for q in offer[n]) for n, x in enumerate(cards)),
                              skins="; ".join(f"{s} ({SKINS[s]})" for s in skins), heads="; ".join(f"{h} ({HEADS[h]})" for h in heads),
                              colours=f"Use the colours of the reference: {', '.join(hexes)}." if hexes else f"Light and coloured backgrounds as gladly as dark ones. Backgrounds of the last videos, take a clearly different colour: {', '.join(look_history('kit_colours.json')[-4:]) or 'none'}."))
    except Exception as e:  # noqa: BLE001 - the parts can also be drawn by lot
        print(f"[kit] parts by lot: {str(e)[:100]}", flush=True)
        g = {}
    hexa = lambda v, other: v if re.fullmatch(r"#[0-9a-fA-F]{6}", str(v)) else other  # noqa: E731
    skin = g.get("skin") if g.get("skin") in skins else random.choice(skins)
    head = g.get("head") if g.get("head") in heads else random.choice(heads)
    move = g.get("move") if g.get("move") in moves else random.choice(moves)
    font = next((f for f in faces if f.lower() == str(g.get("font") or "").lower()), random.choice(faces))
    bg, accent, accent2 = hexa(g.get("bg"), "#10122b"), hexa(g.get("accent"), "#ffd166"), hexa(g.get("accent2"), "#5b2bd9")
    if skin == "chalk":
        bg = "#18211d"
    light = design.lum(bg) > 0.3
    ink = hexa(g.get("ink"), "#ffffff")
    if design.contrast(design.lum(ink), design.lum(bg)) < 6:
        ink = "#14151b" if light else "#ffffff"
    accent = readable(accent, bg)
    if head == "neon" and (light or skin == "paper"):
        head = "marker"
    os.makedirs(assets, exist_ok=True)

    def thing(name) -> Optional[str]:
        real = co.find_name(str(name), co.names()) if name else None
        file = co.object_file(real) if real else None
        if not file:
            return None
        shutil.copyfile(file, os.path.join(assets, os.path.basename(file)))
        return os.path.basename(file)
    pick = {int(c["n"]): c for c in g.get("cards") or [] if isinstance(c, dict) and str(c.get("n")).isdigit()}
    used: List[str] = []
    for n, x in enumerate(cards):
        c = pick.get(n, {})
        layout = c.get("layout") if c.get("layout") in offer[n] and c.get("layout") not in used[-2:] else random.choice([q for q in offer[n] if q not in used[-3:]] or offer[n])
        used.append(layout)
        obj, objs = thing(c.get("object")), c.get("objects") if isinstance(c.get("objects"), list) else []
        rows = [thing(o) for o in objs[:len(x["items"])]] + [None] * len(x["items"])
        if len({r for r in rows if r}) < len([r for r in rows if r]) or any(r is None for r in rows[:len(x["items"])]):
            rows = [None] * len(x["items"])  # all rows with an object of their own, or all with a line icon
        items = [{k: v for k, v in dict(i, obj=rows[k_], icon=i.get("icon") or "BadgeCheck").items() if v not in (None, "")} for k_, i in enumerate(x["items"])]
        if layout == "ranking" and x["kind"] == "compare":
            items = [dict(i, t=t["t"]) for i, t in zip(sorted(items, key=lambda i: -i["share"]), items)]
        h = LAYOUTS[layout][1] + (90 if len(items) == 4 and layout in ("ranking", "checklist", "notification", "hbars") else 0)
        x["layout"], x["h"] = layout, h
        side = {"top": (112, 1), "side": (56, 0.69), "full": (66, 1.28)}[place if place == "top" else x.get("place", "side")]
        x["props"] = {"d": x["d"], "w": 1080, "h": h if place == "top" else h + (110 if x.get("place", "side") == "side" else 0), "top": side[0], "place": "top" if place == "top" else x.get("place", "side"), "scale": side[1],
                      "layout": layout, "title": x["title"], "items": items, "obj": obj, "skin": skin, "head": head, "move": move, "flip": bool(n % 2), "bg": bg, "ink": ink, "accent": accent, "accent2": accent2, "font": font}
        x["props"] = {k: v for k, v in x["props"].items() if v is not None}
        if x.get("note"):
            x["props"]["note"] = x["note"]
        _remember("kit_layouts.json", layout)
        print(f"[kit] {x['t']:.1f}s +{x['d']:.1f} {layout}: {say(x)}", flush=True)
    for file, v in (("kit_moves.json", move), ("kit_skins.json", skin), ("kit_heads.json", head), ("kit_fonts.json", font), ("kit_colours.json", bg)):
        _remember(file, v)
    print(f"[kit] look by Gemma: {skin}, titles {head}, {font}, moves {move}, {bg} {ink} {accent} {accent2}" + (", like the reference" if like else ""), flush=True)
    return cards


# ---------------------------------------------------------------- where a card stands
ZONE = {"top": 0, "float": 0, "left": 0, "right": 0, "window": 1, "loose": 2, "low": 3, "low_turned": 3, "side": 4, "turned": 4, "corner": 4}  # what looks alike


def _turns(offers: List[List[str]], file: str) -> List[str]:
    """A place for every card: none twice before all were used, the next one in another part of the picture, the last videos' places later."""
    old, used, out = look_history(file)[-4:], [], []
    for can in offers:
        count = lambda q: (used.count(q), bool(used) and ZONE.get(q, q) == ZONE.get(used[-1], used[-1]), sum(ZONE.get(q, q) == ZONE.get(u, u) for u in used), q in old)  # noqa: E731
        best = min(count(q) for q in can)
        out.append(random.choice([q for q in can if count(q) == best]))
        used.append(out[-1])
    for q in out:
        _remember(file, q)
    return out


def _loose(x: Dict) -> bool:
    return x["kind"] in ("list", "stats", "versus", "compare", "specs") and 2 <= len(x["items"]) <= 4 and all(len(i["label"]) <= 22 for i in x["items"])


def spots_short(cards: List[Dict], head) -> None:
    """Eight places in an upright video. `head(t, d)` -> (x0, y0, x1, y1) or None. The speaker moves down as far as the card needs; the low places are only for a head high enough."""
    offers = []
    for x in cards:
        z, h = head(x["t"], x["d"]), x["h"]
        can = ["top", "float", "left", "right", "window"] + (["loose"] if _loose(x) else [])
        if z and z[1] - 60 >= 470 and (1720 - z[3] - 10) / h >= 0.64:  # the card fits under the chin, the captions go above the head
            can += ["low", "low_turned"]
        offers.append(can)
    for x, q in zip(cards, _turns(offers, "kit_spots.json")):
        h, z = x["h"], head(x["t"], x["d"])
        hair = z[1] - 60 if z else 520
        x["spot"], x["cap"], x["oy"], bottom = q, None, 0, h
        spot = None
        if q == "float":
            spot, bottom = {"x": 54, "y": 90, "s": 0.9, "from": "up"}, 90 + h * 0.9
        elif q in ("left", "right"):
            spot = {"x": 34 if q == "left" else 1080 - 34 - 778, "y": 130, "s": 0.72, "turn": 13 if q == "left" else -13, "lean": -1.5 if q == "left" else 1.5, "from": q}
            bottom = 130 + h * 0.72
        elif q in ("low", "low_turned"):
            s = round(min(0.84 if q == "low" else 0.74, (1720 - z[3] - 10) / h if z else 0.7), 3)
            y = round(1720 - h * s)
            spot = {"x": round((1080 - 1080 * s) / 2) if q == "low" else 40, "y": 70, "s": s, "from": "down" if q == "low" else "left", **({} if q == "low" else {"turn": 12, "lean": 1.5})}
            x["oy"], x["cap"], bottom = y - 70, round(hair - 190), 0
        elif q == "window":
            b = round(50 + h * 0.86)
            spot, bottom = {"x": 76, "y": 30, "s": 0.86, "hole": [64, b, 952, 1810 - b]}, b
        elif q == "loose":
            n = len(x["items"])
            spot = {"x": 40, "y": 84, "s": 1, "boxes": [[34 if i % 2 == 0 else 556, 190 + (i // 2) * 232 + (i % 2) * 44, 490, 204] for i in range(n)]}
            bottom = 190 + ((n + 1) // 2) * 232 + (44 if n % 2 == 0 else 0)
        if spot:
            tall = 1920 if q == "window" else round(h * spot["s"]) + 150 if x["oy"] else round(bottom) + 60
            x["props"].update(place="spot", spot={"cw": 1080, "ch": tall // 2 * 2, **spot})
        x["down"] = 0 if x["oy"] else max(0, min(620 if q in ("window", "loose") else 500, round(bottom + 50 - hair)))
        print(f"[kit] {x['t']:.1f}s place: {q}", flush=True)


def spots_wide(cards: List[Dict]) -> None:
    """Eight places in a wide video. The speaker stands on the other side; "full" is chosen before."""
    side = [x for x in cards if x.get("place", "side") == "side"]
    offers = [["side", "right", "turned", "right_turned", "corner", "window"] + (["loose"] if _loose(x) else []) for x in side]
    for x, q in zip(side, _turns(offers, "kit_spots_wide.json")):
        h = x["props"]["h"]
        x["spot"], spot = q, None
        w, y = 1080 * 0.69, max(40, round((850 - h * 0.69) / 2))
        if q == "right":
            spot = {"x": round(1920 - 72 - w), "y": y, "s": 0.69, "from": "right"}
        elif q == "turned":
            spot = {"x": 78, "y": y, "s": 0.69, "turn": 15, "lean": -1.5, "from": "left"}
        elif q == "right_turned":
            spot = {"x": round(1920 - 78 - w), "y": y, "s": 0.69, "turn": -15, "lean": 1.5, "from": "right"}
        elif q == "corner":
            spot = {"x": 64, "y": 60, "s": 0.56, "from": "up"}
        elif q == "window":
            spot = {"x": 50, "y": round((1080 - h * 0.74) / 2), "s": 0.74, "hole": [900, 80, 950, 920]}
            x["place"] = "window"
        elif q == "loose":
            n = len(x["items"])
            top = round((850 - 100 - n * 172) / 2) + 30
            spot = {"x": 90, "y": top, "s": 1, "boxes": [[90 + (i % 2) * 110, top + 100 + i * 172, 560, 152] for i in range(n)]}
        if spot:
            x["props"].update(place="spot", spot={"cw": 1920, "ch": 1080, **spot})
        print(f"[kit] {x['t']:.1f}s place: {q}", flush=True)


def readable(colour: str, bg: str) -> str:
    """The colour made lighter or darker until it stands out from the background."""
    rgb = [int(colour[i:i + 2], 16) for i in (1, 3, 5)]
    to = 0 if design.lum(bg) > 0.3 else 255
    for k in range(11):
        c = "#%02x%02x%02x" % tuple(round(v + (to - v) * k / 10) for v in rgb)
        if design.contrast(design.lum(c), design.lum(bg)) >= 3.4:
            return c
    return c


# ---------------------------------------------------------------- captions
# The captions the user likes best (the long video of 2026-12-25): small clean words, one word that matters in colour, on a box, on its own line or underlined.
# Every video gets another pair of these looks, other letters and other colours; the build itself stays. Free inventions and the many builds below were not liked.
HOUSE_FONTS = ["Montserrat", "Poppins", "Outfit", "Sora", "Archivo Black", "Kanit"]
HOUSE_COLOURS = ["#FFD60A", "#FF8A1F", "#4CC2FF", "#3DDC97"]
PLAIN = set("""hai hain ho ka ke ki ko se mein me par aur to toh jo yeh ye woh wo is us ek ne bhi hi na tha thi the kya kar raha rahi rahe gaya gayi gaye matlab main aap log hum jaise kuch apna apne apni wala wale wali uske uski uska
unke unki inke iske iski jinko jinka jisne jiska jis haan hoon hue hua hui hota hoti hote chuka chuki tak kaafi bola bolta wahan yahan humara humari kyunki jaata jaati jaate jata jati jate deta deti dete karta karti karte kiya kiye
liya liye diya diye sakta sakti sakte chahiye saath sath jab tab agar lekin balki jabki aapko aapka aapki aapke mujhe hamein kisi koi sabhi dono donon aaie aaiye isliye bas bis abhi ab phir fir karo karna karne karke hum tum
the a an and of to in it for so much logon logo jitna jitne jitni itna itne itni utna utne utni kitna kitne kitni lage laga lagi laane lane dene karwane paaya paaye paayi paya shaayad shayad din thank you ban banaya""".split())


# the captions of the owner's six reference videos (D:\\chappie_references), drawn by motion/src/edit/Six.tsx
SIX = {"pill": "LyAoEo4NnDc", "plain": "MoVlt-ptxIk", "red": "U19CfIxYJQs", "metal": "aTF6WGVsNH8", "tight": "rii5YptGx2g", "serif": "vkQXGPUVsfs"}


def house(upright: bool) -> Dict:
    """This video's captions: one of the six styles, none again before all six were used, in shorts and long videos together. No model has a say here."""
    used = look_history("house_captions.json")
    last = {x: max((i for i, u in enumerate(used) if u == x), default=-1) for x in SIX}
    never = [x for x in SIX if last[x] < 0]
    six = random.choice(never) if never else min(SIX, key=lambda x: last[x])
    m = re.search(r"caption colour\s+(\w+)", reference())  # a reference gives the colour of the two coloured styles, the build stays
    named = {"yellow": "#FFD60A", "orange": "#FF8A1F", "blue": "#4CC2FF", "cyan": "#4CC2FF", "green": "#3DDC97", "pink": "#FF7AB6", "red": "#FF5A4F"}.get(m[1].lower() if m else "")
    _remember("house_captions.json", six)
    return {"layout": "house", "build": six, "six": six, "accent": named or None, "words": 4, "letters": 22 if upright else 24,
            "strong_font": six, "other_font": "like " + SIX[six], "strong": six, "other": named or "its own colours"}


def house_words(caps: List[Dict], names=frozenset()) -> None:
    """Only a word that carries something is coloured; a phrase of small words stays white."""
    for n, c in enumerate(caps):
        c["n"] = n
        w = c["words"]
        good = [i for i, x in enumerate(w) if _bare(x["text"]) not in PLAIN and len(_bare(x["text"])) > 2 or re.search(r"\d", x["text"])]
        k = next((i for i in good if w[i].get("key")), None)
        if k is None and good:
            k = max(good, key=lambda i: (bool(re.search(r"\d", w[i]["text"])), _bare(w[i]["text"]) in names, len(w[i]["text"])))
        for i, x in enumerate(w):
            x["key"] = i == k
        if k and re.fullmatch(r"\d+", _bare(w[k]["text"])) and re.match(r"[A-Z]", w[k - 1]["text"]):
            w[k - 1]["key"] = True  # "GTA 6" stays together


def house_tree(c: Dict, st: Dict, room: int = 318) -> Dict:
    """The captions before the six styles (not used now)."""
    n, words = c.get("n", 0), c["words"]
    kind, accent = st["looks"][n // 3 % 2], st["accents"][n // 6 % 2]
    k = next((i for i, w in enumerate(words) if w.get("key")), None)
    alone = kind == "stack" and k is not None and len(words) > 1
    shade = "0 0 2px rgba(0,0,0,.95), 0 1px 3px rgba(0,0,0,.9), 0 2px 12px rgba(0,0,0,.85)"

    def word(i, w):
        strong = i == k
        size, text = 21, w["text"]
        if strong:
            text = text.upper()
            size = round(min(40 if alone else 31, room / (len(text) * 0.8 + 0.5)), 1)
        look = {"fontFamily": f'"{st["font" if strong else "second"]}"', "fontSize": f"{size}px", "lineHeight": "1.12", "color": "#ffffff", "textShadow": shade, "fontWeight": {"Montserrat": 900, "Archivo Black": 400}.get(st["font" if strong else "second"], 800)}
        if strong and kind == "box":
            look.update(color="#0b0b0e", background=accent, padding="0 0.22em", borderRadius="6px", textShadow="none")
        elif strong:
            look["color"] = accent
            if kind == "under":
                look["borderBottom"] = "3px solid #ffffff"
        return {"tag": "span", "t": max(0.0, w["t"] - 0.05), "enter": "rise", "cls": "inline-block", "kids": [{"tag": "span", "cls": "inline-block whitespace-nowrap", "style": look, "text": text}]}
    all_ = [word(i, w) for i, w in enumerate(words)]
    lines = [x for x in (all_[:k], all_[k:k + 1], all_[k + 1:]) if x] if alone else [all_]
    return {"tag": "div", "cls": "absolute inset-0 flex flex-col items-center justify-center", "kids": [
        {"tag": "div", "cls": "flex flex-row flex-wrap items-baseline justify-center", "style": {"maxWidth": f"{room + 12}px", "columnGap": "6px", "rowGap": "2px"}, "kids": x} for x in lines]}


def _span(slot: str, cls: str, font: str, enter: str = "rise", style: str = "", inner: str = "") -> str:
    return f'<span data-slot="{slot}" data-in="{enter}" class="{cls}" style="font-family:{font};{style}">{inner}</span>'


def _build(many: int, place: str, cls: str, *slots: str) -> str:
    return f'<div data-words="{many}" data-place="{place}" class="{cls}">{"".join(slots)}</div>'


# {A} = the accent colour of the video
CAPTIONS = {
    "colour": lambda f: _build(4, "center", "flex flex-col items-center", _span("words", "text-3xl text-white uppercase", f, "rise", "", _span("strong", "text-4xl uppercase", f, "zoom", "color:{A}"))),
    "stack": lambda f: _build(4, "center", "flex flex-col items-center gap-1", _span("before", "text-2xl text-white", "Poppins", "blur"), _span("strong", "text-6xl uppercase", f, "zoom", "color:{A}"), _span("after", "text-2xl text-white", "Poppins", "blur")),
    "clean": lambda f: _build(7, "center", "flex flex-col items-center", _span("words", "text-2xl text-white", "Outfit", "blur", "", _span("strong", "text-2xl", "Outfit", "blur", "color:{A}"))),
    "tag": lambda f: _build(4, "center", "flex flex-col items-center gap-2", _span("before", "text-2xl text-white", "Montserrat", "rise"), _span("strong", "text-5xl px-3 rounded-lg uppercase", f, "zoom", "background:{A};color:#101014"), _span("after", "text-2xl text-white", "Montserrat", "rise")),
    "hand": lambda f: _build(4, "center", "flex flex-col items-center", _span("words", "text-4xl text-white", "Kalam", "blur", "", _span("strong", "text-5xl", "Kalam", "zoom", "color:{A}"))),
    "marker": lambda f: _build(4, "center", "flex flex-col items-center", _span("words", "text-3xl text-white", f, "rise", "", _span("strong", "text-3xl px-2", f, "left", "background:linear-gradient(transparent 12%, {A} 12%, {A} 90%, transparent 90%);color:#101014"))),
    "game": lambda f: _build(3, "center", "flex flex-col items-center", _span("words", "text-4xl text-white uppercase", "Luckiest Guy", "drop", "-webkit-text-stroke:1.6px #000", _span("strong", "text-6xl uppercase", "Bangers", "flip", "color:{A};-webkit-text-stroke:1.6px #000"))),
    "thin": lambda f: _build(4, "center", "flex flex-col items-center gap-1", _span("before", "text-xl text-white tracking-widest", "Inter Tight", "blur"), _span("strong", "text-6xl", "Playfair Display", "blur", "color:{A}"), _span("after", "text-xl text-white tracking-widest", "Inter Tight", "blur")),
    "bar": lambda f: _build(4, "left", "flex flex-col items-start gap-1 border-l-4 pl-3 border-[{A}]", _span("before", "text-2xl text-white", "Space Grotesk", "left"), _span("strong", "text-5xl text-white", f, "left"), _span("after", "text-2xl text-white", "Space Grotesk", "left")),
    "fade": lambda f: _build(4, "center", "flex flex-col items-center", _span("words", "text-3xl text-white uppercase", f, "rise", "", _span("strong", "text-5xl uppercase", f, "zoom", "background-image:linear-gradient(180deg,#fff,{A} 85%);-webkit-background-clip:text;-webkit-text-fill-color:transparent"))),
    "box": lambda f: _build(8, "center", "rounded-xl px-4 py-3 bg-slate-950", _span("words", "text-2xl text-white", "Outfit", "blur", "", _span("strong", "text-2xl", "Outfit", "blur", "color:{A}"))),
    "outline": lambda f: _build(3, "center", "flex flex-col items-center", _span("words", "text-4xl text-white uppercase", f, "zoom", "-webkit-text-stroke:5px #000;paint-order:stroke fill", _span("strong", "text-5xl uppercase", f, "zoom", "color:{A};-webkit-text-stroke:6px #000;paint-order:stroke fill"))),
    "neon": lambda f: _build(4, "center", "flex flex-col items-center gap-1", _span("before", "text-2xl text-white", "Outfit", "blur"), _span("strong", "text-5xl text-white uppercase", f, "blur", "text-shadow:0 0 6px {A},0 0 16px {A},0 0 34px {A}"), _span("after", "text-2xl text-white", "Outfit", "blur")),
    "pills": lambda f: _build(4, "center", "flex flex-col items-center", _span("words", "text-2xl px-2 rounded-lg bg-white text-black", "Montserrat", "zoom", "", _span("strong", "text-3xl px-3 rounded-lg", "Montserrat", "zoom", "background:{A};color:#101014"))),
    "tilt": lambda f: _build(4, "center", "flex flex-col items-center gap-1", _span("before", "text-2xl text-white", "Poppins", "left"), _span("strong", "text-5xl uppercase px-3", f, "drop", "background:#ffffff;color:#101014;transform:rotate(-3deg);border-bottom:6px solid {A}"), _span("after", "text-2xl text-white", "Poppins", "right")),
    "frame": lambda f: _build(4, "center", "flex flex-col items-center gap-2", _span("before", "text-xl text-white", "Sora", "rise"), _span("strong", "text-4xl text-white uppercase px-4 py-1", f, "zoom", "border:3px solid {A};border-radius:14px"), _span("after", "text-xl text-white", "Sora", "rise")),
    "mix": lambda f: _build(4, "center", "flex flex-col items-center", _span("words", "text-3xl text-white", "Inter Tight", "rise", "", _span("strong", "text-5xl", "Instrument Serif", "blur", "color:{A}"))),
    "shadow": lambda f: _build(4, "center", "flex flex-col items-center gap-1", _span("before", "text-2xl text-white uppercase", f, "drop"), _span("strong", "text-6xl text-white uppercase", f, "drop", "text-shadow:4px 4px 0 {A}"), _span("after", "text-2xl text-white uppercase", f, "drop")),
    "under": lambda f: _build(4, "center", "flex flex-col items-center", _span("words", "text-3xl text-white", f, "rise", "", _span("strong", "text-4xl text-white", f, "rise", "border-bottom:5px solid {A}"))),
}
LETTERS = ["Montserrat", "Archivo Black", "Poppins", "Sora", "Space Grotesk", "Anton", "Kanit", "Outfit"]


def caption_builds(count: int, accent: str, serious: bool = False, under: str = "#444444") -> List[Dict]:
    """`count` of the twenty builds, none of the last eight videos; like the reference where there is one."""
    names = _fresh([*CAPTIONS, "karaoke"], look_history("kit_captions.json")[-8:], count + 2)
    if reference():
        cards = os.getenv("STYLE_CARDS", "")
        names = ["box"] if os.getenv("STYLE_BOX") == "1" else [n for n in (["hand", "clean", "colour"] if cards == "chalk" else ["tag", "colour", "clean", "pills"] if cards == "pills" else ["clean", "colour", "stack", "thin"])]
    elif serious:
        names = [n for n in names if n != "game"]
    if design.lum(under) > 0.16 and not reference():  # pale clothes: builds with an edge or a box of their own
        names = [n for n in ("outline", "pills", "tag", "tilt", "box", "game", "marker") if n in names] or ["outline", "box"]
    random.shuffle(names)
    accent = readable(accent, "#333333")  # it lies over a video
    out = []
    for name in [n for n in names if n in CAPTIONS][:count]:
        st = design.caption_from(CAPTIONS[name](random.choice(LETTERS)).replace("{A}", accent))
        if st:
            out.append(dict(st, build=name))
    # the whole phrase stands there and every word lights up when it is spoken
    if len(out) == count and "karaoke" in names[:count + 2] and not any(x["build"] == "karaoke" for x in out):
        font = random.choice(LETTERS)
        out[-1] = {"layout": "karaoke", "build": "karaoke", "upper": False, "strong": f"text-3xl text-[{accent}]", "other": "text-3xl text-white", "strong_font": font, "other_font": font, "strong_in": "blur", "other_in": "blur"}
    return out
