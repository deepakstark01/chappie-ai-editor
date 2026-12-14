"""Action scenes picker: Gemma (vision) watches the gameplay instead of reading the transcript.

Used by `--crop action` (web: "🔫 Gaming – action scenes"). A low-res scan copy of the video (or of
--section) is cut into one frame every ACTION_SCAN_STEP seconds, Gemma labels 9 frames per call as
fist_fight / gunfight / cutscene / chase / explore / menu with an action score, and runs of action
frames become the highlights. Labels are cached next to the scan copy, so a re-run is quick.
"""
import base64
import io
import json
import os
import subprocess
import urllib.request
from typing import Dict, List, Optional, Tuple

from ..config import LOCAL_OUTPUT_DIR, OLLAMA_BASE_URL, OLLAMA_MODEL

STEP = float(os.getenv("ACTION_SCAN_STEP", "3"))          # seconds between scanned frames
SCAN_HEIGHT = os.getenv("ACTION_SCAN_HEIGHT", "360")
MIN_LEN = float(os.getenv("ACTION_MIN_SECONDS", "12"))
MAX_LEN = float(os.getenv("ACTION_MAX_SECONDS", "55"))
PAD = 3.0

LABELS = ("fist_fight", "gunfight", "cutscene", "chase", "explore", "menu")
VALUE = {"fist_fight": 10, "gunfight": 9, "cutscene": 6, "chase": 5, "explore": 0, "menu": -5}
TITLES = {
    "fist_fight": "Brutal Hand Fight",
    "gunfight": "John Wick Style Gunfight",
    "cutscene": "Cinematic Moment",
    "chase": "Crazy Chase",
}

PROMPT = """This image is a 3x3 grid of 9 frames from a gameplay stream (a small webcam of the streamer may sit in a corner; ignore it). Frames are numbered 1-9 in the yellow box, left to right, top to bottom, {step:g} seconds apart.
Label each frame with exactly one of:
- fist_fight: hand-to-hand combat, punching, grappling, knife takedown, melee
- gunfight: shooting, aiming down sights at enemies, muzzle flash, enemies being shot, explosions
- cutscene: cinematic story scene (letterbox bars, characters talking/acting, camera not first-person gameplay)
- chase: running/chasing/climbing/driving action without shooting
- explore: walking around, quiet gameplay, looking at things, nothing exciting
- menu: menu, loading screen, black screen, map, pause
Also give "action" 0-10 for each frame (10 = intense John Wick style action).
Reply with JSON only: {{"frames":[{{"n":1,"label":"...","action":0}}, ... 9 items]}}"""


