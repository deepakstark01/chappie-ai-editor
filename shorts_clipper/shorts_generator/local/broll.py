"""B-roll for talking-head shorts (SHORTS_BROLL=on / --broll): when the speaker names something the
viewer wants to SEE (a game, a character, a console), a few seconds of footage of it cut in over the
voice. Gemma picks the moments and writes a search query for each; yt-dlp finds a video on YouTube
(usually the official trailer) and downloads only the few seconds needed; the editor lays the clip
over the speaker (full frame, slow push-in) while captions and sound carry on.

Footage found this way belongs to its owners (trailers, gameplay): fine for commentary / news shorts
in most places, but a platform can still claim it. Off by default.
"""
import hashlib
import json
import os
import re
import subprocess
from typing import Dict, List, Optional, Tuple

from ..config import LOCAL_OUTPUT_DIR

PROMPT = """You are the editor of a vertical talking-head short (Hindi/Hinglish creator, gaming / tech news).
Spoken lines with start time in seconds (length {duration:.1f}s):
{lines}

Pick up to {count} moments where the speaker names something the viewer wants to SEE: a game, a
character, a film, a console, a product, a place. For each one a few seconds of footage of that thing
is cut in over the voice. Rules:
- "t": when the thing is named (seconds), between {first:.1f} and {last:.1f}; moments at least 4 s apart.
- "d": how long to show it, 2.0 to 3.5 seconds (while the speaker is still talking about it).
- "query": a YouTube search in ENGLISH that finds official footage of exactly that thing, e.g.
  "GTA 6 official trailer 2", "iPhone 17 Pro official video", "Elden Ring official gameplay trailer".
- "label": 1-3 words naming what is shown (e.g. "GTA 6").
- "word": the exact spoken word (copied from the lines) at which the footage should start.
- The main subject of the short may be shown 2-3 times while the speaker keeps describing it (what you
  can do in it, how it looks): use the same query again, a different part of the video is used each time.
Only real, named things. Nothing for generic talk ("follow karo", "share karo"). Fewer is fine.{only_rule}
Return JSON: {{"broll": [{{"t": 0.0, "d": 2.5, "query": "", "label": "", "word": ""}}]}}"""


def _lines(words: List[Dict]) -> str:
    out, cur, t0 = [], [], None
    for w in words:
        t0 = w["start"] if t0 is None else t0
        cur.append(str(w["word"]).strip())
        if len(cur) >= 8 or str(w["word"]).rstrip().endswith(("?", "!", ".")):
            out.append(f"{t0:.1f}: {' '.join(cur)}")
            cur, t0 = [], None
    if cur:
        out.append(f"{t0:.1f}: {' '.join(cur)}")
    return "\n".join(out)


ONLY_RULE = """
Use ONLY these sources of footage, nothing else:
{sources}
Go through the sources one by one: every source whose subject is spoken about gets its moment, at the
line where it is said (a person's name → the footage of that person; "superhero vibe" → the action footage).
Up to {count} moments, at least 3.5 s apart. "query" = the NUMBER of the source."""


