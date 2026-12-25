"""Scenes that Gemma composes itself: no fixed layouts.

`beats`    Gemma reads the numbered words and cuts the video into moments, each with a picture idea.
`compose`  for every moment it builds the scene from parts: background, light, camera, 3D objects (Fluent Emoji 3D, MIT),
           words, where everything stands, how it arrives and what it does. It knows its earlier scenes, so each differs.
`settle`   puts right what a layout may not do (overlap, run out of the picture, cover the face); nothing else is changed.
Then `improve` shows Gemma the drawn scene and lets it correct its own work.
"""
import difflib
import json
import os
import re
import urllib.parse
import urllib.request
from typing import Dict, List, Optional, Tuple

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
OBJ_DIR = os.path.join(ROOT, "assets", "objects3d")
SOURCE = "https://raw.githubusercontent.com/microsoft/fluentui-emoji/main/assets/"
W, H = 1080, 1920

BACKS = ("floor", "beams", "rings", "dust", "waves", "rays", "tunnel", "clean")
CAMERAS = ("push", "pull", "left", "right", "up", "roll", "orbit")
ENTERS = ("drop", "left", "right", "rise", "spin", "zoom", "slam", "flip")
AFTERS = ("float", "shake", "swing", "pulse", "glitch", "spin", "sink", "burst")
STYLES = ("solid", "3d", "outline", "metal", "glow", "box")

BEATS = """You direct the edit of a short talking video (Hindi / Hinglish). Spoken words with their numbers:
{words}

Seen in the video: {seen}

Cut it into {count} moments that together tell the story in pictures. A professional edit SHOWS what is said: a danger looks
dangerous, a thing that is named appears, a question hangs in the air. Rules:
- The first moment starts at word 0: it must stop the thumb. Then moments all the way to the last words, never more than about
  four seconds of nothing between two of them.
- "from" and "to": word numbers, 2 to 8 words that belong together.
- "mode": "full" = the picture is all graphics; "split" = the graphics stand in the upper part, the speaker keeps talking below; "over" = the speaker goes dark
  and soft, graphics on top. Mix all three; the first is "split" or "over".
- Pictures can be anything that explains: an app or browser screen with a cursor, a phone, a chat, a rising graph, an alert, a big 3D object, two sides compared,
  a drawing. Every moment another kind. Never footage, trailers or real people.
- "idea": one concrete picture with objects, and what HAPPENS to them (e.g. "a skull rises behind the laptop, the screen shakes").
Return JSON: {{"mood": "serious|clean|tips|tech|warning|fun|hype|emotional", "keys": [numbers of the strong words, one in four, no small words],
"moments": [{{"from": 0, "to": 0, "mode": "", "idea": ""}}]}}"""

SCENE = """You are a motion designer. These 3D objects exist (use the exact names, nothing else):
{names}

Compose ONE scene for a vertical video (x 0 left to 100 right, y 0 top to 100 bottom).
Spoken: {words}
Idea: {idea}
Mode: {mode}. {rule}
Your earlier scenes in this video (make this one clearly different: other background, camera, places, sizes, ways to arrive): {before}

"bg": style one of {backs}; "from" and "to" two dark or deep colours, "light" one strong colour that fits the feeling.
"camera": one of {cameras}.
"objects": 1 to 4 that SHOW the idea. Each: "name"; "word" = number of the spoken word it arrives on; "x", "y" = its middle; "size" = width
(a hero 45 to 60, helpers 18 to 30: make one clearly the biggest); "depth" -2 far to 2 near; "tilt" -25 to 25; "enter" one of {enters};
"after" one of {afters} (what it does then: shake and glitch for danger, float for calm).
"text": 1 or 2 pieces taken from the spoken words. Each: "from", "to" = word numbers (1 to 3 words), "x", "y", "size" 1 to 3 (3 = huge), "style" one of
{styles}, "enter".
Objects and text do not cover each other. Return JSON:
{{"bg": {{"style": "", "from": "#", "to": "#", "light": "#"}}, "camera": "", "objects": [{{"name": "", "word": 0, "x": 50, "y": 40, "size": 50, "depth": 0,
"tilt": 0, "enter": "", "after": ""}}], "text": [{{"from": 0, "to": 0, "x": 50, "y": 70, "size": 3, "style": "", "enter": ""}}]}}"""

