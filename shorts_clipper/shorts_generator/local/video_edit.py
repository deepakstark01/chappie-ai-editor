"""Video edit: the whole uploaded talking-head video, edited with scenes that follow the words.

Gemma works with its eyes too: it watches frames of the video before planning (`watch`) and looks at every
finished scene afterwards (`review`); a scene it cannot read is replaced and drawn again.

Gemma reads the numbered words once and answers with word numbers only (which words matter, where a scene
goes and which icon belongs to which word), so nothing can appear that was not said. The drawing is fixed,
tested templates (motion/src/edit, Remotion + Tailwind):

  captions   small words + the key word big, built up as they are said
  focus      the speaker goes dark and soft, the line is built big in the middle
  screen     a full-screen graphic for a moment: icons on their words
  objects    icons beside the speaker
  warning    hazard strip with the words
  behind     the speaker cut out in front of a graphic background, the word behind the head
  stat       a number that was said, counting up

Each video gets a look (fonts, colours, background, way of moving) that fits its mood and that the last
five videos did not have.
"""
import base64
import difflib
import json
import os
import random
import re
import subprocess
import time
from typing import Dict, List, Optional, Tuple

from ..config import AUDIO_BITRATE, FACE_MODEL_PATH, LOCAL_OUTPUT_DIR, MOTION_DIR, VIDEO_CRF, VIDEO_PRESET, video_encode_args  # noqa: F401

W, H = 1080, 1920
CAPTION_Y = 1350
KEEP = 5  # a look stays away for this many videos


def _f(family: str, weight: int, italic: bool = False) -> Dict:
    return {"family": family, "weight": weight, "italic": italic}


# ratio: small words / big word. palettes: (ink on video, accent, accent2, bg edge, bg centre, ink on bg)
LOOKS: Dict[str, Dict] = {
    "editorial": {"mood": "serious clean", "big": _f("Inter Tight", 800), "small": _f("Instrument Serif", 400, True), "upper": True,
                  "ratio": 0.62, "tracking": -0.045, "pattern": "glow", "fill": "metal", "enter": "blur",
                  "palettes": [("#ffffff", "#ff7a1a", "#d9480f", "#050505", "#1c0d04", "#ffffff"), ("#ffffff", "#5b8cff", "#3730d9", "#04050c", "#0a1030", "#ffffff"), ("#ffffff", "#ff4d6d", "#b5123a", "#070304", "#26060f", "#ffffff")]},
    "podcast": {"mood": "clean emotional serious", "big": _f("Inter Tight", 800), "small": _f("Inter Tight", 500), "upper": False,
                "ratio": 0.46, "tracking": -0.055, "pattern": "plain", "fill": "flat", "enter": "blur",
                "palettes": [("#ffffff", "#ffd166", "#e09f1f", "#0a0b0f", "#23262f", "#ffffff"), ("#ffffff", "#7ee8c7", "#1f9d7a", "#06100e", "#15332c", "#ffffff"), ("#ffffff", "#c4b5fd", "#7c5cf0", "#0b0814", "#251c44", "#ffffff")]},
    "boldpress": {"mood": "warning serious", "big": _f("Montserrat", 900), "small": _f("Montserrat", 600), "upper": True,
                  "ratio": 0.36, "tracking": -0.035, "pattern": "grid", "fill": "flat", "enter": "slam",
                  "palettes": [("#ffffff", "#ff2d2d", "#a30f0f", "#050506", "#17171c", "#ffffff"), ("#ffffff", "#ffd400", "#e08600", "#07070a", "#1b1a12", "#ffffff"), ("#ffffff", "#ff6b00", "#c23c00", "#060504", "#20140c", "#ffffff")]},
    "cream": {"mood": "clean tips", "big": _f("Poppins", 800), "small": _f("Playfair Display", 600, True), "upper": False,
              "ratio": 0.52, "tracking": -0.05, "pattern": "paper", "fill": "flat", "enter": "rise",
              "palettes": [("#ffffff", "#e4572e", "#f3a712", "#f3eedd", "#fbf8ec", "#1c1917"), ("#ffffff", "#2563eb", "#7dd3fc", "#e9eef7", "#f8fafc", "#0f172a"), ("#ffffff", "#0f9d74", "#a7e163", "#ebf3e6", "#f9fcf5", "#10241b")]},
    "tech": {"mood": "tech tips", "big": _f("Space Grotesk", 700), "small": _f("Space Grotesk", 500), "upper": False,
             "ratio": 0.42, "tracking": -0.05, "pattern": "grid", "fill": "flat", "enter": "wipe",
             "palettes": [("#ffffff", "#19e3b1", "#0a8f8f", "#030a12", "#0a2233", "#eafff9"), ("#ffffff", "#a3ff12", "#3fae12", "#050a04", "#12240c", "#f6ffe9"), ("#ffffff", "#38bdf8", "#4f46e5", "#030614", "#0c1a44", "#ecf6ff")]},
    "impact": {"mood": "warning fun hype", "big": _f("Anton", 400), "small": _f("Outfit", 500), "upper": True,
               "ratio": 0.36, "tracking": -0.005, "pattern": "rays", "fill": "outline", "enter": "slam",
               "palettes": [("#ffffff", "#ffe100", "#ff8a00", "#131313", "#2b2b2b", "#ffffff"), ("#ffffff", "#ff3d5a", "#a4002c", "#14060a", "#3a0c18", "#ffffff"), ("#ffffff", "#31f27d", "#0a9d5a", "#04140c", "#0c3a24", "#ffffff")]},
    "comic": {"mood": "fun", "big": _f("Luckiest Guy", 400), "small": _f("Baloo 2", 600), "upper": True,
              "ratio": 0.44, "tracking": 0.0, "pattern": "dots", "fill": "outline", "enter": "slam",
              "palettes": [("#ffffff", "#ffcf24", "#ff7a00", "#5b2be0", "#7c4dff", "#ffffff"), ("#ffffff", "#ff5da2", "#d61f73", "#0f4bd8", "#2f7bff", "#ffffff"), ("#ffffff", "#ffe14d", "#ff9d00", "#d92a4b", "#ff5470", "#ffffff")]},
    "marker": {"mood": "fun tips emotional", "big": _f("Archivo Black", 400), "small": _f("Permanent Marker", 400), "upper": True,
               "ratio": 0.44, "tracking": -0.04, "pattern": "paper", "fill": "flat", "enter": "rise",
               "palettes": [("#ffffff", "#ff5a1f", "#ffc145", "#efe9dc", "#fbf7ee", "#17130e"), ("#ffffff", "#e11d74", "#ffb3d1", "#f6e9ef", "#fff7fb", "#210a16"), ("#ffffff", "#5b4bff", "#b8b0ff", "#ebe9fb", "#faf9ff", "#120f33")]},
    "sora": {"mood": "tech clean", "big": _f("Sora", 800), "small": _f("Sora", 600), "upper": False,
             "ratio": 0.38, "tracking": -0.06, "pattern": "glow", "fill": "metal", "enter": "blur",
             "palettes": [("#ffffff", "#8b7bff", "#5b3df5", "#05040d", "#130e33", "#ffffff"), ("#ffffff", "#2dd4bf", "#0f766e", "#030b0b", "#082a29", "#ffffff"), ("#ffffff", "#fb7185", "#be123c", "#0c0407", "#2c0b15", "#ffffff")]},
    "sport": {"mood": "hype warning", "big": _f("Kanit", 800, True), "small": _f("Kanit", 500, True), "upper": True,
              "ratio": 0.4, "tracking": -0.02, "pattern": "rays", "fill": "flat", "enter": "wipe",
              "palettes": [("#ffffff", "#ff4b1f", "#ffb400", "#0a0a12", "#22222f", "#ffffff"), ("#ffffff", "#00d1ff", "#0072ff", "#030b18", "#0a2648", "#ffffff"), ("#ffffff", "#c6ff00", "#5fb800", "#080c03", "#1d2a0a", "#ffffff")]},
    "cinema": {"mood": "emotional serious", "big": _f("Bebas Neue", 400), "small": _f("Playfair Display", 600, True), "upper": True,
               "ratio": 0.38, "tracking": 0.005, "pattern": "plain", "fill": "flat", "enter": "blur",
               "palettes": [("#ffffff", "#f5c36b", "#a8691c", "#070605", "#2a2117", "#fff6e6"), ("#ffffff", "#e5484d", "#7d1418", "#080405", "#2b1012", "#fff0f0"), ("#ffffff", "#8fc7ff", "#2a5f9e", "#04070b", "#13263b", "#eff7ff")]},
    "pop": {"mood": "fun hype", "big": _f("Outfit", 800), "small": _f("Outfit", 500), "upper": False,
            "ratio": 0.42, "tracking": -0.05, "pattern": "dots", "fill": "flat", "enter": "rise",
            "palettes": [("#ffffff", "#ff4fa3", "#8b3dff", "#fff0f7", "#ffffff", "#2a0a2e"), ("#ffffff", "#00b8a9", "#2f6bff", "#e8fbf8", "#ffffff", "#06302f"), ("#ffffff", "#ff7a00", "#ff2e63", "#fff3e6", "#ffffff", "#32120a")]},
}

ICONS = ("monitor laptop smartphone tablet gamepad-2 joystick keyboard mouse headphones mic camera video tv cpu memory-stick hard-drive "
         "server database wifi bluetooth battery-charging plug cable download upload cloud folder file-text image music play pause "
         "globe link search mail message-circle phone bell heart thumbs-up thumbs-down star crown trophy medal target flame "
         "zap rocket bomb skull ghost bug shield shield-check shield-alert lock key eye eye-off triangle-alert octagon-x ban circle-check "
         "circle-x circle-help lightbulb brain book-open graduation-cap pencil calendar clock hourglass timer map-pin map car bike bus "
         "plane train ship house building school briefcase wallet banknote coins indian-rupee credit-card piggy-bank shopping-cart gift tag "
         "percent trending-up trending-down chart-column users user baby smile frown laugh angry hand handshake dumbbell utensils coffee "
         "pizza sun moon cloud-rain snowflake mountain tree-pine leaf dog cat fish wrench hammer settings code terminal bot sparkles "
         "palette scissors shirt pill stethoscope heart-pulse scale gavel newspaper megaphone flag swords rotate-ccw refresh-cw infinity").split()

PROMPT = """You are a top short-form video editor. A creator talks to the camera (Hindi / Hinglish). The picture must change
WITH the words, like a professional edit. These are the spoken words with their numbers:
{words}

What the video looks like (seen in its frames): {seen}

Answer with word NUMBERS only; the words themselves are shown as spoken.
1. "mood": the one that fits best: serious, clean, tips, tech, warning, fun, hype, emotional.
2. "keys": the numbers of the words that carry the meaning (names, things, actions, numbers, strong words): about one word in
   four, spread over the whole text. Never small words (hai, ki, to, aur, ke, par, the, is).
3. "scenes": {count} scenes, spread evenly from the first words to the last, in different types. Every scene holds a complete
   thought and at least one of the "keys":
   - "screen": THINGS are named that can be drawn (devices, money, data, people, places). "items": 1 to 3 of
     {{"word": number, "icon": name, "label": 1-2 words}}, one item for each thing named (PC and laptop are two items). "from" and "to": the words of that line (2 to 7 words).
   - "objects": same as screen, but smaller, beside the speaker. "items": 1 or 2.
   - "focus": the strongest line, a question or a claim. "from" and "to": 2 to 6 words.
   - "behind": ONE strong word, "word": its number, "from" and "to" around it (2 to 6 words).
   - "warning": the speaker warns, says stop / don't / danger. "from" and "to": the 1 to 3 words of the warning itself.
   - "stat": a number with a unit or price is said. "word": the number of that word.
Each scene has "type", "from", "to". Scenes do not overlap. The first scene starts within the first {early} words.
Icons (use only these names, only when the icon clearly shows the thing): {icons}
Return JSON: {{"mood": "", "keys": [0], "scenes": [{{"type": "screen", "from": 0, "to": 0, "items": [{{"word": 0, "icon": "", "label": ""}}]}}]}}"""

