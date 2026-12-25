"""Local clipping: ffmpeg cut + vertical reframe, then the editing layer (editor.py).

Crop modes (CROP_MODE in .env or --crop):
  * auto   — facecam band on top + gameplay below when a webcam overlay is found,
             otherwise blur. (default)
  * stack  — same as auto.
  * blur   — whole 16:9 frame centred, blurred copy of it fills the background.
             Nothing is cut off; best for gameplay / screen content.
  * center — plain centre crop to the target ratio.
  * face   — slide the crop window to follow the largest face (YuNet in
             OpenCV ≥ 4.8/5.x, Haar cascade on older OpenCV). Best for
             podcasts / talking heads.
  * raw    — only the cut: original frame, no crop, captions or effects,
             for editing by hand.
"""
import json
import os
import re
import shutil
import subprocess
import tempfile
from typing import Callable, Dict, List, Optional, Tuple

from ..config import AUDIO_BITRATE, CROP_MODE, EDIT_ENABLED, FACE_MODEL_PATH, LOCAL_OUTPUT_DIR, VIDEO_CRF, VIDEO_PRESET

CROP_MODES = ("auto", "stack", "blur", "center", "face", "raw", "pro")
RAW_CRF = "16"  # raw clips are encoded again after the manual edit, so keep more quality
OUT_WIDTH = 1080  # Shorts / Reels / TikTok render width


def _ratio(aspect_ratio: str) -> float:
    """Parse '9:16' → 9/16, '1:1' → 1.0."""
    try:
        w, h = aspect_ratio.split(":")
        return float(w) / float(h)
    except (ValueError, ZeroDivisionError):
        return 9.0 / 16.0


def _out_size(aspect_ratio: str) -> Tuple[int, int]:
    r = _ratio(aspect_ratio)
    h = int(round(OUT_WIDTH / r))
    return OUT_WIDTH, h - (h % 2)


def _encode_args(crf: str = VIDEO_CRF) -> List[str]:
    return [
        "-c:v", "libx264", "-preset", VIDEO_PRESET, "-crf", crf, "-profile:v", "high", "-pix_fmt", "yuv420p",
        "-c:a", "aac", "-b:a", AUDIO_BITRATE, "-movflags", "+faststart",
    ]


def _cut_and_filter(
    source_path: str, start: float, end: float, out_path: str, vf: Optional[str] = None,
    crf: str = VIDEO_CRF,
) -> str:
    """ffmpeg input-seek to start, take (end - start), optionally apply a filter graph.

    -ss before -i seeks by keyframe index instead of decoding everything up to
    `start` (minutes saved per clip on multi-hour streams); re-encoding keeps
    the cut frame-accurate.
    """
    source_path = os.path.abspath(os.path.expanduser(source_path))
    out_path = os.path.abspath(os.path.expanduser(out_path))
    cmd = [
        "ffmpeg", "-y", "-loglevel", "error",
        "-ss", f"{start:.3f}",
        "-i", source_path,
        "-t", f"{end - start:.3f}",
    ]
    if vf:
        cmd += ["-filter_complex", vf]
    cmd += _encode_args(crf) + [out_path]
    subprocess.run(cmd, check=True)
    return out_path


def _blur_filter(aspect_ratio: str) -> str:
    w, h = _out_size(aspect_ratio)
    return (
        f"[0:v]split=2[bg][fg];"
        f"[bg]scale={w}:{h}:force_original_aspect_ratio=increase,crop={w}:{h},boxblur=25:3[bgb];"
        f"[fg]scale={w}:{h}:force_original_aspect_ratio=decrease[fgs];"
        f"[bgb][fgs]overlay=(W-w)/2:(H-h)/2,setsar=1"
    )


def _center_filter(aspect_ratio: str) -> str:
    w, h = _out_size(aspect_ratio)
    r = _ratio(aspect_ratio)
    return (
        f"[0:v]crop='min(iw,ih*{r:.6f})':'min(ih,iw/{r:.6f})',"
        f"scale={w}:{h},setsar=1"
    )


