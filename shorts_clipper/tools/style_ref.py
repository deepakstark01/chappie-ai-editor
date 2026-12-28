"""Style reference: a YouTube Short / Instagram Reel link -> what its edit looks like, for our own edit to follow.

Measured from the video: length, cut times, layout (full / wide band / turned sideways), colours, white flashes.
Seen by Gemma (vision, local GPU through Ollama): captions, emoji, memes, cards, letters intro, photo stack, energy.
Kept in output/references/<id>.mp4 + .json, so one link is looked at once.

    python tools/style_ref.py https://www.instagram.com/reel/XXXX/
"""
import base64
import hashlib
import json
import os
import re
import subprocess
import sys
import urllib.request
from typing import Dict, List, Optional
from urllib.parse import urlsplit

from dotenv import load_dotenv

load_dotenv()  # shorts_clipper/.env: Ollama address, browser login for downloads
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
OUT = os.path.join(ROOT, "output", "references")
HOSTS = {"youtube.com", "www.youtube.com", "m.youtube.com", "youtu.be", "instagram.com", "www.instagram.com"}
OLLAMA = os.getenv("OLLAMA_BASE_URL", "http://localhost:11434").rstrip("/").replace("//localhost", "//127.0.0.1")  # localhost costs 2 s a call on Windows
MODEL = os.getenv("STYLE_REF_LLM", "gemma4:12b")
MAX_SECONDS = 180
VERSION = 5
NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0)

PROMPT = """These are 9 frames, in time order (left to right, top to bottom), of one short vertical video. Describe how it is EDITED, not what it is about.
Return JSON only:
{"captions": "none" | "one_word" | "few_words" | "sentences",   (subtitles of speech; a title or a watermark is not a caption)
 "caption_box": true/false,       (a solid box behind the words)
 "caption_color": "white" | "yellow" | "green" | "cyan" | "pink" | "orange",   (colour of the highlighted word)
 "emoji": true/false,             (emoji or sticker graphics added on top)
 "memes": true/false,             (meme pictures or reaction clips cut in)
 "cards": true/false,             (designed info boxes / lists on top)
 "photo_stack": true/false,       (several smaller photos laid over a bigger picture)
 "energy": "calm" | "medium" | "hype",
 "funny": true/false}"""
STUDY = """6 frames, in time order, of ONE professionally edited vertical video. Study how its added graphics LOOK, so that another designer can copy the style.
Return JSON only:
{"cards": "how its info graphics are made: background, frame, lettering (handwritten, bold, serif ...), colours, how things are arranged, arrows, ticks, product pictures",
 "titles": "how titles and big words look: font, colour, outline, box, place",
 "captions": "how the subtitles look: font, colours of normal and strong words, box or no box, how many words, place",
 "caption_box": true/false,    (the subtitles of the speech stand in a filled box)
 "colours": ["#rrggbb", up to 5 colours of the GRAPHICS, the background of the graphics first],
 "design": "chalk" | "pills" | "note" | "tiles" | "type" | "panel"}    (closest: chalk = handwriting or drawings on a black board; pills = outlined or filled rounded labels,
 rows with ticks; note = paper; tiles = blocks side by side; type = only very big letters; panel = a plain dark panel with icons)"""
BOX = ("Look for the subtitles of the speech in this picture (a line or two of text, mostly in the lower half; not a title). Do they stand in a filled box "
       'or bar of their own? Return JSON only: {"subtitles": true/false, "box": true/false}')
LETTERS = ("Is this picture only one big word or number standing alone on a plain background (photos may fill the inside of its "
           'letters)? Read it. Return JSON only, for example {"alone": true, "word": "2024"} or {"alone": false, "word": ""}')
TURNED = ("Is this picture shown the right way up, or was it turned on its side by 90 degrees (horizon vertical, sky at the "
          'left or right edge, buildings and people lying down)? Return JSON only: {"turned": true/false}')


def check_url(url: str) -> str:
    url = (url or "").strip()
    try:
        p = urlsplit(url)
        ok = p.scheme == "https" and (p.hostname or "").lower() in HOSTS and not p.username and p.port in (None, 443)
    except ValueError:
        ok = False
    if not ok or len(url) > 300:
        raise ValueError("The reference must be a YouTube Short or Instagram Reel link.")
    return url


