"""Everything long_edit.py needs, made from the user's own video(s) by the PC alone:

work/joined.mp4      the clips joined in the order of their names, 1920x1080
work/words.json      the spoken words (Hindi numbers as digits)
work/names.json      the games / films / products that are named, data cards from the pasted facts, the length of the hook
work/refs.json       editing techniques: a new mix for every video, the user's own reference first
work/clean.wav       optional: a voice cleaned elsewhere (Auphonic), when a sound file lies beside the clips
broll, broll_audio   official trailers of the named things, with their own sound

Each stage is skipped when its file is there, so a stopped run goes on where it was."""
import difflib
import json
import os
import random
import re
import subprocess
import time
from typing import Dict, List, Optional, Tuple

from . import editor as ed
from . import video_edit as ve
from .long_edit import ENC, GAPS, H, W, _length, _load, _run, progress

VIDEO = (".mp4", ".mov", ".mkv", ".webm", ".m4v")
AUDIO = (".wav", ".mp3", ".m4a", ".flac", ".aac", ".ogg")
STYLES = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "..", "assets", "long_styles.json")
MAX_NAMES = 16
MAX_MINUTES = 40

NAMED = """Part of what is said in a Hindi/Hinglish YouTube video (speech recognition, names are often spelled wrongly):
{text}

List every video game, film, series, console, app, company product, event or famous person that is named and that viewers would like to SEE.
"name": its correct official English name. "heard": exactly how it is written above. "about": game, film, product, event, person or place (one word).
"cancelled": true only if the speaker says that this project was cancelled. Nothing general (PC, trailer, video, gamers), nothing that is not named.
Return JSON: {{"named": [{{"name": "", "heard": "", "about": "", "cancelled": false}}]}}"""

SAME = """Names found in one video, each with how speech recognition wrote it:
{names}

The same thing may stand there several times under different spellings. Join them: one entry for each different thing, most important first, at most {most}.
"name": the full official English name (a sequel keeps its number). "from": the numbers of all lines that mean it. Leave out what is not a real, known thing.
Return JSON: {{"things": [{{"name": "", "from": [1, 4]}}]}}"""

SEARCH = {"product": ("official video", "hands on"), "person": ("official video", "interview"), "place": ("4k travel", "drone"), "event": ("official highlights", "official")}  # everything else: trailers
PICK = """Search results on YouTube for footage of "{name}":
{rows}

Choose the videos that really show {name} itself in good pictures. A game, film or series: official trailers and gameplay trailers (channel of the maker, publisher, console or IGN / GameSpot).
A product or app: the maker's own film, or a clean hands-on. A person: official footage of them. A place: a travel or drone film. An event: official highlights.
Never: reactions, leaks, fan-made, concept, somebody only talking about it, a different thing or an older part / model of it, compilations.
Return JSON: {{"use": [numbers of the best 2, best first]}} - an empty list if none fits."""

FACTS = """Data that the maker of a video pasted. It becomes small cards on the screen, one per thing.
The things: {names}
The data:
{text}

For every thing that has data make one card. Use only numbers and words that stand in the data, nothing of your own knowledge.
- "key": which thing (copy one of the keys)
- "name": its short name; "on": platforms if given, short (PS5, Xbox, PC, Switch 2), else []
- "big": the one most impressive figure, short, as written (8M+, #1, 61.4M, Day 1); "label": what it is, 2-4 words
- "rows": 2-3 comparable figures of the same kind for a small bar chart, each ["short label", number, "how it is shown"], else []
- "date": release date if given (27 Feb 2026), else ""; "note": "Estimated" if the data says it is an estimate, else ""
Return JSON: {{"cards": [{{"key": "", "name": "", "on": [], "big": "", "label": "", "rows": [], "date": "", "note": ""}}]}}"""

STUDY = """12 frames in reading order from ONE professionally edited video. Study how it is EDITED, not what it is about.
List the 4 to 6 different editing techniques you really see. For each: "name" (2-4 words); "look" (concrete: layout, position, size, colours, type of font, background, what is
combined with the speaker); "use" (for what kind of spoken sentence it fits: a number, a list, a strong claim, a named game, a contrast, an emotion ...).
Return JSON: {"techniques": [{"name": "", "look": "", "use": ""}]}"""
CAMERA = r"Talking Head|Gesture|Reaction|B-?Roll|Grading|Multi-Angle|Action Cut|Dynamic Zoom|Full Screen Cutaway|Code Block"  # what a camera does is no graphic

