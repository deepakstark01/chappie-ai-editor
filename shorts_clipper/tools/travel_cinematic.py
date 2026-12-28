"""Cinematic travel shorts from a folder of raw camera clips (DJI / GoPro / phone).

No transcript is used: Gemma (vision) looks at one frame every STEP seconds of every clip, labels it
(mountain view, bike ride, road, sunset ...) with a "cinematic" score, and the best short runs become
shots. Each short is 8-12 shots cut on the beat of a music track from assets/bgm/travel, cropped to 9:16,
some in 2x slow motion (60 fps sources), graded teal/orange with a vignette, joined with short
transitions and a small title.

That is --style classic. The default, --style auto, gives every short its own mix of styles (mountain_styles.py) and
remembers what was used, so no two look the same.

    python tools/travel_cinematic.py E:\\landsdowne --title LANSDOWNE --sub Uttarakhand --shorts 5
    python tools/travel_cinematic.py E:\\landsdowne --only 1          # re-render short 1 only

Stages are cached under output/travel/<folder name>/ (frames, labels.json, plan.json), so a re-run
only renders. --replan picks the shots again, --rescan labels again. With --resume FILE (Chappie web) every
new FILE is a new plan and a new dated folder, and a stopped run goes on from its last finished short.
"""
import argparse
import base64
import io
import json
import os
import random
import re
import subprocess
import sys
import time
import urllib.request
from typing import Dict, List

for _s in (sys.stdout, sys.stderr):  # Windows consoles default to cp1252
    if hasattr(_s, "reconfigure"):
        _s.reconfigure(encoding="utf-8", errors="replace")

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path.insert(0, ROOT)  # shorts_generator, also when this file is started by its path
OUT = os.path.join(ROOT, "output", "travel")
BGM = os.path.join(ROOT, "assets", "bgm", "travel")
FONT = os.path.join(ROOT, "assets", "fonts", "Montserrat-ExtraBold.ttf")
FONT_HINDI = os.path.join(ROOT, "assets", "fonts", "Mukta-ExtraBold.ttf")
OLLAMA = os.getenv("OLLAMA_BASE_URL", "http://localhost:11434").rstrip("/").replace("//localhost", "//127.0.0.1")  # localhost costs 2 s a call on Windows
MODEL = os.getenv("TRAVEL_SCAN_LLM", "gemma4:12b")
STEP = 4.004            # 8 keyframes of a 0.5 s GOP (one Gemma call ~30 s per 9 frames)
W, H, FPS = 1080, 1920, 30

LABELS = ("mountain_view", "bike_ride", "road", "sky_sunset", "nature", "town", "people", "indoor", "bad")
VALUE = {"mountain_view": 3, "bike_ride": 3, "sky_sunset": 3, "road": 1.5, "nature": 1.5,
         "town": 0, "people": -1, "indoor": -4, "bad": -10}

PROMPT = """This image is a 3x3 grid of 9 frames from a travel trip, shot on an action camera. Frames are numbered 1-9 in the yellow box, left to right, top to bottom.
Label each frame with exactly one of:
- mountain_view: hills, valleys, mountain ranges, pine forest slopes, clouds over hills
- bike_ride: riding a motorbike (handlebars/helmet/bike visible) or a bike on a hill road
- road: winding road, highway, road through forest, without a bike in view
- sky_sunset: sunrise, sunset, golden light, dramatic sky
- nature: trees, flowers, river, close-up nature
- town: buildings, market, church, streets, cafe
- people: a person or selfie is the main subject
- indoor: inside a room, hotel, car interior, restaurant
- bad: black, blurry, ground, pocket, finger on lens, very shaky, tilted badly
Also give "cine" 0-10: how beautiful/cinematic the frame is for an Instagram travel reel (10 = breathtaking).
Reply with JSON only: {"frames":[{"n":1,"label":"...","cine":0}, ... 9 items]}"""


def run(cmd: List[str]) -> None:
    subprocess.run(cmd, check=True, stdout=subprocess.DEVNULL, stderr=subprocess.PIPE)


def duration(path: str) -> float:
    out = subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", path],
                         capture_output=True, text=True).stdout.strip()
    try:
        return float(out)
    except ValueError:
        return 0.0


