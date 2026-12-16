"""Motion-graphics overlay drawn with Pillow + numpy, no browser (the open-edits approach).

Same effects, props and timing as the Remotion overlay (shorts_clipper/motion/src/Overlay.tsx):
keyword pop, emoji burst, cut streak, shockwave, end card; plus a ?/! burst (Pillow only). Spring/easing math and the spark burst
follow open-edits' hyper_edits.py / light_fx.py (MIT, Kevin Bahrabadi).

Only the stretches where an effect is visible are drawn. Each stretch → transparent ProRes 4444 .mov.

    python -m shorts_generator.local.motion_pil <props.json> <out-prefix>
prints [{"file": "<out-prefix>_0.mov", "start": 1.23}, ...] like render.mjs.
"""
import hashlib
import json
import math
import os
import subprocess
import sys
from functools import lru_cache
from typing import Dict, List, Tuple

import numpy as np
from PIL import Image, ImageDraw, ImageFilter, ImageFont

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.abspath(os.path.join(HERE, "..", ".."))
FONT_DIR = os.path.join(ROOT, "assets", "fonts")
EMOJI_FONT = r"C:\Windows\Fonts\seguiemj.ttf"
with open(os.path.join(ROOT, "motion", "src", "timing.json"), encoding="utf-8") as _f:
    TIMING = json.load(_f)

P: Dict = {}  # props of the current render (set per worker)


# --------------------------------------------------------------------------- math
def clamp01(p: float) -> float:
    return 0.0 if p < 0 else 1.0 if p > 1 else p


def interp(x: float, x0: float, x1: float, y0: float, y1: float) -> float:
    return y0 + (y1 - y0) * clamp01((x - x0) / (x1 - x0)) if x1 != x0 else y1


def spring(t: float, damping: float = 10.0, stiffness: float = 100.0, mass: float = 1.0) -> float:
    """Damped spring 0→1 (open-edits hyper_edits.spring; same physics as Remotion's spring())."""
    if t <= 0:
        return 0.0
    w0 = math.sqrt(stiffness / mass)
    zeta = damping / (2 * math.sqrt(stiffness * mass))
    if zeta < 1:
        wd = w0 * math.sqrt(1 - zeta * zeta)
        return 1 - math.exp(-zeta * w0 * t) * (math.cos(wd * t) + (zeta * w0 / wd) * math.sin(wd * t))
    if zeta == 1:
        return 1 - math.exp(-w0 * t) * (1 + w0 * t)
    s1 = -w0 * (zeta - math.sqrt(zeta * zeta - 1))
    s2 = -w0 * (zeta + math.sqrt(zeta * zeta - 1))
    return 1 - (s2 * math.exp(s1 * t) - s1 * math.exp(s2 * t)) / (s2 - s1)


def rnd(key: str) -> float:
    """Deterministic 0..1 per key (like Remotion's random(seed))."""
    return int(hashlib.md5(key.encode()).hexdigest()[:8], 16) / 0xFFFFFFFF


def hex_rgb(h: str):
    h = h.lstrip("#")
    return tuple(int(h[i:i + 2], 16) for i in (0, 2, 4))


# --------------------------------------------------------------------------- sprites
def _fade(im: Image.Image, a: float) -> Image.Image:
    if a >= 0.999:
        return im
    im = im.copy()
    im.putalpha(im.getchannel("A").point(lambda v: int(v * max(0.0, a))))
    return im


def paste_center(canvas: Image.Image, sprite: Image.Image, cx: float, cy: float,
                 scale: float = 1.0, angle: float = 0.0, alpha: float = 1.0) -> None:
    """Scale, rotate (degrees, clockwise like CSS) and fade a sprite, centred on (cx, cy)."""
    if scale <= 0.01 or alpha <= 0.004:
        return
    im = sprite
    if abs(scale - 1) > 0.002:
        im = im.resize((max(1, round(im.width * scale)), max(1, round(im.height * scale))), Image.BILINEAR)
    if abs(angle) > 0.05:
        im = im.rotate(-angle, resample=Image.BICUBIC, expand=True)
    im = _fade(im, alpha)
    x, y = round(cx - im.width / 2), round(cy - im.height / 2)
    canvas.alpha_composite(im, (max(0, x), max(0, y)), (max(0, -x), max(0, -y)))