ONES = dict(zip("ek do teen chaar paanch chhah saat aath nau das gyarah barah terah chaudah pandrah solah satrah atharah unnis bees ikkis bais teis chaubis pachchis chhabbis sattais atthais untis tees ikattis".split(), range(1, 32)))
ONES.update(char=4, panch=5, chhe=6, chah=6, chhe_=6, aat=8, no=9, baarah=12, pandreh=15, solaah=16, satra=17, athara=18, atharaa=18, unees=19, bis=20, ikis=21, baais=22, chaubees=24, pachis=25, pacchis=25,
            chabbis=26, chhabis=26, chabis=26, sataais=27, satais=27, sattaais=27, atthaais=28, athais=28, unatis=29, tis=30, iktis=31)
MONTHS = {"january": "January", "janvari": "January", "february": "February", "farvari": "February", "pharvari": "February", "march": "March", "april": "April", "may": "May", "june": "June", "july": "July",
          "august": "August", "agast": "August", "september": "September", "sitambar": "September", "october": "October", "aktubar": "October", "november": "November", "navambar": "November", "december": "December", "disambar": "December"}


def natural(name: str) -> List:
    return [int(x) if x.isdigit() else x.lower() for x in re.split(r"(\d+)", os.path.basename(name))]


def _shape(path: str) -> Tuple[int, int]:
    """Width and height as they are seen (phones store a turned picture)."""
    info = json.loads(_run(["ffprobe", "-v", "error", "-select_streams", "v:0", "-show_entries", "stream=width,height:stream_tags=rotate:stream_side_data=rotation", "-of", "json", path]) or "{}")
    s = (info.get("streams") or [{}])[0]
    turn = next((x.get("rotation") for x in s.get("side_data_list") or [] if "rotation" in x), (s.get("tags") or {}).get("rotate", 0))
    w, h = int(s.get("width") or 0), int(s.get("height") or 0)
    return (h, w) if abs(int(float(turn or 0))) % 180 == 90 else (w, h)


def join(source: str, work: str) -> Dict:
    """→ {"clips": n, "first": length of the first clip}; writes joined.mp4."""
    clips = sorted((os.path.join(source, f) for f in os.listdir(source) if f.lower().endswith(VIDEO)), key=natural) if os.path.isdir(source) else [source]
    if not clips:
        raise SystemExit("FAILED: no video in that folder")
    long = sum(_length(c) for c in clips)
    if long > MAX_MINUTES * 60:
        raise SystemExit(f"FAILED: {long / 60:.0f} minutes of video; the long edit takes up to {MAX_MINUTES}")
    tall = {c for c in clips for w, h in [_shape(c)] if h > w}
    if len(tall) == len(clips):
        raise SystemExit(f"FAILED: {os.path.basename(clips[0])} is upright (9:16). The long edit needs a wide video; use the short video edit for it.")
    parts = []
    for n, c in enumerate(clips):
        print(f"[long] joining {n + 1}/{len(clips)}: {os.path.basename(c)}", flush=True)
        out = os.path.join(work, f"clip_{n:02d}.mp4")
        if not (os.path.isfile(out + ".ok") and os.path.isfile(out)):
            sound = "a:0" in _run(["ffprobe", "-v", "error", "-select_streams", "a", "-show_entries", "stream=codec_type", "-of", "csv=p=0", c]).replace("audio", "a:0")
            if not sound:
                raise SystemExit(f"FAILED: {os.path.basename(c)} has no sound")
            look = f"scale={W}:{H}:force_original_aspect_ratio=increase:flags=lanczos,crop={W}:{H}:(iw-{W})/2:(ih-{H})*0.35,setsar=1,fps=30,format=yuv420p"
            if c in tall:  # an upright clip among wide ones: whole, over a soft copy of itself
                look = (f"fps=30,split[a][b];[a]scale=480:270:force_original_aspect_ratio=increase,crop=480:270,gblur=sigma=14,eq=brightness=-0.12,scale={W}:{H}[back];"
                        f"[b]scale=-2:{H}:flags=lanczos[front];[back][front]overlay=(W-w)/2:0,setsar=1,format=yuv420p")
            _run(["ffmpeg", "-y", "-v", "error", "-i", c, "-map", "0:v:0", "-map", "0:a:0", "-vf", look,
                  "-af", "highpass=f=70,loudnorm=I=-16:TP=-1.5:LRA=9,aresample=48000,aformat=channel_layouts=stereo"] + ENC + ["-c:a", "aac", "-b:a", "256k", out])
            open(out + ".ok", "w").close()
        parts.append(out)
    with open(os.path.join(work, "clips.txt"), "w", encoding="utf-8") as f:
        f.write("\n".join(f"file '{p.replace(chr(92), '/')}'" for p in parts))
    _run(["ffmpeg", "-y", "-v", "error", "-f", "concat", "-safe", "0", "-i", os.path.join(work, "clips.txt"), "-c", "copy", os.path.join(work, "joined.tmp.mp4")])
    os.replace(os.path.join(work, "joined.tmp.mp4"), os.path.join(work, "joined.mp4"))
    return {"clips": len(clips), "first": _length(parts[0])}


