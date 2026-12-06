"""Opus pass: extra "tadka" motion graphics from the Opus Motion Library (vendored in motion/src/opus, MIT).

  hype / meme - 1-2 comic bursts (BONK! / KYA?!) on the funniest or most intense lines; meme also gets one
                bubbly reaction caption
  clean       - none of this (the base edit only)
SHORTS_STYLE / --style picks one; "auto" lets Gemma choose from what is said. A short under 30 s gets
one burst only, so the tadka stays light.

Nothing covers the video: the full-screen pieces (hook slam, kinetic statement) and the subscribe card
were tried and dropped. Each motion is rendered on its own (render_opus.mjs, 30 fps, transparent
ProRes 4444) and laid over the finished short with ffmpeg, in the free bands, never on the face.
"""
import json
import os
import shutil
import subprocess
from typing import Dict, List, Optional, Tuple

STYLES = ("hype", "meme", "clean")
FPS = 30

PLAN_PROMPT = """You are the editor of a vertical short by a Hindi/Hinglish creator ({kind}).
Spoken lines with start time in seconds (length {duration:.1f}s):
{lines}

{style_rule}
Pick moments between {first:.1f}s and {last:.1f}s, at least 3 s apart, avoiding these busy times (+-1.5 s): {busy}.
- "bursts": 1-2 comic onomatopoeia at the funniest / most intense moments. text = ONE short word in CAPS
  with ! or ?, Roman script (BONK! BOOM! OOF! LOL! KYA?! WOW! CLUTCH! OP! BRUH!).
- "reaction": ONE bubbly caption at a reaction moment (meme only): text 1-3 words Roman Hinglish
  taken from or matching what is said, mood = joy | shock | question.
No Devanagari, no emoji, no abuse. Never invent facts that are not said.
Return JSON: {{"style": "hype", "bursts": [{{"t": 0.0, "text": "BOOM!"}}],
 "reaction": {{"t": 0.0, "text": "", "mood": "joy"}}}}"""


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


def _txt(v, n: int = 18) -> str:
    return " ".join("".join(ch for ch in str(v) if ch.isascii() and (ch.isalnum() or ch in " '!?-%.,")).split())[:n]


def available() -> bool:
    from . import motion as mg

    here = os.path.join(os.path.dirname(mg.__file__), "..", "..", "motion")
    return mg.available("remotion") and os.path.isfile(os.path.join(here, "render_opus.mjs"))


def _motion_dir() -> str:
    from . import motion as mg

    return os.path.abspath(os.path.join(os.path.dirname(mg.__file__), "..", "..", "motion"))