SMALL = set("""hai hain ho hoon hun hu tha thi the ki ka ke ko se me mein main par pe to toh aur ya bhi hi na ne is us in un ye yeh wo woh
jo ek kuch koi ab agar lekin kyunki kyuki ki kya aap aapke aapko aapka hum hume mera mere meri tum tumhe raha rahe rahi liye wala wale wali
kar karo karna gaya gayi gaye diya diye sakta sakte sakti a an the of for and or is are was be it this that with you your i we because so but
log lagi laga itna itne kitna kitne jab tab phir fir""".split())


# ---------------------------------------------------------------- look
def look_history(name: str = "video_edit_looks.json") -> List[str]:
    try:
        with open(os.path.join(LOCAL_OUTPUT_DIR, name), encoding="utf-8") as f:
            data = json.load(f)
        return [str(x) for x in data] if isinstance(data, list) else []
    except (OSError, ValueError):
        return []


def remember_look(name: str) -> None:
    _remember("video_edit_looks.json", name)


def _remember(file: str, name: str) -> None:
    keep = (look_history(file) + [name])[-12:]
    try:
        os.makedirs(LOCAL_OUTPUT_DIR, exist_ok=True)
        with open(os.path.join(LOCAL_OUTPUT_DIR, file), "w", encoding="utf-8") as f:
            json.dump(keep, f)
    except OSError:
        pass


def pick_look(mood: str, colour: Optional[tuple] = None, rng: Optional[random.Random] = None) -> Dict:
    """A look for the mood that none of the last KEEP videos had (nor its big font); of its palettes one of the
    two whose accent stands out most from the video's own `colour` (average RGB)."""
    rng = rng or random.Random()
    recent = [h.split("/")[0] for h in look_history()[-KEEP:]]
    fonts = {LOOKS[r]["big"]["family"] for r in recent if r in LOOKS}
    free = [n for n in LOOKS if n not in recent and LOOKS[n]["big"]["family"] not in fonts] or list(LOOKS)
    fits = [n for n in free if mood in LOOKS[n]["mood"].split()] or free
    name = os.getenv("VIDEO_EDIT_LOOK", "").strip().lower()
    name = name if name in LOOKS else rng.choice(fits)
    pal = list(range(len(LOOKS[name]["palettes"])))
    if colour:
        import colorsys

        hue = colorsys.rgb_to_hsv(*(v / 255 for v in colour))[0]

        def apart(k: int) -> float:
            a = LOOKS[name]["palettes"][k][1].lstrip("#")
            h = colorsys.rgb_to_hsv(*(int(a[i:i + 2], 16) / 255 for i in (0, 2, 4)))[0]
            return min(abs(h - hue), 1 - abs(h - hue))
        pal = sorted(pal, key=apart)[-2:]
    return make_look(name, rng.choice(pal))


def make_look(name: str, palette: int) -> Dict:
    base = LOOKS[name]
    ink, accent, accent2, a, b, bg_ink = base["palettes"][palette]
    out = {k: v for k, v in base.items() if k not in ("palettes", "mood")}
    return dict(out, id=f"{name}/{palette}", ink=ink, accent=accent, accent2=accent2, bg=[a, b], bgInk=bg_ink)


# ---------------------------------------------------------------- plan
def _bare(text: str) -> str:
    return re.sub(r"[^\w]+", "", str(text)).lower()


def _same_sound(w: Dict) -> bool:
    """The second model heard nearly the same word (GTA / GT, acche / acchi): not a doubtful one."""
    a, b = _bare(w["word"]), _bare(w.get("alt") or "")
    return bool(a and b) and difflib.SequenceMatcher(None, a, b).ratio() >= 0.79


def gta(words: List[Dict]) -> List[Dict]:
    """The game is heard as "GT 6", "GT6" or a doubtful "gta" before the number: always "GTA 6"."""
    out = [dict(w) for w in words]
    for w, after in zip(out, out[1:] + [{"word": ""}]):
        one = re.fullmatch(r"gta?([456])", _bare(w["word"]))
        if one or re.fullmatch(r"[456]", _bare(after["word"])) and "gt" in (_bare(w["word"])[:2], _bare(w.get("alt") or "")[:2]) and len(_bare(w["word"])) <= 4:
            w["word"] = f"GTA {one[1]}" if one else "GTA"
            w.pop("hide", None)
    return out


# creators of these videos: their names are heard in many ways ("bishaak", "bashakha")
CREATORS = {"Bishakha": r"b[aei]*sh+a+k+h?a*"}


def _figures(out: List[Dict]) -> List[Dict]:
    """A price must be read at once: "bis" (20, also taken for "bas") and a lone "sau" are shown as figures."""
    from . import kit

    number = lambda w: bool(w) and (_bare(w["text"]) in kit.NUM or w["text"][:1].isdigit())  # noqa: E731
    whole = [number(w) for w in out]
    for i, w in enumerate(out):
        bare = _bare(w["text"])
        if bare in ("bis", "bees") and not (i and whole[i - 1]) and not (i + 1 < len(out) and whole[i + 1]):
            w["text"] = "20"
        elif bare == "sau" and not (i and whole[i - 1]) and not (i + 1 < len(out) and whole[i + 1]):
            w["text"] = "100"
        for name, sound in CREATORS.items():
            if re.fullmatch(sound, bare):
                w["text"] = name
    return out


def tidy(words: List[Dict]) -> List[Dict]:
    """Words fit to be shown: doubtful ones out, a word the model wrote twice with another capital once."""
    out: List[Dict] = []
    capitals = {_bare(w["word"]) for w in words if _bare(w["word"]) and str(w["word"]).strip(".,?!").isupper() and len(_bare(w["word"])) > 1} - SMALL  # "US" once is no reason to shout every "us"
    for n, w in enumerate(words):
        text = str(w["word"]).strip().strip(".,;:\"'")
        if text.endswith("?") and n + 1 < len(words) and float(words[n + 1]["start"]) - float(w["end"]) < 0.12 and str(words[n + 1]["word"])[:1].islower():
            text = text[:-1]  # the sentence goes on
        if _bare(text) in capitals:
            text = text.upper()  # PC / pc
        clock = re.fullmatch(r"0?(\d):(\d\d)", text)
        if clock and not any(_bare(x["word"]) in ("baje", "bajey", "am", "pm", "bajkar", "minute") for x in words[max(0, n - 2):n + 3]):
            text = clock[1] + clock[2]  # paracetamol 650 is no time of day
        if not text or (w.get("hide") and not _same_sound(w)):
            continue
        if out and re.fullmatch(r"\d{1,2}", text) and out[-1]["text"].isupper() and len(out[-1]["text"]) > 1:
            out[-1].update(text=f"{out[-1]['text']} {text}", end=float(w["end"]))  # GTA 6
            continue
        if out and re.fullmatch(r"[1-9]", out[-1]["text"]) and re.fullmatch(r"\d\d", text) and float(w["start"]) - out[-1]["end"] < 0.3:
            out[-1].update(text=out[-1]["text"] + text, end=float(w["end"]))  # "3 74" views are 374
            continue
        if out and _bare(out[-1]["text"]) == _bare(text):
            out[-1].update(text=text, end=float(w["end"]))
            continue
        if len(text) > 1 and text[0].isupper() and text[1:].islower() and out:  # the model capitalises at random
            text = text if _bare(text) in NAMES else text.lower()
        out.append({"text": text, "start": float(w["start"]), "end": float(w["end"])})
    return _figures(out)


STOPS = {("ruk", "jao"), ("ruk", "jaiye"), ("ruk", "jaao"), ("mat", "karo"), ("mat", "karna"), ("mat", "kariye"), ("mat", "lena"),
         ("mat", "khelna"), ("bach", "ke"), ("don't", "do"), ("stop", "it")}
NAMES = {"rockstar", "google", "youtube", "instagram", "india", "windows", "playstation", "xbox", "samsung", "apple", "facebook", "whatsapp"}


PROOF = """Speech-to-text of an Indian creator's short video, in casual Hinglish (Roman letters). Word numbers first; "a|b" means a
second listener heard b there:
{words}

Read it as whole sentences and proofread it. List only the words that are WRONG:
- misheard: the sentence makes no sense with it, and a word that SOUNDS nearly the same fits (footsteps are those of an "enemy", not of an "anime");
- wrong form: gender or number does not agree ("video acche lagi" is "video acchi lagi");
- broken spelling of a normal English or Hindi word.
Do not change style, do not translate, do not change correct words, never add words. If a word is nonsense and you cannot tell what
was said, give "" for it. Return JSON: {{"fixes": [{{"n": 0, "heard": "", "right": ""}}]}} (an empty list when all is right)."""


