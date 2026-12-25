"""Where the speaker's face is: tells a talking head from gameplay, and keeps graphics off the face."""
import os
from typing import Dict, List, Optional, Tuple

BIG_FACE = 0.17  # face height / frame height: a webcam overlay stays well below, a talking head above


def _sample(source: str, times: List[float]) -> Tuple[List[Tuple[float, Optional[tuple]]], int, int]:
    """[(time, (x, y, w, h) of the largest face or None)], frame width, frame height (upright, source pixels)."""
    import cv2  # type: ignore

    from ..config import FACE_MODEL_PATH

    if not (hasattr(cv2, "FaceDetectorYN") and os.path.isfile(FACE_MODEL_PATH)):
        return [], 0, 0
    cap = cv2.VideoCapture(source)
    out, W, H, yunet = [], 0, 0, None
    try:
        for t in times:
            cap.set(cv2.CAP_PROP_POS_MSEC, t * 1000)
            ok, frame = cap.read()
            if not ok:
                continue
            if yunet is None:
                H, W = frame.shape[:2]
                sc = 480.0 / max(W, H)
                dw, dh = int(W * sc), int(H * sc)
                yunet = cv2.FaceDetectorYN.create(FACE_MODEL_PATH, "", (dw, dh), 0.6, 0.3, 50)
            _, faces = yunet.detect(cv2.resize(frame, (dw, dh)))
            box = None
            if faces is not None and len(faces):
                box = tuple(float(v) / sc for v in max(faces, key=lambda f: f[2] * f[3])[:4])
            out.append((t, box))
    finally:
        cap.release()
    return out, W, H


def is_talking_head(source: str, start: float, end: float, samples: int = 10) -> bool:
    """A big face in most of the clip (a webcam in the corner of a game is much smaller)."""
    span = max(0.1, end - start)
    try:
        found, _, h = _sample(source, [start + span * (k + 0.5) / samples for k in range(samples)])
    except Exception as e:  # noqa: BLE001 - no OpenCV / unreadable file: treat it as gameplay
        print(f"[faces] detection failed: {str(e)[:120]}", flush=True)
        return False
    big = sum(1 for _, b in found if b and b[3] >= BIG_FACE * h)
    return bool(found) and big >= 0.6 * len(found)


def face_track(source: str, start: float, duration: float, size: Tuple[int, int], step: float = 0.5) -> List[tuple]:
    """Head area over time as (t0, t1, x0, y0, x1, y1, "face") in the short's time and output pixels,
    padded for hair, chin and the punch-in zoom. Source and output have the same shape (9:16)."""
    try:
        found, w, _ = _sample(source, [start + k * step for k in range(int(duration / step) + 1)])
    except Exception as e:  # noqa: BLE001
        print(f"[faces] track failed: {str(e)[:120]}", flush=True)
        return []
    if not w:
        return []
    k, out, last = size[0] / w, [], None
    for t, box in found:
        last = box or last  # a missed frame: the head is where it was
        if not last:
            continue
        x, y, bw, bh = (v * k for v in last)
        t0 = t - start
        out.append((t0 - step, t0 + step, max(0.0, x - 0.3 * bw), max(0.0, y - 0.5 * bh),
                    min(size[0], x + 1.3 * bw), min(size[1], y + 1.15 * bh), "face"))
    return out


def keyword_y(track: List[tuple], default: int) -> Optional[int]:
    """Line for the big keyword pop-ups above the head; None = no room there. No face found = `default`."""
    if not track:
        return default
    tops = sorted(b[3] for b in track)
    top = tops[len(tops) // 10]  # nearly the highest the head gets
    return int(max(150, top - 290)) if top >= 400 else None
