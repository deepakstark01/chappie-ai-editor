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

from ..config import FX_DIR, FX_MAX, FX_PYTHON, FX_TEXT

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
    # overlays drawn in FRONT of the speaker (asked for with front=True)
    "apple-toggles": (3.2, True),
    "checklist": (3.4, True),
    "liquid-glass-graph": (3.0, True),
    "tap": (2.4, False),
}
# glass cards that sit under the chin, where the captions are: the captions move up while they show
UNDER_CHIN = ("checklist", "liquid-glass-graph")
BEHIND_HEAD = ("backdrop-word", "spotlight", "fire-word", "crayon-write", "huge-strike")
FRONT_RULES = """
Also available, drawn in FRONT of the speaker (use them where they fit, they fill the quiet stretches):
- "apple-toggles": iPhone switches flip on one by one. "text" = 2-4 short items joined with | that the
  speaker lists (platforms, options, features), e.g. "PC|PS5|Xbox".
- "checklist": a task list under the chin ticks green. "text" = 2-3 short things the speaker says you
  can do / get, joined with |, e.g. "Open world|Free roam|Co-op".
- "liquid-glass-graph": a glass card with a climbing graph and a counting number. ONLY when a number,
  percentage or growth is SAID: "text" = its label, "from" and "to" = the said numbers ("0%" → "59%",
  "10K" → "1M"). No number said → never use it.
- "tap": a Follow button flips to Following, no text (when they ask to follow / subscribe).
Use at most 3 effects whose word sits behind the head (backdrop-word, spotlight, fire-word, crayon-write)
and spread everything over the whole clip, the second half too."""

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

{text_rule} headline-box: two short lines "LINE ONE|LINE TWO". No emoji, no slurs or abuse.

Lines:
{lines}

