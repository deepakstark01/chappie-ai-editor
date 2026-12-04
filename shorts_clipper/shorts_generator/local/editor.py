"""Short-form editing layer: turns a highlight into a finished, "edited" short.

One ffmpeg pass per short:
  layout (facecam-on-top stack / blurred background / centre crop)
  + punch-in zoom on loud moments
  + word-by-word karaoke captions (Hinglish Roman or Devanagari)
  + hook title for the first seconds
  + progress bar, white flash intro
  + optional background music, ducked under the voice

Ported / adapted from MIT-licensed projects (see THIRD_PARTY_NOTICES.md):
  * OpenShorts (c) 2024 OpenShorts — karaoke ASS generation (subtitles.generate_ass),
    hook pill image (hooks.create_hook_image), camera inset geometry
    (camera_inset.inset_filtergraph), punch-in envelope (punch_in.py).
  * opensource-clipping (c) 2026 Muhammad Naufal Rizqullah — BGM ducking filter
    (studio/audio_bgm.build_bgm_filter), bounce-pop caption animation.
"""
import json
import os
import random
import re
import shutil
import subprocess
import tempfile
from typing import Dict, List, Optional, Tuple

import numpy as np

from ..config import (
    BGM_DIR,
    BGM_VOLUME,
    CAPTION_PRESET,
    CAPTION_SCRIPT,
    FACE_MODEL_PATH,
    HOOK_SECONDS,
)

OUT_W, OUT_H = 1080, 1920
FONT_DIR = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "..", "assets", "fonts"))
DEVANAGARI_RE = re.compile(r"[\u0900-\u097F]")
EMOJI_RE = re.compile("[\U0001F000-\U0001FAFF\u2600-\u27BF\uFE0F\u200D]+")

# ---------------------------------------------------------------------------
# Caption presets (OpenShorts CAPTION_PRESETS, re-tuned for PlayRes 1080x1920)
# ---------------------------------------------------------------------------
CAPTION_PRESETS = {
    # White uppercase Anton, active word yellow + pop. OpenShorts' default look.
    "default": {"font": "Anton", "size": 124, "color": "#FFFFFF", "active": "#FFE500",
                "outline": 8, "shadow": 3, "effect": "pop", "upper": True, "max_chars": 18},
    # Words appear as they are spoken (Hormozi).
    "hormozi": {"font": "Montserrat ExtraBold", "size": 96, "color": "#FFFFFF", "active": "#FFE500",
                "outline": 7, "shadow": 3, "effect": "pop", "upper": True, "max_chars": 12, "reveal": True},
    # Solid box behind the active word (CapCut / Submagic).
    "pill": {"font": "Montserrat ExtraBold", "size": 92, "color": "#FFFFFF", "active": "#7C3AED",
             "outline": 5, "shadow": 0, "effect": "highlight", "upper": True, "max_chars": 12},
    # One big word at a time, bounce (opensource-clipping style).
    "oneword": {"font": "Anton", "size": 170, "color": "#FFFFFF", "active": "#FFE500",
                "outline": 8, "shadow": 3, "effect": "bounce", "upper": True, "max_chars": 1},
}
FONT_FILES = {
    "Anton": "Anton-Regular.ttf",
    "Montserrat ExtraBold": "Montserrat-ExtraBold.ttf",
    "Mukta ExtraBold": "Mukta-ExtraBold.ttf",
}


def _run(cmd: List[str], **kw) -> subprocess.CompletedProcess:
    return subprocess.run(cmd, check=True, **kw)


def _probe_size(path: str) -> Tuple[int, int, float]:
    out = subprocess.run(
        ["ffprobe", "-v", "error", "-select_streams", "v:0", "-show_entries",
         "stream=width,height,avg_frame_rate", "-of", "json", path],
        capture_output=True, text=True, check=True,
    ).stdout
    s = json.loads(out)["streams"][0]
    num, _, den = str(s.get("avg_frame_rate", "30/1")).partition("/")
    fps = float(num) / float(den or 1) if float(den or 1) else 30.0
    return int(s["width"]), int(s["height"]), fps or 30.0


