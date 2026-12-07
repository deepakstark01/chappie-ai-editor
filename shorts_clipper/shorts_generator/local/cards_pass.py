"""Cards pass: clean UI cards (info card, list card, tilted sticker, fact tag, comment bar) drawn in
HTML/CSS by the Remotion layer (motion/src/Cards.tsx) on top of the finished short.

Gemma reads the short's words and picks 2-3 cards; they stay clear of the effects and keyword pop-ups.
On a talking head the speaker's face is found at each card's time (YuNet) so the card is placed in the
free space above the head, between chin and captions, or below the captions, never on the face.
"""
import json
import os
import shutil
import subprocess
from typing import Dict, List, Optional

HOLD = {"info": 2.6, "list": 3.2, "sticker": 1.8, "tag": 2.0, "comment": 2.6}

CARDS_PROMPT = """You design clean on-screen UI cards for a vertical short by a Hindi/Hinglish creator
({kind}). Spoken lines with start time in seconds (length {duration:.1f}s):
{lines}

Pick {count} moments, at least 3.5 s apart, between {first:.1f}s and {last:.1f}s.
Avoid these busy times (+-1.5 s): {busy}.
Kinds (each at most once):
- "info": introduce the topic / game / item. title (1-3 words) + sub (short line)
- "list": when comparing, asking or listing. title (a short question) + items (2-3 short options)
- "sticker": a 2-3 word tilted reaction label (like "100% REAL", "NOOB MOVE", "AI VOICE?")
- "tag": a short fact (a number, level, price, time, name)
- "comment": ONE word the viewers should comment
Text in Roman Hinglish/English, never Devanagari, no emoji in the text, no abuse, max 18 characters per field.
"icon": ONE emoji that fits the card (e.g. 🎮 💰 😱 🔥 📈 ❤️ 🤔).
Return JSON: {{"cards": [{{"kind": "info", "t": 2.0, "title": "", "sub": "", "items": [], "text": "", "icon": ""}}]}}"""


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


def _txt(v) -> str:
    return " ".join("".join(ch for ch in str(v) if ch.isascii() and (ch.isalnum() or ch in " '!?-%.,+:/")).split())[:20]


def _icon(v) -> str:
    """One emoji (no letters/digits), else ""."""
    v = str(v or "").strip().split(" ")[0]
    if not v or len(v) > 8 or any(ch.isascii() for ch in v):
        return ""
    return v


def _valid(raw, first: float, last: float, busy: List[float]) -> List[Dict]:
    cards: List[Dict] = []
    used = set()
    for c in (raw.get("cards") if isinstance(raw, dict) else None) or []:
        if not isinstance(c, dict):
            continue
        k = str(c.get("kind", "")).strip().lower()
        try:
            t = float(c.get("t"))
        except (TypeError, ValueError):
            continue
        if k not in HOLD or k in used or not (first <= t <= last - HOLD[k] + 2.0):
            continue
        t = min(t, last - HOLD[k] + 2.0)
        if any(abs(t - x["t"]) < 3.2 for x in cards) or any(b - 1.2 < t < b + 1.2 for b in busy):
            continue
        card = {"t": round(t, 2), "d": HOLD[k], "kind": k}
        for key in ("title", "sub", "text"):
            if _txt(c.get(key) or ""):
                card[key] = _txt(c[key])
        items = [_txt(i) for i in (c.get("items") or []) if _txt(i)][:3]
        if items:
            card["items"] = items
        if (k == "info" and not card.get("title")) or (k in ("sticker", "tag", "comment") and not card.get("text")) \
                or (k == "list" and not (card.get("title") and len(items) >= 2)):
            continue
        if _icon(c.get("icon")):
            card["icon"] = _icon(c.get("icon"))
        if k == "info":
            card["n"] = 1
        if k in ("sticker", "comment", "tag"):
            card["text"] = card["text"].upper()
        cards.append(card)
        used.add(k)
    return sorted(cards, key=lambda c: c["t"])


