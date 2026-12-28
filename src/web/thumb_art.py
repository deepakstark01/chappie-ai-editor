"""The hand-made part of a thumbnail: the owner cut out of a real photo, light around them, and big lettering.

The photo itself is not redrawn: the person keeps their own face, body and clothes. Only the background is new."""
import os
import random
import re
import sys
from typing import Optional, Tuple

import numpy as np
from PIL import Image, ImageChops, ImageDraw, ImageEnhance, ImageFilter, ImageFont

from src.utils.config import PROJECT_ROOT

W, H = 1280, 720
FONTS = os.path.join(PROJECT_ROOT, "shorts_clipper", "assets", "fonts")
FACE_MODEL = os.path.expanduser(os.getenv("FACE_MODEL_PATH", "~/tools/models/face_detection_yunet_2023mar.onnx"))
# look: fonts, light around the person, hot word (top, bottom colour), tilt of the words
LOOKS = {
    "gaming": (("Anton-Regular", "LilitaOne-Regular"), (255, 196, 0), ((255, 240, 60), (255, 140, 0)), 4),
    "dark": (("Anton-Regular", "BebasNeue-Regular"), (255, 30, 40), ((255, 90, 70), (205, 0, 20)), 0),
    "tech": (("Kanit-ExtraBoldItalic", "RussoOne-Regular"), (0, 200, 255), ((120, 245, 255), (0, 140, 255)), 0),
    "fun": (("LilitaOne-Regular", "Bangers-Regular"), (255, 70, 190), ((255, 245, 70), (255, 170, 0)), 5),
}


def find_face(photo: Image.Image) -> Tuple[int, int, int, int]:
    """x, y, width, height of the biggest face."""
    import cv2

    k = min(1.0, 1000 / max(photo.size))
    small = cv2.cvtColor(np.array(photo.resize((max(1, int(photo.width * k)), max(1, int(photo.height * k))))), cv2.COLOR_RGB2BGR)
    if not os.path.isfile(FACE_MODEL):
        raise ValueError(f"The face model is missing: {FACE_MODEL}")
    faces = cv2.FaceDetectorYN.create(FACE_MODEL, "", (small.shape[1], small.shape[0]), 0.7).detect(small)[1]
    if faces is None or not len(faces):
        raise ValueError("No clear face in this photo. Pick one where you look at the camera.")
    x, y, w, h = max(faces, key=lambda f: f[2] * f[3])[:4] / k
    if h < 90:
        raise ValueError("The face is too small in this photo. Pick a closer one.")
    return int(x), int(y), int(w), int(h)