def clean_voice(source: str, work: str) -> None:
    """A sound file beside the clips is the voice cleaned elsewhere: laid exactly under the video, or left out when parts were cut from it."""
    import numpy as np

    found = [os.path.join(source, f) for f in os.listdir(source) if f.lower().endswith(AUDIO)] if os.path.isdir(source) else []
    out = os.path.join(work, "clean.wav")
    if not found or os.path.isfile(out):
        return
    new, video, own = max(found, key=os.path.getmtime), os.path.join(work, "joined.mp4"), os.path.join(work, "for_auphonic.wav")
    _run(["ffmpeg", "-y", "-v", "error", "-i", video, "-vn", "-af", GAPS, "-ac", "1", own])

    def pcm(path: str):
        return np.frombuffer(subprocess.run(["ffmpeg", "-v", "error", "-i", path, "-ac", "1", "-ar", "8000", "-f", "s16le", "-"], capture_output=True).stdout, np.int16).astype(np.float64)

    a, b, late = pcm(own), pcm(new), []
    for s in np.linspace(8, max(9, len(a) / 8000 - 20), 7):  # the same place in both, seven times
        s = int(s)
        x, start = a[s * 8000:(s + 8) * 8000], max(0, (s - 15) * 8000)
        y = b[start:(s + 25) * 8000]
        if len(x) < 32000 or len(y) <= len(x):
            continue
        n = len(x) + len(y)
        r = np.fft.irfft(np.fft.rfft(y, n) * np.conj(np.fft.rfft(x, n)), n)[:len(y) - len(x)]
        k = int(r.argmax())
        if r[k] / (np.linalg.norm(x) * np.linalg.norm(y[k:k + len(x)]) + 1e-9) > 0.35:
            late.append((start + k) / 8000 - s)
    if len(late) < 3 or max(late) - min(late) > 0.06:
        print(f"[long] {os.path.basename(new)} does not run with the video (something was cut out of it): the video's own sound is used", flush=True)
        return
    off, length = float(np.median(late)), _length(own)
    shift = f"atrim=start={off:.4f},asetpts=PTS-STARTPTS" if off >= 0 else f"adelay={round(-off * 1000)}:all=1"
    _run(["ffmpeg", "-y", "-v", "error", "-i", new, "-vn", "-af", f"aresample=48000,{shift},apad", "-t", f"{length:.4f}", "-ac", "1", out + ".tmp.wav"])
    os.replace(out + ".tmp.wav", out)
    print(f"[long] cleaned voice fits ({off:+.2f} s moved)", flush=True)


def digits(words: List[Dict]) -> List[Dict]:
    """'do hazaar chhabbis' → 2026, 'unnis march' → 19 March: only years and dates, so no ordinary word becomes a number."""
    low = [ve._bare(w["word"]) for w in words]
    out, i = [], 0
    while i < len(words):
        n, text = 1, None
        if low[i] == "do" and i + 1 < len(low) and low[i + 1] in ("hazaar", "hazar", "hajaar", "hajar"):
            v = ONES.get(low[i + 2]) if i + 2 < len(low) else None
            if v and v <= 39:
                n, text = 3, [str(2000 + v)]
        elif i + 1 < len(low) and low[i + 1] in MONTHS and (low[i] in ONES or re.fullmatch(r"[12]?\d|3[01]", low[i])) and low[i] not in ("ek", "do", "no") and not (low[i + 1] in ("may", "march") and i + 1 == len(low) - 1):
            n, text = 2, [str(ONES.get(low[i], low[i])), MONTHS[low[i + 1]]]
        if text:
            t0, t1 = float(words[i]["start"]), float(words[i + n - 1]["end"])
            step = (t1 - t0) / len(text)
            out += [dict(word=x, start=round(t0 + k * step, 3), end=round(t0 + (k + 1) * step, 3)) for k, x in enumerate(text)]
        else:
            out.append(words[i])
        i += n
    return out


