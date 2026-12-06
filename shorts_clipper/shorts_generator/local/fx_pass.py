"""Effects pass: face-tracked effects (giant word behind the head, fire word, stamps, punch-ins...)
drawn by the external claude-video-effects tool (FX_DIR, its own Python 3.12 env with MediaPipe).

That tool is source-available (PolyForm Shield), not part of this repo: Chappie only writes a plan
and runs it as a separate program. Gemma reads the short's words and picks where each effect lands.

Used on talking-head shorts (one big face). Gaming shorts keep the built-in motion layer: there the
face is small inside the facecam box and game characters confuse the person mask.
"""
import json
import os
import subprocess
from typing import Dict, List, Optional

from ..config import FX_DIR, FX_MAX, FX_PYTHON

# Effects that need nothing but the video and a word. Value: (seconds on screen, needs text)
FX_ALLOWED: Dict[str, tuple] = {
    "backdrop-word": (2.0, True),
    "fire-word": (2.0, True),
    "huge-strike": (2.0, True),
    "crayon-write": (2.2, True),
    "confetti-slam": (2.0, True),
    "reject-stamp": (1.6, True),
    "spotlight": (2.2, True),
    "tape-label": (2.0, True),
    "headline-box": (2.2, True),
    "lean-in": (1.0, False),
    "speed-ramp": (1.4, False),
    "countdown-flip": (2.4, False),
}

FX_PROMPT = """You are the editor of a vertical short (Hindi/Hinglish creator: a talking head, or a gaming stream with a facecam).
Below are the spoken lines with their start time in seconds (clip length {duration:.1f}s).

Pick {count} moments for a big face-tracked effect. Spread them out, at least 3 seconds apart,
none before {not_before:.1f}s and none after {last:.1f}s. Choose the strongest moments:
the main point, a number, a surprise, a joke, a strong opinion.

Effects (use each at most once):
- "backdrop-word": the key word of the moment drops in huge behind the head (main point / topic word)
- "fire-word": a huge word slams in with a flame (hype, "best", "insane", big claim)
- "huge-strike": a word the speaker SAID gets crossed out in red. ONLY when they say a wrong idea AND
  its correction (e.g. "mehngi nahi, affordable hai"): strike the wrong word ("MEHNGI") and add a
  "crayon-write" with the correct word ("AFFORDABLE") 3.5-5 s later. No pair said → never use huge-strike.
- "crayon-write": a red crayon writes the word and underlines it (an important tip)
- "confetti-slam": the word slams in with confetti (win, success, good news)
- "reject-stamp": a red stamp slams on screen (rejected, fail, "bekaar", "NO")
- "spotlight": lights go dark, the word glows behind (dramatic reveal, secret)
- "tape-label": a strip of yellow tape with a short line on the chest (a fact or a price)
- "headline-box": punch-in with a two-line headline, lines joined with | (a key statement)
- "lean-in": fast punch-in on the face, no text (an emphasis word)
- "speed-ramp": the camera surges in with motion blur, no text (energy, "chalo", "fast")
- "countdown-flip": a 3-2-1 flip clock, no text (when they count or say "3 cheezein")

"text": 1-2 words in CAPS Roman script (Hinglish, never Devanagari), words the speaker actually says
right then (never invent words that are not in the lines). headline-box: two short lines "LINE ONE|LINE TWO". No emoji, no slurs or abuse.

Lines:
{lines}

Return JSON: {{"effects": [{{"fx": "backdrop-word", "t": seconds, "text": "WORD"}}]}}"""


def available() -> bool:
    return os.path.isfile(FX_PYTHON) and os.path.isfile(os.path.join(FX_DIR, "scripts", "fx.py"))


def _lines(words: List[Dict]) -> str:
    out, cur, t0 = [], [], None
    for w in words:
        t0 = w["start"] if t0 is None else t0
        cur.append(str(w["word"]).strip())
        if len(cur) >= 8 or str(w["word"]).rstrip().endswith(("?", "!", ".")):
            out.append(f"{t0:.1f}: {' '.join(cur)}")
            cur, t0 = [], None
    if cur:
        out.append(f"{t0:.1f}: {' '.join(cur)}")
    return "\n".join(out)


