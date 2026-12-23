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
with open(os.path.join(ROOT, "motion", "src", "styles.json"), encoding="utf-8") as _f:
    STYLES = json.load(_f)  # style names + keyword palettes, shared with Overlay.tsx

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
    if x + im.width <= 0 or y + im.height <= 0:  # fully off the left / top edge: Pillow raises on it
        return
    canvas.alpha_composite(im, (max(0, x), max(0, y)), (max(0, -x), max(0, -y)))


@lru_cache(maxsize=32)
def keyword_sprite(text: str, color: str, size: int, stroke_color: str = "#000000") -> Image.Image:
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
    sc = hex_rgb(stroke_color) + (255,)
    d.text((org[0], org[1] + 10), text, font=font, fill=sc, stroke_width=stroke, stroke_fill=sc)
    d.text(org, text, font=font, fill=hex_rgb(color) + (255,), stroke_width=stroke, stroke_fill=sc)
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
def _kw_spring(c: Image.Image, f: int, k: Dict, y: float, index: int) -> None:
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
    fill, stroke, _ = kw_colors(k)
    spark_burst(c, width / 2, cy, t, hex_rgb(fill), rad=size * 2.6)
    paste_center(c, keyword_sprite(k["text"], fill, size, stroke), width / 2, cy,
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


def _emoji_fountain(c: Image.Image, f: int, e: Dict, y: float, seed: int) -> None:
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


def _cut_sweep(c: Image.Image, f: int, t: float) -> None:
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


def _shock_rings(c: Image.Image, f: int, t: float) -> None:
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


def _end_pill(c: Image.Image, frame: int, text: str) -> None:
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
    cv, hv = P.get("cutVariants") or [], P.get("hitVariants") or []
    for i, t in enumerate(P["cuts"]):
        cut_streak(c, frame, t, cv[i] if i < len(cv) else "", i)
    for i, t in enumerate(P["hits"]):
        shockwave(c, frame, t, hv[i] if i < len(hv) else "")
    key_y = P.get("keywordY") or P["gameTop"] + P["gameHeight"] * 0.16
    for i, k in enumerate(P["keywords"]):
        keyword_pop(c, frame - round(k["t"] * fps), k, key_y, i)
    for i, e in enumerate(P["emojis"]):
        emoji_pop(c, frame - round(e["t"] * fps), e, P["captionY"], i)
    for i, m in enumerate(P.get("marks") or []):
        mark_burst(c, frame - round(m["t"] * fps), m, i)
    end_card(c, frame, P["endCard"], P.get("endVariant") or "")
    return c.tobytes()


# --------------------------------------------------------------------------- style variants
# Every effect comes in several styles (motion/src/styles.json, same names and look as Overlay.tsx);
# motion.py picks one per item. A prop without a variant draws the original look.
PALETTES = STYLES["palettes"]


def _variant(v, kind: str, default: str) -> str:
    return v if v in STYLES[kind] else default


def kw_colors(k: Dict):
    """(fill, stroke, accent) of a keyword: palette, with the danger/win colour as the fill when set."""
    pal = PALETTES.get(k.get("palette") or "yellow") or PALETTES["yellow"]
    fill = k.get("color") or pal["fill"]
    accent = pal["accent"]
    if k.get("color") and accent.upper() == k["color"].upper():
        accent = "#FFFFFF"
    return fill, pal["stroke"], accent


def ease_out3(x: float) -> float:
    x = clamp01(x)
    return 1 - (1 - x) ** 3


def _layer(w: int, h: int):
    im = Image.new("RGBA", (max(1, int(w)), max(1, int(h))), (0, 0, 0, 0))
    return im, ImageDraw.Draw(im)


def paste_at(canvas: Image.Image, im: Image.Image, x: float, y: float, alpha: float = 1.0) -> None:
    """Top-left paste with clipping at every edge."""
    if alpha <= 0.004:
        return
    im = _fade(im, alpha)
    x, y = round(x), round(y)
    sx, sy = max(0, -x), max(0, -y)
    w, h = min(im.width - sx, canvas.width - max(0, x)), min(im.height - sy, canvas.height - max(0, y))
    if w <= 0 or h <= 0:
        return
    canvas.alpha_composite(im, (max(0, x), max(0, y)), (sx, sy, sx + w, sy + h))


@lru_cache(maxsize=16)
def flat_word(text: str, size: int, rgb: tuple) -> Image.Image:
    """Word + stroke in one solid colour, no shadow (RGB-split ghosts)."""
    font = ImageFont.truetype(os.path.join(FONT_DIR, "Anton-Regular.ttf"), size)
    stroke = round(size * 0.11)
    l, t, r, b = font.getbbox(text, stroke_width=stroke)
    pad = 50
    im = Image.new("RGBA", (r - l + 2 * pad, b - t + 2 * pad + 14), (0, 0, 0, 0))
    ImageDraw.Draw(im).text((pad - l, pad - t), text, font=font, fill=rgb + (215,), stroke_width=stroke,
                            stroke_fill=rgb + (215,))
    return im


@lru_cache(maxsize=64)
def glyph_sprite(ch: str, fill: str, stroke_color: str, size: int):
    """One letter on a canvas with the same vertical metrics for every letter, so letters line up.
    Returns (sprite, y offset of the word centre inside it)."""
    font = ImageFont.truetype(os.path.join(FONT_DIR, "Anton-Regular.ttf"), size)
    stroke = round(size * 0.11)
    ref_t, ref_b = font.getbbox("A", stroke_width=stroke)[1::2]
    adv = font.getlength(ch)
    pad = 40
    w = int(adv + 2 * stroke + 2 * pad)
    h = int(ref_b - ref_t + 2 * pad + 14)
    im = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    d = ImageDraw.Draw(im)
    org = (pad + stroke, pad - ref_t)
    sc = hex_rgb(stroke_color) + (255,)
    if ch.strip():
        d.text((org[0], org[1] + 10), ch, font=font, fill=sc, stroke_width=stroke, stroke_fill=sc)
        d.text(org, ch, font=font, fill=hex_rgb(fill) + (255,), stroke_width=stroke, stroke_fill=sc)
    return im


def _word_width(text: str, size: int) -> float:
    return ImageFont.truetype(os.path.join(FONT_DIR, "Anton-Regular.ttf"), size).getlength(text)


@lru_cache(maxsize=8)
def ink_sprite(w: int, h: int, accent: str, seed: int) -> Image.Image:
    """Ink splat behind a stamped word: a blob the size of the word plus drops around it."""
    W, H = int(w * 1.9), int(h * 1.9)
    im, d = _layer(W, H)
    col = hex_rgb(accent)
    cx, cy = W / 2, H / 2
    d.rounded_rectangle([cx - w / 2, cy - h / 2, cx + w / 2, cy + h / 2], int(h * 0.42), fill=col + (235,))
    for i in range(9):
        ang = rnd(f"ink{seed}{i}a") * math.tau
        dist = 0.45 + rnd(f"ink{seed}{i}d") * 0.45
        rr = h * (0.09 + rnd(f"ink{seed}{i}r") * 0.17)
        x, y = cx + math.cos(ang) * w * 0.5 * dist * 1.05, cy + math.sin(ang) * h * 0.5 * dist * 1.3
        d.ellipse([x - rr, y - rr, x + rr, y + rr], fill=col + (220,))
    return im


def keyword_pop(c: Image.Image, f: int, k: Dict, y: float, index: int) -> None:
    v = _variant(k.get("variant"), "keyword", "spring")
    if v == "spring":
        return _kw_spring(c, f, k, y, index)
    fps, width = P["fps"], P["width"]
    total = round(TIMING["keywordHold"] * fps)
    if f < 0 or f > total:
        return
    text = k["text"]
    fill, stroke, accent = kw_colors(k)
    size = min(160, int((width * 0.86) / max(4, len(text) * 0.55)))
    text_w = len(text) * 0.55 * size
    out = interp(f, total - 0.14 * fps, total, 1, 0)
    cx, cy = width / 2, y + size / 2
    sprite = keyword_sprite(text, fill, size, stroke)

    if v == "slam":  # drops from huge onto the screen, shakes on impact, dust lines fly out
        land = 0.12 * fps
        if f < land:
            scale = 2.8 - 1.8 * (f / land) ** 2
        else:
            scale = 1 + 0.06 * math.exp(-(f - land) / 4) * math.cos((f - land) / 2)
        amp = 16 * math.exp(-(f - land) / (0.12 * fps)) if f >= land else 0
        sx, sy = (rnd(f"sl{index}{f}x") - 0.5) * 2 * amp, (rnd(f"sl{index}{f}y") - 0.5) * 2 * amp
        d = max(0.0, f - land) / (0.3 * fps)
        if 0 < d < 1:
            lay, dr = _layer(text_w + 300, size * 2.6)
            ox, oy = lay.width / 2, lay.height / 2
            for i in range(12):
                a = i / 12 * math.tau + 0.2
                r0 = 0.5 + d * 0.5
                px, py = ox + math.cos(a) * (text_w / 2 + 20) * r0, oy + math.sin(a) * size * 0.7 * r0
                ln = 44 * (1 - d) + 8
                col = hex_rgb(accent) if i % 3 == 0 else (255, 255, 255)
                dr.line([px, py, px + math.cos(a) * ln, py + math.sin(a) * ln], fill=col + (int(255 * (1 - d)),), width=8)
            paste_center(c, lay, cx, cy)
        paste_center(c, sprite, cx + sx, cy + sy, scale=scale * (0.85 + 0.15 * out), alpha=min(1.0, f / 3) * out)

    elif v == "type":  # letters pop in one by one, a caret blinks at the end
        chars = list(text)
        step = min(0.05, 0.55 / max(1, len(chars))) * fps
        font = ImageFont.truetype(os.path.join(FONT_DIR, "Anton-Regular.ttf"), size)
        stroke_w = round(size * 0.11)
        total_w = font.getlength(text) + 2 * stroke_w * len(chars) * 0.15
        x = cx - total_w / 2
        lift = (1 - out) * -30
        typed = min(len(chars), int(f // step) + 1)
        caret_x = x
        for i, ch in enumerate(chars):
            adv = font.getlength(ch) + 2 * stroke_w * 0.15
            g = f - i * step
            if g >= 0:
                if ch.strip():
                    s = spring(g / fps, damping=13, stiffness=320, mass=0.4)
                    gs = glyph_sprite(ch, fill, stroke, size)
                    paste_center(c, gs, x + adv / 2, cy + (1 - s) * 40 + lift, scale=s, alpha=out)
                caret_x = x + adv
            x += adv
        x = caret_x
        if typed < len(chars) or int(f / fps * 4) % 2 == 0:
            cw, ch_ = size * 0.09, size * 0.9
            lay, dr = _layer(cw + 8, ch_ + 8)
            dr.rectangle([0, 0, cw + 7, ch_ + 7], fill=(0, 0, 0, 255))
            dr.rectangle([4, 4, cw + 3, ch_ + 3], fill=hex_rgb(accent) + (255,))
            paste_center(c, lay, x + 10 + cw / 2, cy + lift, alpha=out)

    elif v == "glitch":  # RGB split + sliced jitter that settles into the word (and glitches out again)
        tail = total - f < 0.16 * fps
        power = interp(total - f, 0, 0.16 * fps, 1, 0.2) if tail else interp(f, 0, 0.4 * fps, 1, 0)
        r = lambda n: rnd(f"gk{index}-{f // 2}-{n}")  # noqa: E731
        split = 6 + 26 * power
        flick = 0.2 if power > 0.5 and r(9) < 0.18 else 1.0
        a = flick * min(1.0, f / 2 + 0.3) * ((0.4 + 0.6 * out) if tail else 1)
        paste_center(c, flat_word(text, size, (0, 240, 255)), cx - split, cy - 7, alpha=a * 0.85)
        paste_center(c, flat_word(text, size, (255, 0, 80)), cx + split, cy - 7, alpha=a * 0.85)
        h4 = sprite.height / 4
        for i in range(4):
            strip = sprite.crop((0, int(i * h4), sprite.width, int((i + 1) * h4)))
            paste_at(c, strip, cx - sprite.width / 2 + (r(i) - 0.5) * 70 * power, cy - sprite.height / 2 + int(i * h4), a)

    elif v == "flip":  # 3D flip down from the top edge, overshoots and settles
        s = spring(f / fps, damping=11, stiffness=160, mass=0.7)
        rot = (1 - s) * -105 + (1 - out) * 90
        sy = math.cos(math.radians(rot))
        if sy > 0.02:
            im = sprite.resize((sprite.width, max(1, int(sprite.height * sy))), Image.BILINEAR)
            top = cy - sprite.height / 2
            paste_at(c, im, cx - im.width / 2, top, min(1.0, f / 4) * out)

    elif v == "stamp":  # stamped down at an angle, ink splats behind it
        land = 0.1 * fps
        scale = 1.9 - 0.9 * (f / land) ** 2 if f < land else 1 - 0.05 * math.exp(-(f - land) / 3)
        tilt = 6 if index % 2 else -6
        if f >= land:
            grow = clamp01((f - land) / (0.08 * fps))
            ink = ink_sprite(int(text_w + 70), int(size * 1.15), accent, index)
            paste_center(c, ink, cx, cy, scale=max(0.02, grow), angle=tilt, alpha=out)
        paste_center(c, sprite, cx, cy, scale=scale, angle=tilt, alpha=min(1.0, f / 2) * out)

    elif v == "slide":  # colour bar wipes across, the word slides out from behind it, bar shrinks to an underline
        bar_w = text_w + 70
        a = ease_out3(interp(f, 0, 0.16 * fps, 0, 1))
        b = ease_out3(interp(f, 0.16 * fps, 0.34 * fps, 0, 1))
        reveal = clamp01((f - 0.1 * fps) / (0.2 * fps))
        exit_x = (1 - out) * width * 0.6
        left0 = cx - bar_w / 2 + exit_x
        if reveal > 0:
            vis = sprite.crop((0, 0, max(1, int(sprite.width * (0.08 + 0.92 * reveal))), sprite.height))
            paste_at(c, vis, cx - sprite.width / 2 + (1 - reveal) * -50 + exit_x, cy - sprite.height / 2, out)
        bar_top = y + interp(b, 0, 1, -size * 0.08, size * 1.02)
        bar_h = interp(b, 0, 1, size * 1.2, size * 0.14)
        if b >= 1:
            bx, bw = left0 + bar_w * 0.1, bar_w * 0.8
        else:
            bx, bw = left0 + b * bar_w, max(0.0, bar_w * a - b * bar_w)
        if bw > 1:
            lay, dr = _layer(bw, bar_h + 6)
            dr.rounded_rectangle([0, 6, bw - 1, bar_h + 5], 6, fill=(0, 0, 0, 215))
            dr.rounded_rectangle([0, 0, bw - 1, bar_h - 1], 6, fill=hex_rgb(accent) + (255,))
            paste_at(c, lay, bx, bar_top, out)


@lru_cache(maxsize=16)
def emoji_blur(emoji: str, size: int, radius: int) -> Image.Image:
    im = emoji_sprite(emoji, size)
    pad = radius * 3
    big = Image.new("RGBA", (im.width + 2 * pad, im.height + 2 * pad), (0, 0, 0, 0))
    big.alpha_composite(im, (pad, pad))
    return big.filter(ImageFilter.GaussianBlur(radius))


def emoji_pop(c: Image.Image, f: int, e: Dict, y: float, seed: int) -> None:
    v = _variant(e.get("variant"), "emoji", "fountain")
    if v == "fountain":
        return _emoji_fountain(c, f, e, y, seed)
    fps, width = P["fps"], P["width"]
    total = round(TIMING["emojiBurst"] * fps)
    if f < 0 or f > total:
        return
    full = P["gameHeight"] > P["height"] * 0.9
    side = 0 if not full else (-1 if seed % 2 == 0 else 1)
    cx = width / 2 if side == 0 else (width * 0.13 if side < 0 else width * 0.87)
    spread = 0.75 if side == 0 else 0.16
    fade = interp(f, total - 0.35 * fps, total, 1, 0)
    big_size = 170 if side == 0 else 140
    by = y - 145
    big = emoji_sprite(e["emoji"], big_size, shadow=True)
    r = lambda i, n: rnd(f"{seed}-{v}-{i}-{n}")  # noqa: E731
    t = f / fps

    if v == "orbit":  # small ones circle the big one on a tilted ring that opens up
        pop = spring(t, damping=9, stiffness=200, mass=0.6)
        open_ = spring((f - 4) / fps, damping=14, stiffness=120)
        rx = (width * 0.3 if side == 0 else width * 0.11) * open_
        ry = (150 if side == 0 else 210) * open_
        spin = t * 3.2
        n = 7 if side == 0 else 5
        small = emoji_sprite(e["emoji"], 78)
        ring = []
        for i in range(n):
            a = i / n * math.tau + spin
            ring.append(((math.sin(a) + 1) / 2, a))
        for depth, a in sorted(ring):
            if depth >= 0.5:
                continue
            paste_center(c, small, cx + math.cos(a) * rx, by - 20 + math.sin(a) * ry,
                         scale=open_ * (0.6 + 0.5 * depth), alpha=fade * (0.55 + 0.45 * depth))
        paste_center(c, big, cx, by, scale=pop, angle=math.sin(t * 6) * 8, alpha=fade)
        for depth, a in sorted(ring):
            if depth < 0.5:
                continue
            paste_center(c, small, cx + math.cos(a) * rx, by - 20 + math.sin(a) * ry,
                         scale=open_ * (0.6 + 0.5 * depth), alpha=fade * (0.55 + 0.45 * depth))

    elif v == "rain":  # small ones rain down from above, the big one drops in and bounces
        for i in range(10 if side == 0 else 6):
            g = (f - r(i, 0) * 0.45 * fps) / fps
            if g < 0:
                continue
            yy = y - 760 + 900 * g * g + 120 * g
            if yy > y - 40:
                continue
            size = int(64 + r(i, 2) * 40)
            paste_center(c, emoji_sprite(e["emoji"], size), cx + (r(i, 1) - 0.5) * width * spread, yy,
                         angle=(r(i, 3) - 0.5) * 60 + g * 200 * (r(i, 4) - 0.5), alpha=fade * min(1.0, g * 8))
        fall = spring(t, damping=8, stiffness=180, mass=0.7)
        paste_center(c, big, cx, by - (1 - fall) * 520, alpha=fade)

    elif v == "slap":  # slaps in from the side with motion-blur ghosts, wobbles, small ones get knocked off
        d = side if side else (1 if seed % 2 else -1)
        land = 0.13 * fps
        p = clamp01(f / land)
        off = (1 - ease_out3(p)) * width * 0.75 * d
        wob = math.sin((f - land) / fps * 26) * 22 * math.exp(-(f - land) / (0.18 * fps)) if f >= land else -d * 25
        if f < land + 6:
            fade_g = 1 if f < land else 1 - (f - land) / 6
            for i in (4, 3, 2, 1):
                paste_center(c, emoji_blur(e["emoji"], big_size, 3 + i * 2), cx + off + d * i * 55 * (1 - p * 0.7), by,
                             alpha=fade * (0.5 - i * 0.1) * fade_g)
        if f >= land:
            g = (f - land) / fps
            small = emoji_sprite(e["emoji"], 70)
            for i in range(5):
                vx = -d * (200 + r(i, 0) * 250) * (1 if side == 0 else 0.3)
                vy = -(500 + r(i, 1) * 500)
                paste_center(c, small, cx + vx * g, by + vy * g + 1300 * g * g, scale=0.7 + r(i, 2) * 0.4,
                             angle=g * 500 * -d, alpha=fade * max(0.0, 1 - g * 1.2))
            q = (f - land) / (0.25 * fps)
            if q < 1:
                lay, dr = _layer(260, 260)
                for i in range(3):
                    a = math.radians((i - 1) * 18 * -d)
                    x0, y0 = 130, 70 + i * 50
                    ln = 80 * (1 - q)
                    dr.line([x0 - math.cos(a) * ln / 2, y0 - math.sin(a) * ln / 2, x0 + math.cos(a) * ln / 2,
                             y0 + math.sin(a) * ln / 2], fill=(255, 255, 255, 255), width=10)
                paste_center(c, lay, cx - d * big_size * 0.75, by)
        paste_center(c, big, cx + off, by, angle=wob, alpha=fade)

    elif v == "punch":  # zooms out of the screen at you with radial lines, small ones explode outwards
        scale = 3.2 - 2.2 * ease_out3(f / (0.14 * fps)) if f < 0.14 * fps else \
            1 + 0.08 * math.sin(t * 20) * math.exp(-f / (0.2 * fps))
        lp = f / (0.45 * fps)
        R = 330 if side == 0 else 170
        if lp < 1:
            lay, dr = _layer(2 * R, 2 * R)
            for i in range(18):
                a = i / 18 * math.tau + 0.1
                r0 = R * (0.3 + 0.5 * lp)
                r1 = R * (0.6 + 0.4 * lp) * (0.85 if i % 2 else 1)
                col = (255, 229, 0) if i % 3 == 0 else (255, 255, 255)
                dr.polygon([(R + math.cos(a) * r0, R + math.sin(a) * r0),
                            (R + math.cos(a - 0.05) * r1, R + math.sin(a - 0.05) * r1),
                            (R + math.cos(a + 0.05) * r1, R + math.sin(a + 0.05) * r1)], fill=col + (255,))
            paste_center(c, lay, cx, by, alpha=(1 - lp) * fade)
        g = f / total
        small = emoji_sprite(e["emoji"], 66)
        for i in range(8):
            a = i / 8 * math.tau + r(i, 0)
            dist = (380 if side == 0 else 150) * ease_out3(min(1.0, g * 1.6))
            paste_center(c, small, cx + math.cos(a) * dist, by + math.sin(a) * dist * 0.7,
                         scale=0.5 + 0.5 * min(1.0, g * 4), angle=(r(i, 1) - 0.5) * 90, alpha=fade * max(0.0, 1 - g))
        paste_center(c, big, cx, by, scale=scale, alpha=fade * min(1.0, f / 2 + 0.3))


@lru_cache(maxsize=4)
def edge_glow(w: int, h: int) -> np.ndarray:
    """White glow at the edges of the band (zoom punch), alpha 0..0.75."""
    yy, xx = np.mgrid[0:h, 0:w].astype(np.float32)
    d = np.sqrt(((xx - w / 2) / (w / 2)) ** 2 + ((yy - h * 0.45) / (h / 2)) ** 2) / math.sqrt(2)
    return (np.clip((d - 0.45) / 0.55, 0, 1) * 0.75).astype(np.float32)


@lru_cache(maxsize=32)
def whip_line(length: int, thick: int) -> Image.Image:
    im, d = _layer(length + 40, thick + 40)
    a = np.clip(np.interp(np.arange(length), [0, length * 0.7, length], [0, 0.85, 0]), 0, 1)
    line = Image.new("RGBA", (length, thick), (255, 255, 255, 0))
    line.putalpha(Image.fromarray(np.tile((a * 255).astype(np.uint8), (thick, 1)), "L"))
    im.alpha_composite(line, (20, 20))
    return im.filter(ImageFilter.GaussianBlur(5))


def cut_streak(c: Image.Image, f: int, t: float, variant: str = "", seed: int = 0) -> None:
    v = _variant(variant, "cut", "sweep")
    if v == "sweep":
        return _cut_sweep(c, f, t)
    fps, width = P["fps"], P["width"]
    top, height = P["gameTop"], P["gameHeight"]
    g = f - round(t * fps) + round(TIMING["cutLead"] * fps)
    total = round(TIMING["cutLen"] * fps)
    if g < 0 or g > total:
        return
    p = g / total
    band, dr = _layer(width, height)
    if v == "flash":
        a = interp(p, 0, 0.3, 0, 0.85) if p < 0.3 else interp(p, 0.3, 1, 0.85, 0)
        band = Image.new("RGBA", (width, height), (255, 253, 240, int(255 * a)))
    elif v == "whip":
        k = math.sin(math.pi * p)
        band = Image.new("RGBA", (width, height), (255, 255, 255, int(255 * 0.22 * k)))
        for i in range(16):
            r = lambda n: rnd(f"wh-{seed}-{i}-{n}")  # noqa: E731
            ln = int(width * (0.5 + r(0) * 0.9))
            x = interp(p, 0, 1, -ln - r(1) * width * 0.4, width + r(2) * width * 0.3)
            paste_at(band, whip_line(ln, int(8 + r(4) * 30)), x - 20, r(3) * height - 20)
    elif v == "rgb":
        k = min(1.0, math.sin(math.pi * p) * 1.2)
        cols = [(255, 0, 70), (0, 240, 255), (255, 255, 255)]
        for i in range(9):
            r = lambda n: rnd(f"rg-{seed}-{i}-{n}-{g // 2}")  # noqa: E731
            x0 = (r(0) - 0.5) * 160
            y0 = r(1) * height
            dr.rectangle([x0, y0, x0 + width, y0 + 10 + r(2) * 90], fill=cols[i % 3] + (int(105 * k),))
        dr.rectangle([0, 0, 13, height], fill=(255, 0, 70, int(128 * k)))
        dr.rectangle([width - 14, 0, width, height], fill=(0, 240, 255, int(128 * k)))
    elif v == "zoom":
        k = math.sin(math.pi * p)
        glow = (edge_glow(width, height) * k * 255).astype(np.uint8)
        band = Image.new("RGBA", (width, height), (255, 255, 255, 0))
        band.putalpha(Image.fromarray(glow, "L"))
        dr = ImageDraw.Draw(band)
        ccx, ccy = width / 2, height * 0.45
        reach = math.hypot(width, height) * 0.62
        for i in range(40):
            r = lambda n: rnd(f"zm-{seed}-{i}-{n}")  # noqa: E731
            a = i / 40 * math.tau + r(0) * 0.1
            inner = reach * (1 - 0.55 * k * (0.7 + r(1) * 0.3))
            w = 3 + r(2) * 9
            x1, y1 = ccx + math.cos(a) * inner, ccy + math.sin(a) * inner
            x2, y2 = ccx + math.cos(a) * reach, ccy + math.sin(a) * reach
            dr.polygon([(x1, y1), (x2 + math.sin(a) * w, y2 - math.cos(a) * w), (x2 - math.sin(a) * w, y2 + math.cos(a) * w)],
                       fill=(255, 255, 255, 230))
    paste_at(c, band, 0, top)


def _rings(c: Image.Image, cx: float, cy: float, rings: List[tuple], reach: float) -> None:
    """Anti-aliased coloured rings: [(radius, half width, alpha, rgb, glow alpha)] drawn with numpy."""
    width, height = c.width, c.height
    x0, x1 = max(0, int(cx - reach)), min(width, int(cx + reach))
    y0, y1 = max(0, int(cy - reach)), min(height, int(cy + reach))
    yy, xx = np.mgrid[y0:y1, x0:x1].astype(np.float32)
    dist = np.sqrt((xx - cx) ** 2 + (yy - cy) ** 2)
    acc_rgb = np.zeros(dist.shape + (3,), np.float32)
    acc_a = np.zeros_like(dist)
    for r, hw, a, rgb, ga in rings:
        off = np.abs(dist - r)
        core = np.clip(hw - off + 0.5, 0, 1) * a
        glow = np.exp(-np.maximum(off - hw, 0) ** 2 / (2 * 14.0 ** 2)) * ga * (1 - core)
        al = np.clip(core + glow, 0, 1)
        acc_rgb = acc_rgb * (1 - al[..., None]) + np.array(rgb, np.float32) * al[..., None]
        acc_a = acc_a + al * (1 - acc_a)
    safe = np.maximum(acc_a, 1e-6)
    out = np.dstack([np.clip(acc_rgb / safe[..., None] * (acc_a[..., None] > 0), 0, 255), acc_a[..., None] * 255])
    c.alpha_composite(Image.fromarray(out.astype(np.uint8), "RGBA"), (x0, y0))


@lru_cache(maxsize=2)
def flash_sprite(d: int) -> Image.Image:
    yy, xx = np.mgrid[0:d, 0:d].astype(np.float32)
    r = np.sqrt((xx - d / 2) ** 2 + (yy - d / 2) ** 2) / (d / 2)
    a = np.interp(r, [0, 0.6, 1], [0.95, 0.5, 0])
    g = np.interp(r, [0, 0.6, 1], [255, 200, 120])
    b = np.interp(r, [0, 0.6, 1], [255, 0, 0])
    arr = np.dstack([np.full_like(r, 255), g, b, a * 255]).astype(np.uint8)
    return Image.fromarray(arr, "RGBA")


def shockwave(c: Image.Image, f: int, t: float, variant: str = "") -> None:
    v = _variant(variant, "shock", "rings")
    if v == "rings":
        return _shock_rings(c, f, t)
    fps = P["fps"]
    cx, cy = P["width"] / 2, P["gameTop"] + P["gameHeight"] * 0.45
    g = f - round(t * fps)
    total = round(TIMING["shockLen"] * fps)
    if g < 0 or g > total:
        return
    p = 1 - (1 - clamp01(g / total)) ** 3
    if v == "burst":  # comic star burst: spikes shoot out, a hot flash in the middle
        R = 120 + p * 640
        n = 16
        lay, dr = _layer(2 * R + 40, 2 * R + 40)
        o = R + 20
        pts = [(o + math.cos(i / (2 * n) * math.tau) * (R * 0.55 if i % 2 else R),
                o + math.sin(i / (2 * n) * math.tau) * (R * 0.55 if i % 2 else R)) for i in range(2 * n)]
        dr.line(pts + [pts[0]], fill=(255, 229, 0, 255), width=max(3, int(26 * (1 - p))), joint="curve")
        paste_center(c, lay, cx, cy, angle=p * 25, alpha=0.9 * (1 - p))
        fa = interp(g, 0, 0.35 * total, 1, 0)
        if fa > 0:
            paste_center(c, flash_sprite(440), cx, cy, scale=0.6 + p, alpha=fa)
    elif v == "ripple":  # three thin coloured ripples, one after the other
        rings = []
        for lag, rgb in ((0, (0, 240, 255)), (0.14, (255, 60, 200)), (0.28, (255, 255, 255))):
            q = max(0.0, p - lag) / (1 - lag)
            if q <= 0:
                continue
            hw = max(2, 14 * (1 - q)) / 2
            rings.append((30 + q * 680 + hw, hw, 0.95 * (1 - q), rgb, 0.6 * (1 - q)))
        if rings:
            _rings(c, cx, cy, rings, 30 + 680 + 60)


@lru_cache(maxsize=4)
def end_tag_parts(text: str):
    """Yellow slanted tag, black outline + hard shadow, black Anton text, bell and a red arrow."""
    font = ImageFont.truetype(os.path.join(FONT_DIR, "Anton-Regular.ttf"), 78)
    l, t, r, b = font.getbbox(text)
    bell = emoji_sprite("🔔", 70)
    tw = r - l
    pw = 56 * 2 + bell.width + 20 + tw + 20 + 50
    ph = 22 * 2 + max(90, b - t)
    skew = math.tan(math.radians(10)) * ph
    pad = 40
    im, d = _layer(pw + skew + 2 * pad + 12, ph + 2 * pad + 12)

    def para(ox, oy, fill):
        d.polygon([(ox + skew, oy), (ox + skew + pw, oy), (ox + pw, oy + ph), (ox, oy + ph)], fill=fill)

    para(pad + 12, pad + 12, (0, 0, 0, 255))
    para(pad - 6, pad - 6, (0, 0, 0, 255))
    d.polygon([(pad + skew, pad), (pad + skew + pw - 6 * 2, pad), (pad + pw - 12, pad + ph - 12), (pad, pad + ph - 12)],
              fill=(255, 229, 0, 255))
    x = pad + skew / 2 + 56
    by = pad + (ph - 12) / 2
    tx = x + bell.width + 20
    d.text((tx - l, by - (t + b) / 2), text, font=font, fill=(0, 0, 0, 255))
    ax = tx + tw + 24
    return im, bell, (x + bell.width / 2, by), (ax, by)


@lru_cache(maxsize=4)
def end_neon_parts(text: str, bright: bool):
    font = ImageFont.truetype(os.path.join(FONT_DIR, "Montserrat-ExtraBold.ttf"), 66)
    l, t, r, b = font.getbbox(text)
    bell = emoji_sprite("🔔", 70)
    pw = 50 * 2 + bell.width + 22 + (r - l)
    ph = 24 * 2 + max(84, b - t)
    pad = 60
    W, H = pw + 2 * pad, ph + 2 * pad
    box = [pad, pad, pad + pw, pad + ph]
    k = 1.0 if bright else 0.3
    glow, gd = _layer(W, H)
    gd.rounded_rectangle(box, 26, outline=(59, 232, 255, int(255 * k)), width=14)
    im = glow.filter(ImageFilter.GaussianBlur(14))
    shadow, sd = _layer(W, H)
    sd.rounded_rectangle([pad, pad + 18, pad + pw, pad + ph + 18], 26, fill=(0, 0, 0, 120))
    im.alpha_composite(shadow.filter(ImageFilter.GaussianBlur(18)))
    d = ImageDraw.Draw(im)
    d.rounded_rectangle(box, 26, fill=(8, 6, 24, 225), outline=(59, 232, 255, int(255 * (0.35 + 0.65 * k))), width=5)
    tx = pad + 50 + bell.width + 22
    ty = pad + (ph - (b - t)) / 2 - t
    tg, td = _layer(W, H)
    td.text((tx - l, ty), text, font=font, fill=(255, 80, 220, int(255 * k)))
    im.alpha_composite(tg.filter(ImageFilter.GaussianBlur(9)))
    ImageDraw.Draw(im).text((tx - l, ty), text, font=font, fill=(255, 255, 255, 255))
    return im, bell, (pad + 50 + bell.width / 2, pad + ph / 2)


def end_card(c: Image.Image, frame: int, text: str, variant: str = "") -> None:
    v = _variant(variant, "end", "pill")
    if v == "pill":
        return _end_pill(c, frame, text)
    fps, height, width = P["fps"], P["height"], P["width"]
    start, length = end_card_window(P)
    f = frame - round(start * fps)
    if not text or f < 0 or f > round(length * fps):
        return
    leave = clamp01((length * fps - f) / (0.25 * fps)) if P.get("endCardAt") is not None else 1.0
    bell_rot = math.sin(f / fps * 22) * 18 * max(0.0, 1 - f / (1.2 * fps))
    press = 0.94 if 0.9 * fps < f < 1.1 * fps else 1.0
    if v == "tag":
        s = spring(f / fps, damping=11, stiffness=170) * leave
        im, bell, (bx, by), (ax, ay) = end_tag_parts(text)
        card = im.copy()
        paste_center(card, bell, bx, by, angle=bell_rot)
        dx = math.sin(f / fps * 10) * 8
        ImageDraw.Draw(card).polygon([(ax + dx, ay - 26), (ax + dx + 40, ay), (ax + dx, ay + 26)], fill=(255, 45, 45, 255))
        paste_center(c, card, width / 2 + (1 - s) * -width, height - 350 + card.height / 2 - 40, scale=press)
    else:  # neon
        pop = spring(f / fps, damping=10, stiffness=220, mass=0.6) * leave
        bright = not (f < 0.35 * fps and rnd(f"neon-{f // 2}") <= 0.35)
        im, bell, (bx, by) = end_neon_parts(text, bright)
        card = im.copy()
        paste_center(card, bell, bx, by, angle=bell_rot)
        paste_center(c, card, width / 2, height - 360 + card.height / 2 - 60, scale=pop * press)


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