def key_of(name: str, taken) -> str:
    key = re.sub(r"[^a-z0-9]", "", name.lower())[:14] or "x"
    while key in taken:
        key += "x"
    return key


def own_names(text: str) -> List[Tuple[str, str]]:
    """The user's list, one per line: 'Name' or 'Name=YouTube link'."""
    out = []
    for line in (text or "").splitlines():
        name, _, link = line.strip().partition("=")
        name, link = " ".join(name.split())[:60], link.strip()
        if name and not name.startswith("http"):
            out.append((name, link if link.startswith("https://") else ""))
    return out[:30]


def find_names(words: List[Dict], given: List[Tuple[str, str]]) -> Dict:
    """→ {"names": {key: name}, "also": {key: how it is written in the words}, "links", "cancelled"}"""
    raw: List[Dict] = [{"name": n, "heard": n, "cancelled": False} for n, _ in given]
    for a in range(0, len(words), 220):
        text = " ".join(str(w["word"]).strip() for w in words[a:a + 240])
        for x in ve._ask(NAMED.format(text=text)).get("named") or []:
            if isinstance(x, dict) and x.get("name") and ve._bare(x.get("heard") or "") and ve._bare(x["heard"]) in ve._bare(text):
                raw.append({"name": " ".join(str(x["name"]).split())[:60], "heard": str(x["heard"]), "cancelled": x.get("cancelled") is True, "about": str(x.get("about") or "").lower()})
    if not raw:
        return {"names": {}, "also": {}, "links": {}, "cancelled": []}
    lines = "\n".join(f"{i + 1}. {x['name']} (heard: {x['heard']})" for i, x in enumerate(raw))
    things = ve._ask(SAME.format(names=lines, most=MAX_NAMES)).get("things") or [{"name": x["name"], "from": [i + 1]} for i, x in enumerate(raw)]
    names, also, links, cancelled, kinds = {}, {}, {}, [], {}
    for t in things[:MAX_NAMES + len(given)]:
        if not isinstance(t, dict) or not str(t.get("name") or "").strip():
            continue
        rows = [raw[int(i) - 1] for i in t.get("from") or [] if str(i).isdigit() and 0 < int(i) <= len(raw)]
        if not rows:
            continue
        mine = next((g for g in given if any(r["name"] == g[0] for r in rows)), None)
        name = mine[0] if mine else " ".join(str(t["name"]).split())[:60]
        if name in names.values():
            continue
        k = key_of(name, names)
        names[k] = name
        kinds[k] = next((r["about"] for r in rows if r.get("about")), "")
        if mine and mine[1]:
            links[k] = mine[1]
        # written forms that are safe to look for: never one short everyday word
        forms = {" ".join(re.sub(r"[^\w ]", "", f.lower()).split()) for f in [name, name.split(":")[0]] + [r["heard"] for r in rows]}
        forms = {f for f in forms if f and (len(f.split()) > 1 or len(f) >= 4 and f not in ve.SMALL and f not in ONES)}
        if forms:
            also[k] = r"\b(?:" + "|".join(sorted(map(re.escape, forms), key=len, reverse=True)) + r")\b"
        if any(r["cancelled"] for r in rows):
            cancelled.append(k)
    for g, link in given:  # what the user wrote is never lost
        if g not in names.values():
            k = key_of(g, names)
            names[k], also[k] = g, r"\b" + re.escape(re.sub(r"[^\w ]", "", g.lower())) + r"\b"
            if link:
                links[k] = link
    return {"names": names, "also": also, "links": links, "cancelled": cancelled, "kinds": kinds}


def show_names(words: List[Dict], names: Dict[str, str]) -> List[Dict]:
    """Doubtful words are hidden from the captions; one that belongs to a name, or was heard elsewhere without doubt, is not doubtful."""
    sure = {ve._bare(x) for n in names.values() for x in n.split()} | {ve._bare(w["word"]) for w in words if not w.get("hide")}
    return [{k: v for k, v in w.items() if k != "hide" or ve._bare(w["word"]) not in sure} for w in words]


def _figures(text: str) -> set:
    return {x.rstrip("0").rstrip(".") if "." in x else x for x in re.findall(r"\d+(?:\.\d+)?", text.replace(",", ""))}


