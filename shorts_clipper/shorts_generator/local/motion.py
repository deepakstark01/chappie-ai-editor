"""Motion-graphics layer (Pillow or Remotion): keyword pop-ups, emoji bursts, cut streaks, shockwave, end card.

Gemma reads the clip's words and picks where keywords/emojis land; Remotion (shorts_clipper/motion)
renders them as a transparent ProRes 4444 layer that editor.render_short lays over the video.
Needs Node.js and `npm install` in shorts_clipper/motion; without them the short renders without it.
"""
import json
import os
import re
import subprocess
from typing import Dict, List, Optional, Tuple

import sys

from ..config import END_CARD_TEXT, MOTION_DIR, MOTION_ENGINE

MOTION_PROMPT = """You add motion graphics to a short gaming clip (Hindi/Hinglish streamer).
Below are the spoken lines with their start time in seconds (clip length {duration:.1f}s).

Pick the moments that deserve a graphic: reactions, shocks, jokes, fails, wins, strong words.
Aim for about one graphic every 6-8 seconds of speech; skip only if the line is really flat.
- "keywords": 1-3 big pop-up texts. Each is 1-3 words in CAPS Hinglish (Roman script), punchy,
  taken from or summing up what is said right then, e.g. "BHAAG!", "YE KYA THA?!", "GAYA KAAM SE".
  Optional "color": "#FF3B3B" for danger/shock, "#3BFF6E" for wins, otherwise leave it out.
- "emojis": 0-2 emoji bursts on strong emotions: laughing 😂, dead/fail 💀, shock 😱, fire/win 🔥,
  anger 😡, confusion 🤔, love 😍. One emoji each.
Keyword text is letters only: no emoji inside it (emojis go in "emojis").
Never use slurs or abusive words. Keep items at least 3 seconds apart.
Use the time of the line where it happens.

Lines:
{lines}

Return JSON: {{"keywords": [{{"t": seconds, "text": "...", "color": "#RRGGBB"}}], "emojis": [{{"t": seconds, "emoji": "😂"}}]}}"""

ALLOWED_EMOJI = set("😂🤣💀😱🔥😡🤔😍😭😎🤯👀💯😤🥶🤡⏳")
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
    empty: Dict[str, List[Dict]] = {"keywords": [], "emojis": []}
    if not words:
        return empty
    try:
        from .llm import call_local_llm

        data = json.loads(call_local_llm(MOTION_PROMPT.format(duration=duration, lines=_lines(words))))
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
        t, emo = times_ok(e.get("t"), 0.5), str(e.get("emoji") or "").strip().replace("️", "")
        if t is not None and emo in ALLOWED_EMOJI:
            emojis.append({"t": t, "emoji": emo})

    sfx_emojis = [{"t": round(float(t), 2), "emoji": emo}
                  for key, emo in (("funny", "😂"), ("wait", "⏳"))
                  for t in (meme_sfx or {}).get(key, []) if 0.5 <= float(t) <= duration - 2.6]
    taken: List[float] = []
    keywords = _spaced(keywords, taken, 2.5)[:3]
    emojis = _spaced(sfx_emojis, taken, 1.6) + _spaced(emojis, taken, 1.6)  # sound-synced ones first
    # an emoji that came inside a keyword lands with that keyword (top vs caption line: no clash)
    em_taken = [e["t"] for e in emojis]
    kw_times = {k["t"] for k in keywords}
    emojis = (emojis + _spaced([e for e in emojis_from_text if e["t"] in kw_times], em_taken, 1.6))[:3]
    emojis.sort(key=lambda e: e["t"])
    return {"keywords": keywords, "emojis": emojis}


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
                cuts: List[float], hits: List[float], size: Tuple[int, int]) -> Dict:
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
        "keywords": moments["keywords"],
        "emojis": moments["emojis"],
        "cuts": [round(c, 3) for c in cuts],
        "hits": [round(h, 3) for h in hits],
        "endCard": END_CARD_TEXT if duration >= 8 else "",
    }