def proofread(words: List[Dict], raw: List[Dict], seen: str = "") -> List[Dict]:
    """Gemma reads the words in their sentences. Only a word that sounds like the heard one may replace it, so
    nothing is made up; a word it calls nonsense is not shown."""
    from . import kit

    alts = {round(float(w["start"]), 2): str(w.get("alt") or "") for w in raw if w.get("doubt") or w.get("hide")}
    if not words:
        return words
    data = _ask(PROOF.format(words=" ".join(f"{i}:{w['text']}" + (f"|{alts[round(w['start'], 2)]}" if alts.get(round(w["start"], 2)) else "")
                                            for i, w in enumerate(words))))
    fixes = [f for f in data.get("fixes") or [] if isinstance(f, dict)]
    if len(fixes) > max(4, len(words) // 5):
        print(f"[video edit] proofreading ignored: {len(fixes)} changes is a rewrite", flush=True)
        return words
    out, gone = [dict(w) for w in words], set()
    in_sight = {_bare(x) for x in seen.split() if len(x) > 3}  # "Santa" said by someone in a Santa hat is right
    for f in fixes:
        i, right = _int(f.get("n")), str(f.get("right") or "").strip()
        if i is None or not 0 <= i < len(words) or _bare(f.get("heard")) != _bare(words[i]["text"]):
            continue
        old = words[i]["text"]
        if old[:1].isdigit() or _bare(old) in {_bare(c) for c in CREATORS} or _bare(old) in kit.NUM and _bare(old) not in ("do", "ek", "das"):
            continue  # a figure is never "corrected" into a word
        if not right:
            gone.add(i)
            print(f"[video edit] word not shown: {old}", flush=True)
            continue
        me = {_bare(x["text"]) for x in words[max(0, i - 3):i + 3]}
        if right[:1].isupper() and _bare(right) not in NAMES or me & {"hoon", "hun"} and me & {"main", "mein", "mai", "naam"} and _bare(old) not in SMALL:
            continue  # the name of a person: the model knows no better than what was heard
        if _bare(old) in kit.PLAIN and _bare(right) not in kit.PLAIN:
            continue  # "the" (they were) is right as it is, not "thee"
        near = max(difflib.SequenceMatcher(None, _bare(h), _bare(right)).ratio() for h in (old, alts.get(round(words[i]["start"], 2)) or old))
        if len(right.split()) == len(old.split()) and right.isascii() and near >= 0.65 and _bare(old) not in in_sight and _bare(right) != _bare(old):
            out[i]["text"] = right + ("?" if old.endswith("?") and not right.endswith("?") else "")
            print(f"[video edit] word put right: {old} -> {right}", flush=True)
    return [w for i, w in enumerate(out) if i not in gone]


def enemies(words: List[Dict]) -> List[Dict]:
    """"enemy" is often heard as "anime": beside footsteps, kills or aim it is an enemy."""
    for i, w in enumerate(words):
        if _bare(w["text"]) in ("anime", "animi", "enimi") and any(re.match(r"footstep|kill|aim|spot|shoot|headshot|sniper|rush", _bare(x["text"])) for x in words[max(0, i - 4):i + 5]):
            print(f"[video edit] word put right: {w['text']} -> enemy", flush=True)
            w["text"] = "enemy"
    return words


def _int(x) -> Optional[int]:
    try:
        return int(x)
    except (TypeError, ValueError):
        return None


def _ask(prompt: str) -> Dict:
    from .llm import call_local_llm

    try:
        data = json.loads(call_local_llm(prompt))
        return data if isinstance(data, dict) else {}
    except Exception as e:  # noqa: BLE001 - the fallback plan still gives an edit
        print(f"[video edit] Gemma plan failed: {str(e)[:120]}", flush=True)
        return {}


# ---------------------------------------------------------------- eyes
def _see(prompt: str, jpg: bytes) -> Dict:
    import requests

    from ..config import OLLAMA_BASE_URL, OLLAMA_MODEL

    r = requests.post(OLLAMA_BASE_URL.rstrip("/") + "/api/chat", timeout=300, json={
        "model": OLLAMA_MODEL, "stream": False, "format": "json", "think": False, "options": {"temperature": 0.1},
        "messages": [{"role": "user", "content": prompt, "images": [base64.b64encode(jpg).decode()]}]})
    r.raise_for_status()
    data = json.loads(r.json()["message"]["content"])
    return data if isinstance(data, dict) else {}


def _jpg(video: str, at: float, vf: str) -> bytes:
    return subprocess.run(["ffmpeg", "-v", "error", "-ss", f"{at:.3f}", "-i", video, "-an", "-vf", vf, "-frames:v", "1",
                           "-f", "image2pipe", "-c:v", "mjpeg", "-q:v", "3", "-"], capture_output=True).stdout


WATCH = """9 frames of one talking video in reading order (1 = top left). Look carefully. Return JSON:
{"person": "one line: what the speaker is doing", "place": "one line", "things": ["objects really visible"],
"energy": "calm|normal|high", "colours": ["2-3 main colours"]}"""


def watch(video: str, duration: float) -> Dict:
    """What Gemma sees in the video, plus its average colour (so the accent colour can stand out from it)."""
    import cv2
    import numpy as np

    jpg = _jpg(video, 0, f"fps={9 / duration:.5f},scale=270:480,tile=3x3")
    out: Dict = {"text": "", "colour": None}
    if not jpg:
        return out
    pic = cv2.imdecode(np.frombuffer(jpg, np.uint8), cv2.IMREAD_COLOR)
    out["colour"] = tuple(float(v) for v in pic.reshape(-1, 3).mean(axis=0)[::-1])
    try:
        d = _see(WATCH, jpg)
        out["text"] = (f"{d.get('person', '')}; {d.get('place', '')}; visible: {', '.join(map(str, d.get('things') or []))}; "
                       f"energy {d.get('energy', '')}; colours {', '.join(map(str, d.get('colours') or []))}")[:500]
        print(f"[video edit] Gemma sees: {out['text']}", flush=True)
    except Exception as e:  # noqa: BLE001 - planning works from the words alone
        print(f"[video edit] Gemma could not look: {str(e)[:120]}", flush=True)
    return out


def review(video: str, scenes: List[Dict], words: List[Dict]) -> List[int]:
    """Gemma looks at every finished scene and reads it. Numbers of the scenes whose main word it cannot read
    or whose picture is broken."""
    bad = []
    for n, s in enumerate(scenes):
        if s["type"] == "cta":
            continue
        want = _bare(words[_key(s, words, s.get("keys") or set())]["text"])
        jpg = _jpg(video, s["t"] + s["d"] - 0.35, "scale=540:-2")
        try:
            d = _see('A frame of an edited video. Read the big text on it exactly as written. Return JSON: {"text": "all text you can '
                     'read", "cut_off": true if a word runs out of the picture, "covers_eyes": true if a graphic hides the eyes of a '
                     'person who is in sharp focus}', jpg)
        except Exception as e:  # noqa: BLE001
            print(f"[video edit] review skipped: {str(e)[:100]}", flush=True)
            return []
        read = [_bare(x) for x in str(d.get("text") or "").split()] + [_bare(d.get("text") or "")]
        ok = any(difflib.SequenceMatcher(None, want, r).ratio() >= 0.75 or (len(want) > 2 and want in r) for r in read)
        why = [] if ok else [f"'{want}' not readable (read: {str(d.get('text'))[:60]})"]
        why += [k for k in ("cut_off", "covers_eyes") if d.get(k) is True and s["type"] != "behind"]
        s["checked"] = "ok" if not why else "; ".join(why)
        print(f"[video edit] check {s['type']}@{s['t']:.1f}s: {s['checked']}", flush=True)
        if why:
            bad.append(n)
    return bad


def plan(words: List[Dict], duration: float, busy: List[Tuple[float, float]], seen: str = "") -> Dict:
    """{"mood", "keys": set of word numbers, "scenes": [...]} in seconds; every scene is tied to spoken words.
    `busy`: b-roll is on screen there."""
    n = len(words)
    count = max(3, min(24, round(duration / 3.6)))
    data = _ask(PROMPT.format(words=" ".join(f"{i}:{w['text']}" for i, w in enumerate(words)), count=count, early=8, icons=" ".join(ICONS),
                              seen=seen or "a person talking to the camera"))
    keys = {i for i in (_int(k) for k in data.get("keys") or []) if i is not None and 0 <= i < n and _bare(words[i]["text"]) not in SMALL}
    scenes: List[Dict] = []
    for raw in data.get("scenes") or []:
        s = _scene(raw, words, keys, duration) if isinstance(raw, dict) else None
        if s:
            scenes.append(s)
    if not any(s["type"] == "warning" for s in scenes):
        for i in range(n - 1):  # "ruk jao", "mat karo": the speaker says stop
            if (_bare(words[i]["text"]), _bare(words[i + 1]["text"])) in STOPS:
                keys.add(i)
                s = _scene({"type": "warning", "from": i, "to": i + 1}, words, keys, duration)
                scenes = [o for o in scenes if s and _clear(s, [o], [], 0.1)] + ([s] if s else [])
                break
    scenes = _arrange(scenes, busy, duration)
    asked = len(scenes)
    scenes = _fill(scenes, words, keys, busy, duration)
    print(f"[video edit] scenes: {asked} from Gemma, {len(scenes) - asked} added in empty stretches", flush=True)
    mood = str(data.get("mood") or "").strip().lower()
    return {"mood": mood, "keys": keys, "scenes": scenes}


# ---------------------------------------------------------------- ending
END_SECONDS = 2.4
ENDINGS = {"comment": ("a question to the viewers, answered in the comments", "Tumhara kya khayal hai?"),
           "like": ("asks for a like, only when the speaker asks for one", "Pasand aaya?"),
           "share": ("send it to a friend who needs to know this", "Apne dost ko bhejo"),
           "save": ("save it for later, for tips and lists", "Baad ke liye save karo"),
           "line": ("one strong closing line, no button", "Yaad rakhna")}
END_ASK = """The spoken words of a short video by an Indian creator:
{text}
Seen in it: {seen}

Write its ending: one line shown on screen in the last two seconds. Choose the kind that fits this video best:
{kinds}
"line": 2 to 5 words, casual Hinglish in Roman letters like the speaker talks, about THIS video's topic, correct and natural.
No emoji, no hashtags, no facts the speaker did not say, not the words "follow" or "subscribe".
Return JSON: {{"kind": "", "line": ""}}"""


def ending(words: List[Dict], duration: float, handle: str, seen: str) -> Dict:
    """The end of the video: Gemma picks the kind and writes the line; no kind of the last three videos again."""
    recent = look_history("video_edit_endings.json")[-3:]
    asked = next((w for w in reversed(words) if _bare(w["text"]) in ("like", "comment", "share", "save", "follow", "subscribe")
                  and w["start"] > duration * 0.75), None)
    said = {"follow": "profile", "subscribe": "profile"}.get(_bare(asked["text"]), _bare(asked["text"])) if asked else ""
    kinds = [k for k in ENDINGS if k not in recent and (k != "like" or said == "like") and (k != "profile" or handle)] or ["line"]
    if said in kinds:
        kinds = [said]  # the picture shows what the speaker asks for
    data = _ask(END_ASK.format(text=" ".join(w["text"] for w in words), seen=seen, kinds="\n".join(f'- "{k}": {ENDINGS[k][0]}' for k in kinds)))
    kind = str(data.get("kind") or "").strip().lower()
    kind = kind if kind in kinds else random.choice(kinds)
    line = " ".join(re.sub(r"[^A-Za-z0-9 ?!',.&-]", "", str(data.get("line") or "")).split())
    if not 1 < len(line.split()) <= 6 or len(line) > 32 or re.search(r"follow|subscribe", line, re.I):
        line = ENDINGS[kind][1]
    t = duration - END_SECONDS + 0.1
    if asked and said == kind:
        t = max(t - 0.6, min(asked["start"] - 0.05, duration - 1.5))
    print(f"[video edit] ending: {kind} '{line}'", flush=True)
    return {"type": "cta", "t": t, "d": duration - t, "text": line, "kind": kind}


def _head(face: List[tuple], t: float, d: float) -> Optional[tuple]:
    """The head's area (x0, y0, x1, y1) during a scene; y0 is the hair line."""
    now = [b for b in face if b[0] < t + d and b[1] > t] or face
    if not now:
        return None
    return (min(b[2] for b in now), min(b[3] for b in now) + 60, max(b[4] for b in now), max(b[5] for b in now))


def place_footage(broll: List[Dict], scenes: List[Dict], words: List[Dict], end_at: float) -> List[Dict]:
    """Footage Gemma chose (broll.py) finds its place where its thing is named; a graphic scene may end earlier for it, never the opening or a "stop"."""
    out: List[Dict] = []
    for b in broll:
        want = [x for x in re.findall(r"\w+", str(b.get("label") or "").lower())]
        named = [i for i, w in enumerate(words) if _bare(w["text"]) and any(_bare(w["text"]).startswith(x) or (len(x) > 2 and x in _bare(w["text"])) for x in want[:1])]
        times = sorted([max(0.0, words[i]["start"] - 0.15) for i in named], key=lambda t: abs(t - b["t"])) or [b["t"]]
        best = None
        for t in times:
            cut = next((s for s in scenes if s["t"] <= t < s["t"] + s["d"]), None)
            if cut and (cut.get("say") or t - cut["t"] < 1.4):
                t = cut["t"] + cut["d"] + 0.05  # right after it, when the thing was just named
                if t > times[0] + 60 or t - words[0]["start"] < 0 or not any(abs(t - x) < 1.6 for x in times):
                    continue
                cut = None
            ends = [s["t"] for s in scenes if s["t"] > t] + [o["t"] for o in out if o["t"] > t] + [end_at]
            d = min(b["d"], min(ends) - 0.05 - t)
            if any(o["t"] - 0.5 < t < o["t"] + o["d"] + 0.5 for o in out) or d < 1.1:
                continue
            if best is None or d > best[1] + 0.4:
                best = (t, d, cut)
        for t in times if not best else []:  # the thing itself is worth more than a graphic: that one goes
            way = [x for x in scenes if x["t"] < t + 1.8 and t < x["t"] + x["d"]]
            if t < 1.0 or any(x.get("say") or x["t"] < 1.0 for x in way) or any(o["t"] - 3.0 < t < o["t"] + o["d"] + 3.0 for o in out):
                continue
            ends = [x["t"] for x in scenes if x["t"] > t and x not in way] + [o["t"] for o in out if o["t"] > t] + [end_at]
            d = min(b["d"], min(ends) - 0.05 - t)
            if d >= 1.5:
                scenes[:] = [x for x in scenes if x not in way]
                best = (t, d, None)
                break
        if best:
            t, d, cut = best
            if cut:
                cut["d"] = t - 0.02 - cut["t"]
                cut["b"] = max(cut["a"], max([i for i in range(cut["a"], cut["b"] + 1) if words[i]["start"] < t - 0.1] or [cut["a"]]))
            out.append(dict(b, t=round(t, 3), d=round(d, 3)))
        print(f"[video edit] footage {b.get('label')}: " + (f"{best[0]:.1f}s for {best[1]:.1f}s" if best else "no place"), flush=True)
    return sorted(out, key=lambda x: x["t"])


def free_plan(words: List[Dict], duration: float, seen: str, face: List[tuple], end_at: float, broll: List[Dict] = ()) -> Dict:
    """Moments and scenes composed by Gemma (compose.py), in seconds."""
    from . import compose as co

    p = co.beats(_ask, words, end_at, seen, SMALL)
    keys, found = p["keys"], []

    def timed(b: Dict) -> Optional[Dict]:
        t = 0.0 if b["a"] == 0 else max(0.0, words[b["a"]]["start"] - 0.12)
        d = max(1.5, min(3.6, words[b["b"]]["end"] + 0.4 - t))
        d = min(d, end_at - t)
        return dict(b, type="free", t=t, d=d) if d >= 1.2 else None

    for b in p["beats"]:
        s = timed(b)
        if s is None:
            continue
        if found and s["t"] < found[-1]["t"] + found[-1]["d"] + 0.12:
            room = s["t"] - 0.12 - found[-1]["t"]
            if room < 1.4:
                continue
            found[-1]["d"] = room
        found.append(s)
    for i in range(len(words) - 1):  # "ruk jao": the strongest moment of all, never without a picture
        if (_bare(words[i]["text"]), _bare(words[i + 1]["text"])) in STOPS:
            keys.add(i)
            if not any(i - 1 <= s["a"] <= i for s in found):
                s = timed({"a": i, "b": i + 1, "mode": "full", "say": (i, i + 1),
                           "idea": "the speaker says stop: the hardest, most surprising moment of the video"})
                for o in found:  # the one before ends where this begins
                    if o["t"] < s["t"] < o["t"] + o["d"]:
                        o["d"], o["b"] = s["t"] - 0.1 - o["t"], min(o["b"], i - 1)
                found = [o for o in found if o["d"] >= 1.2 and (o["t"] + o["d"] <= s["t"] + 0.01 or o["t"] >= s["t"] + s["d"] - 0.05)] + [s]
                found.sort(key=lambda x: x["t"])
                for o, q in zip(found, found[1:]):
                    o["d"] = min(o["d"], q["t"] - 0.1 - o["t"])
            break
    broll = place_footage(list(broll), found, words, end_at)
    # stretches with nothing but the speaker
    at, extra = 0.0, []
    for a, b in sorted([(s["t"], s["t"] + s["d"]) for s in found + broll]) + [(end_at, end_at)]:
        while a - at > 3.8:
            inside = [i for i, w in enumerate(words) if at + 0.8 < w["start"] and w["end"] < a - 0.7]
            strong = [i for i in inside if i in keys] or [i for i in inside if _bare(words[i]["text"]) not in SMALL]
            if not strong:
                break
            k = min(strong, key=lambda i: abs(words[i]["start"] - (at + 1.8)))
            modes = [s["mode"] for s in found + extra]
            text = " ".join(w["text"] for w in words[max(0, k - 2):k + 3])
            s = timed({"a": max(inside[0], k - 2), "b": min(inside[-1], k + 2), "mode": min(("split", "over", "full"), key=modes.count),
                       "idea": f"show what is meant by: {text}"})
            if s is None or s["t"] + s["d"] > a:
                break
            extra.append(s)
            at = s["t"] + s["d"]
        at = max(at, b)
    found = sorted(found + extra, key=lambda x: x["t"])
    print(f"[video edit] {len(found)} moments ({len(extra)} added in empty stretches), mood {p['mood']}", flush=True)
    return {"mood": p["mood"], "keys": keys, "scenes": found, "broll": broll}


def _free_times(s: Dict, words: List[Dict]) -> None:
    for o in s["scene"]["objects"]:
        o["t"] = max(s["t"] + 0.05, min(s["t"] + s["d"] * 0.6, words[o["word"]]["start"]))
        if s["a"] == 0:
            o["t"] = min(o["t"], s["t"] + 0.5)  # the first second decides
    for t in s["scene"]["text"]:
        for w in t["words"]:
            w["t"] = max(s["t"] + 0.05, min(s["t"] + s["d"] * 0.7, w["t"]))


def caption_look(block: Dict, style: Dict) -> Dict:
    """How a caption is drawn: one of the six styles (Six.tsx), or a tree of its own."""
    from . import design

    return {"six": style["six"], "accent": style.get("accent")} if style["layout"] == "house" else {"tree": design.caption(block, style)}


def _gen(scenes: List[Dict], caps: List[Dict]) -> None:
    """Tailwind makes css only for classes it finds in files: this video's classes go into one."""
    from . import design

    folder = os.path.join(MOTION_DIR, "src", "edit", "gen")
    os.makedirs(folder, exist_ok=True)
    all_ = sorted({c for s in scenes if s["page"] for c in design.classes(s["page"])} | {c for b in caps if b.get("tree") for c in design.classes(b["tree"])})
    with open(os.path.join(folder, "video.html"), "w", encoding="utf-8") as f:
        f.write(f'<div class="{" ".join(all_)}"></div>')


JUDGE = """One picture of a vertical short video{where}. Spoken here: "{words}". It should show: {idea}
It is one still of an animation: do not judge movement, texture or realism, only the layout. Judge it like a strict art director. Return JSON: {{"score": 1 to 10, "problems": ["short and concrete: what is empty, unreadable, cut off, ugly, or does not show the
idea"]}}. A score of 8 or more only for a picture a professional would publish."""
PICK = """Caption styles for the same video, side by side, number 1 on the left. Which one is the easiest to read on a phone and looks the most professional?
Return JSON: {"best": 1}"""


def _stills(scenes: List[Dict], styles: List[Dict], base: str, work: str, tag: str, length: float = 2.0) -> Tuple[Dict[int, bytes], List[List[str]], List]:
    """Draws every scene and caption style once over the real picture: the pictures, the measured faults, the caption pictures with their contrast."""
    import cv2
    import numpy as np

    from . import design

    fps, props = 30, {"fps": 30, "duration": 9999, "width": W, "height": H, "captionY": CAPTION_Y, "blocks": [], "check": True,
                      "look": pick_look("", None), "scenes": []}
    for s in scenes:
        props["scenes"].append({"type": "free", "mode": s["mode"], "t": round(s["t"], 3), "d": round(s["d"], 3), "words": [], "page": s["page"],
                                "h": design.PANEL if s["mode"] == "split" else None})
    props["duration"] = max([s["t"] + s["d"] for s in scenes] or [length]) + 5
    stills = [{"file": os.path.join(work, f"{tag}_{n}.png"), "layer": "scene", "frame": int((s["t"] + s["d"] * 0.8) * fps)}
              for n, s in enumerate(scenes)]
    sample = {"t": 0, "d": 5, "words": [{"text": "bilkul", "t": 0}, {"text": "sahi", "t": 0, "key": True}, {"text": "baat", "t": 0}]}
    caps = [dict(sample, **caption_look(sample, st)) for st in styles]
    stills += [{"file": os.path.join(work, f"{tag}_cap{k}.png"), "layer": "captions", "frame": 60, "props": {"blocks": [c]}} for k, c in enumerate(caps)]
    _gen(scenes, caps)
    path = os.path.join(work, f"{tag}.json")
    with open(path, "w", encoding="utf-8") as f:
        json.dump({"props": props, "stills": stills, "assets": os.path.join(work, "assets"), "scale": 0.5}, f, ensure_ascii=False)
    _free_memory()
    p = subprocess.run(["node", "render_edit.mjs", path], cwd=MOTION_DIR, capture_output=True, text=True, encoding="utf-8", errors="replace")
    if p.returncode:
        print(f"[design] stills failed: {p.stderr.strip()[-400:]}", flush=True)
        return {}, [[] for _ in scenes], []
    found: List[List[str]] = [[] for _ in scenes]
    for line in p.stderr.splitlines():
        m = re.match(r"CHECK (\d+) (\[.*\])", line)
        if m:
            found[int(m.group(1))] = json.loads(m.group(2))
    w, h = W // 2, H // 2

    def frame(t: float):
        return cv2.imdecode(np.frombuffer(_jpg(base, t, f"scale={w}:{h}"), np.uint8), cv2.IMREAD_COLOR).astype(np.float32)

    def lay(under, png):
        a = png[:, :, 3:].astype(np.float32) / 255
        return under * (1 - a) + png[:, :, :3] * a
    pics: Dict[int, bytes] = {}
    for n, s in enumerate(scenes):
        t = s["t"] + s["d"] * 0.8
        png, under = cv2.imread(stills[n]["file"], cv2.IMREAD_UNCHANGED), frame(t)
        if png is None:
            continue
        if png.shape[2] == 3:
            png = np.dstack([png, np.full(png.shape[:2], 255, np.uint8)])
        if s["mode"] == "split":
            down = cv2.warpAffine(under, np.float32([[1, 0, 0], [0, 1, s["down"] / 2]]), (w, h))
            pic = lay(down, png)
        else:
            pic = lay(cv2.GaussianBlur(under, (0, 0), 12) * 0.5 if s["mode"] == "over" else under, png)
        pics[n] = cv2.imencode(".jpg", pic.astype(np.uint8), [cv2.IMWRITE_JPEG_QUALITY, 90])[1].tobytes()
        with open(os.path.join(work, f"{tag}_{n}.jpg"), "wb") as f:
            f.write(pics[n])
    tried = []
    for k in range(len(caps)):
        png = cv2.imread(os.path.join(work, f"{tag}_cap{k}.png"), cv2.IMREAD_UNCHANGED)
        lin = lambda x: (((x / 255) ** 2.2) * (0.0722, 0.7152, 0.2126)).sum(axis=-1)  # noqa: E731
        near = cv2.dilate((png[:, :, 3] > 250).astype(np.uint8), np.ones((5, 5), np.uint8)) > 0
        worst = 99.0
        for t in (2.0, 6.5, 14.2, 21.8):
            under = frame(min(t, props["duration"] - 5.2))
            if near.any():
                seen_ = lin(lay(under, png)[near])
                worst = min(worst, design.contrast(float(np.percentile(seen_, 88)), float(np.percentile(seen_, 14))))
        tried.append((worst, lay(under, png)[CAPTION_Y // 2 - 170:CAPTION_Y // 2 + 130].astype(np.uint8)))
    return pics, found, tried


def style_text() -> str:
    """The style for Gemma's designs: the user's reference, else a new mix of techniques from professional videos in every video."""
    ref = os.getenv("STYLE_REFERENCE", "").strip()
    if ref:
        return f"\nThe creator wants this video in the style of a reference video. Copy that style closely (not its content): its colours, its kind of cards, lettering and layout: {ref}"
    try:
        with open(os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "..", "assets", "long_styles.json"), encoding="utf-8") as f:
            videos = json.load(f)
        recent = look_history("short_styles.json")[-5:]
        name = random.choice([k for k in videos if k not in recent] or list(videos))
        _remember("short_styles.json", name)
        other = random.choice([k for k in videos if k != name])
        mix = videos[name]["techniques"][:4] + random.sample(videos[other]["techniques"], 1)
    except (OSError, ValueError, KeyError, IndexError) as e:
        print(f"[video edit] no techniques: {e}", flush=True)
        return ""
    print("[video edit] techniques: " + ", ".join(str(t["name"]) for t in mix), flush=True)
    return "\nTechniques of a professional editor for this video, use them where they fit: " + "; ".join(f"{t['name']} ({t['look']})" for t in mix)


def design_all(scenes: List[Dict], words: List[Dict], p: Dict, sight: Dict, ref: str, base: str, work: str) -> Tuple[List[Dict], Dict]:
    """Gemma plans all moments together, writes each as its own HTML + Tailwind (design.py), sees them drawn over the video and corrects
    what is wrong. Also the caption style: three drafts, the best readable one stays."""
    import shutil

    import cv2
    import numpy as np

    from . import compose as co
    from . import design

    stage = os.path.join(work, "assets")
    os.makedirs(stage, exist_ok=True)
    have = co.names()
    spoken = " ".join(w["text"] for w in words)

    def picture(name: str, _look: str) -> Optional[str]:
        real = co.find_name(name, have)
        file = co.object_file(real) if real else None
        if not file:
            return None
        base_ = os.path.basename(file)
        if not os.path.isfile(os.path.join(stage, base_)):
            shutil.copyfile(file, os.path.join(stage, base_))
        return base_

    pic = cv2.imdecode(np.frombuffer(_jpg(base, 2.0, "scale=270:480"), np.uint8), cv2.IMREAD_COLOR)
    y = CAPTION_Y // 4
    under = "#%02x%02x%02x" % tuple(int(v) for v in np.median(pic[y - 35:y + 35, 45:-45].reshape(-1, 3), axis=0)[::-1])
    styles, old = [], look_history("video_edit_captions.json")
    from . import kit

    styles = [kit.house(True)]  # the build the user likes, other letters and colours in every video

    if scenes:
        design.storyboard(_ask, scenes, words, sight["text"], ref, ", ".join(look_history("video_edit_fonts.json")[-3:]), have, co.find_name)
        # the cards have a plan of their own: one style, another layout each
        try:
            design.card_ideas(_ask, [s for s in scenes if s.get("must")], ref, look_history("video_edit_cards.json"))
        except Exception as e:  # noqa: BLE001 - then the storyboard's plan stands
            print(f"[design] cards not planned: {str(e)[:100]}", flush=True)
    done, used = [], []

    def write(s: Dict, faults: Optional[List[str]] = None) -> Optional[Dict]:
        for _ in range(2):
            try:
                root = design.page(s, words, used, ref, picture, have, faults)
                if root:
                    return root
            except Exception as e:  # noqa: BLE001
                print(f"[design] {str(e)[:120]}", flush=True)
        return None
    for s in scenes:
        s["page"] = write(s)
        if s["page"]:
            used += design.labels(s["page"], spoken)
            done.append(s)
            print(f"[design] {s['t']:.1f}s {s['mode']} | {design.summary(s['page'])}", flush=True)

    def judge(pics: Dict[int, bytes], found: List[List[str]], todo: List[Dict]) -> List[Tuple[float, List[str]]]:
        out = []
        for n, s in enumerate(todo):
            score, says = 5.0, []
            if n in pics:
                try:
                    d = _see(JUDGE.format(where=", graphics above, the speaker below" if s["mode"] == "split" else "",
                                          words=" ".join(words[i]["text"] for i in range(s["a"], s["b"] + 1)), idea=f"an info card: {s['must']}" if s.get("must") else s["idea"]), pics[n])
                    score, says = float(d.get("score") or 5), [str(x)[:160] for x in d.get("problems") or []][:3]
                except Exception as e:  # noqa: BLE001
                    print(f"[design] could not look: {str(e)[:100]}", flush=True)
            out.append((score - 1.5 * len(found[n]), found[n] + (says if score < 8 else [])))
            print(f"[design] {s['t']:.1f}s score {score:.0f}, measured {found[n]}, sees {says}", flush=True)
        return out
    def filler(s: Dict) -> List[str]:
        return [f'"{t[:30]}" is empty filler: say something about the topic or leave it out' for t in design.texts(s["page"]) if design.FILLER.search(t)][:3]
    pics, found, tried = _stills(done, styles, base, work, "look1", words[-1]["start"])
    for s, f in zip(done, found):
        f += filler(s)
        s["measured"] = list(f)
    first = judge(pics, found, done)
    now = {id(s): x for s, x in zip(done, first)}
    for turn in (2, 3):
        redo = []
        for s in done:
            points, faults = now[id(s)]
            if s["measured"] or (turn == 2 and points < 5):
                was = (s["page"], s["html"], points, s["measured"])
                new = write(s, faults or s["measured"])
                if new:
                    redo.append((s, was))
                    s["page"] = new
        if not redo:
            break
        todo = [s for s, _ in redo]
        pics, found, _ = _stills(todo, [], base, work, f"look{turn}")
        for f, s in zip(found, todo):
            f += filler(s)
        for (s, was), f, got in zip(redo, found, judge(pics, found, todo)):
            if got[0] < was[2]:
                s["page"], s["html"], _, s["measured"] = was
            else:
                s["measured"], now[id(s)] = f, got
            print(f"[design] {s['t']:.1f}s keeps the {'earlier' if s['page'] is was[0] else 'corrected'} design ({was[2]:.1f} -> {got[0]:.1f})", flush=True)

    # better the speaker or the footage than a weak graphic
    weak = [s for s in done if now[id(s)][0] < 5 and not s.get("say")]
    for s in weak:
        print(f"[design] {s['t']:.1f}s left out: {now[id(s)][0]:.1f} points", flush=True)
    done = [s for s in done if s not in weak]
    for s in done:
        gone = design.tidy_page(s, s["measured"], spoken)
        if gone:
            print(f"[design] {s['t']:.1f}s: {gone} useless or hidden texts taken out", flush=True)
    if done:
        design.untrue(_ask, done, spoken)
        _stills(done, [], base, work, "final")

    for s in done:
        s["points"] = now[id(s)][0] - (1 if s["measured"] else 0)
    style = styles[0]
    if tried:
        good = [k for k, (c, _) in enumerate(tried) if c >= 3.0]
        best = max(good or range(len(tried)), key=lambda k: tried[k][0])
        if len(good) > 1:
            try:
                n = int(_see(PICK, cv2.imencode(".jpg", np.hstack([t[1] for t in tried]))[1].tobytes()).get("best") or 0) - 1
                best = n if n in good else best
            except Exception as e:  # noqa: BLE001
                print(f"[design] captions not compared: {str(e)[:100]}", flush=True)
        cv2.imwrite(os.path.join(work, "captions.jpg"), np.hstack([t[1] for t in tried]))
        style = styles[best]
        print(f"[design] caption styles, contrast {[round(c, 1) for c, _ in tried]}: number {best + 1}", flush=True)
        if tried[best][0] < 3.0 and style["layout"] != "house":  # none can be read: the same design in light shades
            for k in ("strong", "other"):
                style[k] = re.sub(r"-(4|5|6|7|8|9)(00|50)\b", "-200", style[k])
    return done, style


def compose_all(scenes: List[Dict], words: List[Dict], look: Dict, face: List[tuple], base: str, work: str) -> List[Dict]:
    """Gemma composes every scene, sees it drawn over the video and corrects it once."""
    import shutil

    from . import compose as co

    stage = os.path.join(work, "assets")
    os.makedirs(stage, exist_ok=True)
    done: List[Dict] = []
    # the scene that says stop keeps the stop sign for itself: composed first
    for s in sorted(scenes, key=lambda x: not x.get("say")):
        s["scene"] = co.compose(_ask, s, words, done, look["upper"], _head(face, s["t"], s["d"]))
        if s["scene"]:
            done.append(s)
            print(f"[compose] {s['t']:.1f}s {s['mode']} | {s['idea'][:90]} | " + ", ".join(o["name"] for o in s["scene"]["objects"])
                  + " | " + " / ".join(" ".join(w["text"] for w in t["words"]) for t in s["scene"]["text"]), flush=True)

    def pictures(todo: List[Dict], tag: str) -> Dict[int, bytes]:
        stills = []
        for s in todo:
            _free_times(s, words)
            for o in s["scene"]["objects"]:
                name = os.path.basename(o["file"])
                if not os.path.isfile(os.path.join(stage, name)):
                    shutil.copyfile(o["file"], os.path.join(stage, name))
            props = {"blocks": [], "scenes": [free_props(s)]}
            at = int((s["t"] + s["d"] * 0.78) * 30)
            for layer in (("behind", "scene") if s["mode"] == "cutout" else ("scene",)):
                stills.append({"file": os.path.join(work, f"{tag}_{s['a']}_{layer}.png"), "layer": layer, "frame": at, "props": props})
        job = {"props": {"fps": 30, "duration": 600, "width": W, "height": H, "look": look, "captionY": CAPTION_Y, "blocks": [], "scenes": []},
               "assets": stage, "stills": stills}
        return {s["a"]: _mock(s, base, work, tag) for s in todo} if stills and draw(job, work, tag) else {}

    done.sort(key=lambda x: x["t"])
    shots = pictures(done, "try")
    again = []
    for s in done:
        if not shots.get(s["a"]):
            continue
        try:
            new = co.improve(_see, s, words, shots[s["a"]], look["upper"], _head(face, s["t"], s["d"]))
        except Exception as e:  # noqa: BLE001
            print(f"[compose] no second look: {str(e)[:100]}", flush=True)
            continue
        if new:
            s["scene"] = new
            again.append(s)
    if again:
        pictures(again, "fix")
    return done


def _mock(s: Dict, base: str, work: str, tag: str) -> bytes:
    """One frame of the scene as it will look, for Gemma's eyes."""
    import cv2
    import numpy as np

    pic = cv2.imdecode(np.frombuffer(_jpg(base, s["t"] + s["d"] * 0.78, f"scale={W // 2}:{H // 2}"), np.uint8), cv2.IMREAD_COLOR)

    def over(under, file):
        top = cv2.resize(cv2.imread(file, cv2.IMREAD_UNCHANGED), (W // 2, H // 2), interpolation=cv2.INTER_AREA).astype(np.float32)
        al = top[..., 3:4] / 255 if top.shape[2] == 4 else 1.0
        return top[..., :3] * al + under * (1 - al)
    name = os.path.join(work, f"{tag}_{s['a']}_")
    if s["mode"] == "cutout":
        back = over(pic.astype(np.float32) * 0, name + "behind.png")
        z = s["zone"]
        yy, xx = np.mgrid[0:H // 2, 0:W // 2].astype(np.float32)  # rough shape of head and body, only for this look
        cx, cy = (z[0] + z[2]) / 4, (z[1] + z[3]) / 4
        body = (((xx - cx) / ((z[2] - z[0]) / 4 * 0.8)) ** 2 + ((yy - cy) / ((z[3] - z[1]) / 4)) ** 2 < 1) | \
               ((yy > z[3] / 2 - 20) & (np.abs(xx - cx) < 90 + (yy - z[3] / 2 + 20) * 1.1))
        pic = np.where(body[..., None], pic, back)
    elif s["mode"] == "over":
        pic = cv2.GaussianBlur(pic, (0, 0), 14).astype(np.float32) * 0.5
    pic = over(pic.astype(np.float32), name + "scene.png")
    return cv2.imencode(".jpg", pic.clip(0, 255).astype(np.uint8), [cv2.IMWRITE_JPEG_QUALITY, 88])[1].tobytes()


def free_props(s: Dict) -> Dict:
    f = s["scene"]
    return {"type": "free", "mode": s["mode"], "t": round(s["t"], 3), "d": round(s["d"], 3), "words": [],
            "free": dict(f, objects=[dict(o, file=os.path.basename(o["file"])) for o in f["objects"]])}


def _scene(raw: Dict, words: List[Dict], keys: set, duration: float) -> Optional[Dict]:
    kind = str(raw.get("type") or "").strip().lower()
    a, b, n = _int(raw.get("from")), _int(raw.get("to")), len(words)
    at = _int(raw.get("word"))
    if a is None or b is None:
        a = b = at
    if a is None or b is None or not (0 <= a <= b < n):
        return None
    limit = {"screen": 8, "objects": 9, "focus": 7, "behind": 7, "warning": 4, "stat": 6}.get(kind)
    if not limit:
        return None
    b = min(b, a + limit - 1)
    if kind in ("focus", "behind", "warning") and not any(i in keys for i in range(a, b + 1)):
        after = [i for i in keys if b < i <= b + 6]  # the line leads up to its strong word: show that part
        if not after:
            return None
        b = min(after)
        a = max(a, b - 2)
    s: Dict = {"type": kind, "a": a, "b": b, "t": max(0.0, words[a]["start"] - 0.1)}
    end = words[b]["end"]
    if kind in ("screen", "objects"):
        items = []
        for it in (raw.get("items") or [])[:3 if kind == "screen" else 2]:
            i = _int(it.get("word")) if isinstance(it, dict) else None
            icon = str(it.get("icon") or "").strip().lower() if isinstance(it, dict) else ""
            if i is None or icon not in ICONS or not (a - 2 <= i <= b + 2) or i >= n or i < 0 or any(x["icon"] == icon for x in items):
                continue
            if any(x["i"] == i for x in items):
                continue
            label = re.split(r"[/,]", str(it.get("label") or words[i]["text"]))[0]
            label = " ".join(re.sub(r"[^\w &+%₹$.-]", "", label).split()[:2])[:14]
            items.append({"i": i, "icon": icon, "label": label if label.isascii() else words[i]["text"], "t": max(s["t"] + 0.12, words[i]["start"])})
        if not items:
            return None
        s["items"] = sorted(items, key=lambda x: x["i"])
        end = max(end, max(i["t"] for i in items) + 0.7)
    if kind == "behind":
        k = at if at is not None and a <= at <= b else next((i for i in range(a, b + 1) if i in keys), None)
        if k is None or not 3 <= len(words[k]["text"]) <= 11:
            return None
        s["key"] = k
    if kind == "stat":
        m = re.search(r"[₹$]?\d[\d,.]*\s?[%kKxX]?", " ".join(w["text"] for w in words[a:b + 1]))
        if not m or len(re.sub(r"\D", "", m.group())) < 2:
            return None  # "GTA 6" is a name, not a figure
        s["number"] = m.group().strip()
    lo, hi = {"screen": (1.5, 3.2), "objects": (1.6, 3.0), "focus": (1.3, 2.8), "behind": (1.4, 2.4), "warning": (1.4, 2.2), "stat": (1.6, 2.6)}[kind]
    s["d"] = max(lo, min(hi, end + 0.35 - s["t"]))
    return s if s["t"] + s["d"] <= duration + 0.2 else None


def _clear(s: Dict, others: List[Dict], busy: List[Tuple[float, float]], gap: float = 0.5) -> bool:
    a, b = s["t"], s["t"] + s["d"]
    return all(b + gap <= o["t"] or a >= o["t"] + o["d"] + gap for o in others) and all(b <= x or a >= y for x, y in busy)


def _arrange(scenes: List[Dict], busy: List[Tuple[float, float]], duration: float) -> List[Dict]:
    """In order, no overlap, not the same type twice in a row, at most two cut-outs (they are slow to make)."""
    out: List[Dict] = []
    cta = duration - END_SECONDS
    for s in sorted(scenes, key=lambda x: x["t"]):
        if s["t"] + s["d"] > cta:
            s["d"] = cta - s["t"]
            if s["d"] < 1.2:
                continue
        if s["type"] == "behind" and sum(o["type"] == "behind" for o in out) >= 2:
            s["type"] = "focus"
        if out and out[-1]["type"] == s["type"]:
            other = {"screen": "objects", "objects": "screen", "focus": "behind" if s.get("key") is not None else None}.get(s["type"])
            if other == "objects" and len(s["items"]) > 2:
                other = None
            s["type"] = other or s["type"]
        if s["type"] == "warning" and any(o["type"] == "warning" for o in out):
            s["type"] = "focus"
        if out and out[-1]["t"] + out[-1]["d"] + 0.15 > s["t"] and s["t"] - 0.15 - out[-1]["t"] >= 1.3:
            out[-1]["d"] = s["t"] - 0.15 - out[-1]["t"]  # the one before makes room
        if _clear(s, out, busy, 0.1):
            out.append(s)
    return out


def _fill(scenes: List[Dict], words: List[Dict], keys: set, busy: List[Tuple[float, float]], duration: float, longest: float = 3.6) -> List[Dict]:
    """A stretch over `longest` seconds with nothing but captions gets a focus line on its strongest words."""
    taken = sorted([(s["t"], s["t"] + s["d"]) for s in scenes] + list(busy) + [(duration - END_SECONDS, duration)])
    at, extra = 0.0, []
    for a, b in taken:
        while a - at > longest:
            mid = at + min((a - at) / 2, longest * 0.7)
            room = [i for i in range(len(words)) if at + 0.9 < words[i]["start"] < a - 1.3]
            near = [i for i in room if i in keys] or [i for i in room if _bare(words[i]["text"]) not in SMALL and len(words[i]["text"]) > 3]
            if not near:
                break
            k = min(near, key=lambda i: abs(words[i]["start"] - mid))
            lo = max(0, k - 2)
            while lo < k and words[lo + 1]["start"] - words[lo]["end"] > 0.35:
                lo += 1
            hi = min(len(words) - 1, k + 1)
            s = {"type": "focus", "a": lo, "b": hi, "t": max(0.0, words[lo]["start"] - 0.1)}
            s["d"] = max(1.3, min(2.4, words[hi]["end"] + 0.35 - s["t"]))
            if not _clear(s, scenes + extra, busy, 0.3):
                break
            if 4 <= len(words[k]["text"]) <= 10 and sum(x["type"] == "behind" for x in scenes + extra) < 2:
                s.update(type="behind", key=k)  # not one focus line after the other
            extra.append(s)
            at = s["t"] + s["d"]
        at = max(at, b)
    return sorted(scenes + extra, key=lambda x: x["t"])


def blocks(words: List[Dict], keys: set, hidden: List[Tuple[float, float]], shown: set = frozenset(), most: int = 4, letters: int = 20) -> List[Dict]:
    """Captions: short phrases with one big word. Not shown while a scene spells the words out itself."""
    groups: List[List[int]] = []
    for i, w in enumerate(words):
        g = groups[-1] if groups else None
        inside = [i in shown or any(a <= w["start"] + 0.02 < b for a, b in hidden)]
        if inside[0]:
            groups.append([])  # the phrase ends where the scene begins
            continue
        if not g or len(g) >= most or w["start"] - words[g[-1]]["end"] > 0.45 or sum(len(words[k]["text"]) for k in g) + len(w["text"]) > letters \
                or (most == 4 and any(k in keys for k in g) and i in keys) or str(words[g[-1]]["text"]).endswith(("?", "!")):
            groups.append([i])
        else:
            g.append(i)
    groups = [g for g in groups if g]
    out = []
    for n, g in enumerate(groups):
        key = next((k for k in g if k in keys), None)
        if key is None:
            big = [k for k in g if _bare(words[k]["text"]) not in SMALL] or g
            key = max(big, key=lambda k: len(words[k]["text"]))
        t = words[g[0]]["start"] - 0.06
        end = words[g[-1]]["end"] + 0.3
        if n + 1 < len(groups):
            end = min(end, words[groups[n + 1][0]]["start"] - 0.06)
        for a, _ in hidden:
            if t < a < end:
                end = a
        if end - t < 0.12:
            continue
        out.append({"t": round(max(0.0, t), 3), "d": round(end - max(0.0, t), 3),
                    "words": [{"text": words[k]["text"], "t": round(words[k]["start"], 3), "key": k == key} for k in g]})
    return out


def _key(s: Dict, words: List[Dict], keys: set) -> int:
    """The word a scene shows big."""
    if s.get("key") is not None:
        return s["key"]
    rng = range(s["a"], s["b"] + 1)
    good = [i for i in rng if i in keys] or [i for i in rng if _bare(words[i]["text"]) not in SMALL] or list(rng)
    return max(good, key=lambda i: len(words[i]["text"]))


def scene_props(s: Dict, words: List[Dict], keys: set, n: int) -> Dict:
    rng = range(s["a"], s["b"] + 1)
    key = _key(s, words, keys)
    out = {"type": s["type"], "t": round(s["t"], 3), "d": round(s["d"], 3), "variant": n,
           "words": [{"text": words[i]["text"], "t": round(words[i]["start"], 3), "key": i == key} for i in rng]}
    for k in ("items", "number", "top"):
        if k in s:
            out[k] = s[k]
    return out


# ---------------------------------------------------------------- picture
ZOOM_MOVE = 0.30  # seconds a zoom in / out takes


def zoom_cuts(duration: float, marks: List[float]) -> List[float]:
    """Where the camera zooms in or out: at scene changes, not closer than 1.6 s."""
    cuts = [0.0]
    for t in sorted(marks):
        if t - cuts[-1] >= 1.6 and duration - t > 1.0:
            cuts.append(t)
    return cuts


def zoom_expr(duration: float, cuts: List[float]) -> str:
    """A calm camera: a slow push, and at every cut a quick smooth move closer or back."""
    parts, drift = [], 0.035
    for i, a in enumerate(cuts):
        b = cuts[i + 1] if i + 1 < len(cuts) else duration + 1
        z = 1.0 if i % 2 == 0 else 1.12
        level = f"({z}+{drift}*(t-{a:.3f})/{b - a:.3f})"
        if i:
            before = (1.0 if i % 2 else 1.12) + drift
            u = f"min(1,(t-{a:.3f})/{ZOOM_MOVE})"
            ease = f"({u}*{u}*(3-2*{u}))"
            level = f"({before:.3f}*(1-{ease})+{level}*{ease})"
        parts.append(f"gte(t,{a:.3f})*lt(t,{b:.3f})*{level}")
    return "(" + "+".join(parts) + ")"


def sound_times(scenes: List[Dict], cuts: List[float], duration: float, busy: List[Tuple[float, float]]) -> Tuple[List[float], List[float]]:
    """(whooshes, pops). A soft whoosh goes with a zoom that can be seen, a pop with a scene or icon that appears.
    Never both on one moment; whooshes at least 4 s apart, all sounds at least 1.5 s."""
    cards = [(s["t"], s["t"] + s["d"]) for s in scenes if s["mode"] == "full"] + list(busy)
    whoosh: List[float] = []
    for c in cuts[1:]:
        seen = not any(a - 0.05 < c + ZOOM_MOVE / 2 < b for a, b in cards) or any(abs(s["t"] - c) < 0.05 and s["mode"] == "full" for s in scenes)
        if seen and (not whoosh or c - whoosh[-1] >= 4.0) and len(whoosh) < max(2, round(duration / 6)):
            whoosh.append(round(c + ZOOM_MOVE / 2, 2))
    pops: List[float] = []
    for s in scenes:
        t = s["t"]
        if s["type"] != "cta" and all(abs(t - w) >= 1.5 for w in whoosh) and (not pops or t - pops[-1] >= 4.0) \
                and len(pops) < max(3, round(duration / 5)):
            pops.append(round(t, 2))
    return whoosh, pops


def cutout(video: str, t: float, d: float, fps: int, out: str) -> bool:
    """Mask video (grey, lossless) of the speaker for video[t : t + d]."""
    import cv2
    import numpy as np

    model = os.path.join(os.path.dirname(MOTION_DIR), "assets", "models", "u2net_human_seg.onnx")
    try:
        import onnxruntime as ort

        net = ort.InferenceSession(model, providers=["CPUExecutionProvider"])
    except Exception as e:  # noqa: BLE001
        print(f"[video edit] no cut-out ({str(e)[:100]})", flush=True)
        return False
    w, h = W // 2, H // 2
    raw = subprocess.run(["ffmpeg", "-v", "error", "-ss", f"{t:.4f}", "-i", video, "-t", f"{d:.4f}", "-vf", f"scale={w}:{h}",
                          "-pix_fmt", "bgr24", "-f", "rawvideo", "-"], capture_output=True).stdout
    pics = np.frombuffer(raw, np.uint8).reshape(-1, h, w, 3)
    if not len(pics):
        return False
    box = lambda m: cv2.boxFilter(m, -1, (17, 17))  # noqa: E731

    def mask(pic):
        x = cv2.cvtColor(cv2.resize(pic, (320, 320), interpolation=cv2.INTER_AREA), cv2.COLOR_BGR2RGB).astype(np.float32)
        x = (x / max(1.0, float(x.max())) - (0.485, 0.456, 0.406)) / (0.229, 0.224, 0.225)
        m = net.run(None, {net.get_inputs()[0].name: x.transpose(2, 0, 1)[None].astype(np.float32)})[0][0, 0]
        m = (m - m.min()) / max(1e-6, float(m.max() - m.min()))
        m = cv2.resize(m, (w, h), interpolation=cv2.INTER_CUBIC)
        g = cv2.cvtColor(pic, cv2.COLOR_BGR2GRAY).astype(np.float32) / 255  # the edge follows the picture (guided filter)
        mg, mm = box(g), box(m)
        k = (box(g * m) - mg * mm) / (box(g * g) - mg * mg + 2e-4)
        m = box(k) * g + box(mm - k * mg)
        return np.clip((m - 0.35) / 0.4, 0, 1)

    step, masks = 3, {}
    for i in sorted(set(range(0, len(pics), step)) | {len(pics) - 1}):
        masks[i] = mask(pics[i])
    if float(np.mean([m.mean() for m in masks.values()])) < 0.06:
        return False  # nobody found
    p = subprocess.Popen(["ffmpeg", "-y", "-v", "error", "-f", "rawvideo", "-pix_fmt", "gray", "-s", f"{w}x{h}", "-r", str(fps), "-i", "-",
                          "-vf", f"scale={W}:{H}", "-c:v", "ffv1", "-pix_fmt", "gray", out], stdin=subprocess.PIPE)
    at = sorted(masks)
    for i in range(len(pics)):
        a = max(k for k in at if k <= i)
        b = min(k for k in at if k >= i)
        m = masks[a] if a == b else masks[a] + (masks[b] - masks[a]) * (i - a) / (b - a)
        p.stdin.write((m * 255).astype(np.uint8).tobytes())
    p.stdin.close()
    return p.wait() == 0


def _free_memory() -> None:
    """The model leaves the memory while the browser draws (both together are too much for 16 GB); the next question loads it again."""
    import requests

    from ..config import OLLAMA_BASE_URL, OLLAMA_MODEL

    try:
        requests.post(OLLAMA_BASE_URL.rstrip("/") + "/api/generate", json={"model": OLLAMA_MODEL, "keep_alive": 0}, timeout=30)
        time.sleep(1.5)
    except Exception as e:  # noqa: BLE001
        print(f"[video edit] model not unloaded: {str(e)[:80]}", flush=True)


def draw(job: Dict, work: str, name: str = "edit") -> bool:
    path = os.path.join(work, f"{name}.json")
    with open(path, "w", encoding="utf-8") as f:
        json.dump(job, f, ensure_ascii=False)
    _free_memory()
    p = subprocess.run(["node", "render_edit.mjs", path], cwd=MOTION_DIR, capture_output=True, text=True, encoding="utf-8", errors="replace")
    for line in p.stderr.splitlines():
        if re.match(r"^(captions|scene|behind) \d", line):
            print(f"[video edit] drew {line}", flush=True)
    if p.returncode != 0 or "ok" not in p.stdout:
        print(f"[video edit] drawing failed: {(p.stderr or p.stdout).strip()[-900:]}", flush=True)
        return False
    return True


def available() -> bool:
    return os.path.isdir(os.path.join(MOTION_DIR, "node_modules", "@remotion", "tailwind-v4"))


def _part(clip: str, start: float, duration: float, work: str) -> str:
    out = os.path.join(work, "look.mp4")
    subprocess.run(["ffmpeg", "-y", "-v", "error", "-ss", f"{start:.3f}", "-t", f"{duration:.3f}", "-i", os.path.abspath(clip), "-an",
                    "-vf", "scale=270:480", "-preset", "ultrafast", out], capture_output=True)
    return out


def spell_names(shown: List[Dict], broll: List[Dict]) -> None:
    """The footage of a product or game carries its real name: a word said there that sounds like it gets that spelling (Razor -> Razer)."""
    import difflib

    for b in broll:
        names = {n.lower(): n for n in re.findall(r"[A-Za-z]{5,}", str(b.get("label") or ""))}
        for w in shown:
            word = _bare(w["text"])
            if len(word) < 5 or word in names or not b["t"] - 1.0 <= w["start"] <= b["t"] + b["d"] + 1.0:
                continue
            near = [n for n in names if n[:2] == word[:2] and abs(len(n) - len(word)) <= 1 and difflib.SequenceMatcher(None, n, word).ratio() >= 0.8]
            if near:
                right = names[near[0]].capitalize()
                print(f"[video edit] name: {w['text']} -> {right}", flush=True)
                w["text"] = re.sub(r"[A-Za-z]+", right, w["text"], count=1)


def render(clip: str, start: float, duration: float, words: List[Dict], broll: List[Dict], fps: int, out: str, work: str,
           grade: str, mark: Optional[str], cta: str, face: List[tuple], applied: Dict) -> bool:
    """Edit clip[start : start + duration] into `out`. False when it could not be drawn (the caller falls back)."""
    from . import design
    from . import details as dt
    from . import editor as ed
    from . import kit
    from ..config import captions_on

    if not words or not available():
        return False
    sight = watch(clip if start == 0 else _part(clip, start, duration, work), duration)
    shown = enemies(proofread(tidy(gta(words)), words, sight["text"]))
    if not shown:
        return False
    spell_names(shown, broll)
    busy = [(b["t"] - 0.1, b["t"] + b["d"] + 0.1) for b in broll]
    end = ending(shown, duration, cta, sight["text"])
    p = free_plan(shown, duration, sight["text"], face, end["t"] - 0.1, broll)
    keys, scenes = p["keys"], p["scenes"]
    look = pick_look(p["mood"], sight["colour"])
    broll = p["broll"]
    # finished graphics with the specs of what is named and what is said (details.py); Gemma's own drawings only where there are few of them
    ref = style_text()
    try:  # cards from finished parts that Gemma puts together (kit.py); figures only from the speech or the user's own data
        stop, own = end["t"] - 0.1, kit.data(os.getenv("LONG_FACTS", ""), shown, max(1, round(duration / 12)), 1.4, end["t"] - 0.1)
        broll = [b for b in broll if all(b["t"] + b["d"] <= x["t"] + 0.05 or b["t"] >= x["t"] + x["d"] + 0.3 for x in own)]
        taken = [(b["t"], b["t"] + b["d"]) for b in broll] + [(x["t"] - 0.6, x["t"] + x["d"] + 0.6) for x in own]
        info = sorted(own + kit.moments(shown, max(2, min(8, round(duration / 7))) - len(own), taken, 1.2, stop), key=lambda x: x["t"])
        info = kit.dress(info, shown, p["mood"], sight["text"], os.path.join(work, "assets"), "top", ref)
        for x in info:
            x.update(id="Kit", idea=kit.say(x))
        kit.spots_short(info, lambda t, d: _head(face, t, d))
    except Exception as e:  # noqa: BLE001 - an edit without details is better than none
        print(f"[details] not possible: {str(e)[:200]}", flush=True)
        info = []
    scenes = [s for s in scenes if all(s["t"] >= x["t"] + x["d"] + 0.4 or s["t"] + s["d"] <= x["t"] - 0.4 for x in info)]
    # Gemma's freely drawn scenes took minutes and never got more than 4 of 10 points: only the one that says stop
    scenes = [s for s in scenes if s.get("say")] if info else [s for s in scenes if s["t"] >= 1.0][:2]
    applied["footage_at"] = [(round(b["t"], 2), round(b["t"] + b["d"], 2)) for b in broll]
    busy = [(b["t"] - 0.1, b["t"] + b["d"] + 0.1) for b in broll]

    # 1. the picture without graphics: camera moves, grade, b-roll
    base = os.path.join(work, "base.mp4")
    marks = [x for s in scenes + info for x in (s["t"], s["t"] + s["d"])]
    pace = float(os.getenv("STYLE_PACE", "0") or 0)  # seconds between two cuts of the reference: the camera moves as often
    if pace:
        for w in shown:
            if all(abs(w["start"] - m) >= max(1.8, min(6.0, pace)) for m in marks + [0.0]) and w["start"] < end["t"] - 1.0:
                marks.append(w["start"])
    cuts = zoom_cuts(duration, marks)
    graph = f"[0:v]{grade + ',' if grade else ''}{ed._zoomed(W, H, (zoom_expr(duration, cuts), '0', '0'))},setsar=1,fps={fps}[v0]"
    inputs, last = ["-ss", f"{start:.3f}", "-t", f"{duration:.3f}", "-i", os.path.abspath(clip)], "v0"
    for k, b in enumerate(broll):
        inputs += ["-i", b["file"]]
        graph += (f";[{k + 1}:v]setpts=PTS-STARTPTS+{b['t']:.3f}/TB[b{k}];[{last}][b{k}]overlay=0:0:eof_action=pass"
                  f":enable='between(t,{b['t']:.3f},{b['t'] + b['d']:.3f})'[v{k + 1}]")
        last = f"v{k + 1}"
    r = subprocess.run(["ffmpeg", "-y", "-v", "error"] + inputs + ["-filter_complex", graph, "-map", f"[{last}]", "-an", "-c:v", "libx264",
                       "-preset", "veryfast", "-crf", "12", "-pix_fmt", "yuv420p", base], cwd=work, capture_output=True, text=True, errors="replace")
    if r.returncode:
        print(f"[video edit] base picture failed: {r.stderr.strip()[-400:]}", flush=True)
        return False

    from . import signs as sg

    # Instagram, YouTube ... said by name: their sign stands above the head (or beside it); a scene makes room for it, never the opening
    head = _head(face, 0, duration)
    top = head[1] - 60 if head else 520
    k = min(0.95, (top - 110) / 430)
    places = [(int((W - 700 * k) / 2), int(top - 20 - 500 * k), k)] if k >= 0.5 else []
    icons = sg.for_short(shown, end["t"], places, [], work, blocked=busy + [(x["t"], x["t"] + x["d"]) for x in info] + [(s["t"], s["t"] + s["d"]) for s in scenes if s["t"] < 1.0 or s.get("say")],
                         head=(head[0], head[2], W) if head and not places else ())
    scenes = [s for s in scenes if all(s["t"] >= x["t"] + x["d"] or s["t"] + s["d"] <= x["t"] for x in icons)]

    room = max(3, round(duration / 7))  # graphics stay special: about one in seven seconds, spread over the video
    while len(scenes) > room:
        free = [s for s in scenes if not s.get("say") and s["t"] >= 1.0 and not s.get("card")]
        if not free:
            break
        times = sorted([s["t"] for s in scenes] + [b["t"] for b in broll])
        scenes.remove(min(free, key=lambda s: min([abs(s["t"] - t) for t in times if t != s["t"]] or [99])))

    for s in scenes:
        s["zone"] = _head(face, s["t"], s["d"])
        s["down"] = max(0, min(420, round(design.PANEL * 3 + 50 - (s["zone"][1] - 60 if s["zone"] else 520))))  # hair just under the panel
    mood = p["mood"]
    p["accent"] = info[0]["props"]["accent"] if info else ""
    ref += f"\nThe whole video says: {' '.join(w['text'] for w in shown)[:700]}\nEvery picture, object and icon belongs to this topic."
    scenes, style = design_all(scenes, shown, p, sight, ref, base, work)
    good = [s for s in scenes if s.get("card") and s["points"] >= 6]
    for s in good:
        _remember("video_edit_cards.json", f"{str(s.get('layout') or '')[:200]} (background {s['art']['bg']}, {s['art']['font']})")
        print(f"[video edit] card by Gemma at {s['t']:.1f}s, {s['points']:.1f} points", flush=True)
    scenes = [s for s in scenes if not s.get("card") or s in good]
    info = dt.draw([x for x in info if not any(s.get("card") is x for s in good)], work)
    print(f"[video edit] captions, {'build ' + style['build'] if style.get('build') else 'invented by Gemma'}: {style['strong_font']} [{style['strong']}] + {style['other_font']} [{style['other']}], {style['layout']}", flush=True)

    # 2. the speaker cut out for the scenes behind the head
    for k, s in enumerate(scenes):
        if s["mode"] == "cutout":
            f0 = round(s["t"] * fps)
            s["t"], s["d"] = f0 / fps, round(s["d"] * fps) / fps
            s["mask"] = f"mask_{k}.mkv"
            if not cutout(base, s["t"], s["d"], fps, os.path.join(work, s["mask"])):
                s["mode"] = "over"

    for s in scenes:
        s["keys"] = keys
    for x in info:  # the speaker moves down under a panel of its own height
        x.update(type="detail", mode="split", page=None)
    scenes = sorted(scenes + info, key=lambda s: s["t"])
    end.update(mode="", page=None)
    if captions_on():  # the closing line would lie on the video's own captions
        scenes.append(end)
    pops: List[float] = []
    for _ in range(1):
        hidden = [(s["t"], s["t"] + s["d"]) for s in scenes if s["mode"] in ("full", "over")]
        big = {i for s in scenes if s["page"] for i in range(s["a"], s["b"] + 1)
               if _bare(shown[i]["text"]) not in SMALL and _bare(shown[i]["text"]) in {_bare(x) for t in design.texts(s["page"]) for x in t.split()}}
        caps = blocks(shown, keys, hidden, big, *((style["words"], style["letters"]) if style["layout"] in ("own", "house") else design.LAYOUTS[style["layout"]][1:]))
        if not captions_on():
            caps = []
            print("[video edit] no captions: the video has its own", flush=True)
        if style["layout"] == "house":
            kit.house_words(caps, NAMES)
        for c in caps:
            c.update(caption_look(c, style))
            for s in scenes:
                if s["mode"] == "split" and min(c["t"] + c["d"], s["t"] + s["d"]) - max(c["t"], s["t"]) > 0.15:
                    c["dy"] = s["cap"] - CAPTION_Y if s.get("cap") else min(130, s["down"])  # with the speaker; above a low card
            if c["t"] + c["d"] > end["t"]:
                c["dy"] = -80  # the closing line stands below
        _gen(scenes, caps)
        props = {"fps": fps, "duration": duration, "width": W, "height": H, "look": look, "captionY": CAPTION_Y, "blocks": caps,
                 "shade": [{"t": round(a, 3), "d": round(b - a, 3)} for a, b in busy],
                 "scenes": [{"type": "free", "mode": s["mode"], "t": round(s["t"], 3), "d": round(s["d"], 3), "words": [], "page": s["page"], "h": design.PANEL if s["mode"] == "split" else None} if s["page"] else {"type": "cta", "t": round(s["t"], 3), "d": round(s["d"], 3), "words": [{"text": s["text"], "t": 0}],
                                                              "kind": s["kind"], "handle": cta} for s in scenes if s["type"] != "detail"]}
        total = int(round(duration * fps))
        raised = max([0] + [-c.get("dy", 0) for c in caps])
        cap_y = CAPTION_Y - 230 - raised
        cap_h = min(H - cap_y, 460 + 300 + raised)
        parts = [{"file": os.path.join(work, "caps.mov"), "layer": "captions", "y": cap_y, "h": cap_h, "from": 0, "to": total - 1}] if caps else []
        for s in scenes:
            if s["type"] == "detail":  # drawn already
                s["back"], s["part"] = None, {"file": s["file"], "y": s.get("oy", 0), "from": round(s["t"] * fps)}
                continue
            a, b = round(s["t"] * fps), min(total - 1, int((s["t"] + s["d"]) * fps) + 1)
            y, h = (1400, 440) if s["type"] == "cta" else (0, design.PANEL * 3 + 60) if s["mode"] == "split" else (0, H)
            name = os.path.join(work, f"part_{s.get('a', 'end')}")
            s["back"] = {"file": name + "_back.mp4", "layer": "behind", "y": 0, "h": H, "from": a, "to": b, "opaque": True} if s["mode"] == "cutout" else None
            s["part"] = None if s["back"] else {"file": name + "_front.mov", "layer": "scene", "y": y, "h": h, "from": a, "to": b}
            parts += [x for x in (s["back"], s["part"]) if x]
        if parts and not draw({"props": props, "parts": parts, "assets": os.path.join(work, "assets")}, work):
            return False

        # 3. together: speaker soft and dark under the focus lines, cut-outs, captions, scenes, sound
        inputs, idx = ["-i", "base.mp4", "-ss", f"{start:.3f}", "-t", f"{duration:.3f}", "-i", os.path.abspath(clip)], 2
        soft = [s for s in scenes if s["mode"] == "over"]
        behind = [s for s in scenes if s["mode"] == "cutout"]
        split = 1 + (1 if soft else 0) + len(behind)
        g = f"[0:v]split={split}[c0]" + ("[sf]" if soft else "") + "".join(f"[p{k}]" for k in range(len(behind)))
        last = "c0"
        if soft:
            ramp = "+".join(f"clip(min((T-{s['t']:.3f})/0.18,({s['t'] + s['d']:.3f}-T)/0.2),0,1)" for s in soft)
            small = f"scale={W // 4}:{H // 4},gblur=sigma=6,eq=brightness=-0.24:saturation=0.7:contrast=0.85"
            g += (f";[sf]{small},split[s1][s2];[s2]format=gray,geq=lum='255*min(1,{ramp})'[sa]"
                  f";[s1][sa]alphamerge,scale={W}:{H}[soft];[{last}][soft]overlay=0:0:format=auto[c1]")
            last = "c1"
        low = [s for s in scenes if s["mode"] == "split"]
        if low:  # the speaker moves down to make room for the panel
            move = "+".join(f"{s['down']}*between(t,{s['t']:.3f},{s['t'] + s['d']:.3f})*min(1-pow(1-clip((t-{s['t']:.3f})/0.35,0,1),3),1-pow(1-clip(({s['t'] + s['d']:.3f}-t)/0.35,0,1),3))"
                            for s in low)
            g += f";[{last}]split[d0][d1];[d0][d1]overlay=x=0:y='{move}':eval=frame:format=auto[dn]"
            last = "dn"
        for k, s in enumerate(behind):
            inputs += ["-i", os.path.basename(s["back"]["file"]), "-i", s["mask"]]
            a, b = s["t"], s["t"] + s["d"]
            g += (f";[{idx}:v]setpts=PTS-STARTPTS+{a:.4f}/TB[bg{k}];[p{k}]trim={a:.4f}:{b:.4f},setpts=PTS-STARTPTS[pp{k}]"
                  f";[pp{k}][{idx + 1}:v]alphamerge,setpts=PTS-STARTPTS+{a:.4f}/TB[cut{k}]"
                  f";[{last}][bg{k}]overlay=0:0:eof_action=pass:enable='between(t,{a:.4f},{b - 0.001:.4f})'[x{k}]"
                  f";[x{k}][cut{k}]overlay=0:0:format=auto:eof_action=pass:enable='between(t,{a:.4f},{b - 0.001:.4f})'[y{k}]")
            last, idx = f"y{k}", idx + 2
        if caps:
            inputs += ["-i", "caps.mov"]
            g += f";[{last}][{idx}:v]overlay=0:{cap_y}:format=auto:eof_action=pass[cap]"
            last, idx = "cap", idx + 1
        if mark:
            inputs += ["-loop", "1", "-framerate", str(fps), "-i", mark]
            g += f";[{idx}:v]format=rgba[wm];[{last}][wm]overlay=x=W-w-14:y=330:shortest=1[mk]"
            last, idx = "mk", idx + 1
        for k, s in enumerate(scenes):
            if not s["part"]:
                continue
            inputs += ["-i", os.path.basename(s["part"]["file"])]
            g += (f";[{idx}:v]setpts=PTS-STARTPTS+{s['part']['from'] / fps:.4f}/TB[g{k}]"
                  f";[{last}][g{k}]overlay=0:{s['part']['y']}:format=auto:eof_action=pass[z{k}]")
            last, idx = f"z{k}", idx + 1

        for x in icons:
            inputs += ["-i", x["file"]]
        more, last = sg.overlay(icons, idx, last)
        g, idx = g + more, idx + len(icons)

        whoosh, pops = sound_times(scenes, cuts, duration, busy)
        pops = sorted(pops + [x["t"] for x in icons if all(abs(x["t"] - p) > 0.6 for p in pops + whoosh)])
        track, used = ed.build_sfx_track(duration, whoosh, [], pops, outro=False)
        ed.write_wav(os.path.join(work, "sfx.wav"), track * 0.6)
        inputs += ["-i", "sfx.wav"]
        g += f";[{last}]format=yuv420p[v];" + ed.audio_filter("[1:a]", None, f"[{idx}:a]", 0.0)
        r = subprocess.run(["ffmpeg", "-y", "-v", "error"] + inputs + ["-filter_complex", g, "-map", "[v]", "-map", "[aout]", "-t", f"{duration:.3f}",
                           "-r", str(fps)] + video_encode_args(VIDEO_CRF, VIDEO_PRESET) + ["-profile:v", "high", "-c:a", "aac", "-b:a", AUDIO_BITRATE,
                           "-ar", "48000", "-movflags", "+faststart", os.path.abspath(out)], cwd=work, capture_output=True, text=True, errors="replace")
        if r.returncode:
            print(f"[video edit] putting it together failed: {r.stderr.strip()[-900:]}", flush=True)
            return False
        break
    remember_look(look["id"])
    if style["layout"] == "own":
        _remember("video_edit_captions_own.json", style["html"][:330])
    if style.get("build"):
        _remember("kit_captions.json", style["build"])
    _remember("video_edit_captions.json", f"{style['strong_font']}: {style['strong']}, {style['layout']}")
    _remember("video_edit_endings.json", end["kind"])
    _remember("video_edit_fonts.json", " + ".join(sorted({s["art"]["font"] for s in scenes if s.get("art")})))
    applied.update(layout="video edit", look=look["id"], mood=p["mood"], sfx=f"{len(whoosh)} soft whoosh, {len(pops)} soft pops", music=None, captions=bool(caps), signs=[f"{x['key']}@{x['t']:.1f}s" for x in icons],
                   caption_words=len(shown), scenes=[f"{s['mode'] or s['type']}@{s['t']:.1f}s+{s['d']:.1f} {s.get('idea') or s.get('text')}"[:140] for s in scenes])
    for line in applied["scenes"]:
        print(f"[video edit] {line}", flush=True)
    print(f"[video edit] look {look['id']} ({look['big']['family']} + {look['small']['family']}), mood {p['mood'] or '?'}, {len(whoosh)} soft whoosh {whoosh}, {len(pops)} soft pops {pops}", flush=True)
    return True
