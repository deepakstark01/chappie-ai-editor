"""One short out of a picked part of a stream (main.py --one-short).

Gemma picks the funniest / most exciting moments of the part, they stay in the order they happened, and are
joined into one clip that then gets the normal edit. As long as there is something worth watching: 20 to 60 s.
"""
import os
import re
import subprocess
from typing import Callable, Dict, List, Optional, Tuple

import numpy as np

from ..config import LOCAL_OUTPUT_DIR, video_encode_args
from ..highlights import _parse_json_loose
from . import sound

MAX_PART = 1200.0  # seconds of stream one short may be picked from
LONGEST, SHORTEST = 62.0, 20.0  # of the joined moments; the pauses in them are still cut out later
SR = 16000

PROMPT = """You edit gaming streams into viral YouTube Shorts. Below is {minutes:.1f} minutes of ONE stream, line by line:
number | start-end second | loudness 0-9 (how loud the voice and game are) | text. The text is speech recognition of Hindi / Hinglish and has mistakes. Whole English sentences are mostly characters of the game, not the streamer. "(nobody talks)" = only game sound: loud there can be a crash, a fight or a chase.

Build ONE short from the most ENTERTAINING moments of it: jokes, laughter, shock, fails, rage, roasting, funny questions, sudden action, a big win or loss.
Rules:
- Pick 2 to 6 moments, each 4 to 20 seconds, together 25 to 60 seconds. Less is fine if little is entertaining. Never fill up with dull talk.
- A moment is a run of lines, from_line to to_line. It must be understandable on its own: include the line that sets it up AND the reaction or punch line.
- Never start or stop in the middle of a sentence.
- Leave out greetings, reading out names, silence, menus, repeating the same thing, and long game dialogue without a reaction.
- The first moment must catch the viewer at once. The last one should end on a laugh, a shock or a punch line.
- score: 0-100, how entertaining it is for someone who does not know the streamer. Be strict.
- title: a short catchy title for the whole short in the streamer's language, in Latin letters, at most 7 words, true to what happens. Say the ONE funniest thing the way a friend would tell it, best from the streamer's own words. Never a summary or a label: no "moments", "aur", "funny", "shocking", "gameplay".

Return JSON only: {{"title": "...", "moments": [{{"from_line": 3, "to_line": 6, "score": 88, "why": "..."}}]}}

{lines}"""


def _loud(audio: Optional[np.ndarray], segs: List[Dict]) -> List[int]:
    if audio is None:
        return [5] * len(segs)
    level = [float(np.sqrt((audio[int(s["start"] * SR):max(int(s["end"] * SR), int(s["start"] * SR) + 160)] ** 2).mean() or 0))
             if int(s["start"] * SR) < len(audio) else 0.0 for s in segs]
    order = np.argsort(np.argsort(level))
    return [int(round(9 * r / max(1, len(segs) - 1))) for r in order]


def lines_of(words: List[Dict], total: float) -> List[Dict]:
    """The words as short lines, split at pauses and sentence ends; stretches of 3 s or more without a word are lines too."""
    out: List[Dict] = []
    for w in words:
        if out and w["start"] - out[-1]["end"] < 0.7 and out[-1]["n"] < 14 and not (out[-1]["n"] > 3 and out[-1]["text"][-1] in ".?!।"):
            out[-1].update(end=max(out[-1]["end"], w["end"]), text=out[-1]["text"] + " " + w["word"], n=out[-1]["n"] + 1)
        else:
            out.append({"start": w["start"], "end": w["end"], "text": w["word"], "n": 1})
    full, at = [], 0.0
    for line in out + [{"start": total, "end": total, "text": "", "n": 0}]:
        while line["start"] - at >= 3:
            end = line["start"] if line["start"] - at < 12 else at + 8
            full.append({"start": at, "end": end, "text": "(nobody talks)", "n": 0})
            at = end
        if line["n"]:
            full.append(line)
        at = max(at, line["end"])
    return full


def _quiet(audio: Optional[np.ndarray], t: float, lo: float, hi: float) -> float:
    """The quietest instant in [lo, hi], so a cut does not click or clip a word; t when there is no sound to look at."""
    if audio is None or hi - lo < 0.06:
        return t
    r = sound.short_rms(audio[int(lo * SR):int(hi * SR)], SR, 0.03)
    return lo + (int(np.argmin(r)) + 0.5) * 0.03 if len(r) > 1 else t


