"""Motion-graphics layer (Pillow or Remotion): keyword pop-ups, emoji bursts, ?/! bursts, cut streaks, shockwave,
end card (the ?/! bursts are drawn by the Pillow engine only).

Gemma reads the clip's words and picks where keywords/emojis land; Remotion (shorts_clipper/motion)
renders them as a transparent ProRes 4444 layer that editor.render_short lays over the video.
Needs Node.js and `npm install` in shorts_clipper/motion; without them the short renders without it.
"""
import json
import os
import random
import re
import subprocess
from typing import Dict, List, Optional, Tuple

import sys

from ..config import END_CARD_TEXT, LOCAL_OUTPUT_DIR, MOTION_DIR, MOTION_ENGINE

MOTION_PROMPT = """You add motion graphics to a short gaming clip (Hindi/Hinglish streamer).
Below are the spoken lines with their start time in seconds (clip length {duration:.1f}s).

Make it lively: aim for one graphic every 3-5 seconds of speech. Pick reactions, shocks, jokes,
fails, wins, questions, confusion and strong words.
- "keywords": 2-5 big pop-up texts. Each is 1-3 words in CAPS Hinglish (Roman script), punchy,
  taken from or summing up what is said right then, e.g. "BHAAG!", "YE KYA THA?!", "GAYA KAAM SE".
  Optional "color": "#FF3B3B" for danger/shock, "#3BFF6E" for wins, otherwise leave it out.
- "emojis": 1-4 emoji bursts, ONLY where the streamer clearly shows that emotion in the words right then.
  Match the emoji to the exact feeling: real laugh / joke 😂 or 🤣, died / failed / "gaya" 💀, shock / scare 😱,
  win / great play 🔥 or 💯, anger / frustration 😡 or 😤, thinking / "kya karu" 🤔, love / cute 😍,
  sad / lost 😭, flex / cool 😎, mind blown 🤯, "dekho" / noticing 👀, awkward / nervous 😅, embarrassed 😳,
  eye roll / annoyed 🙄, facepalm / stupid mistake 🤦, cold / scary calm 🥶, clown / dumb move 🤡,
  smug / teasing 😏, ok / nice 👍.
  One emoji each, never the same emoji twice. "why" = the exact words from the line that show it
  (copy them). No emotion in the words = no emoji there. Do not default to 😂 or 💀: only a real laugh or
  a real fail gets those.
  Recently used in the last shorts (pick OTHER ones unless they are the only exact fit): {recent}
- "marks": 0-3 question/exclamation bursts. "?" when the streamer asks something, is confused or
  lost ("ye kya hai?", "kahan jaun?", "kya hua?"); "!" on a sudden surprise or jump scare.
Keyword text is letters only: no emoji inside it (emojis go in "emojis").
Never use slurs or abusive words. Keep items at least 2 seconds apart.
Use the time of the line where it happens.

Lines:
{lines}

Return JSON: {{"keywords": [{{"t": seconds, "text": "...", "color": "#RRGGBB"}}], "emojis": [{{"t": seconds, "emoji": "😂", "why": "exact words"}}], "marks": [{{"t": seconds, "mark": "?"}}]}}"""

HISTORY = os.path.join(LOCAL_OUTPUT_DIR, "motion_history.json")
ALLOWED_EMOJI = set("😂🤣💀😱🔥😡🤔😍😭😎🤯👀💯😤🥶🤡⏳😅😳🙄🤦👍😏")
MAX_KEYWORDS, MAX_EMOJIS, MAX_MARKS = 5, 5, 3
EMOJI_CHARS = re.compile("[🀀-🫿☀-➿⬀-⯿][️‍]*")


def _lines(words: List[Dict]) -> str:
    lines, cur, cur_t = [], [], None
    for w in words:
        if cur_t is None:
            cur_t = w["start"]
        cur.append(w["word"])
        if len(cur) >= 8 or w["word"].rstrip().endswith(("?", "!", ".")):
            lines.append(f"{cur_t:.1f}: {' '.join(cur)}")
            cur, cur_t = [], None
    if cur:
        lines.append(f"{cur_t:.1f}: {' '.join(cur)}")
    return "\n".join(lines)