def cut_out(photo: Image.Image) -> Tuple[Image.Image, Tuple[int, int, int, int]]:
    """The person from the waist up as RGBA, and where the face is in it."""
    import cv2

    tools = os.path.join(PROJECT_ROOT, "shorts_clipper", "tools")
    if tools not in sys.path:
        sys.path.append(tools)
    from mountain_styles import person_mask

    x, y, w, h = find_face(photo)
    left, top = max(0, int(x + w / 2 - 2.3 * h)), max(0, int(y - 0.9 * h))
    pic = photo.crop((left, top, min(photo.width, int(x + w / 2 + 2.3 * h)), min(photo.height, int(y + 3.4 * h))))
    rgb = np.array(pic)
    mask = person_mask(cv2.cvtColor(rgb, cv2.COLOR_RGB2BGR))
    # the mask comes from a small net: pull its edge onto the edges of the photo (guided filter)
    grey, r = cv2.cvtColor(rgb, cv2.COLOR_RGB2GRAY).astype(np.float32) / 255, max(4, h // 28)
    mean = lambda a: cv2.boxFilter(a, -1, (2 * r + 1, 2 * r + 1))  # noqa: E731
    mg, mm = mean(grey), mean(mask)
    a = (mean(grey * mask) - mg * mm) / (mean(grey * grey) - mg * mg + 1e-4)
    mask = np.clip((mean(a) * grey + mean(mm - a * mg) - 0.42) / 0.45, 0, 1)
    if mask[y - top:y - top + h, x - left:x - left + w].mean() < 0.6:
        raise ValueError("The person can't be cut out of this photo. Pick one with a plainer background.")
    # a green screen behind leaves green on hair and shoulders: taken out near the edge only
    near = cv2.dilate((mask < 0.5).astype(np.uint8), np.ones((2 * (h // 7) + 1,) * 2, np.uint8)) > 0
    top_green = np.minimum(rgb[..., 1], np.maximum(rgb[..., 0], rgb[..., 2]))
    rgb[..., 1] = np.where(near, top_green, rgb[..., 1])
    pic = Image.fromarray(rgb)
    pic.putalpha(Image.fromarray((mask * 255).astype(np.uint8)))
    return pic, (x - left, y - top, w, h)


def _spread(alpha: Image.Image, px: int) -> Image.Image:
    """The shape made bigger by px, with a clean edge."""
    return alpha.filter(ImageFilter.GaussianBlur(px / 1.6)).point(lambda v: max(0, min(255, (v - 14) * 9)))


def _tint(img: Image.Image, colour, alpha: Image.Image, power: float = 1.0) -> Image.Image:
    """Light of this colour added where alpha is."""
    light = Image.composite(Image.new("RGB", img.size, colour), Image.new("RGB", img.size), alpha.point(lambda v: int(v * power)))
    return ImageChops.screen(img, light)


def _person(img: Image.Image, person, side: str, colour) -> Tuple[Image.Image, int]:
    """Puts the person on the picture. Returns it and the x where the free half ends."""
    cut, (fx, fy, fw, fh) = person
    solid = np.array(cut.getchannel("A")) > 128
    rows = np.nonzero(solid.any(axis=1))[0]
    hair = min(int(rows[0]), fy)
    flat = solid[min(rows[0] + 2, len(solid) - 1)].sum() > 0.3 * fw  # hair starts as a straight line
    above = -8 if flat else 26  # hair already cut by the photo's edge goes to the edge of the picture
    k = min(300 / fh, 420 / max(1, fy + fh - hair))
    k = max(k, min(1.5 * k, (H - above) / max(1, cut.height - hair)))  # a tight photo is made bigger, so it reaches the lower edge
    cut = cut.resize((int(cut.width * k), int(cut.height * k)), Image.LANCZOS)
    cx = W * (0.75 if side == "right" else 0.25)
    x, y = int(cx - (fx + fw / 2) * k), int(max(above - hair * k, H - cut.height))
    layer = Image.new("RGBA", (W, H))
    layer.paste(cut, (x, y))
    alpha = np.array(layer.getchannel("A")).astype(np.float32)
    for edge, step in ((x, 1), (x + cut.width - 1, -1)):  # an arm cut off by the photo's edge fades out
        if 0 < edge < W - 1:
            for n in range(70):
                if 0 <= edge + step * n < W:
                    alpha[:, edge + step * n] *= n / 70
    alpha = Image.fromarray(alpha.astype(np.uint8))
    halo = Image.new("L", (W, H))
    ImageDraw.Draw(halo).ellipse((cx - 330, 20, cx + 330, 680), fill=150)
    img = _tint(img, colour, halo.filter(ImageFilter.GaussianBlur(110)))
    img = _tint(img, colour, _spread(alpha, 16).filter(ImageFilter.GaussianBlur(22)), 0.9)
    img.paste((255, 255, 255), (0, 0), _spread(alpha, 5))
    look = ImageEnhance.Color(ImageEnhance.Contrast(layer.convert("RGB")).enhance(1.07)).enhance(1.12)
    inner = ImageChops.subtract(alpha, alpha.filter(ImageFilter.GaussianBlur(9)).point(lambda v: max(0, 2 * v - 255)))
    look = _tint(look, colour, ImageChops.multiply(inner, alpha), 0.45)  # rim light, on the edge only
    img.paste(look, (0, 0), alpha)
    return img, int(cx - (fw * k) * 0.78 if side == "right" else cx + (fw * k) * 0.78)


def _letters(lines, font_name: str, hot, box: Tuple[int, int], digits: bool) -> Image.Image:
    """The words as a picture of their own: gradient, black outline, white line, thick shadow."""
    path = os.path.join(FONTS, font_name + ".ttf")
    wide = max(ImageFont.truetype(path, 100).getlength(" ".join(r)) for r in lines)
    size = int(min(270, box[0] / wide * 100, box[1] / len(lines) / 1.06))
    font = ImageFont.truetype(path, size)
    cap = -font.getbbox("H", anchor="ls")[1]
    row_h, pad, line = int(cap * 1.24), 50, max(4, int(size * 0.045))
    w, h = int(wide * size / 100) + 2 * pad, row_h * len(lines) + 2 * pad
    shape, hot_shape = Image.new("L", (w, h)), Image.new("L", (w, h))
    for k, row in enumerate(lines):
        x, y = (w - font.getlength(" ".join(row))) / 2, pad + k * row_h + cap
        for n, word in enumerate(row):
            is_hot = bool(re.search(r"\d", word)) if digits else (k == len(lines) - 1 and n == len(row) - 1)
            for target in (shape, hot_shape) if is_hot else (shape,):
                ImageDraw.Draw(target).text((x, y), word, font=font, anchor="ls", fill=255)
            x += font.getlength(word + " ")

    def shades(top, low):
        ys = (np.arange(h) - pad) % row_h / cap
        t = np.clip(ys, 0, 1)[:, None, None]
        return Image.fromarray(np.broadcast_to(np.array(top) * (1 - t) + np.array(low) * t, (h, w, 3)).astype(np.uint8))

    black, out = _spread(shape, line), Image.new("RGBA", (w, h))
    for n in range(line + 4, 0, -1):  # the thick side of the letters
        out.paste((0, 0, 0, 255), (n // 2, n), black)
    out.paste((0, 0, 0, 255), (0, 0), black)
    out.paste(shades((255, 255, 255), (214, 220, 232)), (0, 0), shape)
    out.paste(shades(*hot), (0, 0), hot_shape)
    return out


def _rows(parts, most: int):
    """The words on at most `most` lines, as even as possible, in their order."""
    best = [parts]
    for count in range(2, min(most, len(parts)) + 1):
        def split(rest, left):
            if left == 1:
                return [[rest]]
            return [[rest[:i]] + tail for i in range(1, len(rest) - left + 2) for tail in split(rest[i:], left - 1)]
        rows = min(split(parts, count), key=lambda rs: max(len(" ".join(r)) for r in rs))
        if max(len(" ".join(r)) for r in best) > 7:
            best = rows
    return best


def finish(img: Image.Image, words: str, look: str, person: Optional[tuple] = None, side: str = "") -> Image.Image:
    fonts, colour, hot, tilt = LOOKS.get(look, LOOKS["gaming"])
    img = ImageEnhance.Color(ImageEnhance.Contrast(img.convert("RGB").resize((W, H))).enhance(1.08)).enhance(1.18)
    yy, xx = np.mgrid[0:H, 0:W]
    dark = np.clip(((xx / W - 0.5) ** 2 * 1.5 + (yy / H - 0.45) ** 2 * 1.9) * 255, 0, 170)
    if words:
        dark = np.maximum(dark, np.clip((yy / H - 0.5) * 2, 0, 1) * 165)
    img.paste((0, 0, 0), (0, 0), Image.fromarray(dark.astype(np.uint8)))
    free = W
    if person:
        img, free = _person(img, person, side, colour)
    if not words:
        return img
    parts = words.upper().split()
    digits = any(re.search(r"\d", p) for p in parts)
    if person:
        room = free if side == "right" else W - free
        art = _letters(_rows(parts, 3), random.choice(fonts), hot, (room - 50, 400), digits)
        middle = room / 2 if side == "right" else W - room / 2
        turn = tilt if side == "right" else -tilt
    else:
        art, middle, turn = _letters(_rows(parts, 2) if len(words) > 14 else [parts], random.choice(fonts), hot, (W - 130, 290), digits), W / 2, 0
    if turn:
        art = art.rotate(turn, Image.BICUBIC, expand=True)
    # YouTube puts the length of the video in the lower right corner
    x = int(min(W + 34 - art.width, max(-34, middle - art.width / 2)))
    img.paste(art, (x, H + (18 if side != "left" else -12) - art.height), art)
    return img
