"""Build the reaction-meme library for the meme cutaways (shorts_generator/local/meme_pass.py).

    python tools/fetch_memes.py            # download/cut what assets/memes/manifest.json lists (no GIPHY API calls)
    python tools/fetch_memes.py --search   # also search GIPHY for queries added below (1 API call per new query)
    python tools/fetch_memes.py --fresh    # search every query again and rebuild the list

The clips themselves are not in git (assets/memes/*.mp4); the manifest is. Every clip is the GIPHY MP4
rendition (not the GIF), cut to its liveliest ~2 s (most motion), scaled so the long side is 720 px,
H.264 without audio, so the overlay costs little in the edit.

GIPHY budget: the search calls go through fun_pass._giphy_search, which counts every call in
LOCAL_OUTPUT_DIR/giphy_calls.json and stops at 80 an hour (the free key allows 100). Downloading the MP4
files themselves is the media CDN, not an API call.
"""
import argparse
import json
import os
import shutil
import subprocess
import sys

import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path.insert(0, ROOT)
MEMES = os.path.join(ROOT, "assets", "memes")
MANIFEST = os.path.join(MEMES, "manifest.json")
LONG_SIDE, CLIP_LEN, MIN_LEN, LOOP_TO = 720, 2.0, 0.4, 1.6

# (GIPHY search, how many results to keep, tags). Tags are the meme pass vocabulary (meme_pass.TAGS).
QUERIES = [
    ("emotional damage", 2, ["fail", "roast", "sad"]),
    ("bruh", 2, ["bruh", "awkward", "fail"]),
    ("facepalm", 2, ["facepalm", "fail"]),
    ("mind blown", 2, ["mindblown", "shock"]),
    ("wait what", 2, ["confused", "shock"]),
    ("confused math lady", 1, ["confused", "thinking"]),
    ("surprised pikachu", 1, ["shock"]),
    ("shocked face reaction", 2, ["shock"]),
    ("laughing hard", 2, ["laugh"]),
    ("crying meme", 2, ["sad", "cry"]),
    ("deal with it sunglasses", 2, ["cool", "flex", "win"]),
    ("no no no", 2, ["no"]),
    ("celebration dance", 2, ["celebrate", "win"]),
    ("villain laugh", 2, ["evil", "plan"]),
    ("sad violin", 1, ["sad", "fail"]),
    ("slow clap", 2, ["clap", "sarcasm"]),
    ("hera pheri", 2, ["angry", "confused", "bollywood"]),
    ("paresh rawal", 2, ["shock", "angry", "bollywood"]),
    ("jethalal", 2, ["shock", "awkward", "bollywood"]),
    ("bollywood shocked", 2, ["shock", "bollywood"]),
    ("bollywood laughing", 2, ["laugh", "bollywood"]),
    ("bollywood dance celebration", 1, ["celebrate", "win", "bollywood"]),
    ("kya baat hai", 1, ["praise", "win", "bollywood"]),
    ("nahi", 1, ["no", "sad", "bollywood"]),
    ("wasted gta", 2, ["fail", "dead"]),
    ("mission failed", 1, ["fail"]),
    ("this is fine", 1, ["fail", "chaos"]),
    ("awkward", 2, ["awkward"]),
    ("side eye", 2, ["sus", "sarcasm"]),
    ("scared", 2, ["scared"]),
    ("rage angry", 2, ["angry"]),
    ("hell yeah", 1, ["win", "hype"]),
    ("speechless", 1, ["shock", "awkward"]),
    ("dramatic chipmunk", 1, ["shock", "dramatic"]),
    ("visible confusion", 1, ["confused"]),
    ("chefs kiss", 1, ["perfect", "praise", "win"]),
    ("thug life", 1, ["cool", "flex"]),
    ("oh no", 1, ["fail", "scared"]),
    ("steven he emotional damage", 2, ["roast", "fail", "sad"]),
    ("babu bhaiya", 1, ["angry", "confused", "bollywood"]),
    ("rajpal yadav", 1, ["fail", "laugh", "bollywood"]),
    ("johnny lever", 1, ["laugh", "shock", "bollywood"]),
    ("nope", 1, ["no"]),
    ("sad cat", 1, ["sad"]),
]
# looked at after a search (contact sheet): drop the off-topic ones, re-tag what the clip really shows
DROP = {"UsPn68TlofRc4VOHR0",  # German "Emotionaler Schaden" text
        "Cwve980wN68xgQ8yD3",  # a YouTube screenshot, not a reaction
        "MILYEX3EHBSCWZtPp9"}  # a dance scene, not shock
