"""Many short reels from travel folders, each a little different: letters intro + quick cuts + photo stack on black,
turned sideways, or full frame. Every reel gets another part of our own music, with the cuts on its beats.
All on this PC: Gemma (Ollama) checks the shots, ref_render.py draws. Finished reels are skipped, so it can be run again.

    python tools/reel_batch.py --out "D:\\Shorts\\reels" --count 15 --title PAHAD "E:\\trip" "D:\\more clips"
"""
import argparse
import json
import os
import subprocess
import sys
import time
from typing import Dict, List

HERE = os.path.dirname(os.path.abspath(__file__))
if HERE not in sys.path:
    sys.path.insert(0, HERE)
import ref_render  # noqa: E402
import style_ref  # noqa: E402
import travel_cinematic as tc  # noqa: E402

LOOK = ("This is one frame of a mountain trip, for a travel reel. Return JSON only: "
        '{"person_close": true/false, "beauty": 0-10}  (person_close: a face or a body fills a good part of the picture; '
        "a rider far away or hands on a handlebar do not count. beauty: how scenic it is; blur, a plain wall or a parked car = low)")
# layout, letters ("" = none), beats per cut, seconds, photo stack, white flash
KINDS = [("band", "2026", 1, 15, True, True), ("rotated", "", 4, 13, False, False), ("band", "{title}", 1, 14, False, True),
         ("full", "", 2, 13, False, False), ("band", "RIDE", 1, 15, True, False), ("rotated", "", 3, 12, False, False),
         ("band", "HILLS", 2, 16, True, True), ("rotated", "", 2, 12, False, True)]


