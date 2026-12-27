"""Long 16:9 talking-head video, edited by the local model alone (no cloud): `python tools/long_edit.py <folder> [seconds]`.

Every stage keeps its result in the work folder and is skipped when it is there, so a stopped run goes on where it was.
- only silence is shortened, never a word
- every named game gets its own official footage (folder broll: <key>_<x>.mp4)
- between the footage: moments the model designs itself, each with a technique it saw in the reference videos (refs.json), never one twice in a row
- each design is drawn, measured and looked at; what stays broken after one correction is left out (then the speaker is simply seen)"""
import glob
import json
import os
import random
import re
import shutil
import subprocess
from typing import Dict, List, Optional, Tuple

from . import compose as co
from . import design
from . import editor as ed
from . import video_edit as ve
from .signs import signs

FPS, W, H = 30, 1920, 1080
# joined clips have tiny holes between their sounds: they are kept as silence, or the voice would slowly run ahead of the picture
GAPS = "aresample=48000:async=1:min_hard_comp=0.001:first_pts=0"
FILL = 6.0  # seconds of speaker (or graphics) between two shots of the game being talked about
MODES = ("side", "wide_over", "wide_full", "cards", "people", "clip")  # and "words", "number": set by the code
LAYOUTS = {"block": "every strong word on its own line, all as wide as each other", "inline": "small and big words mixed in one line", "giant": "one gigantic word, the rest tiny",
           "echo": "the strong word with outlined copies falling below it", "bar": "a short coloured line above calm text"}
PAINTS = ("accent", "box", "gradient", "plain", "outline")
MOVES = ("rise", "slam", "blur", "slide", "wipe")
LETTERS = ["Archivo Black", "Montserrat", "Poppins", "Outfit", "Sora", "Space Grotesk", "Inter Tight", "Anton", "Kanit"]
PAIR = ["Instrument Serif", "Playfair Display", "Kanit", "Space Grotesk"]
ENC = ["-c:v", "h264_amf", "-quality", "quality", "-rc", "cqp", "-qp_i", "17", "-qp_p", "19", "-pix_fmt", "yuv420p", "-video_track_timescale", "30000"]

MENTIONS = """Words of a Hindi/Hinglish video with their numbers (written by speech recognition, names may be spelled wrongly):
{words}

Which of these things does the speaker NAME, and at which word? Keys:
{keys}
Return JSON: {{"found": [{{"word": number of the first word of the name, "key": ""}}]}}. Only what is really said here; every time it is said."""

SHOTS = """{n} numbered frames (reading order, 4 per row) from the official video of "{name}". Which show the thing itself well: characters, action, products, places, clear and bright
enough? Not: logos, title cards, text, age ratings, black frames, people talking about it. Return JSON: {{"good": [numbers, the best first]}}"""

BEST = """{n} numbered frames (reading order, 3 per row) from the official video of "{name}".
"best": the 3 or 4 frames in which a fan knows it at once: its main character, car or world, large, sharp and well lit.
"bad": every frame with a title, a logo or other text on it, that is nearly black or blurred, or in which nobody could tell what it is (a hand, a wall, a machine).
Return JSON: {{"best": [numbers], "bad": [numbers]}}"""

PLAN = """You are the editor of a professional YouTube video (Hinglish). Style: serious, engaging, calm where nothing needs showing - neither overloaded nor plain.
Names are spelled like this: {names}.
{hook}
This part of the spoken words with their numbers (words in [brackets] are already covered with footage, take none of them):
{words}

Choose {more} strong moments, spread over the whole part, for a graphic. For each:
- "from", "to": word numbers, 2 to 8 words that belong together, outside the brackets.
- "mode": "side" = two or three big words left of the speaker, with an icon; "wide_over" = big typography over the dark, blurred speaker, for a strong claim;
  "wide_full" = big typography over darkened footage of one of the named things, for a rank, a record, something cancelled; "cards" = one to three real pictures of the named things as cards with their
  names, for a list, a comparison or a question between them; "people" = a crowd of little figures lighting up, when most people, everybody, friends or the audience are
  meant; "clip" = a short funny reaction clip over the whole picture, very rarely, only where a joke really fits (at most one here, mostly none). Mix the others.
- "technique": the number of the technique from professional videos that fits this sentence best, each at most once:
{techniques}
- "games": for "wide_full" one, for "cards" one to three keys of the things meant: {keys}.
- "icon": for "side" and "wide_over" the name of one Lucide line icon that shows the thing (trophy, flame, ban, calendar, clock, gamepad-2, trending-up, heart, users ...), or "".
- "clip": for "clip" one of: {clips}.
- "words": 2 to 5 words written big, only from the spoken words of this moment. A viewer without sound must understand them: "TOP 5 BEST SELLING", "PROJECT CANCEL",
  "19 NOVEMBER" - never a torn piece like "TIN TO MERE" or "RECORD BANA". Correct casual Hinglish that keeps the meaning (never drop a "nahi"). No such words: take another moment.
- "strong": the one or two of these words that carry the sentence: they become big.
- "layout": {layouts}.
- "paint": how the strong word looks: "accent" (coloured), "box" (dark on a coloured box), "gradient", "plain" (white), "outline" (only its outline).
- "move": how it comes: "rise", "slam" (hard, for shocks), "blur" (soft, calm), "slide", "wipe". Layout, paint and move follow from the technique and the feeling of the sentence; change them
  from moment to moment.
- "accent": a hex colour that fits the mood, bright, another one each time.
Return JSON: {{"moments": [{{"from": 0, "to": 0, "mode": "", "technique": 0, "games": [], "icon": "", "clip": "", "words": "", "strong": "", "layout": "", "paint": "", "move": "", "accent": "#"}}]}}"""

SENSE = """Big words on the screen of a Hinglish video, each with what is spoken there:
{list}
For each: do they make sense on their own, say the same as the speaker, and are they worth showing? If not, better ones: 2 to 5 of the words spoken there, in the spoken order.
If nothing there is worth showing, "". Return JSON: {{"words": {{"0": "", "1": ""}}}}"""