@lru_cache(maxsize=32)
def keyword_sprite(text: str, color: str, size: int) -> Image.Image:
    """Anton word, thick black stroke, hard drop shadow + soft shadow (CSS text-shadow)."""
    font = ImageFont.truetype(os.path.join(FONT_DIR, "Anton-Regular.ttf"), size)
    stroke = round(size * 0.11)
    l, t, r, b = font.getbbox(text, stroke_width=stroke)
    pad = 50
    w, h = r - l + 2 * pad, b - t + 2 * pad + 14
    org = (pad - l, pad - t)
    soft = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    ImageDraw.Draw(soft).text((org[0], org[1] + 14), text, font=font, fill=(0, 0, 0, 140),
                              stroke_width=stroke, stroke_fill=(0, 0, 0, 140))
    im = soft.filter(ImageFilter.GaussianBlur(15))
    d = ImageDraw.Draw(im)
    d.text((org[0], org[1] + 10), text, font=font, fill=(0, 0, 0, 255), stroke_width=stroke, stroke_fill=(0, 0, 0, 255))
    d.text(org, text, font=font, fill=hex_rgb(color) + (255,), stroke_width=stroke, stroke_fill=(0, 0, 0, 255))
    return im


@lru_cache(maxsize=8)
def glow_sprite(w: int, h: int) -> Image.Image:
    """Elliptical radial gradient: white .85 → yellow .35 at 55% → clear."""
    yy, xx = np.mgrid[0:h, 0:w].astype(np.float32)
    d = np.sqrt(((xx - w / 2) / (w / 2)) ** 2 + ((yy - h / 2) / (h / 2)) ** 2)
    k = np.clip(d / 0.55, 0, 1)
    a = np.where(d < 0.55, 0.85 + (0.35 - 0.85) * k, 0.35 * np.clip((1 - d) / 0.45, 0, 1))
    rgb = np.where((d < 0.55)[..., None], np.stack([255 + 0 * k, 255 + (229 - 255) * k, 255 * (1 - k)], -1),
                   np.array([255, 229, 0], np.float32))
    arr = np.dstack([rgb, a[..., None] * 255]).astype(np.uint8)
    return Image.fromarray(arr, "RGBA")