RULE = {"full": "The whole picture is yours: y 10 to 82.",
        "over": "Behind it the speaker is dark and soft: y 10 to 82.",
        "cutout": "The speaker stands in front from y {top} down. Objects go above and beside the head, y 8 to {low}; text at y 66 to 74."}

LOOK = """This is the scene you made for the spoken words "{words}" (idea: {idea}). Judge it like a strict art director: does the picture show the
idea at once, is there one clear hero, is it full and balanced, are the words big and readable, is anything cut off or hidden?
Your scene as JSON: {scene}
If it is good, return {{"good": true}}. If not, return {{"good": false, "why": "", "scene": the complete improved scene JSON with the same keys}}."""


def names() -> List[str]:
    try:
        with open(os.path.join(OBJ_DIR, "names.json"), encoding="utf-8") as f:
            return json.load(f)
    except (OSError, ValueError):
        return []


def find_name(wanted: str, have: List[str]) -> Optional[str]:
    """The object Gemma means ("PC" is not one: "Desktop computer" is)."""
    low = {n.lower(): n for n in have}
    w = " ".join(str(wanted).lower().split())
    w = {"pc": "desktop computer", "computer": "desktop computer", "controller": "video game", "game controller": "video game", "phone": "mobile phone",
         "danger": "warning", "money": "money bag", "virus": "microbe", "hacker": "ninja", "lock": "locked", "folder": "file folder",
         "question mark": "red question mark", "exclamation mark": "red exclamation mark", "explosion": "collision"}.get(w, w)
    if w in low:
        return low[w]
    near = difflib.get_close_matches(w, list(low), 1, 0.82)
    return low[near[0]] if near else None


def object_file(name: str) -> Optional[str]:
    """Local picture of a 3D object; fetched once, made bigger and crisp."""
    import cv2
    import numpy as np

    slug = re.sub(r"\s+", "_", name.lower()) + "_3d.png"
    big = os.path.join(OBJ_DIR, "big_" + slug)
    if os.path.isfile(big):
        return big
    raw = os.path.join(OBJ_DIR, slug)
    try:
        if not os.path.isfile(raw):
            with urllib.request.urlopen(f"{SOURCE}{urllib.parse.quote(name)}/3D/{urllib.parse.quote(slug)}", timeout=20) as r:
                data = r.read()
            if data[:4] != b"\x89PNG":
                return None
            with open(raw, "wb") as f:
                f.write(data)
        a = cv2.imread(raw, cv2.IMREAD_UNCHANGED)
        if a is None or a.ndim != 3 or a.shape[2] != 4:
            return None
        a = a.astype(np.float32)
        al = a[..., 3:4] / 255
        pre = cv2.resize(a[..., :3] * al, (640, 640), interpolation=cv2.INTER_CUBIC)  # premultiplied: no dark seam on the edge
        al = cv2.resize(al, (640, 640), interpolation=cv2.INTER_CUBIC).clip(0, 1)[..., None]
        c = pre / np.maximum(al, 1e-3)
        c = c + 0.7 * (c - cv2.GaussianBlur(c, (0, 0), 3))
        cv2.imwrite(big, np.dstack([c.clip(0, 255), al * 255]).astype(np.uint8))
        return big
    except Exception as e:  # noqa: BLE001 - the scene goes without it
        print(f"[compose] no picture of {name}: {str(e)[:80]}", flush=True)
        return None


def _num(v, lo: float, hi: float, default: float) -> float:
    try:
        return max(lo, min(hi, float(v)))
    except (TypeError, ValueError):
        return default


def _one(v, allowed, default: str) -> str:
    v = str(v or "").strip().lower()
    return v if v in allowed else default