# ---------------------------------------------------------------------------
# Words: whisper.cpp word timestamps for the clip, optional Hinglish romanisation
# ---------------------------------------------------------------------------
def clip_words(source: str, start: float, end: float, language: Optional[str]) -> List[Dict]:
    """Word-level timestamps (relative to `start`) via whisper.cpp -ml 1 on just this clip."""
    from ..config import WHISPER_CPP_BIN, WHISPER_CPP_MODEL, WHISPER_CPP_THREADS, WHISPER_LANGUAGE

    if not (os.path.isfile(WHISPER_CPP_BIN) and os.path.isfile(WHISPER_CPP_MODEL)):
        return []
    with tempfile.TemporaryDirectory(prefix="words_") as tmp:
        wav = os.path.join(tmp, "a.wav")
        _run(["ffmpeg", "-y", "-loglevel", "error", "-ss", f"{start:.3f}", "-i", source,
              "-t", f"{end - start:.3f}", "-vn", "-ac", "1", "-ar", "16000", "-c:a", "pcm_s16le", wav])
        base = os.path.join(tmp, "w")
        _run([WHISPER_CPP_BIN, "-m", WHISPER_CPP_MODEL, "-f", wav,
              "-l", language or WHISPER_LANGUAGE or "auto", "-t", str(WHISPER_CPP_THREADS),
              "-mc", "0", "-ml", "1", "-sow", "-oj", "-of", base, "-np"],
             stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        with open(base + ".json", encoding="utf-8", errors="replace") as f:
            data = json.load(f)
    words = []
    for item in data.get("transcription", []):
        text = (item.get("text") or "").strip()
        if not text or text.startswith(("[", "(")) or "\ufffd" in text:
            continue
        off = item.get("offsets") or {}
        s, e = off.get("from", 0) / 1000.0, off.get("to", 0) / 1000.0
        if e <= s:
            e = s + 0.12
        words.append({"word": text, "start": s, "end": e})
    return words


def romanize_words(words: List[Dict]) -> List[Dict]:
    """Devanagari → casual Hinglish Roman, word for word (Gemma via Ollama). Keeps timing."""
    if not words or not any(DEVANAGARI_RE.search(w["word"]) for w in words):
        return words
    from .llm import call_local_llm

    out = [dict(w) for w in words]
    for i in range(0, len(words), 60):
        chunk = [w["word"] for w in words[i:i + 60]]
        prompt = (
            "Transliterate each Hindi word into casual Hinglish (Roman/Latin script) the way Indian "
            "YouTubers write it (e.g. मुझे→mujhe, पता→pata, नहीं→nahi, भाई→bhai, यार→yaar). "
            "English words written in Devanagari go back to their normal English spelling "
            "(बट→but, गेम→game). Words already in Latin script stay as they are. "
            "Return JSON {\"words\": [...]} with EXACTLY the same number of items, in the same order.\n"
            f"Input ({len(chunk)} words): {json.dumps(chunk, ensure_ascii=False)}"
        )
        try:
            roman = json.loads(call_local_llm(prompt)).get("words", [])
        except Exception:
            roman = []
        if len(roman) == len(chunk):
            for j, r in enumerate(roman):
                if isinstance(r, str) and r.strip():
                    out[i + j]["word"] = r.strip()
        else:
            print(f"[edit] romanize: got {len(roman)} words for {len(chunk)}, keeping Devanagari for this part", flush=True)
    return out


# ---------------------------------------------------------------------------
# Facecam detection (static webcam overlay on gameplay)
# ---------------------------------------------------------------------------
def detect_facecam(source: str, start: float, end: float, samples: int = 12) -> Optional[Tuple[int, int, int, int]]:
    """Find a streamer's webcam overlay: a face that stays put across frames, then the
    overlay's rectangle from edges that stay put while the game moves.

    Returns (x, y, w, h) in source pixels, or None if there is no facecam.
    """
    try:
        import cv2  # type: ignore
    except ImportError:
        return None
    if not (hasattr(cv2, "FaceDetectorYN") and os.path.isfile(FACE_MODEL_PATH)):
        return None

    cap = cv2.VideoCapture(source)
    if not cap.isOpened():
        return None
    src_w = int(cap.get(cv2.CAP_PROP_FRAME_WIDTH))
    src_h = int(cap.get(cv2.CAP_PROP_FRAME_HEIGHT))
    scale = 640.0 / src_w
    dw, dh = 640, int(round(src_h * scale))
    yunet = cv2.FaceDetectorYN.create(FACE_MODEL_PATH, "", (dw, dh), 0.6, 0.3, 50)

    faces_per_frame, grays = [], []
    for t in np.linspace(start + 0.5, max(start + 0.6, end - 0.5), samples):
        cap.set(cv2.CAP_PROP_POS_MSEC, float(t) * 1000)
        ok, frame = cap.read()
        if not ok:
            continue
        small = cv2.resize(frame, (dw, dh))
        _, faces = yunet.detect(small)
        faces_per_frame.append([] if faces is None else [f[:4] for f in faces])
        grays.append(cv2.cvtColor(small, cv2.COLOR_BGR2GRAY).astype(np.float32))
    cap.release()
    if len(grays) < 4:
        return None

    # A facecam face sits in the same place in most frames; game characters move.
    all_faces = [f for fr in faces_per_frame for f in fr]
    best, best_hits = None, 0
    for f in all_faces:
        cx, cy = f[0] + f[2] / 2, f[1] + f[3] / 2
        hits = sum(
            any(abs((g[0] + g[2] / 2) - cx) < f[2] * 0.6 and abs((g[1] + g[3] / 2) - cy) < f[3] * 0.6 for g in fr)
            for fr in faces_per_frame
        )
        if hits > best_hits:
            best, best_hits = f, hits
    if best is None or best_hits < max(3, int(0.6 * len(faces_per_frame))):
        return None
    fx, fy, fw, fh = [float(v) for v in best]
    # The webcam is an overlay in a corner/side, not the middle of the game.
    if dw * 0.3 < fx + fw / 2 < dw * 0.7 and dh * 0.3 < fy + fh / 2 < dh * 0.7:
        return None

    # The overlay border is a persistent straight edge with a still picture (webcam) on
    # one side and the moving game on the other. Score candidate lines by both.
    std = np.stack(grays).std(axis=0)
    gx = np.mean([np.abs(cv2.Sobel(g, cv2.CV_32F, 1, 0, ksize=3)) for g in grays], axis=0)
    gy = np.mean([np.abs(cv2.Sobel(g, cv2.CV_32F, 0, 1, ksize=3)) for g in grays], axis=0)
    r0, r1 = max(0, int(fy - 0.5 * fh)), min(dh, int(fy + 1.8 * fh))
    c0, c1 = max(0, int(fx - 0.8 * fw)), min(dw, int(fx + 1.8 * fw))
    col_edge, row_edge = gx[r0:r1].mean(axis=0), gy[:, c0:c1].mean(axis=1)
    col_std, row_std = std[r0:r1].mean(axis=0), std[:, c0:c1].mean(axis=1)

    def border(edge, var, lo, hi, outward, frame_edge, fallback):
        """Best line in [lo, hi); outward=+1 means the game lies at higher indexes."""
        n = len(edge)
        lo, hi = max(0, lo), min(n, hi)
        best, best_score = None, 0.0
        for c in range(lo, hi):
            a, b = (c - 6, c - 1) if outward > 0 else (c + 2, c + 7)   # inside
            o1, o2 = (c + 2, c + 7) if outward > 0 else (c - 6, c - 1)  # outside
            if min(a, o1) < 0 or max(b, o2) > n:
                continue
            contrast = float(var[o1:o2].mean() - var[a:b].mean())
            score = float(edge[c]) * max(0.0, contrast)
            if contrast > 6 and score > best_score:
                best, best_score = c, score
        if best is not None:
            return best
        # No border found: the overlay probably runs to the frame edge, if the face is close to it.
        return frame_edge if abs(fallback - frame_edge) < 0.25 * n else fallback

    left = border(col_edge, col_std, int(fx - 3 * fw), int(fx - 0.1 * fw), -1, 0, max(0, int(fx - 1.2 * fw)))
    right = border(col_edge, col_std, int(fx + 1.1 * fw), int(fx + 4 * fw), +1, dw, min(dw, int(fx + 2.2 * fw)))
    top = border(row_edge, row_std, int(fy - 2.5 * fh), int(fy - 0.1 * fh), -1, 0, max(0, int(fy - 0.9 * fh)))
    bottom = border(row_edge, row_std, int(fy + 1.1 * fh), int(fy + 3.5 * fh), +1, dh, min(dh, int(fy + 2.4 * fh)))

    x, y = int(left / scale), int(top / scale)
    w, h = int((right - left) / scale), int((bottom - top) / scale)
    if w < 40 or h < 40 or w > src_w * 0.6 or h > src_h * 0.7:
        return None
    return x - x % 2, y - y % 2, w - w % 2, h - h % 2


# ---------------------------------------------------------------------------
# Punch-in zoom (OpenShorts punch_in.py: loud beats → short eased push)
# ---------------------------------------------------------------------------
PUNCH_ZOOM, RISE, HOLD, FALL = 1.12, 0.25, 1.30, 0.55


def emphasis_times(source: str, start: float, end: float, min_gap: float = 12.0,
                   prominence: float = 0.6, skip_first: float = 2.0) -> List[float]:
    """Seconds (relative to clip) where loudness jumps well above the clip's baseline."""
    try:
        raw = subprocess.run(
            ["ffmpeg", "-v", "error", "-ss", f"{start:.3f}", "-i", source, "-t", f"{end - start:.3f}",
             "-vn", "-ac", "1", "-ar", "8000", "-f", "s16le", "-"],
            capture_output=True, check=True,
        ).stdout
    except subprocess.CalledProcessError:
        return []
    pcm = np.frombuffer(raw, dtype=np.int16).astype(np.float32)
    win = 1600  # 0.2 s at 8 kHz
    n = len(pcm) // win
    if n < 5:
        return []
    rms = np.sqrt((pcm[: n * win].reshape(n, win) ** 2).mean(axis=1))
    base, peak = float(np.median(rms)), float(rms.max())
    if peak - base < 1e-3:
        return []
    thr = base + (peak - base) * prominence
    times, last = [], -1e9
    for i, v in enumerate(rms):
        t = i * 0.2
        if t >= skip_first and v >= thr and t - last >= min_gap and t < (end - start) - 1.0:
            times.append(round(t, 2))
            last = t
    return times


def _zoom_expr(beats: List[float]) -> str:
    if not beats:
        return "1"
    parts = []
    for b in beats:
        parts.append(
            f"if(between(t,{b:.2f},{b + RISE:.2f}),(t-{b:.2f})/{RISE},"
            f"if(between(t,{b + RISE:.2f},{b + RISE + HOLD:.2f}),1,"
            f"if(between(t,{b + RISE + HOLD:.2f},{b + RISE + HOLD + FALL:.2f}),"
            f"1-(t-{b + RISE + HOLD:.2f})/{FALL},0)))"
        )
    amount = parts[0]
    for p in parts[1:]:
        amount = f"max({amount},{p})"
    return f"(1+{PUNCH_ZOOM - 1:.3f}*{amount})"


def _zoomed(w: int, h: int, zexpr: str) -> str:
    """scale up per frame by zexpr, then crop back to w x h around the centre."""
    if zexpr == "1":
        return f"scale={w}:{h}"
    return (f"scale=w='trunc({w}*{zexpr}/2)*2':h='trunc({h}*{zexpr}/2)*2':eval=frame,"
            f"crop={w}:{h}")


# ---------------------------------------------------------------------------
# Layouts
# ---------------------------------------------------------------------------
def stack_layout(src_w: int, src_h: int, cam: Tuple[int, int, int, int], zexpr: str) -> Tuple[str, Dict]:
    """Facecam band on top (its own aspect, max 40%), centre-cropped gameplay below.

    Camera geometry from OpenShorts camera_inset.inset_filtergraph (widen the crop to
    the band's aspect so faces are never stretched)."""
    cx, cy, cw, ch = cam
    cam_h = int(round(OUT_W * ch / float(cw)))
    cam_h = max(int(OUT_H * 0.30), min(cam_h, int(OUT_H * 0.40)))
    cam_h -= cam_h % 2
    band_aspect = OUT_W / float(cam_h)
    if cw / float(ch) < band_aspect:
        want = min(src_w, int(round(ch * band_aspect)))
        cx, cw = int(round(cx + cw / 2 - want / 2)), want
    else:
        want = min(src_h, int(round(cw / band_aspect)))
        cy, ch = int(round(cy + ch / 2 - want / 2)), want
    cx, cy = max(0, min(cx, src_w - cw)), max(0, min(cy, src_h - ch))
    cx, cy, cw, ch = cx - cx % 2, cy - cy % 2, cw - cw % 2, ch - ch % 2

    game_h = OUT_H - cam_h
    gw = int(round(src_h * OUT_W / float(game_h)))
    gw = min(src_w, gw - gw % 2)
    gx = (src_w - gw) // 2
    # If the centre crop would swallow the webcam, slide away from it.
    cam_mid = cam[0] + cam[2] / 2
    if gx < cam[0] + cam[2] and cam[0] < gx + gw:
        gx = min(src_w - gw, cam[0] + cam[2]) if cam_mid < src_w / 2 else max(0, cam[0] - gw)
    graph = (
        f"[0:v]split=2[g][c];"
        f"[c]crop={cw}:{ch}:{cx}:{cy},scale={OUT_W}:{cam_h},setsar=1[cam];"
        f"[g]crop={gw}:{src_h}:{gx}:0,{_zoomed(OUT_W, game_h, zexpr)},setsar=1[game];"
        f"[cam][game]vstack[base]"
    )
    return graph, {"caption_y": cam_h + int(game_h * 0.62), "hook_y": cam_h + 50}


def blur_layout(src_w: int, src_h: int, zexpr: str) -> Tuple[str, Dict]:
    fg_h = int(round(OUT_W * src_h / float(src_w)))
    fg_h = min(OUT_H, fg_h - fg_h % 2)
    top = (OUT_H - fg_h) // 2
    graph = (
        f"[0:v]split=2[bg][fg];"
        f"[bg]scale={OUT_W}:{OUT_H}:force_original_aspect_ratio=increase,crop={OUT_W}:{OUT_H},boxblur=25:3[bgb];"
        f"[fg]{_zoomed(OUT_W, fg_h, zexpr)}[fgs];"
        f"[bgb][fgs]overlay=0:{top},setsar=1[base]"
    )
    return graph, {"caption_y": min(OUT_H - 380, top + fg_h + 170), "hook_y": max(80, top - 330)}


def center_layout(src_w: int, src_h: int, zexpr: str) -> Tuple[str, Dict]:
    r = OUT_W / OUT_H
    graph = (f"[0:v]crop='min(iw,ih*{r:.6f})':'min(ih,iw/{r:.6f})',"
             f"{_zoomed(OUT_W, OUT_H, zexpr)},setsar=1[base]")
    return graph, {"caption_y": int(OUT_H * 0.70), "hook_y": int(OUT_H * 0.12)}


def vertical_layout(zexpr: str) -> Tuple[str, Dict]:
    """Input is already 9:16 (e.g. face-tracked render)."""
    return (f"[0:v]{_zoomed(OUT_W, OUT_H, zexpr)},setsar=1[base]",
            {"caption_y": int(OUT_H * 0.70), "hook_y": int(OUT_H * 0.12)})


# ---------------------------------------------------------------------------
# Captions: karaoke ASS (OpenShorts generate_ass, PlayRes = output pixels)
# ---------------------------------------------------------------------------
def _ass_color(hex_color: str, alpha: int = 0) -> str:
    h = hex_color.lstrip("#")
    return f"&H{alpha:02X}{h[4:6]}{h[2:4]}{h[0:2]}".upper()


def _inline_color(hex_color: str) -> str:
    h = hex_color.lstrip("#")
    return f"&H{h[4:6]}{h[2:4]}{h[0:2]}&".upper()


def _ass_time(s: float) -> str:
    s = max(0.0, s)
    cs = int(round(s * 100))
    return f"{cs // 360000}:{(cs // 6000) % 60:02d}:{(cs // 100) % 60:02d}.{cs % 100:02d}"


def _esc(text: str) -> str:
    return str(text).replace("\\", "/").replace("{", "(").replace("}", ")").replace("\n", " ")


def _measure(font_name: str, size: int):
    try:
        from PIL import ImageFont

        f = ImageFont.truetype(os.path.join(FONT_DIR, FONT_FILES[font_name]), size)
        return lambda text: f.getlength(text)
    except Exception:
        return lambda text: len(text) * size * 0.55


def _blocks(words: List[Dict], max_chars: int, max_dur: float, fits) -> List[List[Dict]]:
    blocks, cur = [], []
    for w in words:
        if cur:
            text_len = sum(len(x["word"]) + 1 for x in cur) + len(w["word"])
            gap = w["start"] - cur[-1]["end"]
            if (text_len > max_chars or w["end"] - cur[0]["start"] > max_dur or gap > 0.8
                    or not fits([x["word"] for x in cur] + [w["word"]])):
                blocks.append(cur)
                cur = []
        cur.append(w)
    if cur:
        blocks.append(cur)
    return blocks


def write_captions(words: List[Dict], path: str, y: int, preset_name: str) -> bool:
    if not words:
        return False
    p = dict(CAPTION_PRESETS.get(preset_name, CAPTION_PRESETS["default"]))
    if any(DEVANAGARI_RE.search(w["word"]) for w in words):
        # Latin display fonts have no Devanagari glyphs; Mukta does, and has no uppercase.
        p.update(font="Mukta ExtraBold", upper=False, size=int(p["size"] * 0.8))
    font, size, upper = p["font"], p["size"], p["upper"]
    measure = _measure(font, size)
    budget = OUT_W * 0.88 - 2 * p["outline"]
    show = (lambda s: s.upper()) if upper else (lambda s: s)

    def fits(ws):
        return len(ws) < 2 or measure(show(" ".join(ws))) * 1.1 <= budget

    blocks = _blocks(words, p["max_chars"], 1.6, fits)
    hi = _inline_color(p["active"])
    effect = p["effect"]
    if effect == "pop":
        active = f"{{\\c{hi}\\fscx90\\fscy90\\t(0,110,\\fscx112\\fscy112)}}"
    elif effect == "bounce":  # opensource-clipping bounce_pop: 70% → 115% → 100%
        active = f"{{\\c{hi}\\fscx70\\fscy70\\t(0,80,\\fscx115\\fscy115)\\t(80,150,\\fscx100\\fscy100)}}"
    elif effect == "highlight":
        active = "{\\rActive}"
    else:
        active = f"{{\\c{hi}}}"

    margin_v = max(40, OUT_H - y)
    styles = (
        f"Style: Default,{font},{size},{_ass_color(p['color'])},{_ass_color(p['color'])},"
        f"&H00000000,&H80000000,1,0,0,0,100,100,0,0,1,{p['outline']},{p['shadow']},2,40,40,{margin_v},1\n"
    )
    if effect == "highlight":
        pad = max(6, size // 7)
        styles += (f"Style: Active,{font},{size},&H00FFFFFF,&H00FFFFFF,{_ass_color(p['active'])},"
                   f"{_ass_color(p['active'])},1,0,0,0,100,100,0,0,3,{pad},0,2,40,40,{margin_v},1\n")
    header = (
        "[Script Info]\nScriptType: v4.00+\n"
        f"PlayResX: {OUT_W}\nPlayResY: {OUT_H}\nWrapStyle: 2\nScaledBorderAndShadow: yes\n\n"
        "[V4+ Styles]\nFormat: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, "
        "BackColour, Bold, Italic, Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, "
        "Outline, Shadow, Alignment, MarginL, MarginR, MarginV, Encoding\n"
        f"{styles}\n[Events]\nFormat: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text\n"
    )
    events = []
    for block in blocks:
        for i, w in enumerate(block):
            s = block[0]["start"] if i == 0 else w["start"]
            e = block[i + 1]["start"] if i < len(block) - 1 else block[-1]["end"] + 0.15
            if e <= s:
                continue
            parts = []
            for j, o in enumerate(block):
                t = _esc(show(o["word"]))
                if j == i:
                    parts.append(f"{active}{t}{{\\r}}")
                elif p.get("reveal") and j > i:
                    parts.append(f"{{\\alpha&HFF&}}{t}{{\\r}}")
                else:
                    parts.append(t)
            events.append(f"Dialogue: 0,{_ass_time(s)},{_ass_time(e)},Default,,0,0,0,,{' '.join(parts)}")
    with open(path, "w", encoding="utf-8-sig") as f:
        f.write(header + "\n".join(events) + "\n")
    return bool(events)


# ---------------------------------------------------------------------------
# Hook title image (OpenShorts hooks "pill" style: one white rounded box per line)
# ---------------------------------------------------------------------------
def make_hook_image(text: str, path: str) -> Optional[Tuple[int, int]]:
    from PIL import Image, ImageDraw, ImageFont

    text = " ".join(str(text or "").split())
    if not text:
        return None
    font_file = "Mukta-ExtraBold.ttf" if DEVANAGARI_RE.search(text) else "Montserrat-ExtraBold.ttf"
    size = 66
    font = ImageFont.truetype(os.path.join(FONT_DIR, font_file), size)
    emoji_font = None
    seg = r"C:\Windows\Fonts\seguiemj.ttf"
    if EMOJI_RE.search(text):
        if os.path.isfile(seg):
            emoji_font = ImageFont.truetype(seg, int(size * 0.9))
        else:
            text = EMOJI_RE.sub("", text).strip()

    def runs(s: str):
        out, cur, cur_emoji = [], "", None
        for ch in s:
            is_e = bool(EMOJI_RE.match(ch)) and emoji_font is not None
            if cur and is_e != cur_emoji:
                out.append((cur, cur_emoji))
                cur = ""
            cur += ch
            cur_emoji = is_e
        if cur:
            out.append((cur, cur_emoji))
        return out

    probe = ImageDraw.Draw(Image.new("RGBA", (1, 1)))

    def width(s: str) -> float:
        return sum(probe.textlength(r, font=emoji_font if e else font) for r, e in runs(s))

    max_w = OUT_W * 0.86 - 2 * int(size * 0.48)
    lines, cur = [], []
    for word in text.split():
        if cur and width(" ".join(cur + [word])) > max_w:
            lines.append(" ".join(cur))
            cur = []
        cur.append(word)
    if cur:
        lines.append(" ".join(cur))
    lines = lines[:3]

    pad_x, pad_y, radius = int(size * 0.48), int(size * 0.26), int(size * 0.36)
    top, bottom = probe.textbbox((0, 0), "AgjpqyÁ", font=font)[1::2]
    line_h = (bottom - top) + 2 * pad_y
    widths = [int(width(ln)) for ln in lines]
    cw, chh = max(widths) + 2 * pad_x + 20, line_h * len(lines) + 20
    img = Image.new("RGBA", (cw, chh), (0, 0, 0, 0))
    draw = ImageDraw.Draw(img)
    for i, (ln, w) in enumerate(zip(lines, widths)):
        bw = w + 2 * pad_x
        x0, y0 = (cw - bw) // 2, 10 + i * line_h
        draw.rounded_rectangle([x0, y0, x0 + bw, y0 + line_h - 4], radius=radius, fill=(255, 255, 255, 250))
        x = x0 + pad_x
        for r, is_e in runs(ln):
            f = emoji_font if is_e else font
            draw.text((x, y0 + pad_y - top), r, font=f, fill=(0, 0, 0), embedded_color=bool(is_e))
            x += probe.textlength(r, font=f)
    img.save(path)
    return cw, chh


# ---------------------------------------------------------------------------
# Background music (opensource-clipping audio_bgm: random track + sidechain ducking)
# ---------------------------------------------------------------------------
def pick_bgm() -> Optional[str]:
    if not os.path.isdir(BGM_DIR):
        return None
    tracks = []
    for root, _dirs, files in os.walk(BGM_DIR):
        tracks += [os.path.join(root, f) for f in files if f.lower().endswith((".mp3", ".m4a", ".wav", ".ogg"))]
    return random.choice(tracks) if tracks else None


def bgm_filter(voice: str, music: str, volume: float) -> str:
    return (
        f"{voice}aformat=sample_fmts=fltp:sample_rates=48000:channel_layouts=stereo,volume=1.15[voc];"
        f"{music}aformat=sample_fmts=fltp:sample_rates=48000:channel_layouts=stereo,volume={volume}[bgm];"
        f"[voc]asplit=2[voc_sc][voc_mix];"
        f"[bgm][voc_sc]sidechaincompress=threshold=0.08:ratio=5.0:attack=100:release=1000[bgm_d];"
        f"[voc_mix][bgm_d]amix=inputs=2:duration=first:normalize=0[aout]"
    )


# ---------------------------------------------------------------------------
# The render
# ---------------------------------------------------------------------------
def render_short(
    source: str,
    start: float,
    end: float,
    out_path: str,
    title: str = "",
    layout: str = "auto",
    language: Optional[str] = None,
    words: Optional[List[Dict]] = None,
    caption_preset: Optional[str] = None,
    caption_script: Optional[str] = None,
    punch_in: bool = True,
    music: bool = True,
) -> Dict:
    """Edit one short in a single ffmpeg pass. Returns what was applied."""
    duration = end - start
    src_w, src_h, _fps = _probe_size(source)
    applied: Dict = {}

    # 1. words → captions
    if words is None:
        words = clip_words(source, start, end, language)
    script = (caption_script or CAPTION_SCRIPT or "roman").lower()
    if words and script == "roman":
        words = romanize_words(words)
    applied["caption_words"] = len(words)

    # 2. punch-in beats
    beats = emphasis_times(source, start, end) if punch_in else []
    applied["punch_ins"] = beats
    zexpr = _zoom_expr(beats)

    # 3. layout
    vertical = src_h > src_w
    cam = None
    if not vertical and layout in ("auto", "stack"):
        cam = detect_facecam(source, start, end)
    if vertical:
        graph, pos = vertical_layout(zexpr)
        applied["layout"] = "vertical"
    elif cam:
        graph, pos = stack_layout(src_w, src_h, cam, zexpr)
        applied["layout"] = f"stack (facecam {cam})"
    elif layout == "center":
        graph, pos = center_layout(src_w, src_h, zexpr)
        applied["layout"] = "center"
    else:
        graph, pos = blur_layout(src_w, src_h, zexpr)
        applied["layout"] = "blur"

    work = tempfile.mkdtemp(prefix="edit_")
    try:
        # libass on Windows: keep the subtitle + fonts paths relative to ffmpeg's cwd
        # (absolute "C:\..." paths need fragile escaping inside a filtergraph).
        shutil.copytree(FONT_DIR, os.path.join(work, "fonts"))
        has_caps = write_captions(words, os.path.join(work, "subs.ass"), pos["caption_y"],
                                  caption_preset or CAPTION_PRESET)
        hook = make_hook_image(title, os.path.join(work, "hook.png")) if title else None
        track = pick_bgm() if music else None
        applied.update(captions=has_caps, hook=bool(hook), music=os.path.basename(track) if track else None)

        inputs = ["-ss", f"{start:.3f}", "-t", f"{duration:.3f}", "-i", os.path.abspath(source)]
        idx = 1
        hook_idx = bar_idx = music_idx = None
        if hook:
            inputs += ["-loop", "1", "-t", f"{duration:.3f}", "-i", "hook.png"]
            hook_idx, idx = idx, idx + 1
        inputs += ["-f", "lavfi", "-i", f"color=c=0xFFE500:s={OUT_W}x12:r=30:d={duration:.3f}"]
        bar_idx, idx = idx, idx + 1
        if track:
            inputs += ["-stream_loop", "-1", "-i", track]
            music_idx, idx = idx, idx + 1

        chain = graph
        last = "base"
        if has_caps:
            chain += f";[{last}]ass=subs.ass:fontsdir=fonts[cap]"
            last = "cap"
        if hook:
            hs = min(HOOK_SECONDS, duration)
            chain += (f";[{hook_idx}:v]format=rgba,fade=out:st={max(0.0, hs - 0.3):.2f}:d=0.3:alpha=1[hk]"
                      f";[{last}][hk]overlay=x=(W-w)/2:y={pos['hook_y']}:enable='lte(t,{hs:.2f})'[hooked]")
            last = "hooked"
        chain += (f";[{last}][{bar_idx}:v]overlay=x='-w+w*t/{duration:.3f}':y=H-12:shortest=1,"
                  f"fade=in:st=0:d=0.25:color=white,format=yuv420p[v]")
        maps = ["-map", "[v]"]
        if track:
            chain += ";" + bgm_filter("[0:a]", f"[{music_idx}:a]", BGM_VOLUME)
            maps += ["-map", "[aout]"]
        else:
            maps += ["-map", "0:a:0?"]

        cmd = (["ffmpeg", "-y", "-loglevel", "error"] + inputs +
               ["-filter_complex", chain] + maps +
               ["-t", f"{duration:.3f}", "-c:v", "libx264", "-preset", "fast", "-crf", "20",
                "-c:a", "aac", "-b:a", "160k", "-movflags", "+faststart", os.path.abspath(out_path)])
        proc = subprocess.run(cmd, cwd=work, capture_output=True, text=True, encoding="utf-8", errors="replace")
        if proc.returncode != 0:
            raise RuntimeError("ffmpeg edit failed: " + proc.stderr.strip()[-800:])
    finally:
        shutil.rmtree(work, ignore_errors=True)
    return applied