def plan(words: List[Dict], duration: float, not_before: float, end_card: float = 2.6,
         only: Optional[List[str]] = None) -> List[Dict]:
    """`_plan` once; with your own sources, up to three times: Gemma's answer varies and sometimes leaves
    sources out, so the plan that uses the most different sources is kept."""
    best = _plan(words, duration, not_before, end_card, only)
    want = len([s for s in (only or []) if s.strip()])
    for _ in range(2 if want > 1 else 0):
        if len({i["query"] for i in best}) >= min(want, max(2, min(6, int(duration // 8)))) - 1:
            break
        again = _plan(words, duration, not_before, end_card, only)
        if len({i["query"] for i in again}) > len({i["query"] for i in best}):
            best = again
    return best


def _plan(words: List[Dict], duration: float, not_before: float, end_card: float = 2.6,
          only: Optional[List[str]] = None) -> List[Dict]:
    """→ [{t, d, query, label}] in the short's timeline; [] when Gemma fails or nothing is named.
    `only` (--broll "..." "..."): searches or YouTube links; the cut-ins use these and nothing else."""
    given = [s.strip() for s in (only or []) if s.strip()]
    said = {s: q for s, q in zip(given, _in_topic(given, words))} if given and not any("=" in s and "://" not in s.split("=")[0] for s in given) else {}
    only, names = [], []
    for s in given:
        # "what it shows=search or link": your own description of the footage, for Gemma to match to the words
        desc, sep, src = s.partition("=")
        if sep and src.strip() and "://" not in desc and not desc.startswith("http"):
            only.append(src.strip())
            names.append(desc.strip())
            continue
        hit = _search(s) if s.startswith(("http://", "https://")) else None  # a bare link: the video's title
        only.append(said.get(s, s))
        names.append(hit["title"] if hit else s)
    if not words or duration < 12:
        return []
    count = max(2, min(6, int(duration // 8)))
    first, last = max(1.5, not_before), duration - end_card - 3.0
    try:
        from .llm import call_local_llm

        raw = json.loads(call_local_llm(PROMPT.format(duration=duration, lines=_lines(words), count=count,
                                                      first=first, last=last, only_rule=ONLY_RULE.format(
                                                          sources="\n".join(f"{i + 1}. {n}" for i, n in enumerate(names)),
                                                          count=max(count, min(8, len(only)))) if only else "")))
    except Exception as e:
        print(f"[broll] Gemma plan failed: {e}", flush=True)
        return []
    items: List[Dict] = []
    for b in sorted((x for x in (raw.get("broll") if isinstance(raw, dict) else None) or [] if isinstance(x, dict)),
                    key=lambda x: float(x.get("t") or 0)):
        try:
            t, d = float(b.get("t")), float(b.get("d") or 2.5)
        except (TypeError, ValueError):
            continue
        query = " ".join(str(b.get("query") or "").split())[:80]
        if only:
            digits = "".join(ch for ch in query if ch.isdigit())
            if not digits or not (1 <= int(digits[:2]) <= len(only)):
                continue
            query = only[int(digits[:2]) - 1]
        d = max(2.0, min(3.5, d))
        t = _snap(words, t, str(b.get("word") or ""))
        if not query or not (first <= t <= last):
            continue
        if items and t < items[-1]["t"] + items[-1]["d"] + 0.8:  # too close: the earlier one ends sooner
            room = t - 0.8 - items[-1]["t"]
            if room < 1.8:
                continue
            items[-1]["d"] = round(room, 2)
        items.append({"t": round(t, 2), "d": round(d, 2), "query": query,
                      "label": " ".join(str(b.get("label") or "").split())[:24].upper()})
        if len(items) >= max(count, min(8, len(only))):
            break
    return items


def _snap(words: List[Dict], t: float, word: str) -> float:
    """Start on the spoken word Gemma named (the nearest one within 4 s of its time), a beat early."""
    key = "".join(ch for ch in word.lower() if ch.isalnum())
    if not key:
        return t
    hits = [w["start"] for w in words
            if "".join(ch for ch in str(w["word"]).lower() if ch.isalnum()) == key and abs(w["start"] - t) <= 4.0]
    return round(max(0.0, min(hits, key=lambda s: abs(s - t)) - 0.15), 2) if hits else t


def _cache_dir() -> str:
    path = os.path.join(os.path.abspath(os.path.expanduser(LOCAL_OUTPUT_DIR)), "broll")
    os.makedirs(path, exist_ok=True)
    return path


TOPIC = """A creator says in a short video: {text}
Footage is wanted for these words: {names}
Write for each one an English YouTube search (3 to 6 words) that finds footage of what is meant IN THIS VIDEO, never of another field: in a video about medicine
"Manufacturing" becomes "tablet manufacturing pharma factory", "Branding" becomes "medicine packaging line". Names of real games, films, products stay as they are,
with "official trailer" or "official video". Return JSON: {{"searches": ["one per word, in the same order"]}}"""
FITS = """A creator says in a short video: {text}
Footage of "{what}" is wanted. Videos found:
{rows}
Which one surely shows it as it is meant in this video? It must be real filmed pictures (a factory, a shop, hands, machines, the product), never a lecture, an explanation, slides or an animation: words like "explained", "lecture", "class", "notes" in a title are a bad sign. Return JSON: {{"best": number, or 0 when none belongs to this topic}}"""


def _in_topic(names: List[str], words: List[Dict]) -> List[str]:
    """Searches that carry the topic of the video: the bare word "Manufacturing" once brought an egg factory into a video about medicine."""
    plain = [n for n in names if not n.startswith(("http://", "https://"))]
    if not plain:
        return names
    try:
        from .llm import call_local_llm

        got = json.loads(call_local_llm(TOPIC.format(text=" ".join(str(w["word"]).strip() for w in words)[:1500], names="; ".join(plain)))).get("searches") or []
        if len(got) != len(plain) or not all(isinstance(x, str) and x.strip() for x in got):
            return names
    except Exception as e:  # noqa: BLE001 - the words themselves are searched then
        print(f"[broll] searches without the topic: {str(e)[:100]}", flush=True)
        return names
    print("[broll] searches: " + "; ".join(f"{a} -> {b}" for a, b in zip(plain, got)), flush=True)
    new = dict(zip(plain, (" ".join(x.split())[:80] for x in got)))
    return [new.get(n, n) for n in names]


REFUSED: set = set()  # videos that were looked at and show nothing but text or a speaker


# previews of picture agencies: their name lies across the whole picture
AGENCY = r"after effects|shutterstock|envato|videohive|motion array|pond5|adobe stock|istock|getty|storyblocks|dreamstime|depositphotos|alamy|template"


def _search(query: str, spoken: str = "", what: str = "") -> Optional[Dict]:
    """The first YouTube result that looks like usable footage (20 s - 20 min, not live, not a Short)."""
    from .downloader import _import_ytdlp, _js_opts

    yt_dlp = _import_ytdlp()
    opts = dict(_js_opts(), quiet=True, no_warnings=True, extract_flat=True, skip_download=True)
    link = query.startswith(("http://", "https://"))  # the user's own pick: that video, no search
    try:
        with yt_dlp.YoutubeDL(opts) as ydl:
            info = ydl.extract_info(query if link else f"ytsearch6:{query}", download=False)
    except Exception as e:
        print(f"[broll] search failed ({query}): {str(e)[:120]}", flush=True)
        return None
    good = []
    for e in ([info] if link else (info or {}).get("entries") or []):
        dur = (e or {}).get("duration") or 0
        if e and e.get("id") and e["id"] not in REFUSED and 20 <= dur <= 1200 and not e.get("live_status") in ("is_live", "is_upcoming"):
            good.append({"id": e["id"], "duration": float(dur), "title": str(e.get("title") or ""),
                         "channel": str(e.get("channel") or e.get("uploader") or "")})
    if not link:
        good = [g for g in good if not re.search(AGENCY, f"{g['title']} {g['channel']}", re.I)]
    if link or not spoken or not good:
        return good[0] if good else None
    try:  # the first hit may be about something else
        from .llm import call_local_llm

        n = int(json.loads(call_local_llm(FITS.format(text=spoken[:1500], what=what or query, rows="\n".join(f"{i + 1}. {g['title'][:90]} | {g['channel'][:30]}" for i, g in enumerate(good))))).get("best") or 0)
    except Exception as e:  # noqa: BLE001
        print(f"[broll] hits not compared: {str(e)[:100]}", flush=True)
        n = 1
    if not 1 <= n <= len(good):
        print(f"[broll] none of the videos found for '{query}' belongs to this topic", flush=True)
        return None
    return good[n - 1]


def _link_time(query: str) -> Optional[float]:
    """Seconds from a YouTube link's t= / start= parameter (t=45, t=1m5s), else None."""
    import re

    m = re.search(r"[?&#](?:t|start)=(?:(\d+)m)?(\d+(?:\.\d+)?)s?(?:&|$)", query) if query.startswith("http") else None
    return (int(m.group(1) or 0) * 60 + float(m.group(2))) if m else None


def fetch(items: List[Dict], used: Optional[Dict[str, int]] = None, spoken: str = "") -> List[Dict]:
    """Download the seconds needed for each item. Adds item["raw"] (a video file) and item["source"]
    (title · channel); items that can't be fetched are dropped. A video used twice gives a later part."""
    from .downloader import FORMAT_SORT, _import_ytdlp, _js_opts

    yt_dlp = _import_ytdlp()
    used = used if used is not None else {}
    out: List[Dict] = []
    found: Dict[str, Optional[Dict]] = {}
    for it in items:
        if it["query"] not in found:
            found[it["query"]] = _search(it["query"], spoken, it.get("label") or "")
            if not found[it["query"]] and spoken and not it["query"].startswith("http"):
                found[it["query"]] = _search(f"{it['query']} b roll stock footage", spoken, it.get("label") or "")
        hit = found[it["query"]]
        if not hit:
            print(f"[broll] nothing found for: {it['query']}", flush=True)
            continue
        n = used.get(it["query"], 0)  # the same source again → a later part of it
        used[it["query"]] = n + 1
        # skip the logos at the start; every reuse of the same video moves further in.
        # A link with a time (…&t=45) starts there instead.
        at = _link_time(it["query"])
        a = (at + n * (it["d"] + 9.0)) if at is not None else max(6.0, hit["duration"] * (0.22 + 0.17 * n))
        a = min(a, max(0.0, hit["duration"] - it["d"] - (7.0 if at is not None else 11.0)))
        if at is None:  # a trailer ends with logos and dates
            a = min(a, hit["duration"] * 0.7)
        b = a + it["d"] + (6.0 if at is not None else 10.0)  # extra seconds: prepare() picks the best-lit stretch (no black frames)
        key = hashlib.md5(f"{hit['id']}:{a:.1f}:{b:.1f}".encode()).hexdigest()[:12]
        path = os.path.join(_cache_dir(), f"{hit['id']}_{key}.mp4")
        if not (os.path.isfile(path) and os.path.getsize(path) > 50_000):
            opts = dict(_js_opts(), quiet=True, no_warnings=True, noplaylist=True, outtmpl=path, overwrites=True,
                        format="bestvideo[height<=1080]/best[height<=1080]/best", format_sort=FORMAT_SORT,
                        merge_output_format="mp4",
                        download_ranges=yt_dlp.utils.download_range_func(None, [(a, b)]),
                        force_keyframes_at_cuts=True)
            try:
                with yt_dlp.YoutubeDL(opts) as ydl:
                    ydl.download([f"https://www.youtube.com/watch?v={hit['id']}"])
            except Exception as e:
                print(f"[broll] download failed ({hit['title'][:40]}): {str(e)[:160]}", flush=True)
                continue
        if not (os.path.isfile(path) and os.path.getsize(path) > 50_000):
            continue
        out.append(dict(it, raw=path, id=hit["id"], source=f"{hit['title'][:60]} · {hit['channel'][:30]}"))
        print(f"[broll] {it['t']:.1f}s +{it['d']:.1f}s  {it['label'] or it['query']}  ←  {out[-1]['source']}"
              f"  ({a:.0f}s in)", flush=True)
    return out


def prepare(item: Dict, out: str, size: Tuple[int, int], fps: int) -> bool:
    """Raw footage → a clip of exactly item["d"] seconds that fills the vertical frame, with a slow push-in."""
    W, H = size
    d = item["d"]
    start = _best_start(item["raw"], d, timed=_link_time(item.get("query") or "") is not None, what=item.get("label") or "")
    if start < 0:
        print(f"[broll] only text or a talking head in: {item.get('source')}", flush=True)
        REFUSED.add(item.get("id"))
        return False
    z = f"(1+0.07*t/{d:.2f})"
    vf = (f"{_bars(item['raw'], start, d)}fps={fps},scale={W}:{H}:force_original_aspect_ratio=increase,crop={W}:{H},"
          f"scale=w='trunc({W}*{z}/2)*2':h='trunc({H}*{z}/2)*2':eval=frame:flags=bicubic,crop={W}:{H},setsar=1")
    p = subprocess.run(["ffmpeg", "-v", "error", "-y", "-ss", f"{start:.2f}", "-i", item["raw"], "-t", f"{d:.3f}", "-an", "-vf", vf,
                        "-c:v", "libx264", "-preset", "fast", "-crf", "14", "-pix_fmt", "yuv420p", out],
                       capture_output=True, text=True, encoding="utf-8", errors="replace")
    if p.returncode != 0 or not os.path.isfile(out) or os.path.getsize(out) < 20_000:
        print(f"[broll] prepare failed: {p.stderr.strip()[-300:]}", flush=True)
        return False
    return True


def _bars(path: str, start: float, d: float) -> str:
    """Filter that takes the black bars of a film picture away ("" when there are none)."""
    log = subprocess.run(["ffmpeg", "-hide_banner", "-ss", f"{start:.2f}", "-t", f"{d:.2f}", "-i", path, "-an", "-vf", "cropdetect=limit=24:round=2:reset=0", "-f", "null", "-"],
                         capture_output=True, text=True, encoding="utf-8", errors="replace").stderr
    size, found = re.search(r"Video:.*? (\d{3,5})x(\d{3,5})", log), re.findall(r"crop=(\d+):(\d+):(\d+):(\d+)", log)
    if not size or not found:
        return ""
    (w, h), (cw, ch, x, y) = map(int, size.groups()), map(int, found[-1])
    if cw * ch > 0.97 * w * h or cw < 0.4 * w or ch < 0.4 * h:  # no bars, or a dark scene
        return ""
    return f"crop={cw}:{ch}:{x}:{y},"


LOOK = """The picture shows {n} moments of one trailer or video, numbered 1 to {n}, in rows from the left to the right. Each is already cut to the upright
picture the viewer gets. One of them is shown for two seconds while a speaker names "{what}". Choose the moment that shows the thing
itself best: people, action, places, the product, clear and bright, with the whole face or thing inside the picture, never half of it at the edge. Never one that shows mostly a logo, a title, a date,
text, a rating, an empty or a blurred picture, a slide of a presentation, a diagram with labels, or somebody explaining to the camera. Return JSON: {{"best": number, or 0 when every moment is a logo, text, a slide or a person explaining}}."""


def _clear_start(path: str, d: float, starts: List[float], what: str = "") -> Optional[float]:
    """Of the possible starts the one Gemma, looking at them, finds clearest (no logo, no title). None: could not look."""
    from .video_edit import _see

    picks = [starts[0]]
    for t in starts[1:]:
        if t - picks[-1] >= 0.8 and len(picks) < 9:
            picks.append(t)
    if len(picks) < 2:
        return None
    try:
        import cv2
        import numpy as np

        cap, tiles = cv2.VideoCapture(path), []
        for n, t in enumerate(picks):
            cap.set(cv2.CAP_PROP_POS_MSEC, (t + min(0.8, d / 2)) * 1000)
            ok, pic = cap.read()
            if ok:
                w = min(pic.shape[1], int(pic.shape[0] * 9 / 16))
                x = (pic.shape[1] - w) // 2
                pic = cv2.resize(pic[:, x:x + w], (234, 416))
            else:
                pic = np.zeros((416, 234, 3), np.uint8)
            cv2.rectangle(pic, (0, 0), (44, 42), (0, 0, 0), -1)
            cv2.putText(pic, str(n + 1), (9, 32), cv2.FONT_HERSHEY_SIMPLEX, 1.0, (0, 255, 255), 2)
            tiles.append(pic)
        cap.release()
        tiles += [np.zeros_like(tiles[0])] * (-len(tiles) % 3)
        sheet = np.vstack([np.hstack(tiles[k:k + 3]) for k in range(0, len(tiles), 3)])
        best = int(_see(LOOK.format(n=len(picks), what=what or "it"), cv2.imencode(".jpg", sheet)[1].tobytes()).get("best") or 0)
    except Exception as e:  # noqa: BLE001
        print(f"[broll] could not look at the footage: {str(e)[:100]}", flush=True)
        return None
    if best == 0 and what:
        return -1.0
    if not 1 <= best <= len(picks):
        return None
    print(f"[broll] of {len(picks)} moments number {best} ({picks[best - 1]:.1f}s) shows it best", flush=True)
    return picks[best - 1]


def _best_start(path: str, d: float, timed: bool = False, what: str = "") -> float:
    """Where in the downloaded piece the `d` seconds start: the stretch whose darkest frame is brightest
    (skips fades to black and title cards), earliest when several are fine. `timed`: the link named the
    second to show, so only a fade right at the start is skipped (at most 1.2 s)."""
    try:
        import numpy as np

        raw = subprocess.run(["ffmpeg", "-v", "error", "-i", path, "-vf", "fps=5,scale=32:18,format=gray",
                              "-f", "rawvideo", "-"], capture_output=True, check=True).stdout
        luma = np.frombuffer(raw, dtype=np.uint8).reshape(-1, 32 * 18).mean(axis=1)
    except Exception:
        return 0.0
    n = int(d * 5) + 1
    if len(luma) <= n:
        return 0.0
    floor = [float(luma[i:i + n].min()) for i in range(len(luma) - n + 1)]
    if timed:
        floor = floor[:7]
    good = [i for i, v in enumerate(floor) if v >= 28.0]
    if not timed and len(good) > 1:
        seen = _clear_start(path, d, [i / 5.0 for i in good], what)
        if seen is not None:
            return seen
    i = good[0] if good else int(max(range(len(floor)), key=lambda k: floor[k]))
    return i / 5.0