_DEVA = dict(zip("कखगघङचछजझञटठडढणतथदधनपफबभमयरलवशषसहळ",
                 "kkggncccjnttddnttddnppbbmyrlvsssh" + "l"))
_DEVA.update({"ं": "n", "ँ": "n", "ड़": "r", "ढ़": "r", "क़": "k", "ख़": "k", "ग़": "g", "ज़": "j", "फ़": "f"})
_ROMAN = (("ch", "c"), ("sh", "s"), ("kh", "k"), ("gh", "g"), ("th", "t"), ("dh", "d"), ("ph", "f"),
          ("bh", "b"), ("jh", "j"), ("w", "v"), ("z", "j"), ("q", "k"), ("x", "ks"))


def _skeleton(word: str) -> str:
    """Consonant outline of a word, the same for Roman and Devanagari spellings ("saari" = "सारी" = "sr"),
    so Gemma's Romanised "why" can be checked against a Devanagari transcript."""
    w = word.lower()
    if any("\u0900" <= c <= "\u097f" for c in w):
        w = w.replace("\u093c", "")  # nukta
        out = "".join(_DEVA.get(c, "") for c in w)
    else:
        for a, b in _ROMAN:
            w = w.replace(a, b)
        w = re.sub(r"(?<=[bcdfgjklmnpqrstvx])h", "", w)  # "chhupo", "bhaag": aspiration is not a letter there
        out = "".join(c for c in w if c.isalpha() and c not in "aeiou")
    return re.sub(r"(.)\1+", r"\1", out.replace("f", "p"))


def _tokens(text: str) -> List[str]:
    # \w alone splits Devanagari words at the vowel signs (ा ी …): keep the whole block together
    return [k for k in (_skeleton(w) for w in re.findall(r"[\w\u0900-\u097f]+", str(text))) if len(k) >= 2]


def _same(a: str, b: str) -> bool:
    from difflib import SequenceMatcher

    return a == b or (min(len(a), len(b)) >= 3 and SequenceMatcher(None, a, b).ratio() >= 0.75)