def plan(words: List[Dict], duration: float, *, style: str, gaming: bool, title: str, hits: List[float],
         busy: List[float], not_before: float, size: Tuple[int, int], game: Tuple[int, int], caption_y: int,
         channel: Optional[str], end_card: float = 2.6) -> Tuple[str, List[Dict]]:
    """→ (style, items). items: {id, start (s), frames, props, label}. [] for clean / failures."""
    style = (style or "auto").strip().lower()
    if style == "clean" or not words or duration < 8:
        return "clean", []
    W, H = size
    first, last = max(0.8, not_before), duration - end_card - 1.0
    from .llm import call_local_llm

    rule = (f'The style is "{style}" (return it as "style").' if style in STYLES else
            'Choose "style": "hype" for gaming action / energy / big wins, "meme" for funny / roast / '
            'awkward / chill talk, "clean" for serious or emotional talk where graphics would hurt.')
    try:
        raw = json.loads(call_local_llm(PLAN_PROMPT.format(
            kind="gaming stream clip" if gaming else "talking head", duration=duration, lines=_lines(words),
            style_rule=rule, first=first, last=last, busy=", ".join(f"{b:.1f}" for b in busy) or "none")))
    except Exception as e:
        print(f"[opus] Gemma plan failed: {e}", flush=True)
        return "clean", []
    picked = style if style in STYLES else str(raw.get("style") or "").strip().lower()
    if picked not in ("hype", "meme"):
        return "clean", []

    items: List[Dict] = []
    taken = list(busy)

    def free(t: float, length: float) -> bool:
        return first <= t <= last and all(not (b - 1.5 < t < b + 1.5) for b in taken) \
            and all(t + length + 0.8 < i["start"] or t > i["start"] + i["frames"] / FPS + 0.8 for i in items)

    def num(v) -> Optional[float]:
        try:
            return float(v)
        except (TypeError, ValueError):
            return None

    full = game[1] > H * 0.9  # talking head / vertical source
    # free bands (0..1 of the height): talking head → below the captions; gaming → the gameplay band
    band_y = min(0.86, (caption_y + 200) / H) if full else (game[0] + game[1] * 0.38) / H

    # 3. comic bursts (both styles): beside the action, never on the face
    for k, b in enumerate((raw.get("bursts") or [])[:1 if duration < 30 else 2]):
        t, text = num(b.get("t") if isinstance(b, dict) else None), _txt((b or {}).get("text", ""), 10).upper()
        if t is None or not text or not free(t, 1.5):
            continue
        x = 0.72 if k % 2 == 0 else 0.3
        items.append({"id": "comic-burst", "start": round(t, 2), "frames": 46, "label": f"burst {text}",
                      "props": {"backdrop": "none", "speedLines": True, "shockwave": False, "seed": 3 + k,
                                "bursts": [{"text": text, "at": 2, "x": x, "y": band_y, "life": 40,
                                            "palette": ["pink", "yellow", "cyan", "green"][(k + len(text)) % 4],
                                            "rotate": -7 if k % 2 == 0 else 6, "size": 0.9, "impact": picked == "hype"}]}})
        taken.append(t)

    # 4. bubbly reaction caption (meme)
    r = raw.get("reaction") if isinstance(raw.get("reaction"), dict) else {}
    rt, rtext = num(r.get("t")), _txt(r.get("text", ""), 16).upper()
    if picked == "meme" and rt is not None and 1 <= len(rtext.split()) <= 3 and free(rt, 2.0):
        mood = str(r.get("mood") or "joy").lower()
        items.append({"id": "hanazi-caption", "start": round(rt, 2), "frames": 60, "label": f"reaction {rtext}",
                      "props": {"text": rtext, "preset": mood if mood in ("joy", "shock", "question") else "joy",
                                "aside": "", "at": 1, "out": 50, "background": "transparent", "y": band_y,
                                "sparkles": True}})
        taken.append(rt)

    return picked, sorted(items, key=lambda i: i["start"])


def busy_times(items: List[Dict]) -> List[float]:
    """Mid-points of the planned motions (for the cards pass to avoid)."""
    return [i["start"] + i["frames"] / FPS / 2 for i in items]


def render(video: str, items: List[Dict], out: str, work: str, size: Tuple[int, int]) -> bool:
    """Render the planned motions and lay them over the finished short."""
    if not items:
        return False
    os.makedirs(work, exist_ok=True)
    plan_path = os.path.join(work, "opus_plan.json")
    with open(plan_path, "w", encoding="utf-8") as f:
        json.dump({"width": size[0], "height": size[1], "items": items}, f, ensure_ascii=False)
    node = shutil.which("node") or "node"
    proc = subprocess.run([node, "render_opus.mjs", plan_path, os.path.join(work, "opus")], cwd=_motion_dir(),
                          capture_output=True, text=True, encoding="utf-8", errors="replace")
    try:
        segs = json.loads(proc.stdout.strip().splitlines()[-1]) if proc.returncode == 0 else []
    except (ValueError, IndexError):
        segs = []
    if not segs:
        print(f"[opus] render failed: {proc.stderr.strip()[-600:]}", flush=True)
        return False
    cmd = ["ffmpeg", "-v", "error", "-y", "-i", video]
    for s in segs:
        cmd += ["-itsoffset", f"{s['start']:.3f}", "-i", s["file"]]
    fc, last = [], "0:v"
    for i in range(1, len(segs) + 1):
        fc.append(f"[{last}][{i}:v]overlay=eof_action=pass:format=auto[v{i}]")
        last = f"v{i}"
    cmd += ["-filter_complex", ";".join(fc), "-map", f"[{last}]", "-map", "0:a", "-c:v", "libx264", "-crf", "18",
            "-preset", "medium", "-pix_fmt", "yuv420p", "-c:a", "copy", "-movflags", "+faststart", out]
    p2 = subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8", errors="replace")
    if p2.returncode != 0 or not os.path.isfile(out) or os.path.getsize(out) < 50_000:
        print(f"[opus] overlay failed: {p2.stderr.strip()[-400:]}", flush=True)
        return False
    return True