def _make_face_detector(cv2, src_w: int, src_h: int) -> Callable:
    """Return detect(frame) -> list of (x, y, w, h). Falls back to 'no faces' (centre crop)."""
    # Detect on a downscaled frame for speed; boxes are scaled back up.
    scale = min(1.0, 640.0 / max(src_w, 1))
    det_w, det_h = max(1, int(src_w * scale)), max(1, int(src_h * scale))

    if hasattr(cv2, "FaceDetectorYN") and os.path.isfile(FACE_MODEL_PATH):
        yunet = cv2.FaceDetectorYN.create(FACE_MODEL_PATH, "", (det_w, det_h), 0.7, 0.3, 50)

        def detect(frame):
            small = cv2.resize(frame, (det_w, det_h))
            _, faces = yunet.detect(small)
            if faces is None:
                return []
            return [tuple(int(v / scale) for v in f[:4]) for f in faces]

        return detect

    if hasattr(cv2, "CascadeClassifier"):
        cascade = cv2.CascadeClassifier(cv2.data.haarcascades + "haarcascade_frontalface_default.xml")

        def detect(frame):
            gray = cv2.cvtColor(cv2.resize(frame, (det_w, det_h)), cv2.COLOR_BGR2GRAY)
            found = cascade.detectMultiScale(gray, scaleFactor=1.1, minNeighbors=5, minSize=(30, 30))
            return [tuple(int(v / scale) for v in f) for f in found]

        return detect

    print(
        f"[clip/local] no face detector available (YuNet model missing at {FACE_MODEL_PATH}); "
        "using centre crop",
        flush=True,
    )
    return lambda frame: []


def already_upright(path: str, aspect_ratio: str) -> bool:
    """The video already has the shape of the short (as it is shown: phones store it turned): the face crop would be the whole picture."""
    r = subprocess.run(["ffprobe", "-v", "error", "-select_streams", "v:0", "-show_entries", "stream=width,height:stream_side_data=rotation:stream_tags=rotate", "-of", "json", os.path.abspath(path)], capture_output=True, text=True)
    try:
        s = json.loads(r.stdout)["streams"][0]
        turn = next((d["rotation"] for d in s.get("side_data_list") or [] if "rotation" in d), s.get("tags", {}).get("rotate", 0))
        w, h = (s["height"], s["width"]) if int(float(turn)) % 180 else (s["width"], s["height"])
        return abs(w / h / _ratio(aspect_ratio) - 1) < 0.02
    except (ValueError, KeyError, IndexError, ZeroDivisionError):
        return False