def cards(text: str, names: Dict[str, str]) -> Dict[str, Dict]:
    """Data cards from the pasted facts. A figure that does not stand in the text is never shown."""
    text = (text or "").strip()[:12000]
    if not text or not names:
        return {}
    have, out = _figures(text), {}
    listed = "; ".join(f"{k} = {n}" for k, n in names.items())
    for c in ve._ask(FACTS.format(names=listed, text=text)).get("cards") or []:
        if not isinstance(c, dict) or c.get("key") not in names or c["key"] in out:
            continue
        big, label = str(c.get("big") or "").strip()[:9], " ".join(str(c.get("label") or "").split())[:28]
        if not big or not label or not _figures(big) <= have:
            print(f"[long] card of {names[c['key']]} left out: '{big}' is not in the data", flush=True)
            continue
        card = {"name": " ".join(str(c.get("name") or names[c["key"]]).split())[:26], "on": [str(p)[:9] for p in c.get("on") or [] if ve._bare(p) and ve._bare(p) in ve._bare(text)][:4], "label": label}
        m = re.fullmatch(r"(\d+(?:\.\d+)?)\s*(M\+?|K\+?|B\+?|%)", big)
        card.update({"to": float(m[1]) if "." in m[1] else int(m[1]), "unit": m[2]} if m else {"big": big})
        rows = []
        for r in c.get("rows") or []:
            try:
                name, value, shown = str(r[0])[:26], float(str(r[1]).replace(",", "")), str(r[2]).strip()[:8]
            except (TypeError, ValueError, IndexError):
                continue
            if value > 0 and shown and _figures(shown) <= have and _figures(shown):
                rows.append([name, value, shown])
        if 2 <= len(rows) <= 3:
            card["rows"] = rows
        date = str(c.get("date") or "").strip()[:14]
        if date and _figures(date) <= have:
            card["date"] = date
        if re.match(r"estimat", str(c.get("note") or ""), re.I):
            card["note"] = "Estimated"
        out[c["key"]] = card
    return out


def hook(words: List[Dict], first: float, clips: int, length: float) -> float:
    """Where the fast opening ends: the first clip when it is a short one of several, else a pause between 20 and 50 s."""
    if clips > 1 and 8 <= first <= 75:
        return round(first, 2)
    if length < 90:
        return round(min(length * 0.2, 12.0), 2)
    gaps = [(b["start"] - a["end"], a["end"]) for a, b in zip(words, words[1:]) if 20 <= a["end"] <= 50]
    return round(max(gaps)[1] if gaps else 35.0, 2)


def styles(reference: str, work: str) -> Dict:
    """Techniques for this video: another mix each time; the user's reference is studied first and carries most weight."""
    with open(STYLES, encoding="utf-8") as f:
        base = json.load(f)
    own = {}
    if reference:
        try:
            from .downloader import _import_ytdlp, _js_opts

            path = os.path.join(work, "reference.mp4")
            if not os.path.isfile(path):
                with _import_ytdlp().YoutubeDL(dict(_js_opts(), quiet=True, no_warnings=True, noplaylist=True, noprogress=True, outtmpl=path, format="best[height<=720]/bestvideo[height<=720]/best", merge_output_format="mp4")) as ydl:
                    ydl.download([reference])
            span = min(_length(path), 240)
            seen = ve._see(STUDY, ve._jpg(path, 0, f"fps={12 / span:.6f},scale=420:-2,tile=4x3"))
            found = [t for t in seen.get("techniques") or [] if isinstance(t, dict) and t.get("look") and not re.search(CAMERA, str(t.get("name")), re.I)]
            if found:
                own["reference"] = {"techniques": found}
                print("[long] from your reference: " + ", ".join(str(t["name"]) for t in found), flush=True)
        except Exception as e:  # noqa: BLE001 - the video is edited without it
            print(f"[long] reference not usable: {str(e)[:120]}", flush=True)
    if own:
        return own  # with a reference only its style
    keep = random.sample(sorted(base), min(len(base), 6))
    return dict(own, **{k: base[k] for k in keep})