def _rgb(v) -> Optional[Tuple[int, int, int]]:
    m = re.fullmatch(r"#?([0-9a-fA-F]{6})", str(v or "").strip())
    return tuple(int(m.group(1)[i:i + 2], 16) for i in (0, 2, 4)) if m else None


def _lum(c) -> float:
    return (0.2126 * c[0] + 0.7152 * c[1] + 0.0722 * c[2]) / 255


def _deep(v, default: str, most: float) -> str:
    """A background colour dark enough for white words."""
    c = _rgb(v) or _rgb(default)
    if _lum(c) > most:
        c = tuple(int(x * most / _lum(c)) for x in c)
    return "#%02x%02x%02x" % c


def _bright(v, default: str) -> str:
    c = _rgb(v) or _rgb(default)
    for _ in range(12):
        if _lum(c) >= 0.42:
            break
        c = tuple(min(255, int(x * 1.12 + 10)) for x in c)
    return "#%02x%02x%02x" % c


def clean(raw: Dict, beat: Dict, words: List[Dict], have: List[str], upper: bool, zone: Optional[tuple]) -> Optional[Dict]:
    """Gemma's scene as numbers that can be drawn. None when nothing usable is in it."""
    a, b, n = beat["a"], beat["b"], len(words)
    bg = raw.get("bg") if isinstance(raw.get("bg"), dict) else {}
    out = {"bg": {"style": _one(bg.get("style"), BACKS, "beams"), "from": _deep(bg.get("from"), "#07070c", 0.10),
                  "to": _deep(bg.get("to"), "#1b1030", 0.20), "light": _bright(bg.get("light"), "#ff5a1f")},
           "camera": _one(raw.get("camera"), CAMERAS, "push"), "objects": [], "text": []}
    for o in (raw.get("objects") or [])[:4]:
        name = find_name(o.get("name"), have) if isinstance(o, dict) else None
        file = object_file(name) if name else None
        if not file or name in beat.get("worn", ()) or any(x["name"] == name for x in out["objects"]):
            continue
        i = int(_num(o.get("word"), a, b, a))
        out["objects"].append({"name": name, "file": file, "word": i, "x": _num(o.get("x"), 0, 100, 50), "y": _num(o.get("y"), 0, 100, 40),
                               "size": _num(o.get("size"), 16, 62, 34), "depth": _num(o.get("depth"), -2, 2, 0), "tilt": _num(o.get("tilt"), -25, 25, 0),
                               "enter": _one(o.get("enter"), ENTERS, "zoom"), "after": _one(o.get("after"), AFTERS, "float")})
    used: set = set()
    for t in (raw.get("text") or [])[:2]:
        if not isinstance(t, dict):
            continue
        i, j = int(_num(t.get("from"), a, b, a)), int(_num(t.get("to"), a, b, a))
        i, j = min(i, j), min(max(i, j), min(i, j) + 2)
        while i < j and _small(words[i]["text"]):  # "ki", "ka kuch": never big
            i += 1
        while j > i and _small(words[j]["text"]):
            j -= 1
        if _small(words[i]["text"]):
            strong = [k for k in range(a, b + 1) if not _small(words[k]["text"]) and k not in used]
            if not strong:
                continue
            i = j = min(strong, key=lambda k: abs(k - i))
        if any(k in used for k in range(i, j + 1)):
            continue
        used |= set(range(i, j + 1))
        out["text"].append({"words": [{"text": words[k]["text"].upper() if upper else words[k]["text"], "t": words[k]["start"]} for k in range(i, min(j + 1, n))],
                            "a": i, "b": j, "x": _num(t.get("x"), 0, 100, 50), "y": _num(t.get("y"), 0, 100, 70), "size": int(_num(t.get("size"), 1, 3, 2)),
                            "style": _one(t.get("style"), STYLES, "solid"), "enter": _one(t.get("enter"), ENTERS, "rise")})
    if beat.get("say"):  # "ruk jao" is shown whole
        i, j = beat["say"]
        first = out["text"][0] if out["text"] else {"x": 50.0, "y": 72.0, "size": 3, "style": "3d", "enter": "slam"}
        out["text"] = [dict(first, a=i, b=j, size=3, words=[{"text": words[k]["text"].upper() if upper else words[k]["text"], "t": words[k]["start"]} for k in range(i, j + 1)])]
    if not out["objects"] and not out["text"]:
        return None
    if out["objects"] and beat["mode"] != "cutout":  # one clear hero
        hero = max(out["objects"], key=lambda o: o["size"])
        hero["size"] = max(52.0, hero["size"])
    settle(out, beat["mode"], zone)
    return out