RETAG = {
    "z5sMPOgIPpsYbOa2he": ["bruh", "facepalm", "bollywood"],  # Sanjay Dutt "arey bhai! bolo yaar isko koi"
    "0Zzr2pEu8UgSOb0K0c": ["praise", "win", "bollywood"],  # "kya baat hai!!!"
    "lmEnOz99jGarcNDMfG": ["praise", "clap", "win", "bollywood"],  # "Kya baat hai!"
    "xT1R9CN4sBynmMsFKo": ["evil", "win", "bollywood"],  # "Mogambo khush hua"
    "bM5HJs4YWocH6": ["confused", "shock", "bollywood"],  # Hera Pheri trio
    "DDsLbuZqw7ZLrvQmnV": ["awkward", "sad", "bollywood"],  # Jethalal hug
    "6uXpqHq47e9Xi": ["awkward", "sarcasm", "bollywood"],  # Aamir Khan "acha hai, acha hai"
    "WTjnWYENpLxS8JQ5rz": ["no"],  # cat "NAH"
    "bnPzps56yRDXH97Wa5": ["laugh", "roast", "bollywood"],  # Rajpal Yadav "ME ME"
    "xUySTzTHMzFzBYcqLS": ["shock", "bollywood"],  # Johnny Lever shocked
}


def _run(cmd, **kw):
    return subprocess.run(cmd, capture_output=True, **kw)


def _probe(path):
    p = _run(["ffprobe", "-v", "error", "-select_streams", "v:0", "-show_entries",
              "stream=width,height:format=duration", "-of", "json", path], text=True)
    d = json.loads(p.stdout or "{}")
    s = (d.get("streams") or [{}])[0]
    return int(s.get("width") or 0), int(s.get("height") or 0), float((d.get("format") or {}).get("duration") or 0)


def _best_start(path, dur):
    """Start of the CLIP_LEN window with the most motion (a meme's punchline moves; the set-up is still)."""
    if dur <= CLIP_LEN + 0.4:
        return 0.0
    raw = _run(["ffmpeg", "-v", "error", "-i", path, "-vf", "fps=10,scale=64:64,format=gray",
                "-f", "rawvideo", "-"]).stdout
    f = np.frombuffer(raw, np.uint8).reshape(-1, 64 * 64).astype(np.float32)
    if len(f) < 3:
        return 0.0
    motion = np.abs(np.diff(f, axis=0)).mean(axis=1)
    n = int(CLIP_LEN * 10)
    if len(motion) <= n:
        return 0.0
    sums = np.convolve(motion, np.ones(n), "valid")
    return round(float(np.argmax(sums)) / 10, 2)


def _download(url, path):
    import requests

    r = requests.get(url, timeout=60)
    if r.status_code != 200 or len(r.content) < 1000:
        return False
    with open(path, "wb") as f:
        f.write(r.content)
    return True


def build(item, raw_dir):
    """Download + trim + normalise one manifest item in place. False when it can't be had."""
    out = os.path.join(MEMES, item["file"])
    raw = os.path.join(raw_dir, item["giphy_id"] + ".mp4")
    if not os.path.isfile(raw) and not _download(item["src"], raw):
        print(f"  ! download failed: {item['giphy_id']}")
        return False
    w, h, dur = _probe(raw)
    if not w or dur < MIN_LEN:
        print(f"  ! too short / unreadable: {item['giphy_id']} ({dur:.1f}s)")
        return False
    loops = 0
    if dur < LOOP_TO:  # a short GIF loop (surprised Pikachu): play it a few times, as GIPHY does
        loops, item["start"] = int(LOOP_TO / dur), 0.0
    if "start" not in item:
        item["start"] = _best_start(raw, dur)
    length = round(min(CLIP_LEN, dur * (loops + 1) - item["start"]), 2)
    scale = f"{LONG_SIDE}:-2" if w >= h else f"-2:{LONG_SIDE}"
    p = _run(["ffmpeg", "-y", "-v", "error", "-stream_loop", str(loops), "-ss", f"{item['start']:.2f}", "-i", raw,
              "-t", f"{length:.2f}",
              "-vf", f"scale={scale}:flags=lanczos,fps=30,format=yuv420p", "-an", "-c:v", "libx264",
              "-preset", "medium", "-crf", "22", "-movflags", "+faststart", out], text=True)
    if p.returncode != 0:
        print(f"  ! ffmpeg: {p.stderr[-200:]}")
        return False
    w, h, d = _probe(out)
    item.update(size=[w, h], duration=round(d, 2), bytes=os.path.getsize(out))
    return True


