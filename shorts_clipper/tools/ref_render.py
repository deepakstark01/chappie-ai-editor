"""Render a reel from a cut plan (JSON): clips at exact times, in the layout of a reference reel.

    python tools/ref_render.py plan.json out.mp4

Plan: {"layout": "band" | "rotated" | "full", "fps": 60, "duration": s, "audio": file or null, "audio_start": s,
       "grade": {"sat": 1.15, "contrast": 1.08, "warm": 0.0}, "bg": [0, 0, 0],
       "shots": [{"start", "end", "clip", "t", "speed"}],
       "intro": {"text": "2026", "reveal": [s per letter], "shots": [one per letter: {"clip", "t"}]},   optional
       "cards": [{"start", "end", "x", "y", "w", "clip", "t"}],   optional: x, y, w are shares of the picture
       "flash": [s, ...],                                          optional white flashes
       "band_h": 1440, "snow": 0.6, "black": [[start, end], ...],  optional: height of the band, falling snow 0..1, fades to black
       "words": [{"text", "t", "end", "x", "y", "size", "dark"}]}  optional: a word goes from blurred to sharp at t; x, y = its left middle, shares of the picture
layout: band = wide picture in the middle of a plain vertical frame; rotated = wide picture turned 90 degrees
(the viewer turns the phone); full = 9:16 crop.
"""
import json
import os
import subprocess
import sys
from typing import Dict, List, Optional

import cv2
import numpy as np
from PIL import Image, ImageDraw, ImageFont

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
FONT = os.path.join(ROOT, "assets", "fonts", "Anton-Regular.ttf")
W, H = 1080, 1920
NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0)


class Reader:
    """Frames of one clip from second `t`, scaled and cropped to w x h."""

    def __init__(self, clip: str, t: float, w: int, h: int, fps: float, speed: float = 1.0, grade: str = ""):
        self.w, self.h, self.last = w, h, None
        vf = (f"setpts={1 / speed:.4f}*(PTS-STARTPTS),fps={fps:g},scale={w}:{h}:force_original_aspect_ratio=increase:"
              f"flags=bicubic,crop={w}:{h}" + (("," + grade) if grade else ""))
        self.p = subprocess.Popen(["ffmpeg", "-v", "error", "-ss", f"{max(0.0, t):.3f}", "-i", clip, "-an", "-vf", vf,
                                   "-f", "rawvideo", "-pix_fmt", "bgr24", "-"], stdout=subprocess.PIPE,
                                  stderr=subprocess.DEVNULL, creationflags=NO_WINDOW)

    def frame(self) -> Optional[np.ndarray]:
        raw = self.p.stdout.read(self.w * self.h * 3)
        if len(raw) == self.w * self.h * 3:
            self.last = np.frombuffer(raw, np.uint8).reshape(self.h, self.w, 3)
        return self.last  # past the end of the clip: its last frame stays

    def close(self) -> None:
        self.p.kill()
        self.p.stdout.close()
        self.p.wait()


def encoder() -> List[str]:
    """The graphics card's H.264 encoder when it works here (AMD, then NVIDIA), else the processor."""
    for args in (["-c:v", "h264_amf", "-quality", "quality", "-rc", "cqp", "-qp_i", "17", "-qp_p", "19", "-qp_b", "21"],
                 ["-c:v", "h264_nvenc", "-preset", "p5", "-rc", "vbr", "-cq", "18", "-b:v", "0"]):
        test = subprocess.run(["ffmpeg", "-v", "error", "-f", "lavfi", "-i", "color=s=1080x1920:d=0.1"] + args
                              + ["-pix_fmt", "yuv420p", "-f", "null", "-"], capture_output=True, creationflags=NO_WINDOW)
        if test.returncode == 0:
            return args
    return ["-c:v", "libx264", "-preset", "medium", "-crf", "17"]


