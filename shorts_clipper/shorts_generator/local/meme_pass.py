"""Meme cutaways (MEME_CUTAWAYS=on, gaming shorts with the fun / full look).

Gemma reads the lines and picks 0-2 moments that call for a classic reaction meme (emotional damage, bruh,
facepalm, mind blown, surprised Pikachu, Hera Pheri, ...), each with the exact spoken words that justify it.
A pick whose words are not said right then (motion.grounded, Roman Hinglish vs Devanagari) is dropped.
The clip comes from the local library assets/memes (built by tools/fetch_memes.py: GIPHY MP4s, ~2 s,
720 px), chosen by tag and never one the last shorts used.

It is shown as a 1-2 s picture-in-picture over the gameplay band: slides in with a white frame, fades out,
while the streamer keeps talking (the meme has no sound; a pop marks it). The timeline does not move, so
captions and effects stay in sync. Its place on screen comes from fun_pass._occupied / _spot: never over
the captions, keyword pop-ups, emoji bursts, ?/! marks, stickers or the face effects.
"""
import json
import os
import random
from typing import Dict, List, Optional

from ..config import LOCAL_OUTPUT_DIR, MOTION_DIR

MEMES = os.path.abspath(os.path.join(MOTION_DIR, "..", "assets", "memes"))
MANIFEST = os.path.join(MEMES, "manifest.json")
HISTORY = os.path.join(LOCAL_OUTPUT_DIR, "meme_history.json")
KEEP_SHORTS = 6  # a meme does not come back for this many shorts
MAX_MEMES, GAP = 2, 6.0  # per short, seconds apart
SHOW = 1.8  # seconds on screen (shorter when the clip is)
LONG_SIDE = 560  # px on the 1080-wide short
BORDER = 8

TAGS = {
    "fail": "a fail, a death, a missed shot, a dumb mistake ('gaya', 'mar gaya', 'khatam')",
    "roast": "someone gets roasted / insulted, emotional damage",
    "bruh": "something stupid or disappointing, 'bruh', 'kya kar raha hai'",
    "facepalm": "a stupid mistake, own goal, 'ye kya kiya'",
    "shock": "real shock or surprise, 'kya!', 'what!', 'abe', jump scare",
    "mindblown": "unbelievable play or fact, 'kaise', 'pagal hai kya'",
    "confused": "confusion, 'ye kya tha', 'samajh nahi aaya', lost, which way",
    "laugh": "a real laugh or joke, 'haha', 'lol'",
    "sad": "sad, lost, 'ro dunga', 'dukh', bad luck",
    "cool": "a flex, a clutch, calm win, 'easy', 'deal with it'",
    "win": "a win, a kill, victory, 'jeet gaye', 'let's go'",
    "celebrate": "celebration, hype, dancing, 'chalo party'",
    "no": "refusing, 'nahi', 'no no no', 'bilkul nahi'",
    "evil": "an evil plan, a trap, a sneaky move, villain laugh",
    "clap": "sarcastic praise of a bad move, 'wah kya baat hai' (sarcastic), slow clap",
    "awkward": "awkward silence, embarrassment, cringe",
    "sus": "suspicious, side eye, 'kuch toh gadbad hai'",
    "scared": "fear, horror, 'darr lag raha', run",
    "angry": "anger, rage, 'gussa', shouting at the game",
}

PROMPT = """You are the editor of a vertical short from a gaming stream (Hindi/Hinglish streamer).
Below are the spoken lines with their start time in seconds (clip length {duration:.1f}s).

Pick 0-2 moments for a 2-second reaction-meme cutaway (like "emotional damage", "bruh", surprised Pikachu,
Hera Pheri Babu Bhaiya), ONLY where the streamer's words right then are a clear meme moment: a fail, a shock,
a joke, a roast, a win, real confusion. A normal line gets no meme; when in doubt, pick nothing.
"tag" is the kind of meme, one of:
{tags}
"why" = the exact words from the line that make it a meme moment (copy them as written).
Nothing before {not_before:.1f}s or after {last:.1f}s; two memes at least {gap:.0f} s apart.
Recently used tags (pick OTHER ones unless only these fit): {recent}

Lines:
{lines}

Return JSON: {{"memes": [{{"t": seconds, "tag": "fail", "why": "exact words"}}]}}"""