def _grid(paths: List[str]) -> str:
    from PIL import Image, ImageDraw

    w, h = 320, 180
    img = Image.new("RGB", (w * 3, h * 3))
    d = ImageDraw.Draw(img)
    for i, p in enumerate(paths):
        x, y = (i % 3) * w, (i // 3) * h
        img.paste(Image.open(p).convert("RGB").resize((w, h)), (x, y))
        d.rectangle([x + w - 30, y, x + w, y + 26], fill=(255, 220, 0))
        d.text((x + w - 22, y + 6), str(i + 1), fill=(0, 0, 0))
    buf = io.BytesIO()
    img.save(buf, "JPEG", quality=85)
    return base64.b64encode(buf.getvalue()).decode()


def _ask(b64: str) -> Dict[int, Dict]:
    body = json.dumps({
        "model": os.getenv("ACTION_SCAN_LLM", "").strip() or OLLAMA_MODEL,
        "messages": [{"role": "user", "content": PROMPT.format(step=STEP), "images": [b64]}],
        "stream": False, "format": "json", "think": False,
        "options": {"temperature": 0.1, "num_ctx": 8192},
    }).encode()
    req = urllib.request.Request(OLLAMA_BASE_URL.rstrip("/") + "/api/chat", body,
                                 {"Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=600) as r:
        data = json.loads(json.loads(r.read())["message"]["content"])
    return {int(x["n"]): x for x in data.get("frames", [])}


def _frames(video: str, start: float, end: float, folder: str) -> List[Tuple[float, str]]:
    """One small jpg every STEP seconds of video[start:end]; returns (time in video, path)."""
    os.makedirs(folder, exist_ok=True)
    have = sorted(f for f in os.listdir(folder) if f.endswith(".jpg"))
    if not have:
        subprocess.run(
            ["ffmpeg", "-nostdin", "-v", "error", "-ss", f"{start:.2f}", "-to", f"{end:.2f}", "-i", video,
             "-vf", f"fps=1/{STEP:g},scale=320:-2", "-q:v", "4", os.path.join(folder, "f_%05d.jpg")],
            check=True)
        have = sorted(f for f in os.listdir(folder) if f.endswith(".jpg"))
    return [(start + i * STEP, os.path.join(folder, f)) for i, f in enumerate(have)]


def label_frames(video: str, start: float, end: float, cache_dir: str) -> Dict[float, Dict]:
    """{time: {"label", "action"}} for every scanned frame, cached in cache_dir/labels.json."""
    frames = _frames(video, start, end, os.path.join(cache_dir, "frames"))
    cache_path = os.path.join(cache_dir, "labels.json")
    done: Dict[str, Dict] = {}
    if os.path.exists(cache_path):
        with open(cache_path, encoding="utf-8") as f:
            done = json.load(f)
    groups = [frames[g:g + 9] for g in range(0, len(frames), 9)]
    for gi, chunk in enumerate(groups, 1):
        keys = [f"{t:.1f}" for t, _ in chunk]
        if all(k in done for k in keys):
            continue
        print(f"[action] Gemma is watching part {gi}/{len(groups)}", flush=True)
        for attempt in range(3):
            try:
                got = _ask(_grid([p for _, p in chunk]))
                for i, k in enumerate(keys, 1):
                    x = got.get(i, {})
                    lab = x.get("label") if x.get("label") in LABELS else "explore"
                    try:
                        act = int(x.get("action") or 0)
                    except (TypeError, ValueError):
                        act = 0
                    done[k] = {"label": lab, "action": max(0, min(10, act))}
                break
            except Exception as e:  # bad JSON / Ollama busy: try again, then leave the part unlabelled
                print(f"[action] part {gi}: attempt {attempt + 1} failed ({e})", flush=True)
        with open(cache_path, "w", encoding="utf-8") as f:
            json.dump(done, f)
    return {float(k): v for k, v in done.items()}


def _hot(v: Dict) -> bool:
    lab, act = v["label"], v["action"]
    if lab in ("fist_fight", "gunfight"):
        return act >= 3
    if lab == "cutscene":
        return act >= 3
    if lab == "chase":
        return act >= 5
    return act >= 7  # "explore" Gemma still rates as wild


def scenes_from_labels(labels: Dict[float, Dict], num_clips: int) -> List[Dict]:
    """Runs of action frames → highlights (times as in `labels`), best first."""
    times = sorted(labels)
    runs: List[List[float]] = []
    gap = 0
    for t in times:
        if _hot(labels[t]):
            if runs and gap <= 1 and t - runs[-1][-1] <= STEP * 2.5:
                runs[-1].append(t)
            else:
                runs.append([t])
            gap = 0
        else:
            gap += 1
    lo, hi = (times[0], times[-1] + STEP) if times else (0, 0)
    pieces: List[Tuple[float, float, List[float]]] = []
    for r in runs:
        s, e = max(lo, r[0] - PAD), min(hi, r[-1] + STEP + PAD)
        if e - s < MIN_LEN:
            continue
        n = max(1, int(-(-(e - s) // MAX_LEN)))  # long scenes: split into ≤ MAX_LEN parts
        step = (e - s) / n
        for i in range(n):
            a, b = s + i * step, s + (i + 1) * step
            pieces.append((a, b, [t for t in r if a - STEP <= t < b]))
    out = []
    for a, b, ts in pieces:
        vals = [labels[t] for t in ts] or [{"label": "explore", "action": 0}]
        kinds = [v["label"] for v in vals]
        kind = max(("fist_fight", "gunfight", "cutscene", "chase"), key=lambda k: (kinds.count(k), VALUE[k]))
        score = sum(VALUE[v["label"]] * 5 + v["action"] * 5 for v in vals) / len(vals)
        score += 10 if kind in ("fist_fight", "gunfight") else 0
        out.append({
            "title": TITLES.get(kind, "Action Moment"),
            "start_time": round(a, 2), "end_time": round(b, 2),
            "score": int(min(100, score)),
            "hook_sentence": "",
            "virality_reason": f"action scan: {kind} ({len(ts)} frames)",
            "action_kind": kind,
        })
    best = sorted(out, key=lambda h: h["score"], reverse=True)[:num_clips]
    return sorted(best, key=lambda h: h["start_time"])  # in story order


def scan_video_for(src: Dict, span: Optional[Tuple[float, float]]) -> Tuple[str, float, float, str]:
    """(scan video, start, end, cache dir); start/end are inside the scan video."""
    if src.get("kind") != "audio":  # a local file / live recording: scan it directly
        video = src["video"]
        from .transcriber import _media_duration

        name = os.path.splitext(os.path.basename(video))[0]
        cache = os.path.join(LOCAL_OUTPUT_DIR, "action_scan", name)
        return video, 0.0, _media_duration(video), cache
    from .downloader import download_clip_ranges

    a, b = span if span else (0.0, float(src.get("duration") or 0))
    if b <= a:
        raise RuntimeError("Action scan: the video length is unknown; give a --section.")
    print(f"[action] downloading a {SCAN_HEIGHT}p copy of {(b - a) / 60:.0f} min to watch", flush=True)
    path = download_clip_ranges(src["url"], src["id"], [(a, b)], fmt=SCAN_HEIGHT,
                                out_dir=os.path.join(LOCAL_OUTPUT_DIR, "action_scan"))[0]
    if not path:
        raise RuntimeError("Action scan: the low-res copy for scanning could not be downloaded.")
    cache = os.path.splitext(path)[0]
    from .transcriber import _media_duration

    return path, 0.0, _media_duration(path), cache


def find_action_scenes(src: Dict, span: Optional[Tuple[float, float]], num_clips: int) -> List[Dict]:
    """Highlights with times relative to the run's media (as the transcript-based picker returns)."""
    video, start, end, cache = scan_video_for(src, span)
    labels = label_frames(video, start, end, cache)
    counts: Dict[str, int] = {}
    for v in labels.values():
        counts[v["label"]] = counts.get(v["label"], 0) + 1
    print(f"[action] frames: {counts}", flush=True)
    scenes = scenes_from_labels(labels, num_clips)
    print(f"[action] {len(scenes)} action scene(s) picked", flush=True)
    return scenes