@lru_cache(maxsize=32)
def emoji_sprite(emoji: str, size: int, shadow: bool = False) -> Image.Image:
    font = ImageFont.truetype(EMOJI_FONT, size)
    l, t, r, b = font.getbbox(emoji)
    pad = 30 if shadow else 6
    im = Image.new("RGBA", (r - l + 2 * pad, b - t + 2 * pad + (10 if shadow else 0)), (0, 0, 0, 0))
    ImageDraw.Draw(im).text((pad - l, pad - t), emoji, font=font, embedded_color=True)
    if not shadow:
        return im
    sh = Image.new("RGBA", im.size, (0, 0, 0, 0))
    sh.putalpha(im.getchannel("A").point(lambda v: v // 2))
    sh = sh.transform(sh.size, Image.AFFINE, (1, 0, 0, 0, 1, -10)).filter(ImageFilter.GaussianBlur(7))
    sh.alpha_composite(im)
    return sh


@lru_cache(maxsize=2)
def streak_sprite(width: int, height: int) -> np.ndarray:
    """Soft white bar 0.55·W wide, 1.4·H tall, skewed -18° (CSS skewX) — premultiplied RGBA float."""
    bw, bh = int(width * 0.55), int(height * 1.4)
    shear = math.tan(math.radians(18))
    extra = int(shear * bh / 2) + 2
    xs = np.arange(bw + 2 * extra, dtype=np.float32)
    rows = np.arange(bh, dtype=np.float32) - bh / 2
    u = (xs[None, :] - extra + rows[:, None] * shear) / bw  # skewX(-18deg): top leans right
    stops = np.array([0, 0.45, 0.5, 0.55, 1.0]), np.array([0, 0.55, 0.8, 0.55, 0])
    a = np.interp(u, *stops) * ((u >= 0) & (u <= 1))
    return a.astype(np.float32), extra


# --------------------------------------------------------------------------- effects
def keyword_pop(c: Image.Image, f: int, k: Dict, y: float, index: int) -> None:
    fps, width = P["fps"], P["width"]
    total = round(TIMING["keywordHold"] * fps)
    if f < 0 or f > total:
        return
    t = f / fps
    pop = spring(t, damping=9, stiffness=210, mass=0.6)
    out = interp(f, total - 0.14 * fps, total, 1, 0)
    scale = pop * interp(out, 0, 1, 0.6, 1)
    tilt = (4 if index % 2 else -4) * (1 - pop * 0.5)
    wobble = math.sin(t * 9) * 1.2 * interp(f, 0, 0.6 * fps, 1, 0)
    size = min(160, int((width * 0.86) / max(4, len(k["text"]) * 0.55)))
    glow = interp(f, 0, 0.25 * fps, 1, 0)
    cy = y + size / 2
    if glow * out > 0.01:
        g = glow_sprite(int(size * 4.5), int(size * 2.2))
        paste_center(c, g, width / 2, y - size * 0.6 + g.height / 2, scale=0.5 + pop, alpha=glow * out)
    spark_burst(c, width / 2, cy, t, hex_rgb(k.get("color") or "#FFE500"), rad=size * 2.6)
    paste_center(c, keyword_sprite(k["text"], k.get("color") or "#FFE500", size), width / 2, cy,
                 scale=scale, angle=tilt + wobble, alpha=out)


def spark_burst(c: Image.Image, cx: float, cy: float, t: float, color, n: int = 14,
                life: float = 0.38, rad: float = 220) -> None:
    """open-edits light_fx.spark_burst: dots flying out with trails as the word lands."""
    p = clamp01(t / life)
    if p <= 0 or p >= 1:
        return
    layer = Image.new("RGBA", (int(rad * 2.4), int(rad * 2.4)), (0, 0, 0, 0))
    d = ImageDraw.Draw(layer)
    ox, oy = layer.width / 2, layer.height / 2
    a = int(230 * (1 - p))
    e = 1 - (1 - p) ** 2
    for i in range(n):
        ang = i / n * math.tau + 0.4
        rr = rad * e * (0.8 + 0.4 * rnd(f"sp{i}"))
        x, y = ox + math.cos(ang) * rr, oy + math.sin(ang) * rr * 0.55
        s = max(2, int(9 * (1 - p)))
        d.line([ox + math.cos(ang) * rr * 0.4, oy + math.sin(ang) * rr * 0.22, x, y], fill=color + (a // 2,), width=4)
        d.ellipse([x - s, y - s, x + s, y + s], fill=color + (a,))
    paste_center(c, layer, cx, cy)


def emoji_pop(c: Image.Image, f: int, e: Dict, y: float, seed: int) -> None:
    fps, width = P["fps"], P["width"]
    total = round(TIMING["emojiBurst"] * fps)
    if f < 0 or f > total:
        return
    # talking head (full frame): rise up the left / right edge so the burst never covers the face
    full = P["gameHeight"] > P["height"] * 0.9
    x0 = width / 2 if not full else (width * 0.13 if seed % 2 == 0 else width * 0.87)
    spread = 0.75 if not full else 0.16
    fade = interp(f, total - 0.35 * fps, total, 1, 0)
    big = spring(f / fps, damping=7, stiffness=240, mass=0.5)
    big_rot = math.sin(f / fps * 14) * 12 * interp(f, 0, 0.8 * fps, 1, 0.15)
    small = emoji_sprite(e["emoji"], 90)
    for i in range(6):
        r = lambda n: rnd(f"{seed}-{i}-{n}")  # noqa: E731
        delay = round(r(0) * 0.25 * fps)
        g = f - delay
        if g < 0:
            continue
        p = interp(g, 0, total - delay, 0, 1)
        dx = (r(1) - 0.5) * width * spread
        rise = 260 + r(2) * 380
        s = spring(g / fps, damping=12, stiffness=200) * (0.55 + r(3) * 0.5)
        cx = x0 + dx * math.sqrt(p)
        cy = y - 60 - rise * (1 - (1 - p) * (1 - p)) + small.height / 2
        paste_center(c, small, cx, cy, scale=s, angle=(r(4) - 0.5) * 70 * p, alpha=fade)
    bs = emoji_sprite(e["emoji"], 170 if not full else 140, shadow=True)
    paste_center(c, bs, x0, y - 250 + 105, scale=big, angle=big_rot, alpha=fade)


# "?" = confused / asking (yellow, white, cyan); "!" = surprise (red, yellow, white)
MARK_COLORS = {"?": ("#FFE500", "#FFFFFF", "#3BD8FF"), "!": ("#FF3B3B", "#FFE500", "#FFFFFF")}
# (x as share of width, y as share of the game band, font size, tilt°, delay s): beside the action,
# not on it — one big mark on the left, two smaller ones on the right.
MARK_SLOTS = ((0.17, 0.42, 250, -14, 0.0), (0.83, 0.30, 190, 12, 0.09), (0.74, 0.62, 140, 20, 0.17))


def mark_burst(c: Image.Image, f: int, m: Dict, seed: int) -> None:
    """Three big ?s (or !s) spring in at the sides of the gameplay, wobble, bob up and fade."""
    fps, width = P["fps"], P["width"]
    top, gh = P["gameTop"], P["gameHeight"]
    total = round(TIMING["markBurst"] * fps)
    if f < 0 or f > total:
        return
    mark = m.get("mark") or "?"
    fade = interp(f, total - 0.3 * fps, total, 1, 0)
    side = -1 if seed % 2 else 1  # alternate which side gets the big one
    for i, (fx, fy, size, tilt, delay) in enumerate(MARK_SLOTS):
        g = f - round(delay * fps)
        if g < 0:
            continue
        t = g / fps
        pop = spring(t, damping=8, stiffness=260, mass=0.6)
        wob = math.sin(t * 11 + i) * 10 * interp(g, 0, 0.7 * fps, 1, 0.25)
        x = width * (fx if side > 0 else 1 - fx)
        y = top + gh * fy - 50 * clamp01(t / TIMING["markBurst"])
        color = MARK_COLORS.get(mark, MARK_COLORS["?"])[i]
        paste_center(c, keyword_sprite(mark, color, size), x, y,
                     scale=pop, angle=(tilt * side) + wob, alpha=fade)


def cut_streak(c: Image.Image, f: int, t: float) -> None:
    fps, width = P["fps"], P["width"]
    top, height = P["gameTop"], P["gameHeight"]
    g = f - round(t * fps) + round(TIMING["cutLead"] * fps)
    total = round(TIMING["cutLen"] * fps)
    if g < 0 or g > total:
        return
    a, extra = streak_sprite(width, height)
    x = int(interp(g, 0, total, -width * 0.9, width * 1.1)) - extra
    y = top - int(height * 0.2)
    # clip the bar to the game band
    sx0, sy0 = max(0, -x), max(0, top - y)
    dx0, dy0 = max(0, x), top
    w = min(a.shape[1] - sx0, width - dx0)
    h = min(a.shape[0] - sy0, top + height - dy0, c.height - dy0)
    if w <= 0 or h <= 0:
        return
    alpha = (a[sy0:sy0 + h, sx0:sx0 + w] * 255).astype(np.uint8)
    layer = Image.new("RGBA", (w, h), (255, 255, 255, 0))
    layer.putalpha(Image.fromarray(alpha, "L"))
    c.alpha_composite(layer, (dx0, dy0))


def shockwave(c: Image.Image, f: int, t: float) -> None:
    fps, width, height = P["fps"], P["width"], P["height"]
    cx, cy = width / 2, P["gameTop"] + P["gameHeight"] * 0.45
    g = f - round(t * fps)
    total = round(TIMING["shockLen"] * fps)
    if g < 0 or g > total:
        return
    p = 1 - (1 - clamp01(g / total)) ** 3
    reach = 40 + 760 + 60
    x0, x1 = max(0, int(cx - reach)), min(width, int(cx + reach))
    y0, y1 = max(0, int(cy - reach)), min(height, int(cy + reach))
    yy, xx = np.mgrid[y0:y1, x0:x1].astype(np.float32)
    dist = np.sqrt((xx - cx) ** 2 + (yy - cy) ** 2)
    a_white = np.zeros_like(dist)
    a_glow = np.zeros_like(dist)
    for lag in (0, 0.12):
        q = max(0.0, p - lag) / (1 - lag)
        r = 40 + q * 760 + max(2, 34 * (1 - q)) / 2  # CSS border sits inside the box: ring centre line
        hw = max(2, 34 * (1 - q)) / 2
        off = np.abs(dist - r)
        a_white = np.maximum(a_white, np.clip(hw - off + 0.5, 0, 1) * 0.9 * (1 - q))
        a_glow = np.maximum(a_glow, np.exp(-np.maximum(off - hw, 0) ** 2 / (2 * 16.0 ** 2)) * 0.6 * (1 - q))
    a_glow *= 1 - a_white
    alpha = np.clip(a_white + a_glow, 0, 1)
    safe = np.maximum(alpha, 1e-6)
    rgb = (np.stack([255 * a_white + 255 * a_glow, 255 * a_white + 229 * a_glow, 255 * a_white], -1) / safe[..., None])
    arr = np.dstack([np.clip(rgb, 0, 255), alpha[..., None] * 255]).astype(np.uint8)
    c.alpha_composite(Image.fromarray(arr, "RGBA"), (x0, y0))


@lru_cache(maxsize=2)
def end_card_parts(text: str):
    font = ImageFont.truetype(os.path.join(FONT_DIR, "Montserrat-ExtraBold.ttf"), 68)
    l, t, r, b = font.getbbox(text)
    bell = emoji_sprite("🔔", 74)
    pw = 52 * 2 + bell.width - 12 + 22 + (r - l)
    ph = 26 * 2 + max(84, b - t)
    pad = 50
    im = Image.new("RGBA", (pw + 2 * pad, ph + 2 * pad + 12), (0, 0, 0, 0))
    soft = Image.new("RGBA", im.size, (0, 0, 0, 0))
    ImageDraw.Draw(soft).rounded_rectangle([pad, pad + 20, pad + pw, pad + ph + 20], ph // 2, fill=(0, 0, 0, 128))
    im.alpha_composite(soft.filter(ImageFilter.GaussianBlur(20)))
    d = ImageDraw.Draw(im)
    d.rounded_rectangle([pad, pad + 12, pad + pw, pad + ph + 12], ph // 2, fill=(0x7A, 0, 0, 255))
    grad = np.linspace(0, 1, ph)[:, None]
    top_c, bot_c = np.array([0xFF, 0x2D, 0x2D]), np.array([0xD9, 0, 0])
    fill = (top_c + (bot_c - top_c) * grad[..., None]) * np.ones((1, pw, 1))
    mask = Image.new("L", (pw, ph), 0)
    ImageDraw.Draw(mask).rounded_rectangle([0, 0, pw - 1, ph - 1], ph // 2, fill=255)
    body = Image.fromarray(fill.astype(np.uint8), "RGB").convert("RGBA")
    body.putalpha(mask)
    im.alpha_composite(body, (pad, pad))
    tx = pad + 52 + bell.width - 12 + 22
    d.text((tx - l, pad + (ph - (b - t)) / 2 - t), text, font=font, fill=(255, 255, 255, 255))
    bell_c = (pad + 52 + (bell.width - 12) / 2, pad + ph / 2)
    return im, bell, bell_c


def end_card_window(props: Dict) -> Tuple[float, float]:
    """(start, seconds) of the follow card: the last seconds, or endCardAt / endCardLen when the short loops."""
    if props.get("endCardAt") is not None:
        return float(props["endCardAt"]), float(props.get("endCardLen") or TIMING["endCard"])
    return props["duration"] - TIMING["endCard"], TIMING["endCard"]


def end_card(c: Image.Image, frame: int, text: str) -> None:
    fps, height, width = P["fps"], P["height"], P["width"]
    start, length = end_card_window(P)
    f = frame - round(start * fps)
    if not text or f < 0 or f > round(length * fps):
        return
    s = spring(f / fps, damping=11, stiffness=170)
    if P.get("endCardAt") is not None:  # looping short: the card leaves before the loop seam (slides down)
        s *= clamp01((length * fps - f) / (0.25 * fps))
    bell_rot = math.sin(f / fps * 22) * 18 * max(0.0, 1 - f / (1.2 * fps))
    press = 0.94 if 0.9 * fps < f < 1.1 * fps else 1.0
    pill, bell, (bx, by) = end_card_parts(text)
    card = pill.copy()
    paste_center(card, bell, bx, by, angle=bell_rot)
    top = height - 360 + (1 - s) * 420
    ph = pill.height - 100 - 12
    paste_center(c, card, width / 2, top + ph / 2 + 6, scale=press)


def draw_frame(frame: int) -> bytes:
    c = Image.new("RGBA", (P["width"], P["height"]), (0, 0, 0, 0))
    fps = P["fps"]
    for t in P["cuts"]:
        cut_streak(c, frame, t)
    for t in P["hits"]:
        shockwave(c, frame, t)
    key_y = P.get("keywordY") or P["gameTop"] + P["gameHeight"] * 0.16
    for i, k in enumerate(P["keywords"]):
        keyword_pop(c, frame - round(k["t"] * fps), k, key_y, i)
    for i, e in enumerate(P["emojis"]):
        emoji_pop(c, frame - round(e["t"] * fps), e, P["captionY"], i)
    for i, m in enumerate(P.get("marks") or []):
        mark_burst(c, frame - round(m["t"] * fps), m, i)
    end_card(c, frame, P["endCard"])
    return c.tobytes()


# --------------------------------------------------------------------------- render
def frame_ranges(props: Dict) -> List[List[int]]:
    """Same windows as render.mjs: seconds each effect shows → merged, padded frame ranges."""
    fps = props["fps"]
    last = max(0, round(props["duration"] * fps) - 1)
    wins = ([(k["t"], k["t"] + TIMING["keywordHold"]) for k in props["keywords"]] +
            [(e["t"], e["t"] + TIMING["emojiBurst"]) for e in props["emojis"]] +
            [(m["t"], m["t"] + TIMING["markBurst"]) for m in props.get("marks") or []] +
            [(c - TIMING["cutLead"], c - TIMING["cutLead"] + TIMING["cutLen"]) for c in props["cuts"]] +
            [(h, h + TIMING["shockLen"]) for h in props["hits"]] +
            ([(end_card_window(props)[0], sum(end_card_window(props)))] if props["endCard"] else []))
    frs = sorted([max(0, math.floor(a * fps) - 2), min(last, math.ceil(b * fps) + 2)] for a, b in wins)
    out: List[List[int]] = []
    for a, b in frs:
        if b <= a:
            continue
        if out and a <= out[-1][1] + round(0.3 * fps):
            out[-1][1] = max(out[-1][1], b)
        else:
            out.append([a, b])
    return out


def _init(props: Dict) -> None:
    P.clear()
    P.update(props)


def render(props: Dict, out_prefix: str, workers: int = 0) -> List[Dict]:
    from multiprocessing import Pool

    ranges = frame_ranges(props)
    if not ranges:
        return []
    fps, w, h = props["fps"], props["width"], props["height"]
    out = []
    with Pool(workers or os.cpu_count() or 4, initializer=_init, initargs=(props,)) as pool:
        for i, (a, b) in enumerate(ranges):
            path = f"{out_prefix}_{i}.mov"
            enc = subprocess.Popen(
                ["ffmpeg", "-y", "-loglevel", "error", "-f", "rawvideo", "-pix_fmt", "rgba", "-s", f"{w}x{h}",
                 "-r", str(fps), "-i", "-", "-c:v", "prores_ks", "-profile:v", "4444",
                 "-pix_fmt", "yuva444p10le", path], stdin=subprocess.PIPE)
            for buf in pool.imap(draw_frame, range(a, b + 1), chunksize=4):
                enc.stdin.write(buf)
            enc.stdin.close()
            if enc.wait() != 0:
                raise RuntimeError(f"ffmpeg failed on {path}")
            out.append({"file": path, "start": a / fps})
    return out


if __name__ == "__main__":
    if len(sys.argv) != 3:
        print("usage: python -m shorts_generator.local.motion_pil <props.json> <out-prefix>", file=sys.stderr)
        sys.exit(2)
    with open(sys.argv[1], encoding="utf-8") as f:
        _props = json.load(f)
    print(json.dumps(render(_props, sys.argv[2])), flush=True)
