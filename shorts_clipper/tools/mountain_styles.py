"""Auto-mix styles for mountain / bike travel shorts: every short gets its own recipe, so no two look the same.

Styles, taken from the reels Deepak picked as references:
  openers  postcard (title scramble over an opening band), cutout (a frozen rider, the places change behind),
           drop (title on the first full-screen shots)
  blocks   beat (full-screen cuts with punch / whip / roll / shake), panels (3 stacked pictures), strips (tall slices
           sliding in), collage (wide slices, then tall ones), polaroid (photo stack), band (slow wide picture + words)
  looks    teal_orange, warm_film, cool_moody, clean;  now and then the whole reel is turned sideways

output/travel/style_history.json remembers the recipes, lines and shots already used: the least used come first.
Gemma (vision, this PC) checks each chosen shot and says where its subject is, so the 9:16 crop keeps it.
Used by travel_cinematic.py (--style auto, the default without a --reference).
"""
import hashlib
import json
import os
import random
import re
import subprocess
import sys
import urllib.request
from typing import Dict, Iterator, List, Optional

import cv2
import numpy as np
from PIL import Image, ImageDraw, ImageFont

HERE = os.path.dirname(os.path.abspath(__file__))
if HERE not in sys.path:
    sys.path.insert(0, HERE)
import ref_render  # noqa: E402
import style_ref  # noqa: E402
import travel_cinematic as tc  # noqa: E402

FPS = 30
HISTORY = os.path.join(tc.OUT, "style_history.json")
MODEL = os.path.join(tc.ROOT, "assets", "models", "u2net_human_seg.onnx")
MODEL_URL = "https://github.com/danielgatis/rembg/releases/download/v0.0.0/u2net_human_seg.onnx"
MODEL_MD5 = "c09ddc2e0104f800e3e1bb4652583d1f"

OPENERS = ["postcard", "cutout", "drop"]
BUSY = ["panels", "strips", "collage"]
CALM = ["polaroid", "band"]
LOOKS = {
    "teal_orange": "eq=contrast=1.10:saturation=1.12:gamma=1.03,colorbalance=rs=-0.06:bs=0.06:rm=0.03:bm=-0.03:rh=0.07:gh=0.03:bh=-0.07",
    "warm_film": "eq=contrast=1.06:saturation=1.08:gamma=1.05,colorbalance=rs=0.02:bs=-0.01:rm=0.04:bm=-0.04:rh=0.09:gh=0.04:bh=-0.09",
    "cool_moody": "eq=contrast=1.12:saturation=0.88:gamma=1.00,colorbalance=rs=-0.07:gs=-0.01:bs=0.07:rm=-0.03:bm=0.04:rh=0.01:bh=0.02",
    "clean": "eq=contrast=1.07:saturation=1.16:gamma=1.05",
}
FX = ["punch", "whip", "roll", "shake", "punch", "rgb"]
WORDS = {"mountain_view": "PAHAD", "bike_ride": "RIDE", "road": "RAASTA", "sky_sunset": "AASMAAN", "nature": "SUKOON",
         "town": "GALIYAN", "people": "YAAR"}
PAIRS = [["SHEHER MEIN ZINDAGI HAI", "PAHADON MEIN SUKOON"], ["YE SIRF PHOTO NAHI", "YAADEIN HAIN"],
         ["MANZIL TO BAHANA HAI", "RAASTA HI SAB KUCH HAI"], ["THODA DOOR", "KHUD KE PAAS"],
         ["NETWORK NAHI THA", "CONNECTION PURA THA"], ["PLAN CHHOTA THA", "YAADEIN BADI"]]
ENDS = ["PAHAD BULA RAHE HAIN", "PHIR CHALEIN?", "AGLI TRIP KAB?", "BAS NIKAL PADO", "WAPAS JAANA HAI", "YAHIN REH JAAUN?"]
LOOK_AT = ("This is one frame of a mountain trip video that will be cropped to a tall phone picture. Return JSON only: "
           '{"ok": true/false, "x": 0-100, "person": "none" | "far" | "close", "beauty": 1-10}  (ok: false when it is blurred, dark, turned on '
           "its side, or a finger, a hand on the lens or a passing car hides the view. x: where the main subject is from left (0) "
           "to right (100); the middle of the view when there is no subject. person: close when one person fills a good part. "
           "beauty: 9 a grand mountain, valley, river or sunset view, 5 an ordinary road or trees, 2 dull or messy)")
FINE = 5  # below this beauty a shot is not used


# ---------------------------------------------------------------- history