def library() -> List[Dict]:
    """The memes whose clip is on disk (tools/fetch_memes.py builds them)."""
    try:
        with open(MANIFEST, encoding="utf-8") as f:
            items = json.load(f).get("memes", [])
    except (OSError, ValueError):
        return []
    return [m for m in items if os.path.isfile(os.path.join(MEMES, m.get("file", "")))]


def _history() -> List[Dict]:
    try:
        with open(HISTORY, encoding="utf-8") as f:
            return json.load(f)[-KEEP_SHORTS:]
    except (OSError, ValueError):
        return []


def _remember(used: List[Dict]) -> None:
    try:
        os.makedirs(os.path.dirname(HISTORY), exist_ok=True)
        with open(HISTORY, "w", encoding="utf-8") as f:
            json.dump((_history() + [{"ids": [m["giphy_id"] for m in used], "tags": [m["tag"] for m in used]}])
                      [-KEEP_SHORTS:], f)
    except OSError:
        pass


def family(meme: Dict) -> str:
    """The meme behind a clip: "steven he emotional damage" and "emotional damage" are one joke."""
    words = str(meme.get("query") or meme.get("file") or "").lower().split()
    return " ".join(words[-2:])


def choose(tag: str, lib: List[Dict], avoid: set, avoid_family: Optional[set] = None) -> Optional[Dict]:
    """A meme for the tag that is not in `avoid` (recent shorts, this short) nor the same joke as one already
    in this short (`avoid_family`): first-tag matches first."""
    fits = [m for m in lib if tag in m.get("tags", []) and m["giphy_id"] not in avoid
            and family(m) not in (avoid_family or set())]
    best = [m for m in fits if m["tags"][0] == tag] or fits
    return random.choice(best) if best else None