def fetch(url: str) -> str:
    """Download the reference once; returns the file."""
    url = check_url(url)
    m = re.search(r"(?:/shorts/|/reels?/|/p/|v=|youtu\.be/|/tv/)([A-Za-z0-9_-]{5,20})", url)
    path = os.path.join(OUT, (m.group(1) if m else hashlib.md5(url.encode()).hexdigest()[:12]) + ".mp4")
    if os.path.isfile(path):
        return path
    os.makedirs(OUT, exist_ok=True)
    print("[reference] downloading the reference video", flush=True)
    import yt_dlp

    opts = {"quiet": True, "noprogress": True, "no_warnings": True, "noplaylist": True, "outtmpl": path[:-4] + ".%(ext)s",
            "format": "bestvideo[height<=1920]+bestaudio/best", "merge_output_format": "mp4",
            "js_runtimes": {"deno": {}, "node": {}}, "remuxvideo": "mp4",
            "match_filter": yt_dlp.utils.match_filter_func(f"!is_live & duration <=? {MAX_SECONDS}")}
    browser, _, profile = os.getenv("YTDLP_COOKIES_BROWSER", "").strip().partition(":")
    if browser.strip():
        opts["cookiesfrombrowser"] = (browser.strip().lower(), profile.strip() or None, None, None)
    try:
        with yt_dlp.YoutubeDL(opts) as ydl:
            ydl.download([url])
    except Exception as e:  # noqa: BLE001 - shown to the user
        raise RuntimeError("The reference could not be downloaded (private, removed, or a login is needed): "
                           + str(e).replace("\n", " ")[:160]) from e
    if not os.path.isfile(path):
        raise RuntimeError(f"The reference could not be used: only videos up to {MAX_SECONDS // 60} minutes.")
    return path


def _probe(path: str) -> Dict:
    d = json.loads(subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format=duration:stream=codec_type",
                                   "-of", "json", path], capture_output=True, text=True, creationflags=NO_WINDOW).stdout)
    return {"duration": float(d["format"]["duration"]), "audio": any(s["codec_type"] == "audio" for s in d["streams"])}


