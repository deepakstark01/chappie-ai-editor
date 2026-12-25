"""Signs for what people name: Instagram, YouTube, clips, comments, "like karo" ... appear at that word.
Used by the long edit (long_edit.py), the talking-head short (video_edit.py) and gaming shorts (editor.py)."""
import json
import os
import re
import subprocess
from typing import Dict, List, Tuple

from .video_edit import MOTION_DIR, _bare

FPS = 30
PIN = (700, 520)  # size of the drawing (motion/src/edit/Pin.tsx)


# places and things people talk about -> their sign, drawn by motion/src/edit/Pin.tsx
SOCIAL = {"instagram": r"insta(?:gram)?", "youtube": r"you ?tube", "facebook": r"facebook|fb", "whatsapp": r"whats ?app", "discord": r"discord", "twitch": r"twitch", "telegram": r"telegram",
          "tiktok": r"tik ?tok", "x": r"twitter", "clip": r"clips?|reels?|shorts",
          "like": r"like (?:kar|karo|karna|karke|button)", "share": r"share (?:kar|karo|karna|karke)", "subscribe": r"subscribe|bell icon"}
SIGNS = {"comment": r"comments?", "Clapperboard": r"trailers?"}


def signs(words: List[Dict], moments: List[Dict], end: float, footage: List[Dict] = []) -> List[Dict]:
    """Instagram, YouTube, clips, comments ... said by name get their sign at that word: several said together come one after the other.
    Free place: top right beside the head; while a card of data stands on the left, on that card. Never over another graphic."""
    text, starts = "", []
    for w in words:
        starts.append(len(text))
        text += _bare(w["text"]) + " "
    hits = []
    for table, group in ((SOCIAL, "social"), (SIGNS, "sign")):
        for key, rx in table.items():
            for h in re.finditer(rf"\b(?:{rx})\b", text, re.I):
                i = max(n for n, x in enumerate(starts) if x <= h.start())
                hits.append((words[i]["start"], group, key, i))
    hits.sort()
    out: List[Dict] = []
    k = 0
    while k < len(hits):
        t0, group, key, i = hits[k]
        together = [hits[k]]
        while group == "social" and k + 1 < len(hits) and hits[k + 1][1] == "social" and hits[k + 1][0] - together[-1][0] < 2.6 and len(together) < 4:
            k += 1
            if hits[k][2] not in [x[2] for x in together]:
                together.append(hits[k])
        k += 1
        named = any(x[2] in SOCIAL and x[2] != "clip" for x in together)
        t = round(max(0.0, t0 - 0.15) * FPS) / FPS
        if out and t < out[-1]["t"] + out[-1]["d"] + (0.3 if named else 6.0) or any(o["key"] == key and t - o["t"] < (20 if named or key == "comment" else 60) for o in out):
            continue
        card = next((m for m in moments if m["mode"] in ("fact", "kit") and m.get("place") != "full" and m["t"] + 1.5 <= t and together[-1][0] + 1.0 < m["t"] + m["d"]), None)
        if card and group != "social" or any(m is not card and m["t"] <= t < m["t"] + m["d"] for m in moments):
            continue
        if group == "sign" and key != "comment" and any(f["t"] - 0.6 < t < f["t"] + f["d"] for f in footage):
            continue  # the trailer itself is on the screen
        stop = min([m["t"] for m in moments if m["t"] > t] + [end])
        if card:
            stop = min(stop, card["t"] + card["d"] - 0.6)
        d = round(min(together[-1][0] - t + (1.9 if group == "social" else 2.4), stop - t - 0.05) * FPS) / FPS
        if d < 1.3:
            continue
        pin = {"t": t, "d": d, "key": key, "mode": "pin", "at": [82, 94] if card else [1190, 30],
               "props": {"kind": "panel" if card else "social" if group == "social" else "comment" if key == "comment" else "icon", "d": d, "accent": ("#FFD60A", "#4CC2FF")[len(out) % 2]}}
        if group == "social":
            pin["props"]["items"] = [{"id": x[2], "t": round(max(0.0, x[0] - 0.12 - t), 2)} for x in together]
        elif key != "comment":
            pin["props"]["icon"] = key
        out.append(pin)
        print(f"[signs] {t:.0f}s: {', '.join(x[2] for x in together)}", flush=True)
    return out