def grade_filter(g: Dict) -> str:
    warm = max(-0.12, min(0.12, float(g.get("warm", 0.0))))
    cold = max(0.0, min(1.0, float(g.get("cold", 0.0))))  # winter look: greens go grey-blue, light areas go to a cool white
    if cold:
        return (f"hue=s={1 - 0.62 * cold:.3f},eq=contrast={1 + 0.16 * cold:.3f}:brightness={0.035 * cold:.3f},"
                f"colorbalance=rs={-0.07 * cold:.3f}:bs={0.10 * cold:.3f}:rm={-0.07 * cold:.3f}:bm={0.09 * cold:.3f}:rh={-0.02 * cold:.3f}:bh={0.05 * cold:.3f},"
                f"vignette=angle={0.42 * cold:.3f}")
    return (f"eq=saturation={float(g.get('sat', 1.15)):.3f}:contrast={float(g.get('contrast', 1.08)):.3f}:gamma=1.05,"
            f"colorbalance=rs={-0.04 + warm / 2:.3f}:bs={0.04 - warm / 2:.3f}:rh={0.04 + warm:.3f}:bh={-0.04 - warm:.3f}")


def letters(text: str, width: int) -> List[Dict]:
    """One mask per letter of the intro text, laid out to `width` px: x, y, w, h, mask (0..1)."""
    size = 100
    size = int(size * width / max(1, ImageFont.truetype(FONT, size).getlength(text)))
    font = ImageFont.truetype(FONT, min(size, 620))
    x, out = (W - font.getlength(text)) / 2, []
    for ch in text:
        l, t, r, b = font.getbbox(ch)
        if r > l and b > t:
            img = Image.new("L", (r - l, b - t), 0)
            ImageDraw.Draw(img).text((-l, -t), ch, font=font, fill=255)
            out.append({"x": int(x + l), "top": t, "w": r - l, "h": b - t,
                        "mask": np.asarray(img, np.float32)[..., None] / 255})
        x += font.getlength(ch)
    if out:
        top, bottom = min(o["top"] for o in out), max(o["top"] + o["h"] for o in out)
        for o in out:
            o["y"] = int(H / 2 - (bottom - top) / 2 + o["top"] - top)
    return out


def word_layers(words: List[Dict], pw: int, ph: int) -> List[Dict]:
    """Each word as masks, blurred to sharp: thin wide slanted letters."""
    font_file, out = os.path.join(ROOT, "assets", "fonts", "Inter.ttf"), []
    for w in words:
        size = int(ph * float(w.get("size", 0.05)))
        font = ImageFont.truetype(font_file, size)
        try:
            font.set_variation_by_axes([32, 400] if len(font.get_variation_axes()) > 1 else [400])
        except (OSError, AttributeError):
            pass
        gap, pad = size * 0.06, size
        wide = int(sum(font.getlength(c) * 1.12 + gap for c in w["text"]) + pad * 2 + size * 0.4)
        img, x = Image.new("L", (wide, size * 3), 0), float(pad)
        for c in w["text"]:
            ImageDraw.Draw(img).text((x, size * 1.5), c, font=font, fill=255, anchor="lm")
            x += font.getlength(c) * 1.12 + gap
        img = img.transform(img.size, Image.AFFINE, (1, 0.21, -0.21 * size * 1.5, 0, 1, 0), Image.BICUBIC)  # slanted
        sharp = np.asarray(img, np.float32) / 255
        out.append({**w, "x0": int(pw * w["x"]) - pad, "y0": int(ph * w["y"]) - int(size * 1.5),
                    "masks": [cv2.GaussianBlur(sharp, (0, 0), size * b) if b else sharp for b in (0.30, 0.20, 0.12, 0.06, 0.02, 0)],
                    "shade": cv2.GaussianBlur(sharp, (0, 0), size * 0.10)})
    return out