def _small(text: str) -> bool:
    from .video_edit import SMALL

    return re.sub(r"\W", "", text).lower() in SMALL


def _boxes(sc: Dict) -> List[Dict]:
    out = []
    for o in sc["objects"]:
        s = o["size"] / 100 * W
        out.append({"ref": o, "w": s * 0.92, "h": s * 0.92, "text": False})
    for t in sc["text"]:
        px = {1: 110, 2: 165, 3: 235}[t["size"]]
        chars = max(1, len(" ".join(w["text"] for w in t["words"])))
        fit = min(1.0, 940 / (chars * 0.60 * px))
        lines = 1
        if fit < 0.62 and len(t["words"]) > 1:  # too long for one line: one word per line
            chars, lines = max(len(w["text"]) for w in t["words"]), len(t["words"])
            fit = min(1.0, 940 / (chars * 0.60 * px), 520 / (lines * px))
        t.update(px=round(px * fit), stack=lines > 1)
        out.append({"ref": t, "w": min(960, chars * 0.60 * px * fit), "h": px * fit * 1.08 * lines, "text": True})
    return out


def settle(sc: Dict, mode: str, zone: Optional[tuple]) -> None:
    """Inside the picture, nothing on anything else, the face stays free. `zone`: (x0, y0, x1, y1) of the head, pixels."""
    top, low = 0.09 * H, 0.83 * H
    hair = zone[1] if zone else 0.3 * H
    if mode == "cutout":
        for o in sc["objects"]:
            o["size"] = min(o["size"], 40)
            o["y"] = min(o["y"], (hair + 30) / H * 100)
        for t in sc["text"]:
            t["y"] = 70.0
        sc["text"] = sc["text"][:1]
    for _ in range(4):
        bx = _boxes(sc)
        for _ in range(60):
            moved = False
            for i, p in enumerate(bx):
                for q in bx[i + 1:]:
                    a, b = p["ref"], q["ref"]
                    dx, dy = (b["x"] - a["x"]) / 100 * W, (b["y"] - a["y"]) / 100 * H
                    ox, oy = (p["w"] + q["w"]) / 2 * 0.94 - abs(dx), (p["h"] + q["h"]) / 2 * 0.94 - abs(dy)
                    if ox <= 0 or oy <= 0:
                        continue
                    moved = True
                    if (ox < oy and not (p["text"] or q["text"])) and mode != "tall":
                        s = (1 if dx >= 0 else -1) * (ox / 2 + 2)
                        a["x"] -= s / W * 100
                        b["x"] += s / W * 100
                    else:
                        s = (1 if dy >= 0 else -1) * (oy / 2 + 2)
                        a["y"] -= s / H * 100
                        b["y"] += s / H * 100
            for p in bx:
                r = p["ref"]
                bottom = hair + 0.22 * p["h"] if mode == "cutout" and not p["text"] else low
                r["x"] = max((p["w"] / 2 + 36) / W * 100, min(100 - (p["w"] / 2 + 36) / W * 100, r["x"])) if p["w"] < W - 72 else 50
                r["y"] = max((top + p["h"] / 2) / H * 100, min((bottom - p["h"] / 2 + (0.3 * p["h"] if mode == "cutout" and not p["text"] else 0)) / H * 100, r["y"]))
            if not moved:
                return
        for o in sc["objects"]:  # still too full
            o["size"] = max(15, o["size"] * 0.88)