def _reframe_face(in_path: str, out_path: str, aspect_ratio: str) -> str:
    """Crop the cut clip to the target aspect ratio, following the largest face."""
    in_path = os.path.abspath(os.path.expanduser(in_path))
    out_path = os.path.abspath(os.path.expanduser(out_path))
    try:
        import cv2  # type: ignore
    except ImportError as e:
        raise RuntimeError(
            "opencv-python is required for --crop face. Install it with:\n"
            "    pip install opencv-python"
        ) from e

    target_ratio = _ratio(aspect_ratio)
    cap = cv2.VideoCapture(in_path)
    if not cap.isOpened():
        raise RuntimeError(f"could not open {in_path}")

    silent_path = out_path + ".silent.mp4"
    writer = None
    try:
        src_w = int(cap.get(cv2.CAP_PROP_FRAME_WIDTH))
        src_h = int(cap.get(cv2.CAP_PROP_FRAME_HEIGHT))
        fps = cap.get(cv2.CAP_PROP_FPS) or 30.0

        # Largest crop that fits inside the frame at the target ratio.
        if target_ratio < src_w / src_h:
            crop_h = src_h
            crop_w = int(crop_h * target_ratio)
        else:
            crop_w = src_w
            crop_h = int(crop_w / target_ratio)
        crop_w = max(2, crop_w - (crop_w % 2))
        crop_h = max(2, crop_h - (crop_h % 2))

        detect_faces = _make_face_detector(cv2, src_w, src_h)
        writer = cv2.VideoWriter(silent_path, cv2.VideoWriter_fourcc(*"mp4v"), fps, (crop_w, crop_h))

        last_center: Optional[Tuple[int, int]] = None
        smoothing = 0.15  # how aggressively to chase a new face position
        faces: list = []
        frame_idx = 0
        while True:
            ret, frame = cap.read()
            if not ret:
                break
            # Every 3rd frame is plenty with smoothing, and ~3x faster.
            if frame_idx % 3 == 0:
                faces = detect_faces(frame)
            frame_idx += 1

            if faces:
                # Largest face — usually the speaker.
                x, y, w, h = max(faces, key=lambda f: f[2] * f[3])
                cx, cy = x + w // 2, y + h // 2
                if last_center is None:
                    last_center = (cx, cy)
                else:
                    lx, ly = last_center
                    last_center = (int(lx + (cx - lx) * smoothing), int(ly + (cy - ly) * smoothing))
            if last_center is None:
                last_center = (src_w // 2, src_h // 2)

            cx, cy = last_center
            x0 = max(0, min(src_w - crop_w, cx - crop_w // 2))
            y0 = max(0, min(src_h - crop_h, cy - crop_h // 2))
            writer.write(frame[y0:y0 + crop_h, x0:x0 + crop_w])
    finally:
        cap.release()
        if writer is not None:
            writer.release()

    try:
        out_w, out_h = _out_size(aspect_ratio)
        # Mux audio from the cut clip back on, re-encoding to H.264 at Shorts resolution.
        cmd = [
            "ffmpeg", "-y", "-loglevel", "error",
            "-i", silent_path,
            "-i", in_path,
            "-map", "0:v:0", "-map", "1:a:0?",
            "-vf", f"scale={out_w}:{out_h},setsar=1",
        ] + _encode_args() + ["-shortest", out_path]
        subprocess.run(cmd, check=True)
    finally:
        if os.path.exists(silent_path):
            os.remove(silent_path)
    return out_path


def known_words(source: str) -> List[Dict]:
    """The checked words of a video the long edit made (words.json beside its footage), [] for any other video."""
    path = os.path.join(os.path.dirname(os.path.abspath(source or "")), "words.json")
    if os.path.basename(source or "").lower() not in ("for_clips.mp4", "joined.mp4") or not os.path.isfile(path):
        return []
    with open(path, encoding="utf-8") as f:
        return [w for w in json.load(f) if str(w.get("word") or "").strip()]


def crop_clip_local(source_path: str, start_time: float, end_time: float, aspect_ratio: str, out_path: str, **kwargs) -> Dict:
    """Cut + reframe (+ edit) one highlight. It is made in a temporary folder: only the finished short appears at `out_path`,
    so nobody opens a half-made file (an open one cannot be removed on Windows, and the run failed)."""
    out_path = os.path.abspath(os.path.expanduser(out_path))
    with tempfile.TemporaryDirectory(prefix="clip_", ignore_cleanup_errors=True) as work:
        made = os.path.join(work, "short.mp4")
        applied = _crop_clip(source_path, start_time, end_time, aspect_ratio, made, **kwargs)
        shutil.move(made, out_path + ".part")
        os.replace(out_path + ".part", out_path)
    return applied


def _crop_clip(
    source_path: str,
    start_time: float,
    end_time: float,
    aspect_ratio: str,
    out_path: str,
    crop_mode: Optional[str] = None,
    title: str = "",
    language: Optional[str] = None,
    edit: Optional[bool] = None,
) -> Dict:
    """Cut + reframe (+ edit: captions, hook, zoom, music) one highlight.

    Returns a dict describing what was applied (empty for plain cuts).
    """
    mode = (crop_mode or CROP_MODE or "auto").lower()
    if mode not in CROP_MODES:
        raise ValueError(f"Unknown crop mode {mode!r}. Use one of: {', '.join(CROP_MODES)}")
    if mode == "pro":  # Pro edit: talking head or gaming, found from the picture
        from .faces import is_talking_head

        mode = "face" if is_talking_head(source_path, start_time, end_time) else "auto"
        print(f"[clip/local] video type: {'talking head' if mode == 'face' else 'gaming / full frame'}", flush=True)
    if mode == "raw":
        _cut_and_filter(source_path, start_time, end_time, out_path, crf=RAW_CRF)
        return {}
    edit = EDIT_ENABLED if edit is None else edit

    if edit and _ratio(aspect_ratio) < 1:
        from .editor import render_short

        words = [dict(w, start=max(0.0, w["start"] - start_time), end=min(end_time, w["end"]) - start_time)
                 for w in known_words(source_path) if w["start"] >= start_time - 0.05 and w["end"] <= end_time + 0.3] or None

        if mode == "face":
            # Face-follow first, then edit the already-vertical clip.
            tmp = out_path + ".face.mp4"
            try:
                if already_upright(source_path, aspect_ratio):  # nothing to crop: only cut and brought to size
                    print("[clip/local] already upright: no crop needed", flush=True)
                    w, h = _out_size(aspect_ratio)
                    subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-ss", f"{start_time:.3f}", "-i", os.path.abspath(source_path), "-t", f"{end_time - start_time:.3f}", "-map", "0:v:0", "-map", "0:a:0?",
                                    "-vf", f"scale={w}:{h}:flags=lanczos,setsar=1", "-c:v", "libx264", "-preset", "veryfast", "-crf", "13", "-pix_fmt", "yuv420p", "-c:a", "aac", "-b:a", "256k", tmp], check=True)
                else:
                    _crop_clip(source_path, start_time, end_time, aspect_ratio, tmp, crop_mode="face", edit=False)
                return render_short(tmp, 0.0, end_time - start_time, out_path, title=title, language=language, words=words)
            finally:
                if os.path.exists(tmp):
                    os.remove(tmp)
        return render_short(
            source_path, start_time, end_time, out_path, title=title,
            layout={"auto": "auto", "stack": "stack", "blur": "blur", "center": "center"}[mode],
            language=language, words=words,
        )

    if mode in ("blur", "auto", "stack"):
        _cut_and_filter(source_path, start_time, end_time, out_path, _blur_filter(aspect_ratio))
        return {}
    if mode == "center":
        _cut_and_filter(source_path, start_time, end_time, out_path, _center_filter(aspect_ratio))
        return {}

    cut_path = out_path + ".cut.mp4"
    try:
        _cut_and_filter(source_path, start_time, end_time, cut_path)
        _reframe_face(cut_path, out_path, aspect_ratio)
    finally:
        if os.path.exists(cut_path):
            os.remove(cut_path)
    return {}


def crop_highlights_local(
    source_path: Optional[str],
    highlights: List[Dict],
    aspect_ratio: str = "9:16",
    out_dir: Optional[str] = None,
    crop_mode: Optional[str] = None,
    language: Optional[str] = None,
    done: Optional[Dict[int, Dict]] = None,
    on_done: Optional[Callable[[int, Dict], None]] = None,
) -> List[Dict]:
    """`done`: results of an earlier, stopped run by short number (kept as they are);
    `on_done(number, result)` is called after every short made now."""
    out_dir = os.path.abspath(os.path.expanduser(out_dir or LOCAL_OUTPUT_DIR))
    os.makedirs(out_dir, exist_ok=True)
    results: List[Dict] = []
    for i, h in enumerate(highlights, 1):
        if done and i in done:
            results.append(done[i])
            continue
        slug = re.sub(r"[^\w\- ]+", "", str(h.get("title") or "")).strip().replace(" ", "_")[:50]
        out_path = os.path.join(out_dir, f"short_{i:02d}{'_' + slug if slug else ''}.mp4")
        print(f"[clip/local] {i}/{len(highlights)}: {h.get('title', '(untitled)')}", flush=True)
        public = {k: v for k, v in h.items() if not k.startswith("_")}
        if h.get("_cut_error"):
            print(f"[clip/local] {i} failed: {h['_cut_error']}", flush=True)
            results.append({**public, "clip_url": None, "error": h["_cut_error"]})
            continue
        # Audio-first mode gives each highlight its own downloaded clip + local cut points.
        clip_source = h.get("_cut_source") or source_path
        start = float(h.get("_cut_start", h["start_time"]))
        end = float(h.get("_cut_end", h["end_time"]))
        try:
            applied = crop_clip_local(
                clip_source, start, end, aspect_ratio, out_path, crop_mode=crop_mode,
                title=str(h.get("title") or "") if h.get("score") is not None else "",
                language=language,
            )
            if applied:
                look = " (clean look)" if applied.get("look") == "clean" else ""
                print(f"[edit] {i}: {applied.get('layout')}{look}, captions={applied.get('captions')} {applied.get('caption_theme', '')} "
                      f"({applied.get('caption_words')} words), hook={applied.get('hook')}, "
                      f"zoom x{len(applied.get('punch_ins', []))}, jump cuts: {applied.get('jump_cuts', 'none')}, "
                      f"sfx: {applied.get('sfx', 'none')}, music={applied.get('music')}", flush=True)
            results.append({**public, "clip_url": out_path, "edit": applied})
            if on_done:
                on_done(i, results[-1])
        except Exception as e:
            print(f"[clip/local] {i} failed: {e}", flush=True)
            results.append({**public, "clip_url": None, "error": str(e)})
    return results
