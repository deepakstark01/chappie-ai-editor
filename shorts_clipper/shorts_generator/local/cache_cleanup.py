"""Delete old download cache and leftover temp folders so the drive does not fill up.

Only these are touched, and only when older than CACHE_KEEP_DAYS:
  - every file in <output*>/clips_src (clip ranges downloaded for shorts)
  - <output*>/source_<id>*.{m4a,webm,opus,mp3,mp4,mkv,part,ytdl} (audio / full downloads; not source_live_*)
  - temp folders this tool makes: edit_*, whispercpp_*, remotion-webpack-bundle-*
Transcripts (.srt), JSON, b-roll, assets, code and live recordings are never deleted.
A file still in use (Windows lock) is skipped.
"""
import glob
import os
import shutil
import tempfile
import time
from typing import Iterator, List, Tuple

from ..config import CACHE_KEEP_DAYS, LOCAL_OUTPUT_DIR

MEDIA_EXTS = (".m4a", ".webm", ".opus", ".mp3", ".mp4", ".mkv", ".part", ".ytdl")
TEMP_PREFIXES = ("edit_", "whispercpp_", "remotion-webpack-bundle-")


def _output_dirs() -> List[str]:
    """LOCAL_OUTPUT_DIR plus its output* siblings (one per channel/user)."""
    dirs = {LOCAL_OUTPUT_DIR}
    parent = os.path.dirname(LOCAL_OUTPUT_DIR)
    dirs.update(glob.glob(os.path.join(parent, "output*")))
    return sorted(d for d in dirs if os.path.isdir(d))


def _candidates() -> Iterator[Tuple[str, bool]]:
    """(path, is_dir) for everything the cleanup may delete, before the age check."""
    for out in _output_dirs():
        clip_dir = os.path.join(out, "clips_src")
        if os.path.isdir(clip_dir):
            for name in os.listdir(clip_dir):
                p = os.path.join(clip_dir, name)
                if os.path.isfile(p):
                    yield p, False
        for name in os.listdir(out):
            p = os.path.join(out, name)
            if (name.startswith("source_") and not name.startswith("source_live_")
                    and name.lower().endswith(MEDIA_EXTS) and os.path.isfile(p)):
                yield p, False
    tmp = tempfile.gettempdir()
    for name in os.listdir(tmp):
        p = os.path.join(tmp, name)
        if name.startswith(TEMP_PREFIXES) and os.path.isdir(p):
            yield p, True


def _size(path: str, is_dir: bool) -> int:
    if not is_dir:
        return os.path.getsize(path)
    total = 0
    for root, _, files in os.walk(path):
        for f in files:
            try:
                total += os.path.getsize(os.path.join(root, f))
            except OSError:
                pass
    return total


def cleanup(days: float = CACHE_KEEP_DAYS, dry_run: bool = False) -> Tuple[int, int]:
    """Delete cache older than `days`. Returns (items deleted, bytes freed)."""
    if days <= 0:
        return 0, 0
    cutoff = time.time() - days * 86400
    count = freed = 0
    for path, is_dir in _candidates():
        try:
            if os.path.getmtime(path) >= cutoff:
                continue
            size = _size(path, is_dir)
            if not dry_run:
                if is_dir:
                    shutil.rmtree(path)
                else:
                    os.remove(path)
            count += 1
            freed += size
        except OSError:
            continue  # in use or already gone
    if count:
        verb = "would delete" if dry_run else "deleted"
        print(f"[cache] {verb} {count} cached items older than {days:g} days ({freed / 1e9:.2f} GB)", flush=True)
    return count, freed


if __name__ == "__main__":
    import sys

    cleanup(dry_run="--dry-run" in sys.argv)