def fps_of(path: str) -> float:
    out = subprocess.run(["ffprobe", "-v", "error", "-select_streams", "v:0", "-show_entries", "stream=r_frame_rate",
                          "-of", "csv=p=0", path], capture_output=True, text=True).stdout.strip()
    try:
        a, b = out.split("/")
        return float(a) / float(b)
    except ValueError:
        return 30.0


# ---------------------------------------------------------------- scan

def extract_frames(video: str, folder: str) -> List[str]:
    os.makedirs(folder, exist_ok=True)
    have = sorted(f for f in os.listdir(folder) if f.endswith(".jpg"))
    if have:
        return [os.path.join(folder, f) for f in have]
    run(["ffmpeg", "-v", "error", "-skip_frame", "nokey", "-i", video,
         "-vf", r"select=not(mod(n\,8)),scale=384:-2", "-fps_mode", "passthrough", "-q:v", "5",
         os.path.join(folder, "f_%05d.jpg")])
    return [os.path.join(folder, f) for f in sorted(os.listdir(folder)) if f.endswith(".jpg")]


def sharpness(path: str) -> float:
    import cv2

    g = cv2.imread(path, cv2.IMREAD_GRAYSCALE)
    return float(cv2.Laplacian(g, cv2.CV_64F).var()) if g is not None else 0.0


def grid(paths: List[str]) -> str:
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