def grounded(words: List[Dict], t, why, window: float = 3.0) -> Optional[float]:
    """Time of the spoken words `why` near `t` (Gemma's reason for an emoji / sticker), or None when
    those words are not said around then: the emoji must match what is being said at that moment.
    Roman and Devanagari spellings match each other. The time snaps to the nearest matching word."""
    try:
        t = float(t)
    except (TypeError, ValueError):
        return None
    want = _tokens(why)
    if not want:
        return None
    near = [w for w in words if abs(float(w["start"]) - t) <= window]
    said = [(w, k) for w in near for k in _tokens(w["word"])]
    hits = [x for x in want if any(_same(x, k) for _, k in said)]
    if len(hits) < max(1, (len(want) + 1) // 2):
        return None
    match = [w for w, k in said if any(_same(x, k) for x in hits)]
    return round(float(min(match, key=lambda w: abs(float(w["start"]) - t))["start"]), 2)


def history() -> List[str]:
    """Emoji used by the last few shorts (bursts and stickers), newest last."""
    try:
        with open(HISTORY, encoding="utf-8") as f:
            return [e for h in json.load(f)[-4:] for e in h]
    except (OSError, ValueError, TypeError):
        return []


def remember(emojis: List[str]) -> None:
    try:
        with open(HISTORY, encoding="utf-8") as f:
            old = json.load(f)
    except (OSError, ValueError):
        old = []
    try:
        os.makedirs(os.path.dirname(HISTORY), exist_ok=True)
        with open(HISTORY, "w", encoding="utf-8") as f:
            json.dump((old + [emojis])[-4:], f, ensure_ascii=False)
    except OSError:
        pass


def _spaced(items: List[Dict], taken: List[float], gap: float) -> List[Dict]:
    out = []
    for it in sorted(items, key=lambda x: x["t"]):
        if all(abs(it["t"] - t) >= gap for t in taken):
            out.append(it)
            taken.append(it["t"])
    return out


def pick_motion_moments(words: List[Dict], duration: float, not_before: float = 0.0,
                        meme_sfx: Optional[Dict[str, List[float]]] = None) -> Dict[str, List[Dict]]:
    """Ask Gemma for keyword pop-ups and emoji bursts. Empty lists when it fails or nothing fits.

    `meme_sfx` (pick_sfx_moments' funny/wait times) also get an emoji: 😂 with the quack, ⏳ with the wait."""
    empty: Dict[str, List[Dict]] = {"keywords": [], "emojis": [], "marks": []}
    if not words:
        return empty
    try:
        from .llm import call_local_llm

        recent = " ".join(dict.fromkeys(history())) or "nothing yet"
        data = json.loads(call_local_llm(MOTION_PROMPT.format(duration=duration, lines=_lines(words), recent=recent)))
    except Exception as e:
        print(f"[motion] Gemma pick failed: {e}", flush=True)
        return empty
    if not isinstance(data, dict):
        return empty

    def times_ok(t, earliest: float = not_before) -> Optional[float]:
        """Inside the clip, clear of the end card; keywords also wait for the title to go."""
        try:
            t = float(t)
        except (TypeError, ValueError):
            return None
        return round(t, 2) if earliest <= t <= duration - 2.6 else None

    keywords, emojis_from_text = [], []
    for k in data.get("keywords") or []:
        if not isinstance(k, dict):
            continue
        raw = str(k.get("text") or "")
        text = " ".join(EMOJI_CHARS.sub(" ", raw).split()).upper()  # the keyword font has no emoji glyphs
        t = times_ok(k.get("t"))
        if t is None or not text or len(text) > 22:
            continue
        for emo in EMOJI_CHARS.findall(raw):  # an emoji Gemma tucked into the text becomes a burst
            emo = emo.replace("️", "")
            if emo in ALLOWED_EMOJI:
                emojis_from_text.append({"t": t, "emoji": emo})
                break
        item = {"t": t, "text": text}
        color = str(k.get("color") or "")
        if len(color) == 7 and color.startswith("#"):
            item["color"] = color
        keywords.append(item)
    emojis = []
    for e in data.get("emojis") or []:
        if not isinstance(e, dict):
            continue
        emo = str(e.get("emoji") or "").strip().replace("️", "")
        at = grounded(words, e.get("t"), e.get("why"))
        t = times_ok(at, 0.5) if at is not None else None
        if t is not None and emo in ALLOWED_EMOJI:
            emojis.append({"t": t, "emoji": emo})
        else:
            print(f"[motion] dropped {emo or '?'}@{e.get('t')}: "
                  f"{'not in the allowed set' if emo not in ALLOWED_EMOJI else 'words do not match the moment'}"
                  f" (why: {str(e.get('why') or '')[:40]!r})", flush=True)

    marks = []
    for m in data.get("marks") or []:
        if not isinstance(m, dict):
            continue
        t, mk = times_ok(m.get("t"), 0.5), str(m.get("mark") or "").strip()[:1]
        if t is not None and mk in ("?", "!"):
            marks.append({"t": t, "mark": mk})
    if not any(m["mark"] == "?" for m in marks):  # a spoken question Gemma missed
        for w in words:
            t = times_ok(w.get("end", w["start"]), 0.5)
            if t is not None and str(w["word"]).rstrip().endswith("?"):
                marks.append({"t": t, "mark": "?"})
                break

    sfx_emojis = [{"t": round(float(t), 2), "emoji": emo}
                  for key, emo in (("funny", "😂"), ("wait", "⏳"))
                  for t in (meme_sfx or {}).get(key, []) if 0.5 <= float(t) <= duration - 2.6]
    taken: List[float] = []
    keywords = _spaced(keywords, taken, 2.5)[:MAX_KEYWORDS]
    emojis = _spaced(sfx_emojis, taken, 1.6) + _spaced(emojis, taken, 1.6)  # sound-synced ones first
    marks = sorted(_spaced(marks, taken, 1.6)[:MAX_MARKS], key=lambda m: m["t"])
    # an emoji that came inside a keyword lands with that keyword (top vs caption line: no clash)
    em_taken = [e["t"] for e in emojis]
    kw_times = {k["t"] for k in keywords}
    emojis = emojis + _spaced([e for e in emojis_from_text if e["t"] in kw_times], em_taken, 1.6)
    once: List[Dict] = []  # each emoji at most once per short: the same burst again reads as a loop
    for e in emojis:
        if all(o["emoji"] != e["emoji"] for o in once):
            once.append(e)
    emojis = once[:MAX_EMOJIS]
    emojis.sort(key=lambda e: e["t"])
    return {"keywords": keywords, "emojis": emojis, "marks": marks}


# --------------------------------------------------------------------------- style variety
# Every effect has several styles (motion/src/styles.json, drawn by both engines). Each short gets a theme
# (different from the last few shorts) that prefers some styles and palettes; within the short, items follow
# their meaning (glitch for confusion, slam for shock, ...) and no two in a row of the same kind look alike.
with open(os.path.join(MOTION_DIR, "src", "styles.json"), encoding="utf-8") as _f:
    STYLES = json.load(_f)
THEME_HISTORY = os.path.join(LOCAL_OUTPUT_DIR, "motion_themes.json")
THEME_MEMORY = 3  # a theme comes back only after this many other shorts
THEMES: Dict[str, Dict[str, List[str]]] = {
    "street": {"keyword": ["slam", "stamp", "slide", "spring"], "palette": ["yellow", "white", "orange"],
               "emoji": ["slap", "punch", "fountain"], "cut": ["whip", "flash", "sweep"],
               "shock": ["burst", "rings"], "end": ["tag"]},
    "neon": {"keyword": ["glitch", "slide", "flip", "type"], "palette": ["cyan", "pink", "violet"],
             "emoji": ["orbit", "punch", "rain"], "cut": ["rgb", "zoom", "flash"],
             "shock": ["ripple", "burst"], "end": ["neon"]},
    "comic": {"keyword": ["stamp", "spring", "flip", "slam"], "palette": ["yellow", "pink", "lime"],
              "emoji": ["fountain", "punch", "slap"], "cut": ["zoom", "sweep", "flash"],
              "shock": ["burst", "rings"], "end": ["pill"]},
    "arcade": {"keyword": ["type", "glitch", "slam", "slide"], "palette": ["lime", "cyan", "yellow"],
               "emoji": ["rain", "orbit", "fountain"], "cut": ["rgb", "whip", "sweep"],
               "shock": ["ripple", "rings"], "end": ["neon"]},
    "hype": {"keyword": ["slam", "flip", "slide", "spring", "stamp"], "palette": ["orange", "white", "yellow"],
             "emoji": ["punch", "fountain", "slap", "rain"], "cut": ["flash", "zoom", "whip"],
             "shock": ["rings", "burst"], "end": ["pill"]},
    "clean": {"keyword": ["type", "slide", "flip", "spring"], "palette": ["white", "violet", "cyan"],
              "emoji": ["orbit", "rain", "fountain"], "cut": ["sweep", "flash", "zoom"],
              "shock": ["ripple", "rings"], "end": ["tag"]},
}
# keyword meaning -> styles that fit it (first fitting one that isn't the previous item's style wins)
_KW_CONFUSED = re.compile(r"\?|\b(KYA|KAISE|KAHAN|KIDHAR|KYU|KYON|KAUN|HUH|WHAT|SAMAJH|PATA NAHI)\b")
_KW_SHOCK = re.compile(r"\b(BHAAG\w*|MAR\w*|KILL\w*|DEAD|GAYA|GAYE|GAYI|KHATAM|BOOM|HEADSHOT|OMG|BAAP|DAR+|BACHAO|"
                       r"NAHI+|NOO+|RUKO|RUK|BHAI|ABE|OYE|PAGAL|KHATARNAK|SHOCK\w*)\b")
_KW_WIN = re.compile(r"\b(JEET\w*|WIN\w*|GG|CLUTCH|OP|BADHIYA|MAST|LEGEND|PRO|EZ|EASY|BOSS|KING|NICE|SHANDAAR|"
                     r"ZABARDAST|BEST|DONE|HO GAYA)\b")
_EMOJI_STYLE = {
    **{e: ["fountain", "rain", "orbit"] for e in "😂🤣"},
    **{e: ["rain", "fountain", "slap"] for e in "💀😭🥶"},
    **{e: ["punch", "slap", "orbit"] for e in "😱🤯😳"},
    **{e: ["slap", "punch", "rain"] for e in "😡😤🤦🙄🤡"},
    **{e: ["orbit", "punch", "fountain"] for e in "🔥💯😎👍😏"},
    **{e: ["orbit", "rain", "fountain"] for e in "🤔👀⏳😅😍"},
}


def _hue(color: str) -> str:
    """'red' / 'green' / '' for a keyword colour (Gemma's danger / win colours)."""
    try:
        r, g, b = (int(color[i:i + 2], 16) for i in (1, 3, 5))
    except (TypeError, ValueError):
        return ""
    return "red" if r > 180 and g < 120 else "green" if g > 180 and r < 140 else ""


def keyword_mood(k: Dict) -> List[str]:
    """Styles that fit what the keyword says, best first ([] = no strong mood, theme decides)."""
    text, hue = str(k.get("text", "")).upper(), _hue(str(k.get("color") or ""))
    if _KW_CONFUSED.search(text):
        return ["glitch", "flip", "type"]
    if hue == "red" or _KW_SHOCK.search(text):
        return ["slam", "stamp", "spring"]
    if hue == "green" or _KW_WIN.search(text):
        return ["stamp", "slide", "spring", "flip"]
    if "!" not in text and len(text.split()) >= 3:  # a calm, longer line reads best typed out
        return ["type", "slide", "flip"]
    return []


def pick_theme(rng: Optional[random.Random] = None) -> str:
    """A theme the last few shorts didn't use."""
    rng = rng or random.Random()
    try:
        with open(THEME_HISTORY, encoding="utf-8") as f:
            recent = [t for t in json.load(f) if isinstance(t, str)][-THEME_MEMORY:]
    except (OSError, ValueError, TypeError):
        recent = []
    fresh = [t for t in THEMES if t not in recent] or list(THEMES)
    return rng.choice(fresh)


def remember_theme(theme: str) -> None:
    try:
        with open(THEME_HISTORY, encoding="utf-8") as f:
            old = [t for t in json.load(f) if isinstance(t, str)]
    except (OSError, ValueError, TypeError):
        old = []
    try:
        os.makedirs(os.path.dirname(THEME_HISTORY), exist_ok=True)
        with open(THEME_HISTORY, "w", encoding="utf-8") as f:
            json.dump((old + [theme])[-8:], f)
    except OSError:
        pass


def _chooser(pool: List[str], rng: random.Random):
    """Returns next(wanted) -> a style. `wanted` = the styles that fit the item's meaning, best first: often the
    best one, otherwise one of them the theme likes (least used first). No fit: the least used style of the theme.
    Never the same style twice in a row when there is a choice."""
    used: Dict[str, int] = {}
    last = [""]

    def nxt(wanted: Optional[List[str]] = None) -> str:
        fits = [w for w in (wanted or []) if w != last[0]]
        pick = ""
        if fits:
            if rng.random() < 0.45:
                pick = fits[0]
            else:
                liked = [w for w in fits if w in pool] or fits
                low = min(used.get(w, 0) for w in liked)
                pick = rng.choice([w for w in liked if used.get(w, 0) == low])
        if not pick:
            options = [p for p in pool if p != last[0]] or pool
            low = min(used.get(p, 0) for p in options)
            options = [p for p in options if used.get(p, 0) == low]
            pick = options[0] if rng.random() < 0.6 else rng.choice(options)
        used[pick] = used.get(pick, 0) + 1
        last[0] = pick
        return pick

    return nxt


def style_items(theme: str, keywords: List[Dict], emojis: List[Dict], cuts: List[float], hits: List[float]) -> Dict:
    """Variant (and palette) for every item of one short. Same inputs -> same styles (build_props runs twice)."""
    th = THEMES.get(theme) or THEMES["comic"]
    seed = f"{theme}|" + "|".join(str(k.get("text")) for k in keywords)  # keywords first: same with or without emojis
    rng = random.Random(seed)
    kw_next = _chooser(th["keyword"], rng)
    pal_next = _chooser(th["palette"], rng)
    out_k = []
    for k in keywords:
        out_k.append(dict(k, variant=kw_next(keyword_mood(k)), palette=pal_next()))
    em_next = _chooser(th["emoji"], rng)
    out_e = []
    for e in emojis:
        out_e.append(dict(e, variant=em_next(_EMOJI_STYLE.get(e.get("emoji", "")))))
    cut_next = _chooser(th["cut"], rng)
    shock_next = _chooser(th["shock"], rng)
    return {"keywords": out_k, "emojis": out_e, "cutVariants": [cut_next() for _ in cuts],
            "hitVariants": [shock_next() for _ in hits], "endVariant": rng.choice(th["end"])}


def available(engine: str = "") -> bool:
    if (engine or MOTION_ENGINE) == "remotion":
        return os.path.isdir(os.path.join(MOTION_DIR, "node_modules", "@remotion", "renderer"))
    return True


def render_overlay(props: Dict, out_prefix: str, engine: str = "") -> List[Dict]:
    """Render the transparent overlay, only where effects are visible.

    Returns [{"file": path.mov, "start": seconds}, ...] (ProRes 4444 with alpha); [] if it can't."""
    engine = engine or MOTION_ENGINE
    if not available(engine):
        print("[motion] Remotion not installed (run `npm install` in shorts_clipper/motion); skipping", flush=True)
        return []
    props_path = out_prefix + ".props.json"
    with open(props_path, "w", encoding="utf-8") as f:
        json.dump(props, f, ensure_ascii=False)
    if engine == "remotion":
        cmd, cwd = ["node", "render.mjs"], MOTION_DIR
    else:  # separate process: the frame pool must not fork the whole pipeline
        cmd, cwd = [sys.executable, "-m", "shorts_generator.local.motion_pil"], os.path.dirname(MOTION_DIR)
    proc = subprocess.run(cmd + [os.path.abspath(props_path), os.path.abspath(out_prefix)],
                          cwd=cwd, capture_output=True, text=True, encoding="utf-8", errors="replace")
    lines = [l for l in proc.stdout.strip().splitlines() if l.startswith("[")]
    if proc.returncode != 0 or not lines:
        print(f"[motion] {engine} render failed: {(proc.stderr or proc.stdout).strip()[-600:]}", flush=True)
        return []
    segs = json.loads(lines[-1])
    return [s for s in segs if os.path.isfile(s["file"])]


def build_props(fps: int, duration: float, game: Tuple[int, int], caption_y: int, moments: Dict[str, List[Dict]],
                cuts: List[float], hits: List[float], size: Tuple[int, int], theme: str = "") -> Dict:
    """Overlay props. `theme` (pick_theme) sets the style of every item; "" = a fresh theme (not remembered)."""
    theme = theme or pick_theme()
    cuts = [round(c, 3) for c in cuts]
    hits = [round(h, 3) for h in hits]
    if theme == "classic":  # not Pro edit: the original look (no variant = the first, old style everywhere)
        styled = {"keywords": moments["keywords"], "emojis": moments["emojis"], "cutVariants": [],
                  "hitVariants": [], "endVariant": ""}
    else:
        styled = style_items(theme, moments["keywords"], moments["emojis"], cuts, hits)
    return {
        "fps": fps,
        "duration": round(duration, 3),
        "width": size[0],
        "height": size[1],
        "gameTop": game[0],
        "gameHeight": game[1],
        "captionY": caption_y,
        # Keywords sit high in the gameplay band; a full-frame layout (already vertical source,
        # facecam inside it) puts them mid-screen instead so they don't cover the face.
        "keywordY": int(game[0] + game[1] * 0.16) if game[1] < size[1] * 0.9 else int(size[1] * 0.40),
        "keywords": styled["keywords"],
        "emojis": styled["emojis"],
        "marks": moments.get("marks", []),
        "cuts": cuts,
        "hits": hits,
        "cutVariants": styled["cutVariants"],
        "hitVariants": styled["hitVariants"],
        "endVariant": styled["endVariant"],
        "theme": theme,
        "endCard": END_CARD_TEXT if duration >= 8 else "",
    }