Return JSON: {{"effects": [{{"fx": "backdrop-word", "t": seconds, "text": "WORD"}}]}}"""


TEXT_SAID = """"text": 1-2 words in CAPS Roman script (Hinglish, never Devanagari), words the speaker actually says
right then (never invent words that are not in the lines)."""
TEXT_SUMMARY = """"text": 1-2 words in CAPS Roman script (Hinglish / English, never Devanagari) that sum up the point
being made right then, the way an editor would label it. Use your own words when no single spoken word
carries it (they explain the battery lasts two days → "BATTERY KING"; they say it is free for everyone → "FREE HAI").
It must be a fair label for what is said: never a new fact, number, name or opinion that is not in the lines,
and never a verdict the speaker did not give (FLOP, BEST, FAKE, SCAM, WORST). A question they ask stays a question.
The judging effects (reject-stamp, fire-word, confetti-slam) always use the exact words that are said.
"huge-strike" still needs the exact wrong word that was said."""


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
                      .split()).upper() for p in str(raw).replace("\n", "|").split("|")]
    parts = [p for p in parts if p][: 2 if two_lines else 1]
    return "|".join(parts)


SAID_ONLY = ("reject-stamp", "fire-word", "confetti-slam", "huge-strike")
# apple-toggles: its card sits at the top, half behind the head
NEEDS_HEADROOM = BEHIND_HEAD + ("confetti-slam", "countdown-flip", "apple-toggles")
FRONT_ONLY = ("apple-toggles", "checklist", "liquid-glass-graph", "tap")


def _row(raw) -> str:
    """One short row of a list overlay: plain Roman text, original case, max 16 characters."""
    return " ".join("".join(ch for ch in str(raw) if ch.isascii() and (ch.isalnum() or ch in " '-+&.")).split())[:16]


def _figure(raw) -> str:
    """A number as said: digits with an optional K / M / % / x (e.g. 59%, 10K, 1.5M), else ""."""
    v = "".join(ch for ch in str(raw or "").strip() if ch.isalnum() or ch in ".%")[:8]
    return v if any(ch.isdigit() for ch in v) else ""


def lift_windows(plan: List[Dict]) -> List[tuple]:
    """Times when a glass card sits where the captions are (the editor moves the captions up for these)."""
    return [(p["start"] - 0.1, p["end"] + 0.1) for p in plan if p["fx"] in UNDER_CHIN]


def pick_fx(words: List[Dict], duration: float, not_before: float = 0.5, end_card: float = 2.6,
            avoid: Optional[List[float]] = None, blocked: Optional[List[tuple]] = None,
            front: bool = False, headroom: bool = True) -> List[Dict]:
    """Ask Gemma for an effect plan in the short's own timeline. [] when nothing fits or it fails."""
    if not words or duration < 8:
        return []
    count = max(1, min(FX_MAX, int(duration // 9)))
    last = duration - end_card - 1.0
    try:
        from .llm import call_local_llm

        prompt = FX_PROMPT.format(
            duration=duration, count=count, not_before=not_before, last=last, lines=_lines(words),
            text_rule=TEXT_SUMMARY if (os.getenv("FX_TEXT") or FX_TEXT).strip().lower() == "summary" else TEXT_SAID)
        if front:  # overlays in front of the speaker too, so no stretch of the clip stays bare
            prompt += FRONT_RULES
        if not headroom:  # the head touches the top of the frame: a word behind / above it would be cut off
            prompt += ("\nThe speaker's head reaches the top of the frame, so there is NO room above it: do not use "
                       + ", ".join(NEEDS_HEADROOM) + ". Put the words in front instead: tape-label (may be used "
                       "twice), headline-box, reject-stamp.")
        if blocked:
            prompt += ("\nNo effect inside these time ranges (other footage is on screen): "
                       + ", ".join(f"{x:.1f}-{y:.1f}s" for x, y in blocked))
        data = json.loads(call_local_llm(prompt))
        items = list((data.get("effects") if isinstance(data, dict) else None) or [])
        if front:  # a long prompt: Gemma often returns only part of it. Ask once more, the second answer fills gaps
            try:
                more = json.loads(call_local_llm(prompt))
                items += list((more.get("effects") if isinstance(more, dict) else None) or [])
            except Exception:
                pass
    except Exception as e:
        print(f"[fx] Gemma pick failed: {e}", flush=True)
        return []
    spoken = {"".join(ch for ch in str(w["word"]).lower() if ch.isalnum()) for w in words}
    plan: List[Dict] = []
    used, taken = set(), list(avoid or [])
    for item in items:
        if not isinstance(item, dict):
            continue
        name = str(item.get("fx") or "").strip().lower()
        if name not in FX_ALLOWED or (name in used and not (name == "tape-label" and not headroom
                                                               and sum(p["fx"] == name for p in plan) < 2)):
            continue
        if name in NEEDS_HEADROOM and not headroom:
            continue
        hold, needs_text = FX_ALLOWED[name]
        if name in FRONT_ONLY and not front:
            continue
        if name in BEHIND_HEAD and front and sum(p["fx"] in BEHIND_HEAD for p in plan) >= 3:
            continue
        try:
            t = float(item.get("t"))
        except (TypeError, ValueError):
            continue
        t = max(t - 0.15, not_before)  # land on the word, not after it
        for a, b in sorted(blocked or []):  # other footage is on screen: wait for it to end (a short wait only)
            if t < a < t + hold and a - t >= 1.6:  # footage starts soon after: the effect just ends earlier
                hold = round(a - t, 2)
            elif t < b and a < t + hold:
                # a list overlay may wait for the footage to end; a word belongs to its moment and may not
                t = b + 0.1 if b - t <= (2.8 if name in FRONT_ONLY else 0.8) else -1.0
        if t < 0:
            continue
        if t + hold > duration - end_card or any(abs(t - x) < 1.2 for x in taken) \
                or any(t < b and a < t + hold for a, b in (blocked or [])) \
                or any(t < p["end"] + 1.5 and p["start"] < t + hold + 1.5 for p in plan):
            continue
        entry = {"fx": name, "start": round(t, 2), "end": round(t + hold, 2)}
        if name in ("apple-toggles", "checklist"):
            rows = [_row(x) for x in str(item.get("text") or "").split("|")]
            rows = [x for x in rows if x][:4 if name == "apple-toggles" else 3]
            if len(rows) < 2:
                continue
            entry["text"] = "|".join(rows) if name == "apple-toggles" else "|".join(x + "::" for x in rows)
        elif name == "liquid-glass-graph":
            label, lo, hi = _row(item.get("text") or ""), _figure(item.get("from")), _figure(item.get("to"))
            said = " ".join(str(w["word"]) for w in words).lower()
            if not (label and lo and hi) or hi.lower().rstrip("%") not in said:  # the number must be spoken
                continue
            entry.update(text=label.upper(), **{"from": lo, "to": hi})
        elif needs_text:
            text = _clean_text(item.get("text") or "", two_lines=(name == "headline-box"))
            if not text or len(text.replace("|", "")) > 18:
                continue
            if name == "tape-label" and len(text) < 6:  # a tape with "PC" on it is a scrap, not a label
                continue
            if name in SAID_ONLY and any("".join(ch for ch in x.lower() if ch.isalnum()) not in spoken
                                         for x in text.replace("|", " ").split()):
                continue  # a stamp / flame / strike judges: only with the speaker's own words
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
    if plan:
        print("[fx] " + ", ".join(f"{p['fx']}@{p['start']:.1f}s" + (f" {p['text']}" if p.get("text") else "")
                                 for p in plan), flush=True)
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