def search_items(items, searched):
    """Search GIPHY for every query not searched yet; new results are added to `items`."""
    from shorts_generator.config import GIPHY_API_KEY

    if not GIPHY_API_KEY:
        sys.exit("GIPHY_API_KEY is not set (.env)")
    seen = {it["giphy_id"] for it in items} | DROP
    for query, keep, tags in QUERIES:
        if query in searched:
            continue
        # fun_pass keeps only fixed_height (a GIF); ask for the MP4 renditions with our own fields
        got = _search(query)
        if got is None:  # network / API trouble: try this query again next time
            continue
        searched.append(query)
        n = 0
        for g in got:
            if n >= keep or g["id"] in seen:
                continue
            seen.add(g["id"])
            slug = "_".join(query.split())[:24]
            items.append({"file": f"{slug}_{g['id'][:8]}.mp4", "tags": tags, "query": query, "giphy_id": g["id"],
                          "url": g["url"], "title": g["title"], "src": g["mp4"]})
            n += 1
        print(f"{query!r}: {len(got)} results, kept {n}")
    return items


def _search(query):
    """One GIPHY gif search through fun_pass's budget counter, returning the MP4 rendition of each result."""
    import time

    import requests
    from shorts_generator.local import fun_pass
    from shorts_generator.config import GIPHY_API_KEY

    now = time.time()
    try:
        with open(fun_pass.GIPHY_LOG, encoding="utf-8") as f:
            calls = [t for t in json.load(f) if now - t < 3600]
    except (OSError, ValueError):
        calls = []
    if len(calls) >= fun_pass.GIPHY_PER_HOUR:
        sys.exit(f"GIPHY budget used up ({len(calls)} calls in the last hour); try again later")
    os.makedirs(os.path.dirname(fun_pass.GIPHY_LOG), exist_ok=True)
    with open(fun_pass.GIPHY_LOG, "w", encoding="utf-8") as f:
        json.dump(calls + [now], f)
    try:
        r = requests.get("https://api.giphy.com/v1/gifs/search", timeout=20, params={
            "api_key": GIPHY_API_KEY, "q": query, "limit": 6, "rating": "pg-13", "lang": "en"})
    except requests.RequestException as e:
        print(f"  ! GIPHY search {query!r} failed: {type(e).__name__}")
        return None
    if r.status_code != 200:
        print(f"  ! GIPHY {r.status_code} for {query!r}")
        return None
    out = []
    for g in r.json().get("data", []):
        mp4 = ((g.get("images") or {}).get("original") or {}).get("mp4")
        if mp4 and g.get("rating") in ("g", "pg", "pg-13"):
            out.append({"id": g["id"], "url": g.get("url", ""), "title": g.get("title", ""), "mp4": mp4.split("?")[0]})
    return out


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--search", action="store_true", help="search GIPHY for the queries not searched yet (1 API call each)")
    ap.add_argument("--fresh", action="store_true", help="forget the manifest and search every query again (~%d API calls)" % len(QUERIES))
    ap.add_argument("--rebuild", action="store_true", help="cut every clip again, even those already on disk")
    args = ap.parse_args()
    os.makedirs(MEMES, exist_ok=True)
    raw_dir = os.path.join(MEMES, "_raw")
    os.makedirs(raw_dir, exist_ok=True)
    try:
        with open(MANIFEST, encoding="utf-8") as f:
            old = json.load(f)
    except (OSError, ValueError):
        old = {}
    items = old.get("memes", []) + old.get("failed", [])
    searched = old.get("searched") or sorted({it["query"] for it in items})
    searched = [q for q in searched if any(it["query"] == q for it in items)]  # nothing kept: search again
    if args.fresh:
        items, searched = [], []
    if args.search or args.fresh or not items:
        search_items(items, searched)
    for it in items:
        if it["giphy_id"] in DROP and os.path.isfile(os.path.join(MEMES, it["file"])):
            os.remove(os.path.join(MEMES, it["file"]))
    items = [dict(it, tags=[t for t in tags if t != "bollywood"] + ["bollywood"] * ("bollywood" in tags))
             for it in items if it["giphy_id"] not in DROP for tags in [RETAG.get(it["giphy_id"], it["tags"])]]
    kept = [it for it in items if os.path.isfile(os.path.join(MEMES, it["file"])) and "size" in it
            and not args.rebuild or build(it, raw_dir)]
    # a clip that could not be made stays listed so the next run tries again without a search
    failed = [it for it in items if it not in kept]
    shutil.rmtree(raw_dir, ignore_errors=True)  # the GIPHY originals: a rebuild downloads them again
    with open(MANIFEST, "w", encoding="utf-8") as f:
        json.dump({"note": "GIPHY reaction clips for meme cutaways; rebuild with tools/fetch_memes.py",
                   "searched": searched, "memes": kept, "failed": failed}, f, ensure_ascii=False, indent=1)
    tags = {}
    for it in kept:
        for t in it["tags"]:
            tags[t] = tags.get(t, 0) + 1
    print(f"{len(kept)} memes in {MEMES}; tags: {dict(sorted(tags.items(), key=lambda x: -x[1]))}")


if __name__ == "__main__":
    main()