def beats(ask, words: List[Dict], duration: float, seen: str, small: set) -> Dict:
    n = len(words)
    count = max(3, min(24, round(duration / 3.4)))
    data = ask(BEATS.format(words=" ".join(f"{i}:{w['text']}" for i, w in enumerate(words)), seen=seen, count=count))
    keys = set()
    for k in data.get("keys") or []:
        if isinstance(k, (int, float)) and 0 <= int(k) < n and re.sub(r"\W", "", words[int(k)]["text"]).lower() not in small:
            keys.add(int(k))
    out = []
    for m in data.get("moments") or []:
        try:
            a, b = int(m["from"]), int(m["to"])
        except (KeyError, TypeError, ValueError):
            continue
        if not 0 <= a <= b < n:
            continue
        out.append({"a": a, "b": min(b, a + 8), "mode": _one(m.get("mode"), ("full", "split", "over"), "split"), "idea": str(m.get("idea") or "")[:240]})
    return {"mood": str(data.get("mood") or "").strip().lower(), "keys": keys, "beats": sorted(out, key=lambda x: x["a"])}


def compose(ask, beat: Dict, words: List[Dict], before: List[Dict], upper: bool, zone: Optional[tuple]) -> Optional[Dict]:
    seen = [o["name"] for b in before for o in b["scene"]["objects"]]
    heroes = {max(b["scene"]["objects"], key=lambda o: o["size"])["name"] for b in before if b["scene"]["objects"]}
    beat["worn"] = {n for n in seen if n in heroes or seen.count(n) >= 2}  # nothing is the big thing twice
    if beat.get("say"):
        beat["worn"] -= {"Stop sign"}
    have = [n for n in names() if n not in beat["worn"]]
    top = round((zone[1] if zone else 0.3 * H) / H * 100)
    told = "; ".join(f"{b['mode']}, {b['scene']['bg']['style']}, light {b['scene']['bg']['light']}, camera {b['scene']['camera']}, "
                     + "+".join(o["name"] for o in b["scene"]["objects"]) for b in before) or "none yet"
    raw = ask(SCENE.format(names=", ".join(have), words=" ".join(f"{i}:{words[i]['text']}" for i in range(beat["a"], beat["b"] + 1)), idea=beat["idea"],
                           mode=beat["mode"], rule=RULE[beat["mode"]].format(top=top, low=max(12, top - 4)), before=told, backs=", ".join(BACKS),
                           cameras=", ".join(CAMERAS), enters=", ".join(ENTERS), afters=", ".join(AFTERS), styles=", ".join(STYLES)))
    raw = raw.get("scene") if isinstance(raw.get("scene"), dict) else raw
    return clean(raw, beat, words, have, upper, zone) if raw else None


def bare(sc: Dict) -> Dict:
    """The scene as Gemma wrote it, for its own review."""
    return {"bg": sc["bg"], "camera": sc["camera"],
            "objects": [{k: (round(v) if isinstance(v, float) else v) for k, v in o.items() if k not in ("file", "t")} for o in sc["objects"]],
            "text": [{"from": t["a"], "to": t["b"], "x": round(t["x"]), "y": round(t["y"]), "size": t["size"], "style": t["style"], "enter": t["enter"]} for t in sc["text"]]}


def improve(see, beat: Dict, words: List[Dict], jpg: bytes, upper: bool, zone: Optional[tuple]) -> Optional[Dict]:
    """Gemma looks at the drawn scene; its better version, or None when it is content."""
    d = see(LOOK.format(words=" ".join(words[i]["text"] for i in range(beat["a"], beat["b"] + 1)), idea=beat["idea"], scene=json.dumps(bare(beat["scene"]))), jpg)
    if d.get("good") is True or not isinstance(d.get("scene"), dict):
        return None
    new = clean(d["scene"], beat, words, names(), upper, zone)
    old = beat["scene"]
    if new and (len(new["objects"]) < len(old["objects"]) or len(new["text"]) < len(old["text"])):
        return None  # a correction may move and swap things, not empty the picture
    if new:
        print(f"[compose] Gemma corrects '{beat['idea'][:50]}': {str(d.get('why'))[:140]}", flush=True)
    return new