def beat_times(track: str, start: float, length: float) -> List[float]:
    """Beats from `start` on, seconds from the first one; [0] is the absolute time of that first beat."""
    import numpy as np

    sr, hop = 11025, 128
    raw = subprocess.run(["ffmpeg", "-v", "error", "-ss", f"{start:.3f}", "-t", f"{length + 3:.3f}", "-i", track, "-ac", "1",
                          "-ar", str(sr), "-f", "s16le", "-"], capture_output=True, creationflags=style_ref.NO_WINDOW).stdout
    x = np.frombuffer(raw, np.int16).astype(np.float32)
    env = np.sqrt(np.add.reduceat(x[: len(x) // hop * hop] ** 2, np.arange(0, len(x) // hop * hop, hop)))
    flux = np.maximum(np.diff(np.log1p(env)), 0)
    fr = sr / hop
    beat = tc.beats(track)
    while beat < 0.38:
        beat *= 2
    while beat > 0.8:
        beat /= 2
    at = int(np.argmax(flux[: int(beat * fr) + 1]))
    first, out = at, []
    while at < len(flux):
        out.append((at - first) / fr)
        a, b = int(at + (beat - 0.07) * fr), int(at + (beat + 0.07) * fr) + 1  # follow the real hits, not a fixed grid
        if b >= len(flux):
            break
        piece = flux[a:b]
        at = a + int(np.argmax(piece)) if piece.max() > flux.mean() * 2 else int(at + beat * fr)
    return [start + first / fr] + out


def shots_of(folder: str) -> List[Dict]:
    """The good shots of a folder, best first: the scan of the travel shorts plus more moments of the scenic parts."""
    work = os.path.join(tc.OUT, os.path.basename(folder.rstrip("\\/")) or "trip")
    os.makedirs(work, exist_ok=True)
    labels = tc.scan(folder, work, False)
    shots = tc.candidate_shots(folder, labels)
    fps = {s["clip"]: s["fps"] for s in shots}
    for name, rows in labels.items():
        taken = [s["t"] for s in shots if s["clip"] == name]
        for r in rows:
            if r["label"] in ("mountain_view", "sky_sunset", "nature") and r["cine"] >= 6 and all(abs(r["t"] - t) >= 8 for t in taken):
                if name not in fps:
                    fps[name] = round(tc.fps_of(os.path.join(folder, name)), 2)
                taken.append(r["t"])
                shots.append({"clip": name, "t": r["t"], "len": tc.STEP, "label": r["label"],
                              "score": r["cine"] + tc.VALUE[r["label"]] - 0.5, "fps": fps[name]})
    path = os.path.join(work, "looks.json")
    try:
        with open(path, encoding="utf-8") as f:
            looks = json.load(f)
    except (OSError, ValueError):
        looks = {}
    good, errors = [], 0
    for i, s in enumerate(shots, 1):
        key = f"{s['clip']}@{s['t']}"
        if key not in looks:
            try:
                d = style_ref._ask(LOOK, style_ref._jpg(os.path.join(folder, s["clip"]), "scale=640:-2", s["t"] + 0.8))
                looks[key] = [d.get("person_close") is True, float(d.get("beauty") or 0)]
                errors = 0
            except Exception as e:  # noqa: BLE001
                errors += 1
                if errors >= 5:
                    raise RuntimeError(f"Gemma (Ollama) is not answering: {e}") from e
                continue
            if i % 20 == 0:
                print(f"[look] {i}/{len(shots)}", flush=True)
                tc.save_json(path, looks)
        close, beauty = looks[key]
        if not close and beauty >= 5:
            scenic = 2.5 if s["label"] in ("mountain_view", "sky_sunset") else 0
            good.append({**s, "clip": os.path.join(folder, s["clip"]), "score": s["score"] + beauty + scenic})
    tc.save_json(path, looks)
    print(f"[look] {folder}: {len(good)} good shots of {len(shots)}", flush=True)
    return good


def plan_reel(n: int, shots: List[Dict], tracks: List[str], used: set, title: str) -> Dict:
    layout, word, per_cut, seconds, stack, flash = KINDS[(n - 1) % len(KINDS)]
    word = word.replace("{title}", title)
    if n > len(KINDS) and word:
        word = {"2026": title, title: "ROADS", "RIDE": "2026"}.get(word, word)
    track = tracks[(n - 1) % len(tracks)]
    total = style_ref._probe(track)["duration"]
    rounds = (n - 1) // len(tracks)  # the same song again = another part of it
    start = min(tc.music_start(track) + rounds * total * 0.27, max(0.0, total - seconds - 5))
    first, *beats = beat_times(track, start, seconds)
    beats = [b for b in beats if b <= seconds]
    lead = min(len(beats) - 8, max(4, len(word) + 1)) if word else 0
    cuts = beats[lead if word else per_cut:-1:per_cut]
    p = {"duration": beats[-1], "cuts": cuts, "intro_text": "9999" if word.isdigit() else word, "photo_stack": stack, "layout": layout,
         "bg": [0, 0, 0], "flash": [cuts[len(cuts) // 2]] if flash else [], "sat": 0.38, "warm": (0.0, 0.06, -0.03)[n % 3],
         "audio": True, "video": track}
    plan = style_ref.cut_plan(p, shots, "", n, word or title, time.strftime("%Y"), used, track)
    if not plan:
        raise RuntimeError("not enough good shots")
    plan["audio_start"] = round(first, 3)
    if plan.get("intro"):  # one letter per beat
        plan["intro"]["reveal"] = [round(b, 3) for b in beats[:len(plan["intro"]["reveal"])]]
    return plan


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("folders", nargs="+")
    ap.add_argument("--out", required=True)
    ap.add_argument("--count", type=int, default=15)
    ap.add_argument("--title", default="PAHAD")
    ap.add_argument("--only", type=int, nargs="*", help="Render only these reel numbers")
    a = ap.parse_args()
    os.makedirs(a.out, exist_ok=True)
    tracks = sorted(os.path.join(tc.BGM, f) for f in os.listdir(tc.BGM) if f.lower().endswith((".mp3", ".m4a", ".wav")))
    shots = sorted((s for f in a.folders for s in shots_of(os.path.abspath(f))), key=lambda s: -s["score"])
    used: set = set()
    failed = 0
    for n in range(1, a.count + 1):
        kind = KINDS[(n - 1) % len(KINDS)][0]
        out = os.path.join(a.out, f"{a.title.lower()}_{n:02d}_{kind}.mp4")
        try:
            plan = plan_reel(n, shots, tracks, used, a.title.upper())  # also for finished ones: keeps `used` the same
            if os.path.isfile(out) or (a.only and n not in a.only):
                continue
            t0 = time.time()
            part = out[:-4] + ".part.mp4"
            ref_render.render(plan, part)
            if abs(style_ref._probe(part)["duration"] - plan["duration"]) > 0.3:
                raise RuntimeError("the file came out with a wrong length")
            os.replace(part, out)
            print(f"[reel {n}/{a.count}] {out} ({plan['duration']:.1f}s, {len(plan['shots'])} shots, "
                  f"{os.path.basename(plan['audio'])} @{plan['audio_start']:.0f}s, made in {time.time() - t0:.0f}s)", flush=True)
        except Exception as e:  # noqa: BLE001 - the other reels are still made
            failed += 1
            print(f"[reel {n}/{a.count}] FAILED: {e}", flush=True)
    print(f"DONE: {a.count - failed} of {a.count} reels in {a.out}", flush=True)
    return 1 if failed else 0


if __name__ == "__main__":
    for _s in (sys.stdout, sys.stderr):
        if hasattr(_s, "reconfigure"):
            _s.reconfigure(encoding="utf-8", errors="replace")
    sys.exit(main())