def _free(box: Tuple[float, ...], t: float, d: float, occ: List[tuple]) -> bool:
    x0, y0, x1, y1 = box
    return all(not (o[0] < t + d and t < o[1] and o[2] < x1 and x0 < o[4] and o[3] < y1 and y0 < o[5]) for o in occ)


def _wide(s: Dict) -> int:
    """Width of what is drawn in the middle of the sign's picture."""
    n, kind = len(s["props"].get("items") or []), s["props"]["kind"]
    return (150 if n > 2 else 190) * n + 28 * (n - 1) + 30 if n else 500 if kind == "comment" else 260


def for_short(words: List[Dict], duration: float, places: List[Tuple[int, int, float]], occ: List[tuple], work: str,
              blocked: List[Tuple[float, float]] = [], most: int = 3,
              head: Tuple[int, int, int] = ()) -> List[Dict]:
    """Signs of a vertical short, drawn and ready to lay over it: {"t", "d", "x", "y", "w", "file"}.
    `places`: (x, y, scale) to try in this order; `occ`: what else is on screen, (t0, t1, x0, y0, x1, y1, ...); `blocked`: times without signs.
    `head`: (left, right, width of the picture) of a head that fills the frame: the sign goes into the wider corner beside the hair."""
    said = [{"text": str(w.get("text") or w.get("word") or ""), "start": float(w["start"])} for w in words]
    found = signs(said, [{"mode": "", "t": a, "d": b - a} for a, b in blocked], duration - 0.3)
    out: List[Dict] = []
    for s in found:
        spots = list(places)
        if head:
            left, right, width = head
            vis, room = _wide(s), max(left, width - right) + 50
            k = min(0.8, room / vis)
            if k >= 0.42:
                x = 12 - (PIN[0] - vis) / 2 * k if left >= width - right else width - 12 - (PIN[0] + vis) / 2 * k
                spots.append((int(x), 40, k))
        for x, y, k in spots:
            if len(out) < most and _free((x, y, x + PIN[0] * k, y + PIN[1] * k), s["t"], s["d"], occ):
                out.append(dict(s, x=x, y=y, w=int(PIN[0] * k) // 2 * 2, file=os.path.join(work, f"sign_{len(out)}.mov")))
                break
    if not out:
        return []
    path = os.path.join(work, "signs.json")
    with open(path, "w", encoding="utf-8") as f:
        json.dump({"assets": work, "stills": False, "items": [{"id": "Pin", "file": s["file"], "props": s["props"]} for s in out]}, f)
    p = subprocess.run(["node", "render_long.mjs", path], cwd=MOTION_DIR, capture_output=True, text=True, encoding="utf-8", errors="replace")
    done = [s for s in out if f"DONE {s['file']}" in p.stdout or f"DONE {s['file'].replace(os.sep, '/')}" in p.stdout]
    if len(done) < len(out):
        print(f"[signs] {len(out) - len(done)} not drawn: {(p.stderr or p.stdout).strip()[-300:]}", flush=True)
    return done


def overlay(items: List[Dict], first: int, last: str) -> Tuple[str, str]:
    """(filter text starting with ";", name of the last picture); the files are inputs first, first + 1, ..."""
    g = ""
    for k, s in enumerate(items):
        g += (f";[{first + k}:v]setpts=PTS-STARTPTS+{s['t']:.4f}/TB,scale={s['w']}:-2[sg{k}]"
              f";[{last}][sg{k}]overlay={s['x']}:{s['y']}:format=auto:eof_action=pass[sgo{k}]")
        last = f"sgo{k}"
    return g, last