def trailers(info: Dict, folder: str, words: List[Dict]) -> None:
    """Up to two official videos of each named thing, with their own sound."""
    from .downloader import FORMAT_SORT, _import_ytdlp, _js_opts

    yt = _import_ytdlp()
    broll, tone = os.path.join(folder, "broll"), os.path.join(folder, "broll_audio")
    os.makedirs(broll, exist_ok=True)
    os.makedirs(tone, exist_ok=True)
    quiet = dict(_js_opts(), quiet=True, no_warnings=True, noprogress=True, noplaylist=True)
    todo = list(info["names"].items())
    for n, (key, name) in enumerate(todo):
        mark = os.path.join(broll, key + ".done")
        if os.path.isfile(mark):
            continue
        print(f"[long] trailers {n + 1}/{len(todo)}: {name}", flush=True)
        try:
            if info["links"].get(key):
                picks = [{"url": info["links"][key], "d": 0}]
            else:
                rows, seen = [], set()
                for q in (f"{name} {x}" for x in SEARCH.get(info.get("kinds", {}).get(key, ""), ("official trailer", "official gameplay trailer"))):
                    with yt.YoutubeDL(dict(quiet, extract_flat=True, skip_download=True)) as ydl:
                        for e in (ydl.extract_info("ytsearch6:" + q, download=False) or {}).get("entries") or []:
                            if e and e.get("id") and e["id"] not in seen and 20 <= (e.get("duration") or 0) <= 1500 and e.get("live_status") not in ("is_live", "is_upcoming"):
                                seen.add(e["id"])
                                rows.append({"url": "https://www.youtube.com/watch?v=" + e["id"], "d": e["duration"], "title": str(e.get("title"))[:90], "by": str(e.get("channel") or e.get("uploader") or "")[:30]})
                use = ve._ask(PICK.format(name=name, rows="\n".join(f"{i + 1}. {r['title']} | {r['by']} | {int(r['d'])} s" for i, r in enumerate(rows)))).get("use") or [] if rows else []
                picks = [rows[int(i) - 1] for i in use if str(i).isdigit() and 0 < int(i) <= len(rows)][:2]
            for k, p in enumerate(picks):
                base = os.path.join(broll, f"{key}_{'ab'[k]}")
                opts = dict(quiet, outtmpl=base + ".%(ext)s", format="bestvideo[height<=1080]+bestaudio/best[height<=1080]", format_sort=FORMAT_SORT, merge_output_format="mp4")
                if p["d"] > 300:  # a long one: only its first minutes
                    opts.update(download_ranges=yt.utils.download_range_func(None, [(0, 180)]), force_keyframes_at_cuts=True)
                with yt.YoutubeDL(opts) as ydl:
                    ydl.download([p["url"]])
                try:
                    _run(["ffmpeg", "-y", "-v", "error", "-i", base + ".mp4", "-vn", "-c:a", "aac", "-b:a", "160k", os.path.join(tone, f"{key}_{'ab'[k]}.m4a")])
                except RuntimeError:
                    pass  # a silent video
                print(f"[long]   {p.get('title') or p['url']}", flush=True)
                time.sleep(3)
            open(mark, "w").close()
        except Exception as e:  # noqa: BLE001 - the speaker is simply seen instead
            print(f"[long] no footage of {name}: {str(e)[:140]}", flush=True)
            if "not a bot" in str(e):
                print("[long] YouTube asks for a login: no more downloads in this run", flush=True)
                return


def prepare(source: str, folder: str, facts: str = "", names: str = "", reference: str = "", upto: Optional[float] = None) -> str:
    """Fills `folder` for long_edit.edit. `upto`: only the first seconds are looked at (a sample)."""
    work = os.path.join(folder, "work")
    os.makedirs(work, exist_ok=True)
    video = os.path.join(work, "joined.mp4")
    progress(1, "joining the clips")
    clips = _load(work, "clips.json", lambda: join(source, work))
    clean_voice(source, work)
    length = min(_length(video), upto or 1e9)
    print(f"[transcribe] {length:.0f} s of speech", flush=True)
    progress(5, "listening to the words")
    raw = _load(work, "words_raw.json", lambda: ed.clip_words(video, 0, length, None, dense=False))
    if len(raw) < 10:
        raise SystemExit("FAILED: no speech was understood in this video")
    words = digits(raw)
    progress(10, "finding the names")
    info = _load(work, "found.json", lambda: find_names(words, own_names(names)))
    print("[long] named: " + (", ".join(info["names"].values()) or "nothing"), flush=True)
    _load(work, "words.json", lambda: show_names(words, info["names"]))
    info = _load(work, "names.json", lambda: dict(info, hook_end=hook(words, clips["first"], clips["clips"], length), facts=cards(facts, info["names"]), fixed=[]))
    _load(work, "refs.json", lambda: styles(reference, work))
    progress(14, "fetching trailers")
    trailers(info, folder, words)
    progress(20, "looking at the footage")
    return folder
