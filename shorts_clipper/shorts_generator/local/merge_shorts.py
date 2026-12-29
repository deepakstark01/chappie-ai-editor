"""Finished shorts joined into one new short (Chappie web, Shorts tab: "Merge").

MERGE_SHORTS holds the chosen shorts in order, as JSON: {"file", "title", "score"} plus, when the run that made them
is still known, "start" / "end" and "url" + "id" (a link) or "video" (a file). With that, the footage without captions is
used and the new short gets an edit of its own, with nothing cut out. Without it for even one of them, the finished files are joined as they are.
"""
import json
import os
import time
from typing import Dict, List

from ..config import CLIP_PAD_SECONDS, FULL_VIDEO_MAX_SECONDS, SOURCE_HEIGHT
from . import one_short


def wanted() -> List[Dict]:
    try:
        parts = json.loads(os.getenv("MERGE_SHORTS") or "[]")
    except ValueError:
        parts = []
    return parts if isinstance(parts, list) else []


def _clean(parts: List[Dict], fmt: str) -> List[tuple]:
    """(file, start, end, part) of the footage without captions."""
    from .downloader import download_clip_ranges

    out, links = [None] * len(parts), {}
    for i, p in enumerate(parts):
        if p.get("id"):
            links.setdefault((p["url"], p["id"]), []).append(i)
        elif os.path.isfile(p["video"]):
            out[i] = (p["video"], p["start"], p["end"], p)
    for (url, vid), which in links.items():
        # the same ranges as the first time, so clips that are still on the disk are not downloaded again
        ranges = [(max(0.0, parts[i]["start"] - CLIP_PAD_SECONDS), parts[i]["end"] + CLIP_PAD_SECONDS) for i in which]
        for i, (a, _), path in zip(which, ranges, download_clip_ranges(url, vid, ranges, fmt=fmt)):
            if path:
                out[i] = (path, parts[i]["start"] - a, parts[i]["end"] - a, parts[i])
    return [c for c in out if c]


def build(parts: List[Dict], fmt: str = SOURCE_HEIGHT) -> Dict:
    """All chosen shorts as one video: what prepare_source gives for a file."""
    from .transcriber import _media_duration

    print(f"[merge] {len(parts)} shorts into one", flush=True)
    if all(p.get("id") or p.get("video") for p in parts):
        cuts = _clean(parts, fmt)
    else:
        cuts = [(p["file"], 0.0, _media_duration(p["file"]), p) for p in parts if os.path.isfile(p["file"])]
    if len(cuts) < len(parts):
        print(f"[merge] {len(parts) - len(cuts)} of them could not be read and are left out", flush=True)
    if len(cuts) < 2:
        raise RuntimeError("The videos to merge could not be read.")
    total = sum(b - a for _, a, b, _ in cuts)
    if total > FULL_VIDEO_MAX_SECONDS:
        raise RuntimeError(f"These shorts are {total / 60:.1f} minutes together. Pick fewer: up to {FULL_VIDEO_MAX_SECONDS / 60:.0f} minutes.")
    reel = one_short.join([c[:3] for c in cuts], f"merge_{time.strftime('%Y%m%d_%H%M%S')}")
    os.environ["FULL_VIDEO"] = "on"  # every clip stays whole, as with --full
    best = max(cuts, key=lambda c: c[3].get("score") or 0)[3]
    print(f"[merge] joined: {total:.0f}s", flush=True)
    return {"kind": "video", "video": reel, "title": best.get("title") or "Merged shorts"}