def _clean_text(raw: str, two_lines: bool) -> str:
    parts = [" ".join("".join(ch for ch in p if ch.isascii() and (ch.isalnum() or ch in " '!?-₹%"))
                      .split()).upper() for p in str(raw).split("|")]
    parts = [p for p in parts if p][: 2 if two_lines else 1]
    return "|".join(parts)


def pick_fx(words: List[Dict], duration: float, not_before: float = 0.5, end_card: float = 2.6,
            avoid: Optional[List[float]] = None) -> List[Dict]:
    """Ask Gemma for an effect plan in the short's own timeline. [] when nothing fits or it fails."""
    if not words or duration < 8:
        return []
    count = max(1, min(FX_MAX, int(duration // 9)))
    last = duration - end_card - 1.0
    try:
        from .llm import call_local_llm

        data = json.loads(call_local_llm(FX_PROMPT.format(
            duration=duration, count=count, not_before=not_before, last=last, lines=_lines(words))))
    except Exception as e:
        print(f"[fx] Gemma pick failed: {e}", flush=True)
        return []
    plan: List[Dict] = []
    used, taken = set(), list(avoid or [])
    for item in (data.get("effects") if isinstance(data, dict) else None) or []:
        if not isinstance(item, dict):
            continue
        name = str(item.get("fx") or "").strip().lower()
        if name not in FX_ALLOWED or name in used:
            continue
        hold, needs_text = FX_ALLOWED[name]
        try:
            t = float(item.get("t"))
        except (TypeError, ValueError):
            continue
        t = max(t - 0.15, not_before)  # land on the word, not after it
        if t + hold > duration - end_card or any(abs(t - x) < 1.2 for x in taken) \
                or any(t < p["end"] + 1.5 and p["start"] < t + hold + 1.5 for p in plan):
            continue
        entry = {"fx": name, "start": round(t, 2), "end": round(t + hold, 2)}
        if needs_text:
            text = _clean_text(item.get("text") or "", two_lines=(name == "headline-box"))
            if not text or len(text.replace("|", "")) > 18:
                continue
            entry["text"] = text
        plan.append(entry)
        used.add(name)
        if len(plan) >= count:
            break
    # a strike only makes sense with its correction written right after it (MEHNGI → AFFORDABLE)
    plan = [p for p in plan if p["fx"] != "huge-strike"
            or any(q["fx"] == "crayon-write" and 0 < q["start"] - p["start"] < 6.0 for q in plan)]
    # camera moves first when they overlap text effects (the tool's rule)
    plan.sort(key=lambda p: (p["start"], p["fx"] not in ("lean-in", "spotlight", "speed-ramp")))
    return plan


def render_fx(video: str, plan: List[Dict], out: str, width: int = 1080) -> bool:
    """Run the effects tool on a finished short. Keeps the short's audio. False if it can't."""
    if not plan or not available():
        return False
    plan_path = os.path.splitext(out)[0] + ".fx.json"
    with open(plan_path, "w", encoding="utf-8") as f:
        json.dump({"effects": plan}, f, ensure_ascii=False, indent=1)
    cmd = [FX_PYTHON, os.path.join(FX_DIR, "scripts", "fx.py"), "--plan", plan_path, video, out,
           "--width", str(width)]
    proc = subprocess.run(cmd, cwd=FX_DIR, capture_output=True, text=True, encoding="utf-8", errors="replace")
    try:
        os.remove(plan_path)
    except OSError:
        pass
    if proc.returncode != 0 or not os.path.isfile(out) or os.path.getsize(out) < 50_000:
        print(f"[fx] effects render failed: {(proc.stderr or proc.stdout).strip()[-500:]}", flush=True)
        return False
    return True