def draw_words(pic: np.ndarray, layers: List[Dict], t: float) -> None:
    for w in layers:
        if not w["t"] <= t < w["end"]:
            continue
        p = min(1.0, (t - w["t"]) / 0.45)
        a = min(1.0, p * 1.6) * min(1.0, (w["end"] - t) / 0.2)
        m = w["masks"][min(5, int(p * 6))]
        x, y, (h, wd) = w["x0"], w["y0"], m.shape
        l, tp, r, b = max(0, x), max(0, y), min(pic.shape[1], x + wd), min(pic.shape[0], y + h)
        if r <= l or b <= tp:
            continue
        part = (slice(tp - y, b - y), slice(l - x, r - x))
        area, ink = pic[tp:b, l:r].astype(np.float32), 20.0 if w.get("dark") else 255.0
        area *= 1 - (w["shade"][part][..., None] * a * (0.0 if w.get("dark") else 0.55))
        k = m[part][..., None] * a
        pic[tp:b, l:r] = np.clip(area * (1 - k) + ink * k, 0, 255).astype(np.uint8)


class Snow:
    """Soft flakes in three depths that fall and sway."""

    def __init__(self, w: int, h: int, amount: float):
        rng = np.random.default_rng(7)
        self.w, self.h, self.flakes = w, h, []
        for count, r, speed, light in ((150, 2.0, 150, 0.75), (60, 3.6, 260, 0.65), (14, 10.0, 430, 0.28)):
            y, x = np.mgrid[-3 * r:3 * r + 1, -3 * r:3 * r + 1]
            dot = np.exp(-(x * x + y * y) / (2 * (r * 0.75) ** 2)).astype(np.float32) * light
            for _ in range(int(count * amount)):
                self.flakes.append((rng.uniform(0, w), rng.uniform(0, h), speed * rng.uniform(0.7, 1.3), rng.uniform(0, 6.3), rng.uniform(8, 30), dot * rng.uniform(0.5, 1.0)))

    def draw(self, pic: np.ndarray, t: float) -> None:
        for x, y, v, phase, sway, dot in self.flakes:
            s = dot.shape[0]
            px, py = int((x + t * v * 0.22 + sway * np.sin(t * 1.3 + phase)) % (self.w + s)) - s, int((y + t * v) % (self.h + s)) - s
            l, tp, r, b = max(0, px), max(0, py), min(self.w, px + s), min(self.h, py + s)
            if r > l and b > tp:
                a = dot[tp - py:b - py, l - px:r - px, None]
                area = pic[tp:b, l:r]
                area[:] = (area + (255 - area) * a).astype(np.uint8)


def ease(v: float) -> float:
    v = max(0.0, min(1.0, v))
    return 1 - (1 - v) ** 3