def fit(moments: List[Dict]) -> List[Dict]:
    """In stream order, overlaps joined, the weakest left out until it is short enough."""
    out: List[Dict] = []
    for m in sorted(moments, key=lambda m: m["start"]):
        if out and m["start"] - out[-1]["end"] < 0.8:
            out[-1] = {**out[-1], "end": max(out[-1]["end"], m["end"]), "score": max(out[-1]["score"], m["score"])}
        else:
            out.append(dict(m))
    while len(out) > 1 and sum(m["end"] - m["start"] for m in out) > LONGEST:
        out.remove(min(out, key=lambda m: m["score"]))
    if len(out) > 1:  # a clearly weaker one only makes the short longer
        best = max(m["score"] for m in out)
        for m in sorted(out, key=lambda m: m["score"]):
            if m["score"] < best - 30 and sum(x["end"] - x["start"] for x in out) - (m["end"] - m["start"]) >= SHORTEST:
                out.remove(m)
    return out


def pick(media: str, total: float, language: Optional[str], llm: Callable[[str], str]) -> Tuple[str, List[Dict]]:
    """(title, moments with start / end in seconds of `media`)."""
    from . import editor

    if total > MAX_PART + 5:
        raise RuntimeError(f"One short can be made from up to {MAX_PART / 60:.0f} minutes; this part is {total / 60:.0f}.")
    print(f"[one short] listening to {total / 60:.1f} minutes word by word", flush=True)
    # The normal transcript has lines of up to 45 s, too coarse to cut a joke out: every word with its own time instead.
    segs = lines_of(editor.clip_words(media, 0.0, total, language, dense=True), total)
    audio = sound.load(media, SR)
    lines = "\n".join(f"{i} | {s['start']:.0f}-{s['end']:.0f} | {v} | {s['text']}" for i, (s, v) in enumerate(zip(segs, _loud(audio, segs)), 1))
    title, found = "", []
    for _ in range(2):  # Gemma sometimes answers with nothing usable
        data = _parse_json_loose(llm(PROMPT.format(minutes=total / 60, lines=lines)))
        title = str(data.get("title") or "").strip() or title
        for m in data.get("moments") or []:
            try:
                a, b, score = int(m["from_line"]), int(m["to_line"]), int(float(m.get("score") or 50))
            except (KeyError, TypeError, ValueError):
                continue
            if not 1 <= a <= b <= len(segs):
                continue
            while b > a and segs[b - 1]["end"] - segs[a - 1]["start"] > 32:
                b -= 1  # a run-away moment: keep its beginning
            before = segs[a - 2]["end"] if a > 1 else 0.0
            after = segs[b]["start"] if b < len(segs) else total
            start, end = segs[a - 1]["start"], segs[b - 1]["end"]
            start = _quiet(audio, start, max(0.0, min(start, max(before, start - 0.4))), start + 0.03)
            # after the last word there is often a laugh or a scream: keep up to 0.9 s of it
            end = _quiet(audio, end, end, max(end, min(after, end + 0.9, total)))
            found.append({"start": max(0.0, start), "end": min(total, end), "score": score, "why": str(m.get("why") or "")})
        if found:
            break
    if not found:
        raise RuntimeError("No entertaining moment was found in this part. Try another part of the stream.")
    return title, fit(found)


def join(cuts: List[Tuple[str, float, float]], name: str) -> str:
    """One video of the (file, start, end) cuts, back to back."""
    folder = os.path.join(os.path.abspath(os.path.expanduser(LOCAL_OUTPUT_DIR)), "clips_src")
    os.makedirs(folder, exist_ok=True)
    out = os.path.join(folder, re.sub(r"[^\w-]+", "_", name) + ".mp4")
    size = subprocess.run(["ffprobe", "-v", "error", "-select_streams", "v:0", "-show_entries", "stream=width,height",
                           "-of", "csv=p=0", cuts[0][0]], capture_output=True, text=True, check=True).stdout.strip().split(",")
    w, h = (int(x) // 2 * 2 for x in size[:2])
    cmd, graph = ["ffmpeg", "-nostdin", "-v", "error", "-y"], ""
    for i, (path, a, b) in enumerate(cuts):
        d = b - a
        cmd += ["-ss", f"{a:.3f}", "-t", f"{d:.3f}", "-i", path]
        graph += (f"[{i}:v]scale={w}:{h},setsar=1,fps=60,format=yuv420p,setpts=PTS-STARTPTS[v{i}];"
                  f"[{i}:a]aresample=48000,aformat=channel_layouts=stereo,asetpts=PTS-STARTPTS,"
                  f"afade=t=in:d=0.03,afade=t=out:st={max(0.0, d - 0.04):.3f}:d=0.04[a{i}];")
    graph += "".join(f"[v{i}][a{i}]" for i in range(len(cuts))) + f"concat=n={len(cuts)}:v=1:a=1[v][a]"
    subprocess.run(cmd + ["-filter_complex", graph, "-map", "[v]", "-map", "[a]", *video_encode_args(),
                          "-c:a", "aac", "-b:a", "192k", out], check=True)
    return out