def pick_cards(words: List[Dict], duration: float, not_before: float, busy: List[float], gaming: bool,
               end_card: float = 2.6) -> List[Dict]:
    """2-3 cards in the short's timeline; [] when Gemma fails. One retry if it gives fewer than 2."""
    if not words or duration < 8:
        return []
    count = 3 if duration >= 18 and gaming else 2  # talking head: light, like the 02:52 test
    first, last = max(0.8, not_before), duration - end_card - 0.4
    from .llm import call_local_llm

    best: List[Dict] = []
    for _ in range(2):
        try:
            raw = json.loads(call_local_llm(CARDS_PROMPT.format(
                kind="gaming stream clip" if gaming else "talking head", duration=duration, lines=_lines(words),
                count=count, first=first, last=last - 2.0, busy=", ".join(f"{b:.1f}" for b in busy) or "none")))
        except Exception as e:
            print(f"[cards] Gemma pick failed: {e}", flush=True)
            continue
        cards = _valid(raw, first, last, busy)
        if len(cards) > len(best):
            best = cards
        if len(best) >= 2:
            break
    return best


def face_boxes(video: str, cards: List[Dict]) -> None:
    """Talking head: add card["face"] = [x, y, w, h] (output pixels) = the head's area while the card
    is on screen (union of 4 samples; padded for hair / headphones above and the chin below)."""
    try:
        import cv2  # type: ignore
    except ImportError:
        return
    from ..config import FACE_MODEL_PATH

    if not (hasattr(cv2, "FaceDetectorYN") and os.path.isfile(FACE_MODEL_PATH)):
        return
    cap = cv2.VideoCapture(video)
    if not cap.isOpened():
        return
    W, H = int(cap.get(cv2.CAP_PROP_FRAME_WIDTH)), int(cap.get(cv2.CAP_PROP_FRAME_HEIGHT))
    sc = 360.0 / W
    dw, dh = 360, int(round(H * sc))
    yunet = cv2.FaceDetectorYN.create(FACE_MODEL_PATH, "", (dw, dh), 0.6, 0.3, 50)
    try:
        for c in cards:
            boxes = []
            for k in range(4):
                cap.set(cv2.CAP_PROP_POS_MSEC, (c["t"] + c["d"] * k / 3) * 1000)
                ok, frame = cap.read()
                if not ok:
                    continue
                _, faces = yunet.detect(cv2.resize(frame, (dw, dh)))
                if faces is None or not len(faces):
                    continue
                x, y, w, h = max(faces, key=lambda f: f[2] * f[3])[:4] / sc
                boxes.append((x - 0.18 * w, y - 0.55 * h, x + 1.18 * w, y + 1.08 * h))
            if boxes:
                x0 = max(0, min(b[0] for b in boxes)); y0 = max(0, min(b[1] for b in boxes))
                x1 = min(W, max(b[2] for b in boxes)); y1 = min(H, max(b[3] for b in boxes))
                c["face"] = [int(x0), int(y0), int(x1 - x0), int(y1 - y0)]
    finally:
        cap.release()


def render_cards(video: str, props: Dict, cards: List[Dict], out: str, work: str,
                 fun: Optional[Dict] = None) -> bool:
    """Render the cards (Remotion, transparent) and lay them over the finished short.
    `fun` (fun_pass.plan): screen effects and stickers drawn in the same layer."""
    from . import motion as mg

    if cards and props.get("gameHeight", 0) > props.get("height", 1920) * 0.9:  # talking head / full frame
        face_boxes(video, cards)
        print(f"[cards] face boxes: {[c.get('face') for c in cards]}", flush=True)

    p = dict(props, keywords=[], emojis=[], marks=[], cuts=[], hits=[], endCard="", cards=cards, look="venom",
             fx=(fun or {}).get("fx", []), stickers=(fun or {}).get("stickers", []))
    segs = mg.render_overlay(p, os.path.join(work, "cards"), engine="remotion")
    if not segs:
        print("[cards] render failed", flush=True)
        return False
    cmd = ["ffmpeg", "-v", "error", "-y", "-i", video]
    for s in segs:
        cmd += ["-itsoffset", f"{s['start']:.3f}", "-i", s["file"]]
    fc, last = [], "0:v"
    for i in range(1, len(segs) + 1):
        fc.append(f"[{last}][{i}:v]overlay=eof_action=pass:format=auto[v{i}]")
        last = f"v{i}"
    from ..config import video_encode_args

    cmd += ["-filter_complex", ";".join(fc), "-map", f"[{last}]", "-map", "0:a"] + video_encode_args("18") + \
           ["-c:a", "copy", "-movflags", "+faststart", out]
    proc = subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8", errors="replace")
    if proc.returncode != 0 or not os.path.isfile(out) or os.path.getsize(out) < 50_000:
        print(f"[cards] overlay failed: {proc.stderr.strip()[-400:]}", flush=True)
        return False
    return True