def render(plan: Dict, out: str) -> str:
    fps, total = float(plan.get("fps", 60)), float(plan["duration"])
    layout = plan.get("layout", "full")
    pw, ph = {"band": (W, int(plan.get("band_h") or 608) // 2 * 2), "rotated": (H, W), "full": (W, H)}[layout]
    look = grade_filter(plan.get("grade") or {})
    bg = np.empty((H, W, 3), np.uint8)
    bg[:] = tuple(int(c) for c in reversed(plan.get("bg") or [0, 0, 0]))
    shots = sorted(plan["shots"], key=lambda s: s["start"])
    cards = plan.get("cards") or []
    intro = plan.get("intro") or {}
    glyphs = letters(str(intro.get("text") or ""), 900) if intro else []
    intro_end = shots[0]["start"] if shots else 0.0
    readers: Dict[str, Reader] = {}
    words = word_layers(plan.get("words") or [], pw, ph)
    snow = Snow(pw, ph, float(plan["snow"])) if plan.get("snow") else None

    def reader(key: str, *args, **kw) -> Reader:
        if key not in readers:
            readers[key] = Reader(*args, **kw)
        return readers[key]

    cmd = ["ffmpeg", "-y", "-v", "error", "-f", "rawvideo", "-pix_fmt", "bgr24", "-s", f"{W}x{H}", "-r", f"{fps:g}", "-i", "-"]
    if plan.get("audio"):
        fade = max(0.0, total - 0.25)
        cmd += ["-ss", f"{float(plan.get('audio_start', 0)):.3f}", "-i", plan["audio"], "-map", "0:v", "-map", "1:a:0?",
                "-af", f"afade=t=out:st={fade:.3f}:d=0.25", "-c:a", "aac", "-b:a", "192k"]
    cmd += encoder() + ["-pix_fmt", "yuv420p", "-movflags", "+faststart", "-t", f"{total:.3f}", out]
    enc = subprocess.Popen(cmd, stdin=subprocess.PIPE, creationflags=NO_WINDOW)
    try:
        for n in range(int(round(total * fps))):
            t = (n + 0.5) / fps
            canvas = bg.copy()
            i = next((k for k in range(len(shots) - 1, -1, -1) if shots[k]["start"] <= t), None)
            if i is None:  # intro: the clips play inside the letters
                for k, g in enumerate(glyphs):
                    at = float(intro["reveal"][min(k, len(intro["reveal"]) - 1)])
                    if t < at:
                        continue
                    s = intro["shots"][k % len(intro["shots"])]
                    pic = reader(f"g{k}", s["clip"], s["t"], g["w"] + g["w"] % 2, g["h"] + g["h"] % 2, fps, grade=look).frame()
                    if pic is None:
                        continue
                    shown = int(g["h"] * ease((t - at) / 0.35))
                    m = g["mask"][:shown]
                    area = canvas[g["y"]:g["y"] + shown, g["x"]:g["x"] + g["w"]]
                    area[:] = (pic[:shown, :g["w"]] * m + area * (1 - m)).astype(np.uint8)
            else:
                for k in [k for k in readers if k[0] == "g" or (k[0] == "s" and int(k[1:]) < i)]:
                    readers.pop(k).close()
                s = shots[i]
                pic = reader(f"s{i}", s["clip"], s["t"], pw, ph, fps, s.get("speed", 1.0), look).frame()
                pic = np.zeros((ph, pw, 3), np.uint8) if pic is None else pic.copy()
                for k, c in enumerate(cards):
                    if c["start"] <= t < c["end"]:
                        cw = int(pw * c["w"]) // 2 * 2
                        ch = int(cw * 9 / 16) // 2 * 2
                        small = reader(f"c{k}", c["clip"], c["t"], cw, ch, fps, grade=look).frame()
                        if small is None:
                            continue
                        z = 0.8 + 0.2 * ease((t - c["start"]) / 0.12)  # pops in
                        small = cv2.resize(small, (int(cw * z), int(ch * z)), interpolation=cv2.INTER_AREA)
                        x = max(0, min(pw - small.shape[1], int(pw * c["x"] + (cw - small.shape[1]) / 2)))
                        y = max(0, min(ph - small.shape[0], int(ph * c["y"] + (ch - small.shape[0]) / 2)))
                        pic[y:y + small.shape[0], x:x + small.shape[1]] = small
                for f in plan.get("flash") or []:
                    if f <= t < f + 0.22:
                        a = 1 - (t - f) / 0.22
                        pic = (pic * (1 - a) + 255 * a).astype(np.uint8)
                if snow:
                    snow.draw(pic, t)
                draw_words(pic, words, t)
                for a, b in plan.get("black") or []:
                    if a <= t < b:
                        pic = (pic * max(0.0, 1 - (t - a) / max(0.05, (b - a) * 0.7))).astype(np.uint8)
                if layout == "rotated":
                    pic = cv2.rotate(pic, cv2.ROTATE_90_CLOCKWISE)
                y = (H - pic.shape[0]) // 2
                canvas[y:y + pic.shape[0], :] = pic
            enc.stdin.write(canvas.tobytes())
    finally:
        for r in readers.values():
            r.close()
        enc.stdin.close()
        code = enc.wait()
    if code:
        raise RuntimeError(f"ffmpeg could not write {os.path.basename(out)}")
    return out


if __name__ == "__main__":
    with open(sys.argv[1], encoding="utf-8") as fh:
        render(json.load(fh), sys.argv[2])