def _frames(path: str, fps: float, w: int, h: int):
    """All frames at `fps`, squeezed to w x h, as one array."""
    import numpy as np

    raw = subprocess.run(["ffmpeg", "-v", "error", "-i", path, "-an", "-vf", f"fps={fps:g},scale={w}:{h}", "-f", "rawvideo",
                          "-pix_fmt", "rgb24", "-"], capture_output=True, creationflags=NO_WINDOW).stdout
    return np.frombuffer(raw, np.uint8)[: len(raw) // (w * h * 3) * (w * h * 3)].reshape(-1, h, w, 3)


def _cuts(path: str) -> List[float]:
    out = subprocess.run(["ffmpeg", "-hide_banner", "-v", "error", "-i", path, "-an", "-vf",
                          "scale=320:-2,select='gt(scene,0.1)',metadata=print:file=-", "-f", "null", "-"],
                         capture_output=True, text=True, creationflags=NO_WINDOW).stdout
    cuts: List[float] = []
    for t in re.findall(r"pts_time:([\d.]+)", out):
        if not cuts or float(t) - cuts[-1] >= 0.2:  # one transition is one cut
            cuts.append(round(float(t), 3))
    return cuts


def _ask(prompt: str, jpg: bytes) -> Dict:
    # no num_ctx here or in the other Gemma calls: another context size than the chat bots use makes Ollama reload the model
    body = json.dumps({"model": MODEL, "stream": False, "format": "json", "think": False, "keep_alive": "5m",
                       "options": {"temperature": 0.1},
                       "messages": [{"role": "user", "content": prompt, "images": [base64.b64encode(jpg).decode()]}]}).encode()
    req = urllib.request.Request(OLLAMA + "/api/chat", body, {"Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=300) as r:
        d = json.loads(json.loads(r.read())["message"]["content"])
    if not isinstance(d, dict):
        raise ValueError("no JSON object")
    return d


def _jpg(path: str, vf: str, at: float = 0.0) -> bytes:
    return subprocess.run(["ffmpeg", "-v", "error", "-ss", f"{at:.3f}", "-i", path, "-an", "-vf", vf, "-frames:v", "1",
                           "-f", "image2pipe", "-c:v", "mjpeg", "-q:v", "3", "-"], capture_output=True,
                          creationflags=NO_WINDOW).stdout


def analyse(path: str) -> Dict:
    """The style profile of a downloaded reference (kept beside it)."""
    import cv2
    import numpy as np

    keep = path[:-4] + ".style.json"
    try:
        with open(keep, encoding="utf-8") as f:
            saved = json.load(f)
        if saved.get("version") == VERSION:
            return dict(saved, video=path)
    except (OSError, ValueError):
        pass
    p: Dict = {"version": VERSION, **_probe(path)}
    dur = p["duration"]
    p["cuts"] = [c for c in _cuts(path) if 0.2 <= c <= dur - 0.2]

    pics = _frames(path, 10, 90, 160)
    if not len(pics):
        raise RuntimeError("The reference video could not be read.")
    rows = pics.astype(np.float32).std(axis=2).max(axis=2)  # how much each row of each frame varies
    flat = (rows < 6).mean(axis=0) > 0.85
    top = int(np.argmin(flat)) if not flat.all() else 0
    bottom = int(np.argmin(flat[::-1])) if not flat.all() else 0
    band = top >= 24 and bottom >= 24  # 15 % of the height, above and below
    p["bg"] = [int(v) for v in np.median(pics[:, : max(1, top)].reshape(-1, 3), axis=0)] if band else [0, 0, 0]
    inside = pics[:, top:160 - bottom] if band else pics
    light = inside.reshape(len(inside), -1).mean(axis=1)
    white = [i / 10 for i in range(len(light)) if light[i] > 235 and (i == 0 or light[i - 1] <= 235)]
    p["flash"] = [t for t in white if t > 0.5][:6]
    body = inside[(light > 25) & (light < 235)]
    body = (body if len(body) else inside)[::5]
    hsv = cv2.cvtColor(body.reshape(1, -1, 3), cv2.COLOR_RGB2HSV)[0].astype(np.float32)
    lab = cv2.cvtColor(body.reshape(1, -1, 3), cv2.COLOR_RGB2LAB)[0].astype(np.float32)
    p["sat"], p["warm"] = round(float(hsv[:, 1].mean() / 255), 3), round(float(lab[:, 2].mean() - 128) / 128, 3)

    print(f"[reference] Gemma ({MODEL}) is looking at the reference", flush=True)
    seen: Dict = {}
    try:
        seen = _ask(PROMPT, _jpg(path, f"fps={9.2 / dur:.5f},scale=300:-2,tile=3x3:padding=6:color=gray"))
    except Exception as e:  # noqa: BLE001 - the measured part still works
        print(f"[reference] Gemma could not describe it ({str(e)[:100]}); using cuts, layout and colours only", flush=True)
    p["study"] = []
    for part in (0.0, 0.5):  # two sheets of large frames: small print cannot be read on nine little ones
        try:
            p["study"].append(_ask(STUDY, _jpg(path, f"fps={12.2 / dur:.5f},scale=400:-2,tile=3x2:padding=6:color=gray", dur * part)))
        except Exception as e:  # noqa: BLE001
            print(f"[reference] half of it could not be studied ({str(e)[:80]})", flush=True)
    boxes = []
    for part in (0.15, 0.4, 0.65, 0.9) if p["study"] and seen.get("captions") not in (None, "none") else ():
        try:
            got = _ask(BOX, _jpg(path, "scale=540:-2", dur * part))
            boxes += [got.get("box") is True] if got.get("subtitles") is True else []
        except Exception:  # noqa: BLE001
            pass
    p["boxed"] = sum(boxes) * 2 > len(boxes)
    turned = 0
    if not band:
        for part in (0.2, 0.5, 0.8):
            try:
                turned += _ask(TURNED, _jpg(path, "scale=540:-2", dur * part)).get("turned") is True
            except Exception:  # noqa: BLE001
                pass
    p["layout"] = "band" if band else "rotated" if turned >= 2 else "full"

    def pick(key: str, allowed, default):
        return seen.get(key) if seen.get(key) in allowed else default

    p["seen"] = bool(seen)
    p["captions"] = pick("captions", ("none", "one_word", "few_words", "sentences"), "few_words")
    p["caption_color"] = pick("caption_color", ("white", "yellow", "green", "cyan", "pink", "orange"), "yellow")
    p["energy"] = pick("energy", ("calm", "medium", "hype"), "medium")
    if len(p["cuts"]) / dur > 1.2:  # nine still frames do not show the pace
        p["energy"] = "hype"
    for k in ("caption_box", "emoji", "memes", "cards", "photo_stack", "funny"):
        p[k] = seen.get(k) is True
    p["intro_text"] = ""
    if band and p["cuts"] and p["cuts"][0] >= 1.0:  # letters need time on their own before the first cut
        try:
            got = _ask(LETTERS, _jpg(path, "scale=540:-2", p["cuts"][0] - 0.15))
            if got.get("alone") is True:
                p["intro_text"] = re.sub(r"[^\w ]+", "", str(got.get("word") or "")).strip()[:12]
        except Exception:  # noqa: BLE001
            pass
    if p["seen"]:  # a failed look is asked again next time
        with open(keep, "w", encoding="utf-8") as f:
            json.dump(p, f, indent=1)
    return dict(p, video=path)


def describe(p: Dict) -> str:
    cuts = p["cuts"]
    pace = f"{len(cuts)} cuts in {p['duration']:.0f}s"
    layout = {"band": "wide picture on plain bars", "rotated": "turned sideways", "full": "full frame"}[p["layout"]]
    extra = [k.replace("_", " ") for k in ("emoji", "memes", "cards", "photo_stack", "funny") if p[k]]
    if p["intro_text"]:
        extra.append("letters intro")
    if p["flash"]:
        extra.append("white flash")
    return f"{layout}, {pace}, captions {p['captions'].replace('_', ' ')}, {p['energy']}" + (", " + ", ".join(extra) if extra else "")


def look_text(p: Dict) -> str:
    """The studied look in words, for the model that designs the graphics."""
    rows = []
    for k in ("cards", "titles", "captions"):
        said = list(dict.fromkeys(str(s.get(k) or "").strip()[:420] for s in p.get("study") or [] if s.get(k)))
        if said:
            rows.append(f"{k}: " + " / ".join(said))
    cols = [c for s in p.get("study") or [] for c in s.get("colours") or [] if isinstance(c, str) and re.fullmatch(r"#[0-9a-fA-F]{6}", c)]
    if cols:
        rows.append("colours: " + ", ".join(dict.fromkeys(cols)))
    return "; ".join(rows)


def design_env(p: Dict) -> Dict[str, str]:
    """What the cards and captions of our own edit take from this video (kit.py, design.py)."""
    return {"STYLE_REFERENCE": f"{describe(p)}; caption colour {p.get('caption_color', '')}; {look_text(p)}", "STYLE_CARDS": design_of(p),
            "STYLE_BOX": "1" if p["captions"] == "sentences" and (p["caption_box"] or p["boxed"]) else "0", "STYLE_PACE": f"{p['duration'] / (len(p['cuts']) + 1):.1f}"}


def design_of(p: Dict) -> str:
    got = [str(s.get("design")) for s in p.get("study") or [] if s.get("design") and s.get("design") != "panel"]
    return max(got, key=got.count) if got else "panel" if p.get("study") else ""


def profile(url: str) -> Dict:
    p = analyse(fetch(url))
    print(f"[reference] style: {describe(p)}", flush=True)
    return p


def edit_env(p: Dict, gaming: bool) -> Dict[str, str]:
    """The profile as settings of the shorts editor (spoken shorts: gaming / talking head)."""
    if not p["seen"]:
        return {}
    env = {"CAPTION_PRESET": "oneword" if p["captions"] == "one_word" else "pill" if p["caption_box"] else "default",
           "CAPTION_COLORS": {"green": "lime", "cyan": "cyan", "pink": "pink", "orange": "orange"}.get(p["caption_color"], "classic"),
           "MEME_CUTAWAYS": "on" if p["memes"] or p["funny"] else "off",
           "SHORTS_STYLE": "meme" if p["funny"] or p["memes"] else "hype" if p["energy"] == "hype" else "clean"}
    if gaming:
        env["EDIT_LOOK"] = "full" if p["cards"] else "fun" if p["emoji"] or p["memes"] or p["funny"] else "clean"
    elif not (p["emoji"] or p["memes"] or p["cards"] or p["funny"]):
        env["EDIT_LOOK"] = "clean"
    return env


def cut_plan(p: Dict, shots: List[Dict], src: str, n: int, title: str, year: str, used: set,
             track: Optional[str] = None) -> Optional[Dict]:
    """A plan for ref_render.py: this folder's shots on the cut times of the reference. `shots`: candidates,
    best first ({clip, t, len, label, score, fps}); `used` collects (clip, t) over the shorts of a run."""
    total = min(p["duration"], 60.0)
    if p.get("only"):  # kinds of shots this reel is made of
        shots = [s for s in shots if s["label"] in p["only"]] or shots
    cuts = [c for c in p["cuts"] if c < total - 0.2]
    if len(cuts) < 3:  # one long take: a calm pace of our own
        step = max(1.2, total / 12)
        cuts = [round(step * k, 3) for k in range(1, int(total / step))]
    intro = p["intro_text"]
    edges = (cuts if intro else [0.0] + cuts) + [total]
    slots = list(zip(edges, edges[1:]))
    cards: List[Dict] = []
    if p["photo_stack"] and len(slots) >= 6:  # a longer moment in the middle holds the photo stack
        mid = min(range(1, len(slots) - 1), key=lambda k: abs(slots[k][0] - total * 0.45))
        end = mid
        while slots[end][1] - slots[mid][0] < 1.2 and end < len(slots) - 2:
            end += 1
        a, b = slots[mid][0], slots[end][1]
        slots[mid:end + 1] = [(a, b)]
        cards = [{"start": round(a + (b - a) * 0.17 * (k + 1), 3), "end": b, "x": x, "y": y, "w": 0.36}
                 for k, (x, y) in enumerate(((0.62, 0.03), (0.42, 0.24), (0.22, 0.45), (0.02, 0.62)))]
    need = len(slots) + len(cards)
    if len(shots) < min(need, 6):
        return None

    chosen: List[Dict] = []
    per_clip: Dict[str, int] = {}
    fresh = [s for s in shots if (s["clip"], s["t"]) not in used]
    pool = fresh if len(fresh) >= need else fresh + [s for s in shots if s not in fresh]  # later shorts may reuse
    while len(chosen) < need and pool:
        last = chosen[-1]["label"] if chosen else ""
        a, b = slots[len(chosen)] if len(chosen) < len(slots) else (0, 0)
        long = b - a
        # best shot, but another kind than the last one and not the same clip again and again
        best = max(pool, key=lambda s: s["score"] - (3 if s["label"] == last else 0) - 2.5 * per_clip.get(s["clip"], 0) - (2.5 if s["len"] < long else 0)
                   - (6 if (s["clip"], s["t"]) in used else 0))
        pool.remove(best)
        chosen.append(best)
        per_clip[best["clip"]] = per_clip.get(best["clip"], 0) + 1
    count = len(chosen)
    used.update((s["clip"], s["t"]) for s in chosen)

    def at(k: int) -> Dict:
        s = chosen[k % count]
        return {"clip": os.path.join(src, s["clip"]), "t": round(s["t"] + 0.3, 3)}

    out_shots = []
    for k, (a, b) in enumerate(slots):
        slow = chosen[k % count]["fps"] >= 50 and b - a >= 1.0
        out_shots.append({"start": a, "end": b, "speed": 0.5 if slow else 1.0, **at(k)})
    for k, c in enumerate(cards):
        c.update(at(len(slots) + k))
    result = {"layout": p["layout"], "bg": p["bg"], "fps": 60 if len(slots) / total > 1 else 30, "duration": round(total, 3),
              "shots": out_shots, "cards": cards,
              "flash": [min((a for a, _ in slots), key=lambda a: abs(a - f)) for f in p["flash"] if f < total],
              "grade": {"sat": round(max(1.0, min(1.35, 1.0 + (p["sat"] - 0.2) * 0.8)), 3), "contrast": 1.08,
                        "warm": round(max(-0.05, min(0.08, p["warm"] / 2)), 3)},
              "audio": track or (p["video"] if p["audio"] else None), "audio_start": 0.0}
    for k in ("band_h", "words", "snow", "black"):  # written by hand into <id>.style.json beside the reference
        if p.get(k):
            result[k] = p[k]
    if p.get("grade"):
        result["grade"] = p["grade"]
    if intro:
        text = year if intro.isdigit() and len(intro) == 4 else title.upper()[:12]
        letters = len(text.replace(" ", ""))
        span = max(0.1, edges[0] - 0.7)
        result["intro"] = {"text": text, "reveal": [round(span * k / max(1, letters - 1), 3) for k in range(letters)],
                           "shots": [at(k) for k in range(min(letters, count))]}
    return result


if __name__ == "__main__":
    for _s in (sys.stdout, sys.stderr):
        if hasattr(_s, "reconfigure"):
            _s.reconfigure(encoding="utf-8", errors="replace")
    print(json.dumps(profile(sys.argv[1]), indent=1, ensure_ascii=False))