def load_json(path: str, default):
    try:
        with open(path, encoding="utf-8") as f:
            got = json.load(f)
        return got if isinstance(got, type(default)) else default
    except (OSError, ValueError):
        return default


def least_used(options: List, hist: Dict, key: str, rnd: random.Random):
    """The option used least so far; among equals the one not seen for longest, then by chance."""
    past = [v for r in hist.get("reels", []) for v in (r.get(key) if isinstance(r.get(key), list) else [r.get(key)])]
    last = {v: i for i, v in enumerate(past)}
    return min(options, key=lambda o: (past.count(o), last.get(o, -1), rnd.random()))


# ---------------------------------------------------------------- shots

class Shots:
    """The usable moments of a folder. take() gives the best one that is unlike what the reel already shows."""

    def __init__(self, src: str, labels: Dict[str, List[Dict]], work: str, hist: Dict):
        self.src, self.hist = src, hist
        self.path = os.path.join(work, "focus.json")
        self.focus = load_json(self.path, {})
        self.fps: Dict[str, float] = {}
        self.errors = 0
        self.pool: List[Dict] = []
        for name, rows in labels.items():
            folder = os.path.join(work, "frames", os.path.splitext(name)[0])
            files = sorted(f for f in os.listdir(folder) if f.endswith(".jpg")) if os.path.isdir(folder) else []
            soft = sorted(r["sharp"] for r in rows)[len(rows) // 5] if len(rows) >= 5 else 0
            for i, r in enumerate(rows):
                if r["label"] in ("bad", "indoor") or r["cine"] < (4 if r["label"] in ("people", "town") else 6) or r["sharp"] < soft:
                    continue
                self.pool.append({"clip": name, "t": r["t"], "label": r["label"], "score": r["cine"] + min(r["sharp"], 900) / 600,
                                  "pic": os.path.join(folder, files[i]) if i < len(files) else ""})
        self.reset()

    def reset(self) -> None:
        self.taken: List[Dict] = []

    @staticmethod
    def key(s: Dict) -> str:
        return f"{s['clip']}@{s['t']}"

    def seen(self, s: Dict) -> int:
        return self.hist.setdefault("shots", {}).get(self.key(s), 0)

    @staticmethod
    def signature(s: Dict) -> Optional[np.ndarray]:
        if "sig" not in s:
            img = cv2.imread(s["pic"]) if s["pic"] else None
            s["sig"] = None if img is None else cv2.resize(img, (16, 9), interpolation=cv2.INTER_AREA).astype(np.float32) / 255
        return s["sig"]

    def alike(self, s: Dict) -> bool:
        a = self.signature(s)
        limit = 0.13 if s["label"] == "bike_ride" else 0.09  # handlebar views look alike: they must differ more
        sigs = [o["sig"] for o in self.taken if o["sig"] is not None]
        return a is not None and bool(sigs) and float(np.abs(np.stack(sigs) - a).mean(axis=(1, 2, 3)).min()) < limit

    def look(self, s: Dict) -> Dict:
        """Gemma's view of the shot, kept in focus.json."""
        k = self.key(s)
        if "beauty" not in self.focus.get(k, {}):
            try:
                if s["pic"]:  # the frame of the scan: no need to open the clip again
                    with open(s["pic"], "rb") as f:
                        jpg = f.read()
                else:
                    jpg = style_ref._jpg(os.path.join(self.src, s["clip"]), "scale=640:-2", s["t"])
                d = style_ref._ask(LOOK_AT, jpg)
                x = max(0.0, min(100.0, float(d.get("x", 50))))
                self.focus[k] = {"ok": d.get("ok") is not False, "x": x / 100, "person": str(d.get("person") or "none"),
                                 "beauty": float(d.get("beauty", FINE))}
                self.errors = 0
                if len(self.focus) % 20 == 0:
                    tc.save_json(self.path, self.focus)
            except Exception as e:  # noqa: BLE001 - one bad answer: the middle of the picture
                self.errors += 1
                if self.errors >= 5:
                    raise RuntimeError(f"Gemma (Ollama) is not answering: {e}") from e
                return {"ok": True, "x": 0.5, "person": "none", "beauty": FINE}
        return self.focus[k]

    def dark(self, s: Dict) -> bool:
        a = self.signature(s)
        return a is not None and float(a.mean()) < 0.22

    def take(self, want: Optional[List[str]] = None, person: str = "", beauty: float = FINE) -> Dict:
        """`want`: these labels only, when there are any left. person="close": one person filling the picture; without it
        such shots are left out, as the crop would cut the head off."""
        last = self.taken[-1]["label"] if self.taken else ""
        clips = [s["clip"] for s in self.taken]
        rides = sum(s["label"] == "bike_ride" for s in self.taken)

        def worth(s: Dict) -> float:
            v = s["score"] - 4 * self.seen(s) - 2.5 * clips.count(s["clip"]) - (3 if s["label"] == last else 0)
            return v - (6 if s["label"] == "bike_ride" and rides >= 0.15 * (len(self.taken) + 4) else 0)

        used = {self.key(s) for s in self.taken}
        near = [(s["clip"], s["t"]) for s in self.taken]
        left = [s for s in self.pool if self.key(s) not in used and not any(c == s["clip"] and abs(t - s["t"]) < 8 for c, t in near)]
        for group in ([s for s in left if s["label"] in want] if want else [], left):
            tries = 0
            for s in sorted(group, key=lambda s: -worth(s)):
                if self.dark(s) or self.alike(s):
                    continue
                f = self.look(s)
                tries += 1
                if f["ok"] and (f["person"] == person if person else f["person"] != "close" and f["beauty"] >= beauty):
                    self.signature(s)
                    self.taken.append(s)
                    return self.out(s, f)
                if tries >= 25:
                    break
            if person:
                break
        if person:
            raise LookupError("no such shot")
        rest = [s for s in left if self.focus.get(self.key(s), {}).get("ok", True)] or left or self.pool
        s = max(rest, key=worth)  # a small folder: better something alike than nothing
        self.signature(s)
        self.taken.append(s)
        return self.out(s, self.look(s))

    def out(self, s: Dict, f: Dict) -> Dict:
        if s["clip"] not in self.fps:
            self.fps[s["clip"]] = tc.fps_of(os.path.join(self.src, s["clip"]))
        return {"clip": os.path.join(self.src, s["clip"]), "t": round(s["t"], 3), "label": s["label"], "x": round(f["x"], 3),
                "fast": self.fps[s["clip"]] >= 50}

    def done(self) -> None:
        for s in self.taken:
            self.hist["shots"][self.key(s)] = self.seen(s) + 1
        tc.save_json(self.path, self.focus)


# ---------------------------------------------------------------- cutout of a person

def person_mask(pic: np.ndarray) -> np.ndarray:
    """0..1 mask of the person in a BGR picture (U2-Net human segmentation on the processor)."""
    import onnxruntime as ort

    if not os.path.isfile(MODEL):
        print("[style] downloading the person cutout model (once, 168 MB)", flush=True)
        os.makedirs(os.path.dirname(MODEL), exist_ok=True)
        part, md5 = MODEL + ".part", hashlib.md5()
        with urllib.request.urlopen(MODEL_URL, timeout=60) as r, open(part, "wb") as f:
            while chunk := r.read(1 << 20):
                md5.update(chunk)
                f.write(chunk)
        if md5.hexdigest() != MODEL_MD5:
            os.remove(part)
            raise RuntimeError("the cutout model came damaged")
        os.replace(part, MODEL)
    net = ort.InferenceSession(MODEL, providers=["CPUExecutionProvider"])
    x = cv2.cvtColor(cv2.resize(pic, (320, 320), interpolation=cv2.INTER_AREA), cv2.COLOR_BGR2RGB).astype(np.float32)
    x = (x / max(1.0, float(x.max())) - (0.485, 0.456, 0.406)) / (0.229, 0.224, 0.225)
    m = net.run(None, {net.get_inputs()[0].name: x.transpose(2, 0, 1)[None].astype(np.float32)})[0][0, 0]
    m = (m - m.min()) / max(1e-6, float(m.max() - m.min()))
    m = cv2.resize(m, (pic.shape[1], pic.shape[0]), interpolation=cv2.INTER_CUBIC)
    m = np.clip((m - 0.35) / 0.4, 0, 1)
    count, lab, stats, _ = cv2.connectedComponentsWithStats((m > 0.5).astype(np.uint8))
    if count > 1:  # the biggest figure only
        big = 1 + int(np.argmax(stats[1:, cv2.CC_STAT_AREA]))
        m = m * cv2.dilate((lab == big).astype(np.uint8), np.ones((9, 9), np.uint8))
    return m.astype(np.float32)


def cuts_out(shot: Dict, size) -> bool:
    """Is there one clear figure, standing on the lower edge, that can be cut out of this shot?"""
    r = Reader(shot, *size, "null")
    try:
        pic = r.frame()
    finally:
        r.close()
    m = person_mask(pic) > 0.5
    area = float(m.mean())
    return 0.08 <= area <= 0.55 and bool(m[-12:].any()) and not m[: size[1] // 25].any()


# ---------------------------------------------------------------- plan

def plan_reel(n: int, shots: Shots, tracks: List[str], hist: Dict, title: str, sub: str) -> Dict:
    from reel_batch import beat_times

    rnd = random.Random(f"{title}{n}{len(hist.get('reels', []))}")
    shots.reset()
    track = least_used(tracks, hist, "music", rnd) if tracks else None
    if track:
        length = style_ref._probe(track)["duration"]
        rounds = sum(r.get("music") == track for r in hist.get("reels", []))  # the same song again = another part of it
        start = tc.music_start(track) + (rounds * 0.27 * length) % max(1.0, length - 45)
        first, *beat = beat_times(track, min(start, max(0.0, length - 40)), 36)
    else:
        first, beat = 0.0, [i * 0.65 for i in range(56)]
    if len(beat) > 9 and beat[8] - beat[0] < 8 * 0.45:  # a fast song: cut on every second beat
        beat = beat[::2]

    sideways = len(hist.get("reels", [])) % 5 == 4  # every fifth reel
    size = (1920, 1080) if sideways else (1080, 1920)
    look = least_used(list(LOOKS), hist, "look", rnd)
    opener = least_used(OPENERS, hist, "opener", rnd)
    busy1 = least_used(BUSY, hist, "blocks", rnd)
    busy2 = least_used([b for b in BUSY if b != busy1], hist, "blocks", rnd)
    calm = least_used(CALM, hist, "blocks", rnd)
    figure = None
    if opener == "cutout":
        for _ in range(4):
            try:
                figure = shots.take(["people"], person="close")
            except LookupError:
                break
            if cuts_out(figure, size):
                break
            shots.taken[-1]["score"] -= 100  # stays out of this run
            figure = None
        if not figure:
            opener = least_used(["postcard", "drop"], hist, "opener", rnd)

    order = [(opener, 4), ("beat", 6), (busy1, 5), ("beat", 6), (calm, 6), ("beat", 6), (busy2, 5), ("end", 5)]
    while sum(k for _, k in order) >= len(beat):  # a short song: smaller blocks
        order = [(name, max(3, k - 1)) for name, k in order]
        if all(k == 3 for _, k in order):
            break
    scenic, any_ = ["mountain_view", "sky_sunset", "nature"], None
    pair, end_line = least_used([p[0] for p in PAIRS], hist, "pair", rnd), least_used(ENDS, hist, "end", rnd)
    blocks, at, fx_last = [], 0, ""
    for name, k in order:
        times = [round(beat[min(i, len(beat) - 1)], 3) for i in range(at, at + k + 1)]
        if at == 0:
            times[0] = 0.0
        half = [round((a + b) / 2, 3) for a, b in zip(times, times[1:])]
        b: Dict = {"kind": name, "start": times[0], "end": times[-1]}
        if name == "beat":
            marks = [times[0]]
            for i in range(1, k):  # mostly one shot a beat, one long and one double-time moment
                if i != 1:
                    marks.append(times[i])
                if i == k - 2:
                    marks.append(half[i])
            marks = sorted(marks)
            b["shots"] = []
            for i, m in enumerate(marks):
                fx = "flash" if i == 0 else rnd.choice([f for f in FX if f != fx_last])
                fx_last = fx
                s = shots.take(any_)
                s.update(at=m, fx=fx, speed=1.8 if s["fast"] and s["label"] in ("bike_ride", "road") else 1.0)
                b["shots"].append(s)
            b["word"] = WORDS.get(b["shots"][0]["label"], "")
        elif name == "postcard":
            marks = [0.0] + sorted(times[1:-1] + half[1:])
            b["shots"] = [{**shots.take(scenic if i % 2 == 0 else any_), "at": m} for i, m in enumerate(marks)]
        elif name == "cutout":
            marks = sorted(times[:-1] + half)
            b["figure"], b["shots"] = figure, [{**shots.take(scenic), "at": m} for m in marks]
        elif name == "drop":
            b["shots"] = [{**shots.take(scenic if i == 0 else any_), "at": m, "fx": "flash" if i else ""} for i, m in enumerate((times[0], times[2]))]
        elif name == "panels":
            b["shots"] = [{**shots.take(any_), "at": m} for m in times[:3]]
        elif name == "strips":
            b["shots"] = [{**shots.take(any_), "at": m} for m in sorted(times[:3] + half[:2])]
        elif name == "collage":
            marks = sorted(times[:-1] + half)
            b["shots"] = [{**shots.take(any_), "at": m, "tall": i >= 4} for i, m in enumerate(marks[:9])]
        elif name == "polaroid":
            b["shots"] = [{**shots.take(["people"] if i % 2 == 0 else any_), "at": m} for i, m in enumerate(times[:-1])]
        elif name == "band":
            b["shots"] = [{**shots.take(scenic), "at": m, "speed": 0.5} for m in (times[0], times[k // 2])]
        if name in CALM:
            b["lines"], b["turn"] = next(p for p in PAIRS if p[0] == pair), times[k // 2]
        if name == "end":
            s = shots.take(["mountain_view", "sky_sunset"], beauty=7)
            b["shots"] = [{**s, "at": times[0], "fx": "flash", "speed": 0.5 if s["fast"] else 1.0}]
            b["line"] = end_line
        blocks.append(b)
        at += k
    shots.done()
    hist.setdefault("reels", []).append({"opener": opener, "blocks": [busy1, busy2, calm], "look": look, "sideways": sideways,
                                         "music": track, "pair": pair, "end": end_line})
    hist["reels"] = hist["reels"][-200:]
    return {"size": size, "look": look, "title": title.upper(), "sub": sub.upper(), "blocks": blocks,
            "duration": blocks[-1]["end"], "audio": track, "audio_start": round(first, 3)}


def plan_reels(src: str, labels: Dict, work: str, count: int, title: str, sub: str, tracks: List[str]) -> List[Dict]:
    hist = load_json(HISTORY, {})
    shots = Shots(src, labels, work, hist)
    if len({s["clip"] for s in shots.pool}) < 3 or len(shots.pool) < 15:
        raise RuntimeError("Not enough good mountain / ride / road / sunset shots in this folder.")
    out = []
    for n in range(1, count + 1):
        print(f"[plan] {n}/{count}: Gemma is choosing the shots", flush=True)
        mix = plan_reel(n, shots, tracks, hist, title, sub)
        print(f"[plan] {n}/{count}: {' > '.join(b['kind'] for b in mix['blocks'])}, {mix['look']}"
              + (", sideways" if mix["size"][0] > mix["size"][1] else ""), flush=True)
        out.append({"n": n, "theme": mix["blocks"][0]["kind"], "mix": mix})
        tc.save_json(HISTORY, hist)
    return out


# ---------------------------------------------------------------- draw

def ease(v: float) -> float:
    return 1 - (1 - max(0.0, min(1.0, v))) ** 3


class Reader:
    """Frames of one shot, cropped to w x h round its subject; the last frame stays when the clip ends."""

    def __init__(self, s: Dict, w: int, h: int, look: str):
        self.w, self.h, sp = w, h, float(s.get("speed", 1.0))
        vf = (f"setpts=(PTS-STARTPTS)/{sp:g},fps={FPS},scale={w}:{h}:force_original_aspect_ratio=increase:flags=bicubic,"
              f"crop={w}:{h}:'max(0,min(iw-ow,iw*{float(s.get('x', 0.5)):.3f}-ow/2))':(ih-oh)/2,{look}")
        self.p = subprocess.Popen(["ffmpeg", "-v", "error", "-hwaccel", "auto", "-ss", f"{max(0.0, s['t']):.3f}", "-i", s["clip"],
                                   "-an", "-vf", vf, "-f", "rawvideo", "-pix_fmt", "bgr24", "-"],
                                  stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, creationflags=ref_render.NO_WINDOW)
        self.last = np.zeros((h, w, 3), np.uint8)

    def frame(self) -> np.ndarray:
        raw = self.p.stdout.read(self.w * self.h * 3)
        if len(raw) == self.w * self.h * 3:
            self.last = np.frombuffer(raw, np.uint8).reshape(self.h, self.w, 3)
        return self.last

    def close(self) -> None:
        self.p.kill()
        self.p.stdout.close()
        self.p.wait()


def warp(f: np.ndarray, z: float, dx: float = 0, dy: float = 0, rot: float = 0) -> np.ndarray:
    h, w = f.shape[:2]
    m = cv2.getRotationMatrix2D((w / 2, h / 2), rot, z)
    m[:, 2] += (dx, dy)
    return cv2.warpAffine(f, m, (w, h), flags=cv2.INTER_LINEAR, borderMode=cv2.BORDER_REFLECT_101)


def flash(f: np.ndarray, i: int, long: int = 5, top: float = 0.85) -> np.ndarray:
    if i >= long:
        return f
    a = top * (1 - i / long) ** 1.6
    return cv2.addWeighted(f, 1 - a, np.full_like(f, 255), a, 0)


def effect(f: np.ndarray, fx: str, i: int, n: int) -> np.ndarray:
    """Frame `i` of a full-screen shot of `n` frames."""
    h = f.shape[0]
    z, dx, dy, rot = 1.02 + 0.035 * i / max(n, 1), 0.0, 0.0, 0.0
    fade = float(np.exp(-i / 3))
    if fx in ("punch", "rgb", "flash"):
        z += 0.15 * fade
    elif fx == "shake":
        z, dx, dy = z + 0.05 * fade, 22 * fade * np.sin(i * 2.4), 16 * fade * np.cos(i * 3.1)
    elif fx == "roll":
        z, rot = z + 0.12 * fade, 5 * fade
    elif fx == "whip" and i < 4:
        dy = -(1 - ease((i + 1) / 4)) * h * 0.45
    g = warp(f, z, dx, dy, rot)
    if fx == "whip" and i < 4:
        g = cv2.blur(g, (1, int(140 * (1 - i / 4)) | 1))
    if fx == "rgb" and i < 5:
        d = 16 - 3 * i
        g = np.dstack([np.roll(g[..., 0], -d, 1), g[..., 1], np.roll(g[..., 2], d, 1)])
    return flash(g, i) if fx == "flash" else g


class Words:
    """Centred text as cached masks."""

    def __init__(self, w: int, h: int):
        self.w, self.h, self.kept = w, h, {}

    def mask(self, text: str, size: int, y: float) -> np.ndarray:
        key = (text, size, y)
        if key not in self.kept:
            hindi = bool(re.search(r"[\u0900-\u097f]", text))
            path, gap = tc.FONT_HINDI if hindi else tc.FONT, 0 if hindi else size // 12
            limit = min(self.w, 1080) * 0.88
            while True:
                font = ImageFont.truetype(path, size)
                parts = [text] if hindi else list(text)
                wide = sum(font.getlength(p) + gap for p in parts) - gap
                if wide <= limit or size <= 20:
                    break
                size = max(20, int(size * limit / wide))
                gap = 0 if hindi else size // 12
            img = Image.new("L", (self.w, self.h), 0)
            d, x = ImageDraw.Draw(img), (self.w - wide) / 2
            for p in parts:
                d.text((x, self.h * y), p, font=font, fill=255, anchor="lm")
                x += font.getlength(p) + gap
            self.kept[key] = np.asarray(img, np.float32) / 255
        return self.kept[key]

    def put(self, f: np.ndarray, text: str, size: int, y: float, op: float = 1.0) -> np.ndarray:
        if not text or op <= 0:
            return f
        m = self.mask(text, size, y)
        rows = np.where(m.any(axis=1))[0]
        if not len(rows):
            return f
        a, b = max(0, rows[0] - 30), min(self.h, rows[-1] + 31)
        m, f = m[a:b], f.copy()
        shade = cv2.GaussianBlur(m, (0, 0), 9)[..., None] * 0.6 * op
        part, m = f[a:b] * (1 - shade), m[..., None] * op
        f[a:b] = (part * (1 - m) + 255 * m).astype(np.uint8)
        return f


def scramble(text: str, share: float, seed: int) -> str:
    rnd, keep = random.Random(seed), int(len(text) * share)
    return "".join(c if j < keep or c == " " else rnd.choice("ABCDEFGHJKLMNPRSTUVXYZ0123456789") for j, c in enumerate(text))


def slide(canvas: np.ndarray, pic: np.ndarray, x: int, y: int) -> None:
    """Paste `pic` with its corner at x, y; parts outside the canvas are cut."""
    h, w = canvas.shape[:2]
    a, b, c, d = max(0, x), max(0, y), min(w, x + pic.shape[1]), min(h, y + pic.shape[0])
    if c > a and d > b:
        canvas[b:d, a:c] = pic[b - y:d - y, a - x:c - x]


def card(canvas: np.ndarray, pic: np.ndarray, rot: float, dx: float, dy: float, z: float) -> np.ndarray:
    h, w = canvas.shape[:2]
    ch, cw = pic.shape[:2]
    m = cv2.getRotationMatrix2D((cw / 2, ch / 2), rot, z if h > w else z * 0.78)
    m[:, 2] += (w / 2 - cw / 2 + dx, h * 0.45 - ch / 2 + dy)
    a = cv2.warpAffine(np.ones((ch, cw), np.float32), m, (w, h))
    shade = cv2.resize(cv2.GaussianBlur(cv2.resize(a, (w // 4, h // 4)), (0, 0), 7), (w, h))[..., None] * 0.5
    a = a[..., None]
    return (canvas * (1 - shade) * (1 - a) + cv2.warpAffine(pic, m, (w, h)) * a).astype(np.uint8)


def draw(b: Dict, plan: Dict, words: Words) -> Iterator[np.ndarray]:
    """The frames of one block."""
    w, h = plan["size"]
    look, kind, shots = LOOKS[plan["look"]], b["kind"], b["shots"]
    line = 1920 / h  # text gaps are measured on an upright picture
    f0 = round(b["start"] * FPS)
    n = round(b["end"] * FPS) - f0
    marks = [max(0, round(s["at"] * FPS) - f0) for s in shots] + [n]
    readers: Dict[int, Reader] = {}

    def read(k: int, rw: int, rh: int, **kw) -> np.ndarray:
        if k not in readers:
            readers[k] = Reader({**shots[k], **kw}, rw, rh, look)
        return readers[k].frame()

    def drop(before: int) -> None:
        for k in [k for k in readers if k < before]:
            readers.pop(k).close()

    try:
        base = np.zeros((h, w, 3), np.uint8)
        extra: Dict = {}
        for i in range(n):
            t = i / FPS
            cur = max(k for k in range(len(shots)) if marks[k] <= i or k == 0)
            j, long = i - marks[cur], marks[cur + 1] - marks[cur]
            if kind in ("beat", "drop", "end"):
                drop(cur)
                g = effect(read(cur, w, h), shots[cur].get("fx", ""), j, long)
                if kind == "beat" and cur == 0:
                    g = words.put(g, b.get("word", ""), 150, 0.72, min(1, (i + 1) / 2, (long - j) / 3))
                elif kind == "drop":
                    share = min(1.0, i / (0.45 * n))
                    g = words.put(g, scramble(plan["title"], share, i // 2), 150, 0.44, min(1, (n - i) / 3))
                    g = words.put(g, plan["sub"], 44, 0.44 + 0.07 * line, min(1, i / 12, (n - i) / 3))
                elif kind == "end":
                    share = min(1.0, max(0.0, (t - 0.5) / 0.5))
                    if t > 0.5:
                        g = words.put(g, scramble(b["line"], share, i // 2), 96, 0.24)
                        g = words.put(g, plan["title"], 40, 0.24 + 0.06 * line, min(1, (t - 0.5) * 2))
                    g = (g * min(1.0, max(0.0, (n - 4 - i) / 14))).astype(np.uint8)
            elif kind in ("postcard", "band"):
                drop(cur)
                bw, bh = w, (608 if h > w else 804)
                pic = warp(read(cur, bw, bh), 1.03 + 0.05 * j / max(1, long) + (0.1 * np.exp(-j / 3) if kind == "band" else 0))
                tall = bh
                if kind == "postcard":
                    tall = int(bh * (0.03 + 0.97 * ease((t - 0.3) / max(0.6, n / FPS * 0.65)))) if t > 0.3 else 0
                g = base.copy()
                if tall > 1:
                    top = (bh - tall) // 2
                    g[(h - tall) // 2:(h - tall) // 2 + tall] = pic[top:top + tall]
                if kind == "postcard":
                    g = words.put(g, scramble(plan["title"], min(1.0, t / 1.3), i // 2), 104, 0.5, min(1, (i + 1) / 4))
                    g = words.put(g, plan["sub"], 34, 0.5 - 0.037 * line, min(1, i / 10))
            elif kind == "cutout":
                drop(cur)
                if not extra:
                    r = Reader(b["figure"], w, h, look)
                    extra["pic"] = r.frame().copy()
                    r.close()
                    extra["mask"] = person_mask(extra["pic"])
                z = 1.0 + 0.05 * i / n
                back = warp(read(cur, w, h), 1.08 + 0.10 * np.exp(-j / 2))
                m = warp(extra["mask"], z, 0, (z - 1) * -h / 2)[..., None]
                shade = cv2.resize(cv2.GaussianBlur(cv2.resize(m, (w // 4, h // 4)), (0, 0), 10), (w, h))[..., None] * 0.45
                g = (back * (1 - shade) * (1 - m) + warp(extra["pic"], z, 0, (z - 1) * -h / 2) * m).astype(np.uint8)
                g = words.put(g, scramble(plan["title"], min(1.0, i / (0.5 * n)), i // 2), 150, 0.87 - 0.07 * line, min(1, i / 6))
                g = words.put(g, plan["sub"], 44, 0.87, min(1, i / 12))
            elif kind in ("panels", "strips", "collage"):
                g = base.copy()
                wide = [k for k in range(len(shots)) if not (kind == "strips" or shots[k].get("tall"))]
                upright = [k for k in range(len(shots)) if k not in wide]
                gap = 6 if kind == "panels" else 0
                for group, tall in ((wide, False), (upright, True)):
                    for p, k in enumerate(group):
                        if marks[k] > i:
                            continue
                        size = ((w if tall else h) - gap * (len(group) - 1)) / len(group)
                        a, z = int(p * (size + gap)), int((p + 1) * size + p * gap)
                        pw, ph = (z - a, h) if tall else (w, z - a)
                        pic = read(k, pw, ph)
                        if kind == "panels":
                            pic = warp(pic, 1.03 + 0.14 * np.exp(-(i - marks[k]) / 2.6))
                        gone = 1 - ease((i - marks[k] + 1) / 7)
                        side = 1 if p % 2 else -1
                        slide(g, pic, a if tall else int(side * gone * w), int(side * gone * h) if tall else a)
                if upright and wide and marks[upright[-1]] + 7 < i:
                    drop(upright[0])  # all covered now
                g = flash(g, i, 4, 0.6)
            else:  # polaroid
                if cur != extra.get("cur", -1):
                    rnd = random.Random(f"{shots[cur]['clip']}{cur}")
                    drop(cur)
                    pic = read(cur, 700, 778)
                    if "cur" in extra:
                        base = card(base, extra["card"], *extra["pose"], 1.0)
                    else:
                        back = cv2.GaussianBlur(cv2.resize(pic, (w // 4, h // 4)), (0, 0), 9)
                        base = cv2.resize((back * 0.45).astype(np.uint8), (w, h))
                    frame = np.full((920, 760, 3), 244, np.uint8)
                    frame[30:808, 30:730] = pic
                    extra.update(cur=cur, card=frame, pose=(rnd.choice([-1, 1]) * rnd.uniform(3, 9), rnd.uniform(-70, 70), rnd.uniform(-60, 60) * h / 1920))
                g = card(base, extra["card"], *extra["pose"], 1 + 0.55 * (1 - ease((j + 1) / 6)))
                g = flash(g, j, 3, 0.5)
            if kind in CALM:
                second = b["start"] + t >= b["turn"]
                since = (b["start"] + t - (b["turn"] if second else b["start"])) * FPS
                g = words.put(g, b["lines"][second], 64, 0.5 if kind == "band" else 0.84 if h > w else 0.93, min(1, since / 6, (n - i) / 3))
            yield g
    finally:
        drop(len(shots) + 1)


def render(plan: Dict, out: str) -> str:
    w, h = plan["size"]
    total = float(plan["duration"])
    part = out[:-4] + ".part.mp4"
    cmd = ["ffmpeg", "-y", "-v", "error", "-f", "rawvideo", "-pix_fmt", "bgr24", "-s", "1080x1920", "-r", str(FPS), "-i", "-"]
    if plan.get("audio"):
        cmd += ["-ss", f"{plan['audio_start']:.3f}", "-i", plan["audio"], "-map", "0:v", "-map", "1:a:0", "-af",
                f"apad,afade=t=in:d=0.1,afade=t=out:st={max(0.0, total - 0.8):.3f}:d=0.8,loudnorm=I=-14:TP=-1.5,aresample=48000",
                "-c:a", "aac", "-b:a", "192k"]
    cmd += ["-vf", "scale=out_color_matrix=bt709:out_range=tv,format=yuv420p"] + ref_render.encoder() + [
        "-colorspace", "bt709", "-color_primaries", "bt709", "-color_trc", "bt709", "-movflags", "+faststart", "-t", f"{total:.3f}", part]
    enc = subprocess.Popen(cmd, stdin=subprocess.PIPE, creationflags=ref_render.NO_WINDOW)
    words = Words(w, h)
    try:
        for b in plan["blocks"]:
            for f in draw(b, plan, words):
                enc.stdin.write(np.ascontiguousarray(cv2.rotate(f, cv2.ROTATE_90_CLOCKWISE) if w > h else f).tobytes())
            words.kept.clear()
    finally:
        enc.stdin.close()
        code = enc.wait()
    if code or abs(style_ref._probe(part)["duration"] - total) > 0.3:
        raise RuntimeError(f"{os.path.basename(out)} came out broken")
    os.replace(part, out)
    return out
