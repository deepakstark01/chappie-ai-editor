"""Colour grade for the gameplay: one look per creator, kept stable across shorts.

The user wants no colour filter (it turned grey and white yellow), so COLOR_GRADE=off is the default.
COLOR_GRADE=on: each creator (the watermark / channel name) gets one of the looks below the
first time a short is made for them, and keeps it (output/color_grade.json). New creators get the look
used least so far, so different channels look different. COLOR_GRADE=<look name> forces that look,
COLOR_GRADE=off turns grading off.

Looks are plain ffmpeg filters (colorbalance + eq + vibrance + curves), applied inside the layout
graph: only the footage is graded, never the captions, hook, watermark or graphics drawn on top.
The facecam band of the stack layout gets the same look at a fraction of the strength, with
saturation pushed through `vibrance` (which spares already-saturated skin tones), so faces stay natural.
"""
import json
import os
from typing import Dict, Optional

# rs/gs/bs = shadows, rm/gm/bm = midtones, rh/gh/bh = highlights (colorbalance, -1..1)
LOOKS: Dict[str, Dict] = {
    # crisp contrast, rich colour: the classic "esports" pop
    "punchy": {"contrast": 1.08, "saturation": 1.30, "gamma": 1.03, "brightness": 0.01, "vibrance": 0.15,
               "balance": (0, 0, 0, 0, 0, 0, 0, 0, 0), "curve": 0.035},
    # cinematic: teal shadows, warm orange highlights
    "teal_orange": {"contrast": 1.06, "saturation": 1.12, "gamma": 1.03, "brightness": 0.01, "vibrance": 0.12,
                    "balance": (-0.05, 0.0, 0.06, 0.02, 0.0, -0.02, 0.08, 0.02, -0.08), "curve": 0.035},
    # warm, sunny, vibrant
    "warm_vibrant": {"contrast": 1.05, "saturation": 1.25, "gamma": 1.04, "brightness": 0.015, "vibrance": 0.18,
                     "balance": (0.02, 0.0, -0.03, 0.06, 0.02, -0.05, 0.04, 0.01, -0.04), "curve": 0.03},
    # cool neon: blue shadows, cyan-leaning mids, bright highlights, high saturation
    "cool_neon": {"contrast": 1.08, "saturation": 1.32, "gamma": 1.02, "brightness": 0.0, "vibrance": 0.15,
                  "balance": (-0.02, -0.01, 0.07, -0.03, 0.0, 0.04, 0.02, 0.0, 0.04), "curve": 0.035},
}
STATE_FILE = "color_grade.json"
FACECAM_STRENGTH = 0.3


def _mode() -> str:
    from ..config import COLOR_GRADE

    return (os.getenv("COLOR_GRADE") or COLOR_GRADE or "off").strip().lower()


def pick_look(creator: Optional[str]) -> Optional[str]:
    """The look for this creator (stable), a forced look, or None when grading is off."""
    mode = _mode()
    if mode in ("off", "false", "none", "0", "no"):
        return None
    if mode in LOOKS:
        return mode
    from ..config import LOCAL_OUTPUT_DIR

    key = (creator or "").strip().lstrip("@").lower() or "_default"
    state = os.path.join(LOCAL_OUTPUT_DIR, STATE_FILE)
    try:
        with open(state, encoding="utf-8") as f:
            data = json.load(f)
        if not isinstance(data, dict):
            data = {}
    except (OSError, ValueError):
        data = {}
    look = data.get(key)
    if look in LOOKS:
        return look
    used = list(data.values())
    look = min(LOOKS, key=lambda n: (used.count(n), list(LOOKS).index(n)))  # least used, then in order
    data[key] = look
    try:
        os.makedirs(LOCAL_OUTPUT_DIR, exist_ok=True)
        with open(state, "w", encoding="utf-8") as f:
            json.dump(data, f, indent=1, sort_keys=True)
    except OSError:
        pass
    return look


def grade_filter(look: Optional[str], strength: float = 1.0) -> str:
    """ffmpeg filter chain (no leading/trailing comma) for `look` at `strength` (0..1); "" = none."""
    p = LOOKS.get(look or "")
    if not p or strength <= 0:
        return ""
    k = max(0.0, min(1.0, strength))

    def mix(v: float, neutral: float) -> float:
        return neutral + (v - neutral) * k

    parts = []
    bal = [b * k for b in p["balance"]]
    if any(abs(b) > 1e-4 for b in bal):
        names = ("rs", "gs", "bs", "rm", "gm", "bm", "rh", "gh", "bh")
        parts.append("colorbalance=" + ":".join(f"{n}={v:.3f}" for n, v in zip(names, bal) if abs(v) > 1e-4))
    sat = mix(p["saturation"], 1.0)
    vib = p["vibrance"] * k
    if k < 1.0:  # facecam: colour through vibrance (gentle on skin), flat saturation stays ~1
        vib, sat = vib + (sat - 1.0) * 0.5, 1.0 + (sat - 1.0) * 0.3
    parts.append(f"eq=contrast={mix(p['contrast'], 1.0):.3f}:saturation={sat:.3f}"
                 f":gamma={mix(p['gamma'], 1.0):.3f}:brightness={p['brightness'] * k:.3f}")
    if vib > 0.01:
        parts.append(f"vibrance=intensity={vib:.3f}")
    c = p["curve"] * k
    if c > 0.005:  # gentle S-curve round the mids, toe kept open so dark games don't go black
        parts.append(f"curves=all='0/0 0.08/0.08 0.3/{0.3 - c * 0.6:.3f} 0.7/{0.7 + c:.3f} 1/1'")
    return ",".join(parts)