def ask(b64: str) -> Dict[int, Dict]:
    body = json.dumps({
        "model": MODEL, "messages": [{"role": "user", "content": PROMPT, "images": [b64]}],
        "stream": False, "format": "json", "think": False, "keep_alive": "30m",
        "options": {"temperature": 0.1},
    }).encode()
    req = urllib.request.Request(OLLAMA + "/api/chat", body, {"Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=600) as r:
        data = json.loads(json.loads(r.read())["message"]["content"])
    return {int(x["n"]): x for x in data.get("frames", []) if "n" in x}


def ask_twice(b64: str) -> Dict[int, Dict]:
    for last in (False, True):
        try:
            return ask(b64)
        except Exception as e:  # noqa: BLE001 - one bad call must not stop a 1-hour scan
            print(f"[scan] gemma error: {e}", flush=True)
            if last:
                raise


def scan(src: str, work: str, rescan: bool) -> Dict[str, List[Dict]]:
    path = os.path.join(work, "labels.json")
    labels: Dict[str, List[Dict]] = {}
    if os.path.exists(path) and not rescan:
        with open(path, encoding="utf-8") as f:
            labels = json.load(f)
    clips = sorted(f for f in os.listdir(src) if f.lower().endswith((".mp4", ".mov")))
    failed = 0  # clips in a row that Gemma did not answer for
    for ci, name in enumerate(clips, 1):
        if name in labels:
            continue
        video = os.path.join(src, name)
        dur = duration(video)
        if dur < 4:
            labels[name] = []
            continue
        frames = extract_frames(video, os.path.join(work, "frames", os.path.splitext(name)[0]))
        rows: List[Dict] = []
        for i in range(0, len(frames), 9):
            chunk = frames[i:i + 9]
            try:
                got = ask_twice(grid(chunk))
            except Exception:  # noqa: BLE001 - not cached as "bad": the next run asks again
                rows = None
                break
            for j, p in enumerate(chunk):
                g = got.get(j + 1, {})
                lab = g.get("label") if g.get("label") in LABELS else "bad"
                rows.append({"t": round((i + j) * STEP, 3), "label": lab,
                             "cine": float(g.get("cine") or 0), "sharp": round(sharpness(p), 1)})
        if rows is None:
            failed += 1
            if failed >= 3:
                raise RuntimeError("Gemma (Ollama) is not answering. Labels so far are saved; run it again later.")
            continue
        failed = 0
        labels[name] = rows
        with open(path, "w", encoding="utf-8") as f:
            json.dump(labels, f)
        tops = sorted(rows, key=lambda r: -r["cine"])[:1]
        print(f"[scan {ci}/{len(clips)}] {name} {dur:.0f}s -> {len(rows)} frames"
              + (f", best {tops[0]['label']} {tops[0]['cine']:g}" if tops else ""), flush=True)
    return {name: labels[name] for name in clips if name in labels}  # not clips that left the folder


# ---------------------------------------------------------------- plan

def candidate_shots(src: str, labels: Dict[str, List[Dict]]) -> List[Dict]:
    """Runs of good frames -> one shot (best window) per run, scored."""
    shots = []
    for name, rows in labels.items():
        if not rows:
            continue
        sharp_vals = sorted(r["sharp"] for r in rows)
        sharp_floor = sharp_vals[len(sharp_vals) // 5] if sharp_vals else 0  # bottom 20 % of the clip = soft
        fps = None
        run_rows: List[Dict] = []

        def flush():
            nonlocal fps
            if len(run_rows) < 2:
                return
            if fps is None:
                fps = fps_of(os.path.join(src, name))
            # best 2-frame window inside the run
            best = max(range(len(run_rows) - 1), key=lambda k: run_rows[k]["cine"] + run_rows[k + 1]["cine"])
            a, b = run_rows[best], run_rows[best + 1]
            lab = max((a, b), key=lambda r: VALUE[r["label"]])["label"]
            shots.append({"clip": name, "t": a["t"], "len": b["t"] - a["t"] + STEP * 0.5,
                          "label": lab, "score": (a["cine"] + b["cine"]) / 2 + VALUE[lab],
                          "fps": round(fps, 2), "run": len(run_rows)})
            # long runs (a long ride) give a second shot further on
            if len(run_rows) >= 8:
                k = max(range(best + 4, len(run_rows) - 1), key=lambda k: run_rows[k]["cine"], default=None)
                if k is not None:
                    c = run_rows[k]
                    shots.append({"clip": name, "t": c["t"], "len": STEP * 1.5, "label": c["label"],
                                  "score": c["cine"] + VALUE[c["label"]] - 0.5, "fps": round(fps, 2),
                                  "run": len(run_rows)})

        for r in rows:
            ok = r["cine"] >= 6 and VALUE[r["label"]] >= 1 and r["sharp"] > sharp_floor
            if ok:
                run_rows.append(r)
            else:
                flush()
                run_rows = []
        flush()
    shots.sort(key=lambda s: -s["score"])
    return shots


THEMES = [
    {"name": "pahad", "want": ["mountain_view", "sky_sunset", "nature"], "line": "Pahadon ki subah"},
    {"name": "ride", "want": ["bike_ride", "road", "mountain_view"], "line": "Ride to the hills"},
    {"name": "golden", "want": ["sky_sunset", "mountain_view", "bike_ride"], "line": "Golden hour"},
    {"name": "best", "want": ["mountain_view", "bike_ride", "sky_sunset", "road", "nature"], "line": "Lost in the hills"},
    {"name": "mix", "want": ["bike_ride", "mountain_view", "road", "nature", "sky_sunset"], "line": "Weekend escape"},
]


def plan(shots: List[Dict], count: int, per_short: int, tracks: List[str]) -> List[Dict]:
    used = set()
    used_clip_count: Dict[str, int] = {}
    shorts = []
    for i in range(count):
        th = THEMES[i % len(THEMES)]
        pick: List[Dict] = []
        per_clip: Dict[str, int] = {}
        for s in shots:
            key = (s["clip"], s["t"])
            if key in used or s["label"] not in th["want"]:
                continue
            if per_clip.get(s["clip"], 0) >= 2 or used_clip_count.get(s["clip"], 0) >= 3:
                continue
            # theme order as a soft preference: first label of the theme gets a bonus
            pick.append(s)
            per_clip[s["clip"]] = per_clip.get(s["clip"], 0) + 1
            if len(pick) >= per_short * 2:
                break
        pick.sort(key=lambda s: -(s["score"] + (1.5 if s["label"] == th["want"][0] else 0)))
        pick = pick[:per_short]
        for s in pick:
            used.add((s["clip"], s["t"]))
            used_clip_count[s["clip"]] = used_clip_count.get(s["clip"], 0) + 1
        # story order: open wide (mountain/sky), ride in the middle, best frame last
        order = {"mountain_view": 0, "sky_sunset": 0, "road": 1, "bike_ride": 1, "nature": 2}
        pick.sort(key=lambda s: (order.get(s["label"], 1), s["clip"], s["t"]))
        if len(pick) > 2:
            best = max(pick, key=lambda s: s["score"])
            pick.remove(best)
            pick.append(best)
        shorts.append({"n": i + 1, "theme": th["name"], "line": th["line"],
                       "music": tracks[i % len(tracks)] if tracks else None, "shots": pick})
    return shorts


# ---------------------------------------------------------------- music

def beats(track: str) -> float:
    """Beat interval (s) of a music track, from the onset envelope autocorrelation (60-160 bpm)."""
    import numpy as np

    sr = 11025
    raw = subprocess.run(["ffmpeg", "-v", "error", "-i", track, "-t", "60", "-ac", "1", "-ar", str(sr),
                          "-f", "s16le", "-"], capture_output=True).stdout
    x = np.frombuffer(raw, dtype=np.int16).astype(np.float32)
    hop = 256
    n = len(x) // hop
    env = np.sqrt(np.add.reduceat(x[: n * hop] ** 2, np.arange(0, n * hop, hop)))
    flux = np.maximum(np.diff(np.log1p(env)), 0)
    flux -= flux.mean()
    ac = np.correlate(flux, flux, "full")[len(flux) - 1:]
    fr = sr / hop
    lo, hi = int(fr * 60 / 160), int(fr * 60 / 60)
    lag = lo + int(np.argmax(ac[lo:hi]))
    return lag / fr


def music_start(track: str) -> float:
    """Skip a quiet intro: first second where loudness reaches 60 % of the track's median."""
    import numpy as np

    sr = 4000
    raw = subprocess.run(["ffmpeg", "-v", "error", "-i", track, "-t", "60", "-ac", "1", "-ar", str(sr),
                          "-f", "s16le", "-"], capture_output=True).stdout
    x = np.abs(np.frombuffer(raw, dtype=np.int16).astype(np.float32))
    sec = x[: len(x) // sr * sr].reshape(-1, sr).mean(axis=1)
    if not len(sec):
        return 0.0
    med = float(np.median(sec))
    for i, v in enumerate(sec):
        if v >= 0.6 * med:
            return float(max(0, i - 0.5))
    return 0.0


# ---------------------------------------------------------------- render

GRADE = ("eq=contrast=1.07:saturation=1.18:gamma=1.02,"
         "colorbalance=rs=-0.05:bs=0.06:rm=0.02:bm=-0.02:rh=0.07:gh=0.02:bh=-0.07,"
         "vibrance=intensity=0.12,vignette=angle=PI/5")


def render_shot(src: str, s: Dict, length: float, slow: bool, out: str, push: str) -> None:
    """One shot: 9:16 crop, optional 2x slow motion, a slow push-in or pan, grade. Exactly `length` s."""
    speed = 0.5 if slow else 1.0
    src_len = length * speed + 0.1
    t0 = max(0.0, s["t"] + 0.2)
    zoom = {"in": "1.0+0.06*min(t/{L},1)", "out": "1.06-0.06*min(t/{L},1)"}.get(push, "1.04").format(L=length)
    # crop a 9:16 window from the 16:9 frame; pans move it left->right / right->left
    xexpr = {"left": "(iw-ow)*(0.65-0.3*min(t/{L},1))", "right": "(iw-ow)*(0.35+0.3*min(t/{L},1))"}.get(push, "(iw-ow)/2")
    xexpr = xexpr.format(L=length)
    vf = (f"setpts={1 / speed:g}*PTS," if slow else "")
    vf += (f"fps={FPS},crop=w=ih*9/16:h=ih:x='{xexpr}':y=0,"
           f"scale=w='{W}*({zoom})':h='{H}*({zoom})':eval=frame:flags=bicubic,"
           f"crop={W}:{H},{GRADE},setsar=1,format=yuv420p")
    run(["ffmpeg", "-y", "-v", "error", "-ss", f"{t0:.3f}", "-t", f"{src_len:.3f}", "-i", os.path.join(src, s["clip"]),
         "-vf", vf, "-t", f"{length:.3f}", "-an", "-c:v", "libx264", "-preset", "medium", "-crf", "17", out])


def clean_text(text: str) -> str:
    """Title text that is safe inside an ffmpeg filter and a Windows file name."""
    return " ".join(re.sub(r"[^\w\s&.!’\u0900-\u097f-]", " ", (text or "").replace("'", "’")).replace("_", " ").split())[:40]


def font_for(text: str) -> str:
    font = FONT_HINDI if re.search(r"[\u0900-\u097f]", text) else FONT
    return font.replace("\\", "/").replace(":", r"\:")


def render_short(src: str, short: Dict, work: str, outdir: str, title: str, sub: str) -> str:
    shots = short["shots"]
    if not shots:
        raise SystemExit(f"short {short['n']}: no shots")
    beat = beats(short["music"]) if short["music"] else 0.5
    while beat < 0.4:
        beat *= 2
    rnd = random.Random(short["n"])
    tmp = os.path.join(work, f"short{short['n']}")
    os.makedirs(tmp, exist_ok=True)
    pushes = ["in", "left", "out", "right", "in", "none"]
    parts, lens = [], []
    XF = 0.35
    for i, s in enumerate(shots):
        bars = 4 if (i == 0 or i == len(shots) - 1) else rnd.choice([2, 4, 4]) if beat < 0.6 else rnd.choice([2, 2, 4])
        length = bars * beat + XF  # the crossfade eats XF, so the cut still lands on the beat
        slow = s["fps"] >= 50 and (s["label"] in ("bike_ride", "road") or rnd.random() < 0.35)
        # do not slow a shot past the end of its good run
        out = os.path.join(tmp, f"s{i:02d}.mp4")
        render_shot(src, s, length, slow, out, pushes[i % len(pushes)])
        parts.append(out)
        lens.append(length)
        print(f"  shot {i + 1}/{len(shots)} {s['label']:<13} {s['clip']} @{s['t']:.0f}s {length:.2f}s"
              + (" slow-mo" if slow else ""), flush=True)

    # join with crossfades (fade / smooth slides / fade through black on the last one)
    trans = ["fade", "smoothleft", "fade", "smoothup", "fade", "circleopen", "fade", "smoothright"]
    inputs: List[str] = []
    for p in parts:
        inputs += ["-i", p]
    chain, cur, off = [], "[0:v]", 0.0
    for i in range(1, len(parts)):
        off += lens[i - 1] - XF
        t = "fadeblack" if i == len(parts) - 1 else trans[(i + short["n"]) % len(trans)]
        nxt = f"[x{i}]"
        chain.append(f"{cur}[{i}:v]xfade=transition={t}:duration={XF}:offset={off:.3f}{nxt}")
        cur = nxt
    total = sum(lens) - XF * (len(parts) - 1)
    big = title.upper()
    big_size = min(120, int(1250 / max(1, len(big))))  # a long title still fits the 1080 px width
    text = (f"{cur}drawtext=fontfile='{font_for(big)}':text='{big}':fontsize={big_size}:fontcolor=white:"
            f"x=(w-tw)/2:y=h*0.40:shadowcolor=black@0.5:shadowx=0:shadowy=4:"
            f"alpha='if(lt(t,0.4),0,if(lt(t,1.2),(t-0.4)/0.8,if(lt(t,3.2),1,max(0,1-(t-3.2)/0.6))))'")
    if sub:
        text += (f",drawtext=fontfile='{font_for(sub)}':text='{sub.upper()}':fontsize=40:fontcolor=white@0.9:"
                 f"x=(w-tw)/2:y=h*0.40+150:shadowcolor=black@0.5:shadowx=0:shadowy=3:"
                 f"alpha='if(lt(t,0.9),0,if(lt(t,1.7),(t-0.9)/0.8,if(lt(t,3.2),1,max(0,1-(t-3.2)/0.6))))'")
    text += (f",drawtext=fontfile='{font_for(short['line'])}':text='{short['line']}':fontsize=54:fontcolor=white:"
             f"x=(w-tw)/2:y=h*0.78:shadowcolor=black@0.6:shadowx=0:shadowy=3:"
             f"alpha='if(lt(t,{total - 3.2:.2f}),0,if(lt(t,{total - 2.4:.2f}),(t-{total - 3.2:.2f})/0.8,1))'[v]")
    chain.append(text)
    final = os.path.join(outdir, f"{title.lower()}_{short['n']}_{short['theme']}.mp4")
    cmd = ["ffmpeg", "-y", "-v", "error"] + inputs
    if short["music"]:
        ms = music_start(short["music"])
        cmd += ["-ss", f"{ms:.2f}", "-i", short["music"]]
        chain.append(f"[{len(parts)}:a]atrim=0:{total:.3f},afade=t=in:d=0.3,"
                     f"afade=t=out:st={total - 2.0:.3f}:d=2.0,loudnorm=I=-14:TP=-1.5[a]")
        maps = ["-map", "[v]", "-map", "[a]", "-c:a", "aac", "-b:a", "192k"]
    else:
        maps = ["-map", "[v]"]
    cmd += ["-filter_complex", ";".join(chain)] + maps + [
        "-c:v", "libx264", "-preset", "slow", "-crf", "18", "-r", str(FPS), "-movflags", "+faststart",
        "-t", f"{total:.3f}", final]
    run(cmd)
    print(f"[short {short['n']}] {final} ({total:.1f}s, {len(parts)} shots, music {os.path.basename(short['music'] or '-')})",
          flush=True)
    return final


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("folder")
    ap.add_argument("--title", default=None, help="Big title (default: folder name)")
    ap.add_argument("--sub", default="", help="Small line under the title, e.g. Uttarakhand")
    ap.add_argument("--shorts", type=int, default=5)
    ap.add_argument("--shots", type=int, default=9, help="Shots per short")
    ap.add_argument("--only", type=int, default=None, help="Render only this short number")
    ap.add_argument("--out", default=os.getenv("SHORTS_DIR") or os.path.join(os.path.expanduser("~"), "Videos", "Shorts"))
    ap.add_argument("--rescan", action="store_true")
    ap.add_argument("--replan", action="store_true")
    ap.add_argument("--scan-only", action="store_true")
    ap.add_argument("--resume", default=None, metavar="FILE", help="Save the progress here; if it exists, go on from it")
    ap.add_argument("--reference", default=None, metavar="URL", help="YouTube Short / Instagram Reel whose edit to follow: cut times, layout, colours, letters intro, photo stack")
    ap.add_argument("--style", choices=("auto", "classic"), default="auto", help="auto: another mix of styles for every short; classic: the calm cinematic edit")
    ap.add_argument("--music", default=None, metavar="FILE", help="With --style auto: this song instead of assets/bgm/travel")
    ap.add_argument("--no-ref-song", action="store_true", help="With --reference: our own music instead of its sound")
    a = ap.parse_args()
    try:
        return make(a)
    except subprocess.CalledProcessError as e:
        print("FAILED: ffmpeg: " + (e.stderr or b"").decode("utf-8", "replace").strip()[-300:].replace("\n", " "), flush=True)
    except Exception as e:  # noqa: BLE001 - Chappie web reads this line
        print(f"FAILED: {e}", flush=True)
    return 1


def save_json(path: str, data) -> None:
    os.makedirs(os.path.dirname(os.path.abspath(path)), exist_ok=True)
    with open(path + ".tmp", "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=1)
    os.replace(path + ".tmp", path)


def make(a) -> int:

    src = os.path.abspath(a.folder)
    name = os.path.basename(src.rstrip("\\/")) or "trip"
    title = clean_text(a.title or name) or "Trip"
    a.sub = clean_text(a.sub)
    work = os.path.join(OUT, name)
    os.makedirs(work, exist_ok=True)
    from shorts_generator.people import person_folder

    a.out = person_folder(a.out, default="Travel")
    run_state: Dict = {}
    if a.resume:  # same layout as shorts_generator/local/checkpoint.py, which Chappie web reads
        try:
            with open(a.resume, encoding="utf-8") as f:
                run_state = json.load(f)
        except (OSError, ValueError):
            run_state = {"run_dir": os.path.join(a.out, f"{time.strftime('%Y-%m-%d %H-%M')} — {title} (travel)"),
                         "highlights": [None] * a.shorts, "done": {}, "plan": None}
            save_json(a.resume, run_state)
        if not os.path.isdir(run_state["run_dir"]):  # deleted: its shorts are made again
            run_state["done"] = {}
    shorts = run_state.get("plan")
    ref = None
    if a.reference and not shorts:  # before the long scan, so a bad link fails at once
        import style_ref

        ref = style_ref.profile(a.reference)
    labels = {} if shorts else scan(src, work, a.rescan)
    if a.scan_only:
        return 0
    plan_path = os.path.join(work, "plan_auto.json" if a.style == "auto" else "plan.json")
    tracks = sorted(os.path.join(BGM, f) for f in os.listdir(BGM) if f.lower().endswith((".mp3", ".m4a", ".wav"))) \
        if os.path.isdir(BGM) else []
    if shorts:
        print(f"[resume] {len(run_state['done'])} of {len(shorts)} shorts are already made", flush=True)
    elif ref:
        shots, used, shorts = candidate_shots(src, labels), set(), []
        for n in range(1, a.shorts + 1):
            track = tracks[(n - 1) % len(tracks)] if tracks and a.no_ref_song else None
            cut = style_ref.cut_plan(ref, shots, src, n, title, time.strftime("%Y"), used, track)
            if cut:
                shorts.append({"n": n, "theme": "reference", "ref": cut})
        if not shorts:
            raise RuntimeError("Not enough good mountain / ride / road / sunset shots in this folder.")
    elif a.style == "auto" and not (a.only and os.path.exists(plan_path)):
        import mountain_styles

        shorts = mountain_styles.plan_reels(src, labels, work, a.shorts, title, a.sub, [os.path.abspath(a.music)] if a.music else tracks)
        save_json(plan_path, shorts)
    elif os.path.exists(plan_path) and not (a.replan or a.rescan or a.resume):
        with open(plan_path, encoding="utf-8") as f:
            shorts = json.load(f)
    else:
        shots = candidate_shots(src, labels)
        print(f"{len(shots)} candidate shots: " + ", ".join(
            f"{lab} {sum(1 for s in shots if s['label'] == lab)}" for lab in LABELS if any(s['label'] == lab for s in shots)))
        shorts = [s for s in plan(shots, a.shorts, a.shots, tracks) if len(s["shots"]) >= 3]
        if not shorts:
            raise RuntimeError("Not enough good mountain / ride / road / sunset shots in this folder.")
        if len(shorts) < a.shorts:
            print(f"[plan] good shots for {len(shorts)} of {a.shorts} shorts only", flush=True)
        with open(plan_path, "w", encoding="utf-8") as f:
            json.dump(shorts, f, indent=1)
    if a.resume:
        run_state.update(plan=shorts, highlights=[s["n"] for s in shorts])
        save_json(a.resume, run_state)
    outdir = run_state.get("run_dir") or os.path.join(a.out, f"{name}_travel")
    if a.style == "auto" and not (ref or run_state):  # every run is a new set: never over the last one
        outdir += time.strftime(" %Y-%m-%d %H-%M")
    os.makedirs(outdir, exist_ok=True)
    made = []
    for i, sh in enumerate(shorts, 1):
        if a.only and sh["n"] != a.only:
            continue
        if str(i) in run_state.get("done", {}):
            made.append(run_state["done"][str(i)])
            continue
        print(f"[clip/local] {i}/{len(shorts)}: {title} {sh['theme']}", flush=True)
        if sh.get("mix"):
            import mountain_styles

            made.append(mountain_styles.render(sh["mix"], os.path.join(outdir, f"{title.lower()}_{sh['n']}_{sh['theme']}.mp4")))
            print(f"[short {sh['n']}] {made[-1]} ({sh['mix']['duration']:.1f}s)", flush=True)
        elif sh.get("ref"):
            import ref_render

            made.append(ref_render.render(sh["ref"], os.path.join(outdir, f"{title.lower()}_{sh['n']}_reference.mp4")))
        else:
            made.append(render_short(src, sh, work, outdir, title, a.sub))
        if a.resume:
            run_state["done"][str(i)] = made[-1]
            save_json(a.resume, run_state)
    print(f"Shorts folder: {outdir}")
    for path in made:
        print(f"clip: {path}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