def plan(words: List[Dict], duration: float, not_before: float, layout: Dict, occ: List[tuple],
         busy: List[float], end_card: float = 2.4) -> List[Dict]:
    """[{t, d, file, path, x, y, w, h, tag, why, giphy_id, from_right}] — the memes to lay over the short.
    `occ` = fun_pass._occupied(...) plus the stickers; `busy` = times of other big moments (screen effects,
    stickers, style motions) that the meme keeps 1.5 s away from."""
    from .fun_pass import _spot
    from .llm import call_local_llm
    from .motion import _lines, grounded

    lib = library()
    last = duration - end_card - SHOW
    if not lib or not words or last <= not_before + 1:
        if not lib:
            print("[meme] library empty (run tools/fetch_memes.py): no memes", flush=True)
        return []
    hist = _history()
    recent_ids = {i for h in hist for i in h.get("ids", [])}
    recent_tags = list(dict.fromkeys(t for h in hist[-3:] for t in h.get("tags", [])))
    have = {t for m in lib for t in m.get("tags", [])}
    tags = {k: v for k, v in TAGS.items() if k in have}
    prompt = PROMPT.format(duration=duration, not_before=not_before, last=last, gap=GAP, lines=_lines(words),
                           tags="\n".join(f'  "{k}": {v}' for k, v in tags.items()),
                           recent=", ".join(recent_tags) or "nothing yet")
    try:
        data = json.loads(call_local_llm(prompt))
    except Exception as e:
        print(f"[meme] plan failed: {str(e)[:120]}", flush=True)
        return []
    picks = data.get("memes") if isinstance(data, dict) else None
    out: List[Dict] = []
    used = set(recent_ids)
    for item in (picks or [])[:4]:
        if not isinstance(item, dict) or len(out) >= MAX_MEMES:
            continue
        tag = str(item.get("tag") or "").strip().lower()
        why = str(item.get("why") or "")[:80]
        at = grounded(words, item.get("t"), why)
        if tag not in tags or at is None:
            print(f"[meme] dropped {tag or '?'}@{item.get('t')}: "
                  f"{'unknown tag' if tag not in tags else 'words do not match the moment'} (why: {why!r})", flush=True)
            continue
        if any(o["tag"] == tag for o in out):  # two memes of one kind in a short read as a repeat
            print(f"[meme] dropped {tag}@{at}: this short already has a '{tag}' meme", flush=True)
            continue
        meme = choose(tag, lib, used, {family(o) for o in out})
        if not meme:
            print(f"[meme] dropped {tag}@{at}: every '{tag}' meme was used in the last shorts", flush=True)
            continue
        d = round(min(SHOW, float(meme.get("duration") or SHOW)), 2)
        mw, mh = meme.get("size") or [720, 405]
        w = LONG_SIDE if mw >= mh else int(LONG_SIDE * mw / mh)
        h = int(w * mh / mw)
        spot, why_not = None, set()
        # the reaction lands just after the words; may slip a little (later first) for a free place
        for shift in (0.3, 0.6, 0.9, 0.0, 1.2, 1.5, -0.3):
            t = round(at + shift, 2)
            if not (not_before <= t <= last):
                why_not.add("outside the short (hook / end card)")
                continue
            if any(abs(t - o["t"]) < GAP for o in out):
                why_not.add("next to the other meme")
                continue
            if any(t - 1.5 < b < t + d + 1.5 for b in busy):
                why_not.add("on another effect")
                continue
            blockers: set = set()
            spot = _spot(t, d, w + 2 * BORDER, h + 2 * BORDER, layout, occ, prefer_right=len(out) % 2 == 0,
                         blockers=blockers)
            if spot:
                break
            why_not.add(f"screen taken by {', '.join(sorted(blockers)) or 'other'}")
        if not spot:
            print(f"[meme] dropped {tag}@{at}: {'; '.join(sorted(why_not))}", flush=True)
            continue
        scale = spot["size"] / float(w + 2 * BORDER)
        sw, sh = int(w * scale) // 2 * 2, int(h * scale) // 2 * 2
        right = spot["x"] > layout.get("width", 1080) / 2
        m = {"t": t, "d": d, "file": meme["file"], "path": os.path.join(MEMES, meme["file"]), "x": spot["x"],
             "y": spot["y"], "w": sw, "h": sh, "tag": tag, "why": why, "giphy_id": meme["giphy_id"],
             "label": meme.get("query", tag), "query": meme.get("query", ""), "from_right": right}
        out.append(m)
        used.add(meme["giphy_id"])
        occ.append((t, t + d, spot["x"], spot["y"], spot["x"] + sw + 2 * BORDER, spot["y"] + sh + 2 * BORDER, "meme"))
    out.sort(key=lambda m: m["t"])
    print(f"[meme] Gemma: {len(picks or [])} picks -> kept "
          f"{[(m['label'], m['t'], m['why']) for m in out]}", flush=True)
    _remember(out)
    return out


def filters(memes: List[Dict], inputs: List[int], last: str) -> tuple:
    """ffmpeg filter_complex piece laying each meme over `last`: (chain text, new last label).
    The clip gets a white frame, slides in from its side (ease-out, 0.25 s) and fades in / out."""
    chain = ""
    for k, (m, idx) in enumerate(zip(memes, inputs)):
        t, d, b = m["t"], m["d"], BORDER
        off = (m["w"] + 2 * b + 80) * (1 if m["from_right"] else -1)
        x = f"{m['x']}+{off}*pow(max(0\\,1-(t-{t:.3f})/0.25)\\,3)"
        chain += (f";[{idx}:v]trim=0:{d:.3f},setpts=PTS-STARTPTS,scale={m['w']}:{m['h']},"
                  f"pad={m['w'] + 2 * b}:{m['h'] + 2 * b}:{b}:{b}:color=white,format=yuva420p,"
                  f"fade=t=in:st=0:d=0.12:alpha=1,fade=t=out:st={max(0.0, d - 0.22):.3f}:d=0.22:alpha=1,"
                  f"setpts=PTS+{t:.3f}/TB[mm{k}]"
                  f";[{last}][mm{k}]overlay=x='{x}':y={m['y']}:eof_action=pass:format=auto"
                  f":enable='between(t,{t:.3f},{t + d:.3f})'[meme{k}]")
        last = f"meme{k}"
    return chain, last