def _load(work: str, name: str, make):
    path = os.path.join(work, name)
    if os.path.isfile(path):
        with open(path, encoding="utf-8") as f:
            return json.load(f)
    data = make()
    with open(path + ".tmp", "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False)
    os.replace(path + ".tmp", path)
    return data


def _run(cmd: List[str], **kw) -> str:
    r = subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8", errors="replace", **kw)
    if r.returncode:
        raise RuntimeError(f"{cmd[0]}: {r.stderr.strip()[-600:]}")
    return r.stdout + r.stderr


def _length(path: str) -> float:
    return float(_run(["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", path]).split()[0])


# ---------------------------------------------------------------- time
def keep_ranges(video: str, length: float, longest: float = 0.75, left: float = 0.2) -> List[List[int]]:
    """Frames that stay. Only what is really silent goes: a pause longer than `longest` keeps `left` seconds on both sides."""
    log = _run(["ffmpeg", "-hide_banner", "-i", video, "-t", f"{length:.3f}", "-vn", "-af", f"{GAPS},silencedetect=noise=-33dB:d={longest}", "-f", "null", "-"])
    a = [float(x) for x in re.findall(r"silence_start: (-?[\d.]+)", log)]
    b = [float(x) for x in re.findall(r"silence_end: ([\d.]+)", log)] + [length]
    out, at = [], 0
    for s, e in zip(a, b):
        s, e = round((max(0.0, s) + left) * FPS), round((e - left) * FPS)
        if e - s >= 6:
            if s > at:
                out.append([at, s])
            at = e
    end = int(length * FPS)
    if end - at > 3:
        out.append([at, end])
    return out


def to_out(t: float, keep: List[List[int]]) -> float:
    f, done = t * FPS, 0
    for a, b in keep:
        if f < a:
            break
        if f <= b:
            return (done + f - a) / FPS
        done += b - a
    return done / FPS


# ---------------------------------------------------------------- footage
def shots(broll: str, names: Dict[str, str], work: str) -> Dict[str, List[Dict]]:
    """Per game the good shots of its trailers: [{file, a, b, crop}], picked by the model from frames."""
    out: Dict[str, List[Dict]] = {}
    for path in sorted(glob.glob(os.path.join(broll, "*.mp4"))):
        key = os.path.basename(path).rsplit("_", 1)[0]
        try:
            length = _length(path)
            log = _run(["ffmpeg", "-hide_banner", "-i", path, "-an", "-vf", "scale=320:-2,select='gt(scene,0.22)',showinfo", "-f", "null", "-"])
        except RuntimeError as e:
            print(f"[long] {os.path.basename(path)} not usable: {str(e)[-120:]}", flush=True)
            continue
        cuts = [0.0] + [float(x) for x in re.findall(r"pts_time:([\d.]+)", log)] + [length]
        found = [(a + 0.12, b - 0.12) for a, b in zip(cuts, cuts[1:]) if b - a >= 1.5 and a > min(6.0, length * 0.08) and b < length - min(9.0, length * 0.1)]
        long_ = [(a + k * 5, min(b, a + k * 5 + 5)) for a, b in found for k in range(int((b - a) // 5) + 1) if min(b, a + k * 5 + 5) - a - k * 5 >= 1.2]
        found = long_[:: max(1, len(long_) // 16)][:16]
        if not found:
            continue
        sheet = os.path.join(work, "sheet")
        shutil.rmtree(sheet, ignore_errors=True)
        os.makedirs(sheet)
        for n, (a, b) in enumerate(found, 1):
            _run(["ffmpeg", "-y", "-v", "error", "-ss", f"{(a + b) / 2:.2f}", "-i", path, "-frames:v", "1", "-vf", "scale=400:225:force_original_aspect_ratio=increase,crop=400:225",
                  os.path.join(sheet, f"{n:02d}.png")])
        jpg = subprocess.run(["ffmpeg", "-v", "error", "-i", os.path.join(sheet, "%02d.png"), "-vf", "tile=4x4", "-frames:v", "1", "-f", "image2pipe", "-c:v", "mjpeg", "-q:v", "3", "-"],
                             capture_output=True).stdout
        try:
            good = [int(x) - 1 for x in ve._see(SHOTS.format(n=len(found), name=names.get(key, key)), jpg).get("good") or [] if str(x).isdigit() and 0 < int(x) <= len(found)]
        except Exception as e:  # noqa: BLE001
            print(f"[long] shots of {key} not looked at: {str(e)[:80]}", flush=True)
            good = []
        good = list(dict.fromkeys(good)) or list(range(len(found) // 3, len(found)))
        bars = re.findall(r"crop=(\d+:\d+:\d+:\d+)", _run(["ffmpeg", "-hide_banner", "-ss", f"{length * 0.4:.1f}", "-t", "12", "-i", path, "-an", "-vf", "cropdetect=24:4:0", "-f", "null", "-"]))
        out.setdefault(key, []).append([{"file": path.replace("\\", "/"), "a": round(found[i][0], 2), "b": round(found[i][1], 2), "crop": bars[-1] if bars else ""} for i in good])
        print(f"[long] {os.path.basename(path)}: {len(good)} good shots of {len(found)}", flush=True)
    # the trailers of one game take turns
    return {k: [lst[i] for i in range(max(map(len, v))) for lst in v if i < len(lst)] for k, v in out.items()}


def ranked(pool: Dict[str, List[Dict]], names: Dict[str, str], work: str) -> Dict[str, List[Dict]]:
    """Bright shots first come, first served; pieces of one long shot look the same, so its other pieces come last."""
    import numpy as np

    out = {}
    for key, have in pool.items():
        for s in have:
            raw = subprocess.run(["ffmpeg", "-v", "error", "-ss", f"{(s['a'] + s['b']) / 2:.2f}", "-i", s["file"], "-frames:v", "1", "-vf", "scale=320:180", "-pix_fmt", "gray",
                                  "-f", "rawvideo", "-"], capture_output=True).stdout
            g = np.frombuffer(raw, np.uint8).astype(float).reshape(180, 320) if len(raw) == 57600 else np.zeros((180, 320))
            s["light"] = round(float(g.mean()), 1)
            s["sharp"] = float(np.abs(np.diff(g, axis=1)).mean() / (g.std() + 8))
        mid = sorted(s["light"] for s in have)[len(have) // 2]
        clear = sorted(s["sharp"] for s in have)[len(have) // 5]
        good = [s for s in have if s["light"] >= max(26.0, 0.6 * mid) and s["sharp"] >= clear] or have
        first, later, ends = [], [], {}
        for s in good:
            same = any(f == s["file"] and (abs(a - s["b"]) < 0.4 or abs(b - s["a"]) < 0.4) for f, a, b in ends.values())
            ends[len(ends)] = (s["file"], s["a"], s["b"])
            (later if same else first).append(s)
        have = first + later
        # looked at once more, larger: what a fan knows at once comes first, titles and unclear pictures go
        look = have[:12]
        for n, x in enumerate(look):
            crop = f"crop={x['crop']}," if x.get("crop") else ""
            _run(["ffmpeg", "-y", "-v", "error", "-ss", f"{(x['a'] + x['b']) / 2:.2f}", "-i", x["file"], "-frames:v", "1", "-vf", f"{crop}scale=480:270:force_original_aspect_ratio=increase,crop=480:270",
                  os.path.join(work, f"look_{n:02d}.png")])
        jpg = subprocess.run(["ffmpeg", "-v", "error", "-i", os.path.join(work, "look_%02d.png"), "-frames:v", "1", "-vf", "tile=3x4", "-f", "image2pipe", "-c:v", "mjpeg", "-q:v", "3", "-"],
                             capture_output=True).stdout
        for f in glob.glob(os.path.join(work, "look_*.png")):
            os.remove(f)
        try:
            d = ve._see(BEST.format(n=len(look), name=names.get(key, key)), jpg)
            num = lambda k: [int(x) - 1 for x in d.get(k) or [] if str(x).isdigit() and 0 < int(x) <= len(look)]  # noqa: E731
            best, bad = list(dict.fromkeys(num("best")))[:4], set(num("bad"))
            bad -= set(best)
            order = best + [n for n in range(len(have)) if n not in best and n not in bad]
            print(f"[long] {key}: best {[b + 1 for b in best]}, out {sorted(b + 1 for b in bad)}", flush=True)
            have = [dict(have[n], best=n in best) for n in order] or have
        except Exception as e:  # noqa: BLE001
            print(f"[long] {key} not looked at again: {str(e)[:80]}", flush=True)
        out[key] = have
    return out


def mentions(words: List[Dict], names: Dict[str, str], also: Dict[str, str]) -> List[Dict]:
    found = {}
    keys = "\n".join(f"- {k}: {n}" for k, n in names.items())
    for a in range(0, len(words), 110):
        part = range(a, min(len(words), a + 120))
        for m in ve._ask(MENTIONS.format(words=" ".join(f"{i}:{words[i]['text']}" for i in part), keys=keys)).get("found") or []:
            if isinstance(m, dict) and str(m.get("word")).isdigit() and int(m["word"]) in part and m.get("key") in names:
                found[int(m["word"])] = m["key"]
    text, starts = "", []
    for w in words:
        starts.append(len(text))
        text += re.sub(r"[^\w ]", "", w["text"].lower()) + " "
    for k, rx in also.items():  # and what plain reading finds
        for m in re.finditer(rx, text):
            i = max(n for n, s in enumerate(starts) if s <= m.start())
            if not any(abs(i - j) <= 3 and key == k for j, key in found.items()):
                found[i] = k
    out = []
    for i in sorted(found):
        if not (out and out[-1]["key"] == found[i] and i - out[-1]["i"] <= 3):
            out.append({"i": i, "key": found[i]})
    return out


def place_footage(found: List[Dict], pool: Dict[str, List[Dict]], words: List[Dict], end: float, hook_end: float) -> List[Dict]:
    """A shot (two when a game is named for the first time) from the moment its name is said."""
    out: List[Dict] = []
    used: Dict[str, int] = {}
    for n, m in enumerate(found):
        have = pool.get(m["key"])
        if not have:
            continue
        t = max(0.0, words[m["i"]]["start"] - 0.12)
        last = next((o for o in reversed(out) if o["key"] == m["key"]), None)
        if last and t < last["t"] + last["d"] + 5.0:
            continue
        if out and t < out[-1]["t"] + out[-1]["d"]:
            cut = t - out[-1]["t"]
            if cut >= 0.9:
                out[-1]["d"] = cut
            else:
                t = out[-1]["t"] + out[-1]["d"]
                if t - words[m["i"]]["start"] > 1.6:
                    continue
        first = m["key"] not in used
        for k in range(2 if first and t > hook_end else 1):
            s = have[used.get(m["key"], 0) % len(have)]
            used[m["key"]] = used.get(m["key"], 0) + 1
            d = min(s["b"] - s["a"], 2.6 if t > hook_end else 2.2, end - t)
            if d < 0.8:
                break
            out.append({"key": m["key"], "t": round(t * FPS) / FPS, "d": max(24, round(d * FPS)) / FPS, "file": s["file"], "a": s["a"], "crop": s["crop"], "light": s.get("light", 99)})
            t = out[-1]["t"] + out[-1]["d"]
    # the hook: quick looks at the games of this video before the first name and wherever nothing else is shown
    faces, turn = [k for k in dict.fromkeys(m["key"] for m in found[::-1]) if pool.get(k) and k not in ("tga", "joystick")], 0
    faces = faces or [k for k in pool if k not in ("tga", "joystick")]

    def quick(t: float, stop: float, many: int, d: float) -> None:
        nonlocal turn
        for _ in range(many):
            if t + d > stop or not faces:
                return
            key = faces[turn % len(faces)]
            turn += 1
            s = pool[key][used.get(key, 0) % len(pool[key])]
            if t < 2:  # the very first pictures: the brightest
                s = max(pool[key][:8], key=lambda x: x.get("light", 0))
            used[key] = used.get(key, 0) + 1
            out.append({"key": key, "t": round(t * FPS) / FPS, "d": round(d * FPS) / FPS, "file": s["file"], "a": s["a"], "crop": s["crop"], "light": s.get("light", 99)})
            t = out[-1]["t"] + out[-1]["d"]
    named = [o for o in out if o["t"] < hook_end]
    if words[0]["start"] < hook_end:
        quick(0.0, named[0]["t"] if named else hook_end, 4, 0.7)
        for n, o in enumerate(named):
            stop = named[n + 1]["t"] if n + 1 < len(named) else hook_end
            t = o["t"] + o["d"] + 6.5
            while t + 3.5 < stop:
                quick(t, stop, 2, 1.1)
                t += 2.2 + 6.5
    out.sort(key=lambda o: o["t"])
    # while a game is still being talked about, another shot of it every few seconds
    more = []
    for n, o in enumerate(out):
        stop = out[n + 1]["t"] if n + 1 < len(out) else end
        if o["t"] < hook_end:
            continue
        t, have = o["t"] + o["d"], pool[o["key"]]
        while t + FILL + 2.6 < stop and t + FILL < o["t"] + 32:
            w = next((w for w in words if w["start"] >= t + FILL), None)
            if not w or w["start"] + 3.0 > stop:
                break
            s = have[used[o["key"]] % len(have)]
            used[o["key"]] += 1
            d = max(24, round(min(s["b"] - s["a"], 2.6) * FPS)) / FPS
            more.append({"key": o["key"], "t": round((w["start"] - 0.1) * FPS) / FPS, "d": d, "file": s["file"], "a": s["a"], "crop": s["crop"], "light": s.get("light", 99)})
            t = more[-1]["t"] + d
    out = sorted(out + more, key=lambda o: o["t"])
    for a, b in zip(out, out[1:]):
        a["d"] = min(a["d"], round((b["t"] - a["t"]) * FPS) / FPS)
    return [o for o in out if o["d"] >= 0.6]


# ---------------------------------------------------------------- moments
def techniques(refs: Dict) -> List[Dict]:
    """All techniques of all reference videos, the videos taking turns."""
    lists = [[dict(t, src=k) for t in (r.get("techniques") or []) if isinstance(t, dict) and t.get("look")] for k, r in refs.items() if isinstance(r, dict)]
    return [x[i] for i in range(max(map(len, lists), default=0)) for x in lists if i < len(x)]


def plan(words: List[Dict], footage: List[Dict], refs: Dict, names: Dict[str, str], end: float, hook_end: float, pool: Dict[str, List[Dict]], stopped: List[str] = (), clips: Dict[str, List[str]] = {}) -> List[Dict]:
    strong, second = random.sample(LETTERS, 2), random.choice(PAIR)  # this video's own letters
    print(f"[long] letters: {strong} + {second}", flush=True)
    tech, out, turn = techniques(refs), [], 0
    hexa = re.compile(r"#[0-9a-fA-F]{6}")
    covered = lambda i: any(f["t"] - 0.1 < words[i]["end"] and words[i]["start"] < f["t"] + f["d"] + 0.1 for f in footage)  # noqa: E731
    a = 0
    while a < len(words):
        b = a
        limit = hook_end if words[a]["start"] < hook_end else words[a]["start"] + 50
        while b + 1 < len(words) and words[b + 1]["start"] < limit:
            b += 1
        free = max(0.0, words[b]["end"] - words[a]["start"] - sum(f["d"] for f in footage if words[a]["start"] <= f["t"] < words[b]["end"]))
        hook = words[a]["start"] < hook_end
        count = max(1, round(free / (3.6 if hook else 6.5)))
        offer = [tech[(turn + k) % len(tech)] for k in range(min(len(tech), count + 5))] if tech else []
        turn += count + 2
        d = ve._ask(PLAN.format(names=", ".join(names.values()), more=count + 2, clips=", ".join(clips) or "none", keys=", ".join(names), layouts="; ".join(f'"{k}" ({v})' for k, v in LAYOUTS.items()),
                                hook="This is the HOOK of the video: it must hold the viewer, one strong picture after the other." if hook else "",
                                words=" ".join(f"[{words[i]['text']}]" if covered(i) else f"{i}:{words[i]['text']}" for i in range(a, b + 1)),
                                techniques="\n".join(f"  {n}: {t.get('name')} - {t.get('look')} (for: {t.get('use')})" for n, t in enumerate(offer))))
        got = []
        for m in d.get("moments") or []:
            try:
                i, j = int(m["from"]), int(m["to"])
            except (KeyError, TypeError, ValueError):
                continue
            if not a <= i <= j <= b or covered(i):
                continue
            j = min(j, i + 8)
            while j > i and any(covered(k) for k in range(i, j + 1)):
                j -= 1
            t = max(0.0, words[i]["start"] - 0.12)
            stop = min([f["t"] for f in footage if f["t"] > t] + [end])
            dur = min(max(2.4, words[j]["end"] + 0.7 - t), 5.0, stop - t - 0.05)
            if dur < 1.5:
                continue
            accent = m["accent"] if hexa.fullmatch(str(m.get("accent"))) and design.lum(m["accent"]) > 0.18 else "#ffd60a"
            before = next((f["key"] for f in reversed(footage) if f.get("key") in pool and f["t"] <= t and t - f["t"] < 30), None)
            games = [g for g in m.get("games") or [] if g in pool and g not in ("tga", "joystick")][:3] or ([before] if before else [])
            mode = m.get("mode") if m.get("mode") in MODES else "side"
            if re.search(r"\b(cancel|band kar|delay)", " ".join(w["text"] for w in words[i:j + 1]).lower()):  # never a game beside "cancel" that was not cancelled
                games = [g for g in games if g in stopped and any(f["key"] == g and abs(f["t"] - t) < 25 for f in footage)]
                mode = "wide_full" if games else "wide_over"
            text = " ".join(w["text"] for w in words[i:j + 1]).lower()
            crowd = re.search(r"\b(zyaadaatar|sab log|sabne|sabko|sabki|gamers|logon|har koi|audience)\b", text)
            if mode == "people" and not crowd:
                mode = "side"
            elif crowd and mode in ("side", "wide_over", "wide_full") and not any(x["mode"] == "people" and t - x["t"] < 40 for x in out + got):
                mode = "people"
            if mode == "clip" and (m.get("clip") not in clips or t < hook_end or sum(x["mode"] == "clip" for x in out + got) >= 3 or any(x["mode"] == "clip" and (abs(t - x["t"]) < 120 or x["clip"] == m["clip"]) for x in out + got)):
                mode = "side"
            if mode in ("wide_full", "cards") and not games:
                mode = "wide_over"
            k = m.get("technique")
            how = offer[int(k)] if str(k).isdigit() and int(k) < len(offer) else (offer[len(got) % len(offer)] if offer else {})
            spoken = [words[x]["text"] for x in range(i, j + 1)]
            got.append({"a": i, "b": j, "t": round(t * FPS) / FPS, "d": round(dur * FPS) / FPS, "mode": mode, "idea": "", "how": how, "games": games, "icon": str(m.get("icon") or ""), "clip": str(m.get("clip") or ""), "wish": {k: str(m.get(k) or "") for k in ("strong", "layout", "paint", "move")},
                        "art": {"accent": accent, "font": strong[len(got) % 2], "second": second, "screen": design.negated(design.own_words(str(m.get("words") or ""), spoken), words, i, j)}})
        try:  # read once more: words that say nothing on their own
            better = ve._ask(SENSE.format(list="\n".join(f'{n}: "{x["art"]["screen"]}" - spoken: {" ".join(w["text"] for w in words[x["a"]:x["b"] + 1])}' for n, x in enumerate(got)))).get("words") or {}
            for n, x in enumerate(got):
                if str(n) in better:
                    x["art"]["screen"] = design.negated(design.own_words(str(better[str(n)]), [w["text"] for w in words[x["a"]:x["b"] + 1]]), words, x["a"], x["b"]) if str(better[str(n)]).strip() else ""
        except Exception as e:  # noqa: BLE001
            print(f"[long] words not read again: {str(e)[:80]}", flush=True)
        got = [x for x in got if x["art"]["screen"]]
        for m in sorted(got, key=lambda x: x["t"]):
            if out and m["t"] < out[-1]["t"] + out[-1]["d"] + (0.5 if hook else 1.4):
                continue
            recent = [x["mode"] for x in out[-2:]]
            if recent and m["mode"] == recent[-1]:  # never the same kind twice in a row
                m["mode"] = next(x for x in ("side", "wide_over", "cards" if m["games"] else "side") if x != recent[-1])
            out.append(m)
        print(f"[long] {words[a]['start']:.0f}-{words[b]['end']:.0f}s: {len(got)} moments planned", flush=True)
        a = b + 1
    return out


def kit_cards(facts: List[Dict], footage: List[Dict], words: List[Dict], end: float, hook_end: float, names: Dict[str, str], work: str) -> List[Dict]:
    """The data cards and cards about what is said, from the parts in kit.py. When that fails, the finished data cards stay as they were."""
    from . import kit

    def tells(m: Dict) -> bool:
        """Beside the user's own data only cards with figures, a comparison, steps or real names: "Upcoming Games: Information / Games List" says nothing."""
        named = [i for i in m["items"] if any(ve._bare(q) in ve.NAMES for q in i["label"].split())]
        ok = any(i.get("value") for i in m["items"]) or m["kind"] in ("versus", "steps", "before_after") or len(named) * 2 > len(m["items"])
        if not ok:
            print(f"[kit] left out, no names or figures: {kit.say(m)}", flush=True)
        return ok
    try:
        out = [dict(kit.from_fact(m["fact"], m["t"], m["d"], m["a"]), place="side", key=m["key"]) for m in facts]
        a = 1.0
        while a < end - 6:
            b = min(end, a + 50) if end - a > 75 else end
            taken = [(f["t"], f["t"] + f["d"]) for f in footage] + [(m["t"] - 0.8, m["t"] + m["d"] + 0.8) for m in out]
            free = (b - a) - sum(max(0.0, min(y, b) - max(x, a)) for x, y in taken)
            out += [dict(m, place="side") for m in kit.moments(words, round(free / 11), taken, a, b) if not facts or tells(m)]
            a = b
        out.sort(key=lambda m: m["t"])
        wide = 0
        for n, m in enumerate(out):  # every third card over the whole picture, the speaker soft behind it
            if n - wide >= 2 and not m.get("own") and m["kind"] in ("versus", "compare", "timeline", "steps", "before_after", "number", "percent", "fact"):
                m["place"], wide = "full", n
        about = ", ".join(names.values())
        for n in range(0, len(out), 8):  # another look after eight cards
            kit.dress(out[n:n + 8], words[max(0, out[n]["a"] - 60):out[min(len(out), n + 8) - 1]["b"] + 60], "engaging", f"a creator talking to the camera about {about}"[:300], os.path.join(work, "assets"), "wide",
                      ve.style_text())
        kit.spots_wide(out)
        return [{"a": m["a"], "b": m["b"], "t": m["t"], "d": m["d"], "mode": "kit", "place": m["place"], "spot": m.get("spot", ""), "key": m.get("key", ""), "idea": "", "how": {}, "games": [], "icon": "", "clip": "",
                 "wish": {"strong": "", "layout": "", "paint": "", "move": ""}, "art": {"accent": "", "font": "", "second": "", "screen": m["title"] + " " + " ".join(i["label"] + " " + i.get("value", "") for i in m["items"])},
                 "props": m["props"]} for m in out]
    except Exception as e:  # noqa: BLE001
        print(f"[long] cards from parts not possible, the finished ones stay: {str(e)[:200]}", flush=True)
        return facts


def caption_design(words: List[Dict], moments: List[Dict], video: str, keep: List[List[int]], end: float, work: str) -> Dict:
    """The captions of this video: one or two that Gemma invents and two known builds, drawn over the video; Gemma takes the best. {} = the captions as before."""
    import cv2
    import numpy as np

    from . import kit

    try:
        accent = next((m["props"]["accent"] for m in moments if m["mode"] == "kit"), "#FFD60A")
        said, seen, old = kit.reference(), "a creator talking to the camera, wide video", ve.look_history("video_edit_captions_own.json")
        ref = f"The creator wants the lettering and captions of a reference video; at least four of the ideas follow it closely: {said}" if said else ""
        styles = []
        for idea in design.caption_ideas(ve._ask, "engaging", seen, ref, old, "#444444")[:4]:
            new = design.own_caption("engaging", seen, ref, old, "#444444", idea)
            styles += [new] if new else []
            if len(styles) == 2:
                break
        styles += kit.caption_builds(2, accent)
        sample = {"t": 0, "d": 5, "words": [{"text": "yeh", "t": 0}, {"text": "bilkul", "t": 0}, {"text": "sahi", "t": 0, "key": True}, {"text": "baat", "t": 0}]}
        trees = [design.caption(sample, st, 700) for st in styles]
        ve._gen([], [{"tree": t} for t in trees])
        files = [os.path.join(work, f"capdraft_{n}.png") for n in range(len(styles))]
        _draw([{"id": "Caps", "file": f, "props": {"d": 3, "caps": [{"t0": 0, "t1": 3, "n": 0, "words": [], "tree": t}], "look": {}}} for f, t in zip(files, trees)], os.path.join(work, "assets"), work, True)
        under = cv2.resize(cv2.imdecode(np.frombuffer(ve._jpg(video, keep[0][0] / FPS + min(end, 20) / 2, "scale=960:540"), np.uint8), 1), (960, 540))[380:530].astype(np.float32)
        shown, good = [], []
        for n, f in enumerate(files):
            png = cv2.imread(f, cv2.IMREAD_UNCHANGED)
            if png is None or png.shape[2] < 4 or not (png[:, :, 3] > 200).any():
                continue
            al = png[:, :, 3:].astype(np.float32) / 255
            good.append(n)
            shown.append((under * (1 - al) + png[:, :, :3] * al).astype(np.uint8)[:, 180:780])
        n = int(ve._see(ve.PICK.replace("side by side, number 1 on the left", "one below the other, number 1 at the top"), cv2.imencode(".jpg", np.vstack(shown))[1].tobytes()).get("best") or 1) - 1
        style = styles[good[n if 0 <= n < len(good) else 0]]
        cv2.imwrite(os.path.join(work, "captions.jpg"), np.vstack(shown))
        ve._remember("kit_captions.json", style["build"]) if style.get("build") else ve._remember("video_edit_captions_own.json", style["html"][:330])
        return style
    except Exception as e:  # noqa: BLE001
        print(f"[long] captions as before: {str(e)[:200]}", flush=True)
        return {}


def fact_cards(facts: Dict[str, Dict], found: List[Dict], footage: List[Dict], words: List[Dict], keep: List[List[int]], end: float, hook_end: float) -> List[Dict]:
    """A small card of data beside the speaker, once per game, right after the first footage of it. Its footage makes room."""
    out: List[Dict] = []
    for key, x in facts.items():
        after = max(hook_end, to_out(x["after"], keep) if x.get("after") else 0.0)
        hit = next((m for m in found if m["key"] == key and words[m["i"]]["start"] >= after - 0.5), None)
        if not hit:
            continue
        t = words[hit["i"]]["start"]
        shown = [f for f in footage if f["key"] == key and t - 0.5 <= f["t"] < t + 4]
        if shown:
            t = max(f["t"] + f["d"] for f in shown[:2])
        t = max([t] + [o["t"] + o["d"] + 0.8 for o in out if o["t"] <= t + 7 and t < o["t"] + o["d"] + 0.8])
        t = round(t * FPS) / FPS
        if t + 4.5 > end:
            continue
        d = min(6.6, end - t - 0.1)
        # another game named meanwhile: the card leaves before its footage
        other = [f["t"] for f in footage if f["key"] != key and t + 4.0 < f["t"] < t + d]
        d = round((min(other) - t if other else d) * FPS) / FPS
        footage[:] = [f for f in footage if f["t"] + f["d"] <= t + 0.02 or f["t"] >= t + d - 0.02]
        i = min(range(len(words)), key=lambda n: abs(words[n]["start"] - t))
        out.append({"a": i, "b": i, "t": t, "d": d, "mode": "fact", "key": key, "idea": "", "how": {}, "games": [key], "icon": "", "clip": "", "wish": {"strong": "", "layout": "", "paint": "", "move": ""},
                    "art": {"accent": "", "font": "", "second": "", "screen": x["name"]}, "fact": x})
        print(f"[long] {t:.0f}s card: {x['name']}", flush=True)
    return sorted(out, key=lambda m: m["t"])


MONTH = r"(?:january|february|march|april|may|june|july|august|september|october|november|december)"
NUMBER = re.compile(rf"\b20[0-3]\d\b|\b\d{{1,2}} {MONTH}\b|\b{MONTH} \d{{1,2}}\b|\btop \d+\b|\b\d{{2,}} plus \w+", re.I)


def numbers(words: List[Dict], moments: List[Dict], end: float) -> List[Dict]:
    """Every year, date and rank that is spoken stands big on the screen at that moment, over the speaker or the footage."""
    text, starts = "", []
    for w in words:
        starts.append(len(text))
        text += w["text"] + " "
    out: List[Dict] = []
    for hit in NUMBER.finditer(text):
        i = max(n for n, x in enumerate(starts) if x <= hit.start())
        j = max(n for n, x in enumerate(starts) if x < hit.end())
        t = round((words[i]["start"] - 0.1) * FPS) / FPS
        said = hit.group(0)
        near_ = [m for m in moments if m["t"] < t + 1.6 and t < m["t"] + m["d"] + 0.1]
        if any(any(x in m["art"]["screen"].lower().split() for x in said.lower().split() if x.isdigit()) for m in near_):
            continue
        if out and (t < out[-1]["t"] + out[-1]["d"] + 0.2 or said.lower() == out[-1]["art"]["screen"].lower() and t < out[-1]["t"] + 5):
            continue
        inside = [m for m in near_ if m["t"] <= t]
        if inside:  # another graphic is already there: the caption-sized words must do
            continue
        stop = min([m["t"] for m in moments if m["t"] > t] + [end])
        d = min(max(1.5, words[j]["end"] - t + 0.7), stop - t - 0.05)
        if d < 0.9 or inside:
            continue
        out.append({"a": i, "b": j, "t": t, "d": round(d * FPS) / FPS, "mode": "number", "idea": "", "how": {}, "games": [], "icon": "", "clip": "",
                    "wish": {"strong": " ".join(x for x in said.split() if x.isdigit()), "layout": "inline", "paint": "", "move": ""},
                    "art": {"accent": random.choice(("#FFD60A", "#FF8A1F", "#4CC2FF")), "font": "", "second": "", "screen": said}})
    return out


SPELL = """Words of a Hinglish video (Hindi in Roman letters), written by speech recognition, with their numbers. They become captions.
{words}

Find the words that are clearly written wrongly: a misheard or misspelled word whose right form is certain from the sentence. Known names: {names}.
Leave slang, grammar and everything uncertain as it is. Everyday spelling (zyada, accha, bahut). Only one word for one word. Return JSON: {{"fix": {{"12": "right word"}}}}"""


def spelled(words: List[Dict], names: Dict[str, str]) -> List[Dict]:
    """The words once more read for misspellings; only small corrections are taken over."""
    import difflib

    out = [dict(w) for w in words]
    for n in range(len(out) - 1, 0, -1):  # one word heard as two
        if (ve._bare(out[n - 1]["text"]), ve._bare(out[n]["text"])) in (("multi", "player"), ("may", "be")):
            out[n - 1].update(text=out[n - 1]["text"] + out[n]["text"].lower(), end=out.pop(n)["end"])
    words = [dict(w) for w in out]
    for a in range(0, len(words), 60):
        part = range(a, min(len(words), a + 60))
        try:
            fix = ve._ask(SPELL.format(words=" ".join(f"{i}:{words[i]['text']}" for i in part), names=", ".join(names.values()))).get("fix") or {}
        except Exception as e:  # noqa: BLE001
            print(f"[long] spelling not read: {str(e)[:80]}", flush=True)
            continue
        for k, new in fix.items():
            if str(k).isdigit() and int(k) in part and isinstance(new, str) and re.fullmatch(r"[A-Za-z0-9&' ]{2,18}", new.strip()):
                old = out[int(k)]["text"]
                if "chh" in old.lower() and "chh" not in new.lower():  # another, rude word
                    continue
                if old != new and not re.search(r"\d", old + new) and " " not in new.strip() and " " not in old and difflib.SequenceMatcher(None, old.lower(), new.lower()).ratio() >= 0.62:
                    out[int(k)]["text"] = new.strip()
                    print(f"[long] spelling: {old} -> {new}", flush=True)
    for w in out:
        w["text"] = ROMAN.get(w["text"].lower(), w["text"])
    return out


ROMAN = {"jit": "jeet", "thik": "theek", "tin": "teen", "kaaphi": "kaafi", "shaamti": "shaanti", "chodiye": "chhodiye", "chodo": "chhodo", "chod": "chhod", "chodkar": "chhodkar", "chodna": "chhodna"}  # how it is usually written


PLAIN = set("hai hain ho ka ke ki ko se mein par aur to jo yeh woh is us ek ne bhi hi na tha thi the kya kar raha rahi rahe gaya gayi matlab bhai main aap log hum jaise kuch ye wo raha apna apne"
            " wala wale wali uske uski uska unke unki inke iske iski jinko jinka jisne jiska haan aage hoon hue hua hui hota hoti hote rahegi rahega rahenge chuka chuki tak kaafi kaaphi bola bolta wahan yahan apni humara humari iska uska jis jiske liye kyunki jinhonne inhone unhone isko usko baad".split())


def captions(words: List[Dict], moments: List[Dict], end: float, names: Dict[str, str] = {}) -> List[Dict]:
    """What is said, two to four words at a time, wherever no other words stand on the screen. One word of each carries the weight."""
    busy = [(m["t"] - 0.05, m["t"] + m["d"] - 0.1) for m in moments if m["mode"] != "fact" and m.get("place") != "side"]
    # words that belong to one name are never torn apart
    pairs = {(ve._bare(a), ve._bare(b)) for n in [*names.values(), "Call of Duty Modern Warfare 4", "Game of the Year", "Assassins Creed", "Big Walk"] for a, b in zip(n.split(), n.split()[1:])}
    whole = lambda a, b: (ve._bare(a["text"]), ve._bare(b["text"])) in pairs  # noqa: E731
    groups: List[List[Dict]] = []
    for w in words:
        if any(a < w["end"] - 0.05 and w["start"] < b for a, b in busy):
            groups.append([])
            continue
        g = groups[-1] if groups else None
        if g and w["start"] - g[-1]["end"] < 0.4 and (len(g) < 4 and sum(len(x["text"]) + 1 for x in g) + len(w["text"]) <= 24 or whole(g[-1], w) and len(g) < 6) and w["end"] - g[0]["start"] < 2.4:
            g.append(w)
        else:
            groups.append([w])
    groups = [g for g in groups if g]
    out = []
    for n, g in enumerate(groups):
        t0, t1 = max(0.0, g[0]["start"] - 0.06), g[-1]["end"] + 0.35
        if n + 1 < len(groups):
            t1 = min(t1, groups[n + 1][0]["start"] - 0.06)
        t1 = min([t1, end] + [a + 0.05 for a, _ in busy if a > t0])
        if t1 - t0 < 0.25:
            continue
        best = max(range(len(g)), key=lambda k: (bool(re.search(r"\d", g[k]["text"])), g[k]["text"][:1].isupper() and k > 0, ve._bare(g[k]["text"]) not in PLAIN, len(g[k]["text"])))
        heavy = ve._bare(g[best]["text"]) not in PLAIN
        named = lambda k: g[k]["text"].lower() in ve.NAMES or k > 0 and whole(g[k - 1], g[k]) or k + 1 < len(g) and whole(g[k], g[k + 1]) or bool(re.match(r"GTA|COD|\d+$|top$|of$", g[k]["text"]))  # a whole name is strong  # noqa: E731
        out.append({"t0": round(t0, 3), "t1": round(t1, 3), "words": [{"text": w["text"], "t": round(w["start"] - 0.05, 3), "strong": heavy and (k == best or named(k) and named(best) and all(named(x) for x in range(min(k, best), max(k, best))))} for k, w in enumerate(g)]})
    return out


def progress(percent: float, what: str = "") -> None:
    print(f"[long] progress {percent:.0f} {what}".rstrip(), flush=True)


def _draw(items: List[Dict], assets: str, work: str, stills: bool, span: Tuple[int, int] = (0, 0)) -> str:
    path = os.path.join(work, "draw.json")
    with open(path, "w", encoding="utf-8") as f:
        json.dump({"assets": assets, "stills": stills, "items": items}, f, ensure_ascii=False)
    ve._free_memory()
    p, log = subprocess.Popen(["node", "render_long.mjs", path], cwd=ve.MOTION_DIR, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, encoding="utf-8", errors="replace"), []
    for line in p.stdout:
        log.append(line)
        if line.startswith("DONE "):  # noted at once: a stopped run keeps every finished one
            if not stills:
                open(line[5:].strip() + ".ok", "w").close()
            n = sum(x.startswith("DONE ") for x in log)
            progress(span[0] + (span[1] - span[0]) * n / len(items), f"graphics {n}/{len(items)}")
    if p.wait():
        raise RuntimeError("graphics not drawn: " + "".join(log)[-600:])
    return "".join(log)


def _props(m: Dict) -> Dict:
    if m["mode"] == "kit":
        return m["props"]
    return {"type": m["type"], "d": m["d"], "mode": m["mode"]}


def near(colour: str) -> str:
    """The model's colour, as the closest one that looks good on film."""
    rgb = lambda c: [int(c[i:i + 2], 16) for i in (1, 3, 5)]  # noqa: E731
    return min(("#FFD60A", "#FF8A1F", "#FF453A", "#4CC2FF", "#3DDC97", "#B79CFF"), key=lambda c: sum((a - b) ** 2 for a, b in zip(rgb(c), rgb(colour))))


LOOSE = {"ko", "mein", "ka", "ke", "ki", "se", "par", "ne", "aur", "to", "jo", "yeh", "woh", "is", "us", "ek", "matlab"}


def dress(moments: List[Dict], words: List[Dict], work: str, names: Dict[str, str], pool: Dict[str, List[Dict]]) -> List[Dict]:
    """The model's choices made ready to draw: each word with the time it is spoken, real pictures of the games, never the same look as the two moments before."""
    assets = os.path.join(work, "assets")
    os.makedirs(assets, exist_ok=True)
    turn: Dict[str, int] = {}
    last: List[Dict] = []

    def still(key: str) -> str:
        turn[key] = turn.get(key, 0) + 1
        good = [x for x in pool[key] if x.get("best")] or pool[key]
        s = good[(turn[key] - 1) % len(good)]
        name = f"{key}_{turn[key]}.jpg"
        crop = f"crop={s['crop']}," if s.get("crop") else ""
        _run(["ffmpeg", "-y", "-v", "error", "-ss", f"{(s['a'] + s['b']) / 2:.2f}", "-i", s["file"], "-frames:v", "1", "-vf", f"{crop}scale=1120:630:force_original_aspect_ratio=increase,crop=1120:630,eq=gamma="
              f"{1.3 if s.get('light', 99) < 60 else 1.05}", "-q:v", "2", os.path.join(assets, name)])
        return name

    for m in moments:
        if m["mode"] == "kit":
            continue
        if m["mode"] == "fact":
            f = next((x["art"] for x in moments if x["art"]["font"] and not x.get("fixed")), {"font": "Montserrat"})
            m["type"] = {"fact": m["fact"], "font": f["font"], "accent": {"re9": "#FF453A", "crimson": "#FF8A1F", "bond": "#4CC2FF", "forza": "#3DDC97", "cod": "#FFD60A", "gta6": "#B79CFF",
                                                                           "hela": "#3DDC97", "iron": "#FF453A", "wick": "#4CC2FF"}.get(m["key"], "#FFD60A"), "words": [], "cards": []}
            continue
        shown, at, spoken = [], m["a"], range(m["a"], m["b"] + 1)
        screen = m["art"]["screen"].split()
        while not m.get("fixed") and len(screen) > 1 and ve._bare(screen[-1]) in LOOSE:
            screen.pop()
        while not m.get("fixed") and len(screen) > 1 and ve._bare(screen[0]) in LOOSE - {"ek", "is"}:
            screen.pop(0)
        for x in screen:
            i = next((i for i in range(at, m["b"] + 1) if ve._bare(x) in [ve._bare(y) for y in words[i]["text"].split()]), None)
            if i is not None:
                at = i
            t = words[i]["start"] if i is not None else (words[spoken[0]]["start"] + 0.25 * len(shown))
            shown.append({"text": x, "t": round(max(shown[-1]["t"] + 0.06 if shown else 0.05, min(m["d"] - 1.1, t - m["t"] - 0.05)), 2)})
        strong = {ve._bare(x) for x in m["wish"]["strong"].split()}
        for w in shown:
            w["strong"] = ve._bare(w["text"]) in strong
        n = sum(w["strong"] for w in shown)
        if n == 0 or n > 3:  # the longest word, or a number
            best = max(shown, key=lambda w: (w["text"].isdigit(), len(w["text"])))
            for w in shown:
                w["strong"] = w is best
        look = {}
        for key, have in (("layout", tuple(LAYOUTS)), ("paint", PAINTS), ("move", MOVES)):
            taken = [x[key] for x in last[-2:]]
            look[key] = m["wish"][key] if m["wish"][key] in have and m["wish"][key] not in taken else random.choice([x for x in have if x not in taken])
        last.append(look)
        title = {g: re.sub(r"\s*\(.*?\)|^Marvel's | game$", "", names[g]) for g in m["games"]}
        if m["mode"] in ("side", "words") or look["layout"] == "echo":  # thin outlines cannot be read there
            look["paint"] = "accent" if look["paint"] == "outline" else look["paint"]
        if m["mode"] == "side" and look["layout"] == "echo":
            look["layout"] = "block"
        if m["mode"] == "number":
            look["paint"] = random.choice([x for x in ("accent", "gradient", "box") if x not in [y["paint"] for y in last[-3:-1]]])
        fonts = next((x["art"] for x in moments if x["art"]["font"] and not x.get("fixed") and x["mode"] not in ("fact", "kit")), {"font": "Montserrat", "second": "Space Grotesk"})
        m["art"]["font"], m["art"]["second"] = m["art"]["font"] or fonts["font"], m["art"]["second"] or fonts["second"]
        if re.search(r"kharaab|cancel|down|flop|band ", m["art"]["screen"].lower() + " ") and re.search(r"up|check|heart|star|trophy|smile", m.get("icon") or ""):
            m["icon"] = "triangle-alert"  # never a happy sign beside bad news
        icon = design.icon_name(m["icon"]) if m.get("icon") and m["mode"] in ("side", "wide_over") else None
        m["type"] = {**look, "icon": design._camel("-" + icon) if icon else "", "align": random.choice(("left", "center")), "font": m["art"]["font"], "second": m["art"]["second"], "accent": near(m["art"]["accent"]), "words": shown,
                     "cards": [{"src": still(g), "name": title[g]} for g in m["games"]] if m["mode"] == "cards" else []}
        print(f"[long] {m['t']:.0f}s {m['mode']} {look} {' '.join(w['text'].upper() if w['strong'] else w['text'].lower() for w in shown)}  <- {(m.get('how') or {}).get('src', '')} {(m.get('how') or {}).get('name', '')}", flush=True)
    return moments


# ---------------------------------------------------------------- picture
def _speaker(zoom: float, fx: float, side: bool, push: float, n: int, at: float = 0.68) -> str:
    """The speaker framed: closer or wider, and to the side (`at` of the width) when a graphic stands on the other."""
    z = f"({zoom}+{push}*n/{max(1, n)})"
    x = "0" if side else f"max(0,min(iw-{W},{fx:.3f}*iw-{W // 2}))"
    if side:  # the face goes to about 68 percent of the width
        x = f"max(0,min(iw-{W},{fx:.3f}*iw-{int(W * at)}))"
    return (f"scale=w='trunc({W}*{z}/2)*2':h='trunc({H}*{z}/2)*2':eval=frame:flags=bicubic,crop={W}:{H}:x='{x}':y='(ih-{H})*0.3',eq=contrast=1.04:saturation=1.07")


def base_picture(video: str, keep: List[List[int]], footage: List[Dict], moments: List[Dict], face: List[tuple], total: int, work: str, pool: Dict[str, List[Dict]], clips: Dict[str, List[str]]) -> str:
    """The video without graphics: pauses out, framing changes at the cuts, footage in. Piece by piece, so little memory is needed."""
    folder = os.path.join(work, "pieces")
    os.makedirs(folder, exist_ok=True)
    marks = {0, total}
    at, joins = 0, []
    for a, b in keep:
        joins.append((at, a))
        marks.add(at)
        at += b - a
    for x in footage + moments:
        marks |= {round(x["t"] * FPS), min(total, round((x["t"] + x["d"]) * FPS))}
    cuts = sorted(m for m in marks if 0 <= m <= total)
    lines, wide = [], True
    since = 0
    for n, (a, b) in enumerate(zip(cuts, cuts[1:])):
        if b <= a:
            continue
        out = os.path.join(folder, f"{a:06d}_{b:06d}.mp4")
        lines.append(f"file '{out.replace(chr(92), '/')}'")
        src = next(s + a - o for o, s in reversed(joins) if o <= a)
        f = next((x for x in footage if round(x["t"] * FPS) <= a < round((x["t"] + x["d"]) * FPS)), None)
        m = next((x for x in moments if round(x["t"] * FPS) <= a < round((x["t"] + x["d"]) * FPS)), None)
        if a - since >= 2.2 * FPS or f:
            wide, since = not wide, a
        if os.path.isfile(out) and os.path.getsize(out) > 2000:
            continue
        if f:
            late = a / FPS - f["t"]
            crop = (f"crop={f['crop']}," if f.get("crop") else "") + ("eq=gamma=1.3," if f.get("light", 99) < 60 else "")
            inp = ["-ss", f"{f['a'] + late:.3f}", "-i", f["file"]]
            vf = (f"fps={FPS},{crop}scale={W}:{H}:force_original_aspect_ratio=increase,crop={W}:{H},scale=w='trunc({W}*(1+0.05*n/{b - a})/2)*2':h='trunc({H}*(1+0.05*n/{b - a})/2)*2':eval=frame,"
                  f"crop={W}:{H}")
        elif m and m["mode"] == "clip":  # the whole clip small enough to be seen, on its own blurred self
            clip = clips[m["clip"]][0]
            long_ = _length(clip)
            inp = ["-stream_loop", "-1", "-ss", f"{min(max(0.0, long_ - m['d']) * 0.3, 3.0) + a / FPS - m['t']:.3f}", "-i", clip]
            vf = (f"fps={FPS},split[x][y];[x]scale={W}:{H}:force_original_aspect_ratio=increase,crop={W}:{H},gblur=sigma=30,eq=brightness=-0.15[x];"
                  f"[y]scale=1300:700:force_original_aspect_ratio=decrease:flags=lanczos[y];[x][y]overlay=(W-w)/2:60")
        elif m and m["mode"] == "wide_full":  # its game, dark, behind the big words
            have = pool[m["games"][0]]
            s = next((x for x in have[::-1] if x["b"] - x["a"] >= m["d"]), max(have, key=lambda x: x["b"] - x["a"]))
            crop = f"crop={s['crop']}," if s.get("crop") else ""
            inp = ["-ss", f"{s['a'] + a / FPS - m['t']:.3f}", "-i", s["file"]]
            vf = f"fps={FPS},{crop}scale={W}:{H}:force_original_aspect_ratio=increase,crop={W}:{H},gblur=sigma=5,colorlevels=romax=0.5:gomax=0.5:bomax=0.54"
        else:
            now = [x for x in face if x[0] <= src / FPS <= x[1]] or face
            fx = (now[0][2] + now[0][4]) / 2 / W if now else 0.52
            inp = ["-ss", f"{src / FPS:.4f}", "-i", video]
            side = bool(m and (m["mode"] in ("side", "fact") or m.get("place") in ("side", "window")))
            left = bool(m and m.get("spot") in ("right", "right_turned"))  # the card is on the right
            vf = _speaker(1.4 if left else 1.32 if side else 1.45 if m and m.get("zoom") else 1.0 if wide else 1.16, fx, side, 0.0 if side else 0.02, b - a, 0.31 if left else 0.715 if m and m.get("spot") == "window" else 0.68)
            if m and (m["mode"] in ("wide_over", "cards", "people") or m.get("place") == "full"):
                vf += f",scale={W // 4}:{H // 4},gblur=sigma=5,eq=brightness=-0.1:contrast=0.8:saturation=0.9,scale={W}:{H}"
        _run(["ffmpeg", "-y", "-v", "error"] + inp + ["-an", "-vf", vf + ",setsar=1,format=yuv420p,tpad=stop_mode=clone:stop_duration=3", "-r", str(FPS), "-frames:v", str(b - a)] + ENC + [out])
    with open(os.path.join(work, "pieces.txt"), "w", encoding="utf-8") as f:
        f.write("\n".join(lines))
    base = os.path.join(work, "base.mp4")
    _run(["ffmpeg", "-y", "-v", "error", "-f", "concat", "-safe", "0", "-i", os.path.join(work, "pieces.txt"), "-c", "copy", base])
    return base


def game_sound(footage: List[Dict], folder: str, total: int, hook_end: float):
    """The trailers' own sound, exactly under their picture: at most 3 s, soft, faded, some seconds apart; the first look at a game is louder."""
    import numpy as np

    track, last, seen = np.zeros(total * 48000 // FPS, np.float32), -99.0, set()
    for f in sorted(footage, key=lambda x: x["t"]):
        path = os.path.join(folder, os.path.splitext(os.path.basename(f["file"]))[0] + ".m4a")
        first = f["key"] not in seen
        if f["d"] < 1.0 or f["t"] - last < (6.0 if first else 14.0) or not os.path.isfile(path):
            continue
        d = min(3.0, f["d"] + 0.4)
        raw = subprocess.run(["ffmpeg", "-v", "error", "-ss", f"{f['a']:.3f}", "-t", f"{d:.3f}", "-i", path, "-ac", "1", "-ar", "48000", "-f", "s16le", "-"], capture_output=True).stdout
        x = np.frombuffer(raw, np.int16).astype(np.float32) / 32768
        if len(x) < 24000 or (loud := float(np.sqrt((x ** 2).mean()))) < 0.004:
            continue
        x = x * min(6.0, (0.05 if first and f["t"] > hook_end else 0.035) / loud)  # about 12 to 15 dB under the voice
        n = len(x)
        x[:4800] *= np.linspace(0, 1, 4800)
        x[-min(n, 28800):] *= np.linspace(1, 0, min(n, 28800)) ** 1.5
        at = round(f["t"] * 48000)
        n = min(n, len(track) - at)
        track[at:at + n] += x[:n]
        last = f["t"] + d
        seen.add(f["key"])
    print(f"[long] own sound of {len(seen)} games", flush=True)
    return track if seen else None


def sound(video: str, keep: List[List[int]], footage: List[Dict], moments: List[Dict], total: int, work: str, games=None) -> str:
    """The voice without the long pauses (10 ms fades at the joins) and few soft sounds: whoosh for full scenes, pop for small ones, at least 5 s apart."""
    import wave

    import numpy as np

    raw = subprocess.run(["ffmpeg", "-v", "error", "-i", video, "-vn", "-af", GAPS, "-ac", "1", "-ar", "48000", "-f", "s16le", "-"], capture_output=True).stdout
    pcm = np.frombuffer(raw, np.int16).astype(np.float32) / 32768
    step, fade = 48000 // FPS, np.linspace(0, 1, 480, dtype=np.float32)
    parts = []
    for a, b in keep:
        x = pcm[a * step:b * step].copy()
        x = np.pad(x, (0, (b - a) * step - len(x)))
        x[:480] *= fade
        x[-480:] *= fade[::-1]
        parts.append(x)
    voice = np.concatenate(parts)
    whoosh, pops, last = [], [], -9.0
    for m in sorted(moments, key=lambda x: x["t"]):
        if m["t"] - last >= 5.0:
            (whoosh if m["mode"] in ("wide_full", "wide_over", "cards", "people", "clip") or m.get("place") == "full" else pops).append(round(m["t"] + (0.12 if m["mode"].startswith("wide") else 0), 2))
            last = m["t"]
    fx = os.path.join(work, "sfx.wav")
    track, _ = ed.build_sfx_track(total / FPS, whoosh, [], pops, outro=False)
    track = track * 0.5
    if games is not None:
        n = min(len(track), len(games))
        track[:n] += games[:n]
    ed.write_wav(fx, track)
    path = os.path.join(work, "voice.wav")
    with wave.open(path, "wb") as f:
        f.setnchannels(1)
        f.setsampwidth(2)
        f.setframerate(48000)
        f.writeframes((np.clip(voice, -1, 1) * 32767).astype(np.int16).tobytes())
    out = os.path.join(work, "sound.m4a" if games is None else "sound_games.m4a")
    _run(["ffmpeg", "-y", "-v", "error", "-i", path, "-i", fx, "-filter_complex", "[0:a]aformat=channel_layouts=stereo[a];[1:a]aresample=48000,aformat=channel_layouts=stereo[b];"
          "[a][b]amix=inputs=2:duration=first:normalize=0,alimiter=limit=0.89:level=false,loudnorm=I=-14:TP=-1.2:LRA=11,aresample=48000[o]", "-map", "[o]", "-c:a", "aac", "-b:a", "256k", out])
    return out


def edit(folder: str, upto: Optional[float] = None) -> str:
    """folder/work: joined.mp4, words.json, refs.json, names.json; folder/broll. Returns the finished video."""
    src = os.path.join(folder, "work")
    work = os.path.join(folder, f"edit_{int(upto)}" if upto else "edit_full")
    os.makedirs(work, exist_ok=True)
    video = os.path.join(src, "joined.mp4")
    with open(os.path.join(src, "names.json"), encoding="utf-8") as f:
        info = json.load(f)
    length = min(_length(video), upto or 1e9)
    voice_file = os.path.join(src, "clean.wav")  # the voice cleaned elsewhere; it must be as long as the video
    if os.path.isfile(voice_file):
        off = _length(voice_file) - _length(os.path.join(src, "for_auphonic.wav"))
        if abs(off) > 0.1:
            raise SystemExit(f"[long] clean.wav is {off:+.2f} s longer/shorter than the original: something was cut out of it. Switch off every cutting option and export again.")
        print("[long] using the cleaned voice", flush=True)
    else:
        voice_file = video

    ve.NAMES |= {x.lower() for n in info["names"].values() for x in re.findall(r"[A-Za-z]{3,}", n) if x[0].isupper()} - {"the", "game", "games", "big", "walk", "call", "first", "light"}
    with open(os.path.join(src, "words.json"), encoding="utf-8") as f:
        raw = [w for w in json.load(f) if w["end"] <= length]

    def ranges() -> List[List[int]]:  # the video starts with the first word and ends soon after the last
        a, b = int((raw[0]["start"] - 0.15) * FPS), int(min(length, raw[-1]["end"] + 0.8) * FPS)
        return [[max(a, x), min(b, y)] for x, y in keep_ranges(voice_file, length) if min(b, y) - max(a, x) > 3]

    keep = _load(work, "keep.json", ranges)
    total = sum(b - a for a, b in keep)
    print(f"[long] {length:.0f} s, {length - total / FPS:.1f} s of silence out", flush=True)
    words = _load(work, "shown.json", lambda: [dict(w, start=to_out(w["start"], keep), end=to_out(w["end"], keep)) for w in ve.tidy(raw)])
    hook_end = to_out(info["hook_end"], keep)
    with open(os.path.join(src, "refs.json"), encoding="utf-8") as f:
        refs = json.load(f)
    pool = _load(src, "shots.json", lambda: shots(os.path.join(folder, "broll"), info["names"], src))
    clips: Dict[str, List[str]] = {}
    for f in sorted(x for x in glob.glob(os.path.join(folder, "memes", "*")) if x.lower().endswith((".mp4", ".gif", ".webm", ".mov", ".webp"))):
        clips.setdefault(os.path.basename(f).rsplit("_", 1)[0], []).append(f.replace("\\", "/"))
    pool = _load(src, "ranked.json", lambda: ranked(pool, info["names"], src))
    found = _load(work, "mentions.json", lambda: mentions(words, info["names"], info["also"]))
    print("[long] named: " + ", ".join(f"{m['key']}@{words[m['i']]['start']:.0f}" for m in found), flush=True)
    end = total / FPS
    progress(24, "planning the edit")
    footage = _load(work, "footage.json", lambda: place_footage(found, pool, words, end, hook_end))
    print(f"[long] {len(footage)} pieces of footage, {sum(f['d'] for f in footage):.0f} s", flush=True)
    cards = fact_cards(info.get("facts", {}), found, footage, words, keep, end, hook_end)
    cards = _load(work, "kit.json", lambda: kit_cards(cards, footage, words, end, hook_end, info["names"], work))
    moments = _load(work, "plan.json", lambda: plan(words, sorted(footage + cards, key=lambda f: f["t"]), refs, info["names"], end, hook_end, pool, info.get("cancelled", []), clips))
    for x in info.get("fixed", []):
        t = to_out(x["near"], keep)
        i = next((i for i, w in enumerate(words) if abs(w["start"] - t) < 8 and ve._bare(w["text"]) == ve._bare(x["words"].split()[0]) and i + 1 < len(words)
                  and ve._bare(words[i + 1]["text"]) == ve._bare(x["words"].split()[1])), None)
        if x["near"] > length or i is None or any(m.get("fixed") == x["words"] for m in moments):
            continue
        a, b = words[i]["start"] - 0.1, words[min(len(words) - 1, i + len(x["words"].split()) - 1)]["end"] + 0.9
        a, b = round(a * FPS) / FPS, round(b * FPS) / FPS
        footage[:] = [f for f in footage if f["t"] + f["d"] <= a or f["t"] >= b]
        moments = sorted([m for m in moments if m["t"] + m["d"] <= a or m["t"] >= b] + [{"a": i, "b": min(len(words) - 1, i + len(x["words"].split()) - 1), "t": a, "d": round(b - a, 4), "mode": "words", "idea": "",
                         "how": {}, "games": [], "fixed": x["words"], "zoom": True, "wish": {"strong": x["strong"], "layout": "inline", "paint": "box", "move": "slam"},
                         "art": {"accent": "#ffd60a", "font": "Archivo Black", "second": "Kanit", "screen": x["words"]}}], key=lambda m: m["t"])
    if not os.path.isfile(os.path.join(work, "moments.json")):
        moments = sorted(moments + cards, key=lambda m: m["t"])
        moments = sorted(moments + numbers(words, moments, end), key=lambda m: m["t"])
    moments = _load(work, "moments.json", lambda: dress(moments, words, work, info["names"], pool))

    files = [os.path.join(work, f"g_{n:03d}.mov") for n in range(len(moments))]
    todo = [{"id": "Kit" if m["mode"] == "kit" else "Long", "file": f, "props": _props(m)} for n, (f, m) in enumerate(zip(files, moments)) if not os.path.isfile(f + ".ok")]
    if todo:
        log = _draw(todo, os.path.join(work, "assets"), work, False, (28, 70))
        for f in re.findall(r"DONE (.+\.mov)", log):
            open(f.strip() + ".ok", "w").close()
        for line in re.findall(r"BROKEN .*", log):
            print(f"[long] {line}", flush=True)
    caps = _load(work, "caps.json", lambda: captions(spelled(words, info["names"]), moments, end, info["names"]))
    from . import kit
    from ..config import captions_on

    if not captions_on():
        caps = []
        print("[long] no captions: the video has its own", flush=True)

    look = _load(work, "caplook.json", lambda: {q: v for q, v in kit.house(False).items() if q in ("six", "accent")})
    style: Dict = {}  # the captions the user likes; designs of their own (caption_design) were not
    if style:
        for c in caps:
            k = max(range(len(c["words"])), key=lambda i: (bool(c["words"][i].get("strong")), len(c["words"][i]["text"])))
            for i, w in enumerate(c["words"]):
                w["key"] = i == k
        ve._gen([], [{"tree": design.caption(c, style, 700)} for c in caps[:40]])
    print(f"[long] {len(caps)} captions, look {style.get('build') or 'invented by Gemma' if style else look}", flush=True)
    progress(70, "captions")
    strips = []
    for n, a in enumerate(range(0, int(end) + 1, 30)):
        part = [dict(c, t0=c["t0"] - a, t1=c["t1"] - a, n=k, words=[dict(w, t=w["t"] - a) for w in c["words"]]) for k, c in enumerate(caps) if a <= c["t0"] < a + 30]
        for c in part if style else ():
            c["tree"] = design.caption(c, style, 700)
        if part:
            strips.append((a, os.path.join(work, f"cap_{n:03d}.mov"), {"caps": part, "look": look, "d": round(max(c["t1"] for c in part) + 0.1, 2)}))
    todo = [{"id": "Caps", "file": f, "props": q} for _, f, q in strips if not os.path.isfile(f + ".ok")]
    if todo:
        log = _draw(todo, os.path.join(work, "assets"), work, False, (70, 84))
        for f in re.findall(r"DONE (.+\.mov)", log):
            open(f.strip() + ".ok", "w").close()
        for line in re.findall(r"BROKEN .*", log):
            print(f"[long] {line}", flush=True)
    pairs = [(m, f) for m, f in zip(moments, files) if os.path.isfile(f + ".ok")]
    pins = _load(work, "signs.json", lambda: signs(words, moments, end, footage))
    pin_files = [os.path.join(work, f"sign_{n:03d}.mov") for n in range(len(pins))]
    todo = [{"id": "Pin", "file": f, "props": p["props"]} for p, f in zip(pins, pin_files) if not os.path.isfile(f + ".ok")]
    if todo:
        for line in re.findall(r"BROKEN .*", _draw(todo, os.path.join(work, "assets"), work, False, (84, 84))):
            print(f"[long] {line}", flush=True)
    pins = [(p, f) for p, f in zip(pins, pin_files) if os.path.isfile(f + ".ok")]
    heard = [m for m, _ in pairs] + [p for p, _ in pins]
    from .faces import face_track

    progress(84, "putting the video together")
    face = _load(work, "face.json", lambda: [list(x) for x in face_track(video, 0, length, (W, H))])
    base = base_picture(video, keep, footage, [m for m, _ in pairs], face, total, work, pool, clips)
    music = game_sound(footage, os.path.join(folder, "broll_audio"), total, hook_end)
    voices = {"final.mp4": sound(voice_file, keep, footage, heard, total, work)}
    if music is not None:  # two videos: with the games' own sound, and without it in case a claim comes
        voices["final_games.mp4"] = sound(voice_file, keep, footage, heard, total, work, music)

    # graphics on top, a minute at a time
    pairs += pins
    pairs += [({"t": a, "d": q["d"], "mode": "caps"}, f) for a, f, q in strips if os.path.isfile(f + ".ok")]
    spans = [(m["t"], m["d"]) for m, _ in pairs if m["mode"] != "caps"]
    names_, a = [], 0
    while a < total:
        b = min(total, a + 60 * FPS)
        while b < total and any(round(t * FPS) < b < round((t + d) * FPS) for t, d in spans):
            b += 1
        inp, g, last = ["-ss", f"{a / FPS:.4f}", "-i", base], "", "0:v"
        for m, f in pairs:
            s = round(m["t"] * FPS)
            late = 0.0
            if m["mode"] == "caps" and s < a < s + m["d"] * FPS:  # a strip of captions that began in the part before
                late, s = (a - s) / FPS, a
            if a <= s < b:
                k = sum(1 for x in inp if x == "-i")
                inp += (["-ss", f"{late:.4f}"] if late else []) + ["-i", f]
                g += f"[{k}:v]setpts=PTS-STARTPTS+{(s - a) / FPS:.4f}/TB[g{k}];[{last}][g{k}]overlay={"0:760" if m["mode"] == "caps" else ":".join(map(str, m.get("at", (0, 0))))}:format=auto:eof_action=pass[v{k}];"
                last = f"v{k}"
        out = os.path.join(work, f"part_{len(names_):02d}.mp4")
        _run(["ffmpeg", "-y", "-v", "error"] + inp + (["-filter_complex", g + f"[{last}]format=yuv420p[o]", "-map", "[o]"] if g else ["-map", "0:v"]) + ["-an", "-r", str(FPS), "-frames:v", str(b - a)] + ENC + [out])
        names_.append(out)
        a = b
    progress(97, "sound")
    with open(os.path.join(work, "parts.txt"), "w", encoding="utf-8") as f:
        f.write("\n".join(f"file '{n.replace(chr(92), '/')}'" for n in names_))
    for name, voice in voices.items():
        final = os.path.join(work, name)
        _run(["ffmpeg", "-y", "-v", "error", "-f", "concat", "-safe", "0", "-i", os.path.join(work, "parts.txt"), "-i", voice, "-map", "0:v", "-map", "1:a", "-c", "copy", "-shortest",
              "-movflags", "+faststart", final])
    print(f"[long] ready: {final} ({_length(final):.1f} s, expected {end:.1f} s)", flush=True)
    return final
