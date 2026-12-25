"""Edits the user's own long talking video: python tools/long_video.py <video or folder of clips> [--seconds 60] [--reference LINK] [--resume FILE]

A folder: its clips are joined in the order of their names, the first (when short) is the hook; a sound file in it is the cleaned voice.
Facts for the data cards and extra names come from the environment (LONG_FACTS, LONG_NAMES): free text, and one 'Name' or 'Name=link' per line."""
import argparse
import json
import os
import re
import shutil
import sys
import time

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
os.chdir(os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
for s in (sys.stdout, sys.stderr):
    if hasattr(s, "reconfigure"):
        s.reconfigure(encoding="utf-8", errors="replace")
from dotenv import load_dotenv  # noqa: E402

load_dotenv(os.path.join("..", ".env"))
load_dotenv(os.path.join("..", "..", "chappie", ".env"))  # a worktree beside the live copy uses its settings
NEED = 30 * 1024 ** 3  # a ten-minute video needs about 15 GB while it is made


def work_root() -> str:
    """Where the big working files go: the output folder, or the emptiest disk when that one is nearly full."""
    from shorts_generator.config import LOCAL_OUTPUT_DIR

    if shutil.disk_usage(os.path.splitdrive(LOCAL_OUTPUT_DIR)[0] + "\\").free >= NEED:
        return os.path.join(LOCAL_OUTPUT_DIR, "long")
    drives = [f"{d}:\\" for d in "CDEFGH" if os.path.isdir(f"{d}:\\")]
    best = max(drives, key=lambda d: shutil.disk_usage(d).free)
    if shutil.disk_usage(best).free < 12 * 1024 ** 3:
        raise SystemExit("FAILED: the long edit needs at least 12 GB of free disk space")
    return os.path.join(best, "chappie_work")


def tidy_up(work: str) -> None:
    """The big files of a finished video; the plan and the words stay."""
    for name in os.listdir(work):
        if re.fullmatch(r"(?:g_\d+|cap_\d+)\.mov(?:\.ok)?|part_\d+\.mp4|base\.mp4|final(?:_games)?\.mp4|(?:voice|sfx)\.wav", name):
            os.remove(os.path.join(work, name))
    shutil.rmtree(os.path.join(work, "pieces"), ignore_errors=True)


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("source")
    ap.add_argument("--seconds", type=float, default=None)
    ap.add_argument("--reference", default="")
    ap.add_argument("--resume", default="")
    a = ap.parse_args()
    from shorts_generator.local.long_edit import edit
    from shorts_generator.local.long_prep import prepare

    source = os.path.abspath(a.source)
    stem = re.sub(r"[^A-Za-z0-9 _-]+", "_", os.path.splitext(os.path.basename(source))[0]).strip(" ._")[:50] or "video"
    state = {}
    if a.resume and os.path.isfile(a.resume):
        with open(a.resume, encoding="utf-8") as f:
            state = json.load(f)
    if not state.get("work"):
        stamp = time.strftime("%Y%m%d_%H%M%S")
        root = os.path.abspath(os.path.expanduser(os.getenv("SHORTS_DIR") or os.path.join("~", "Videos", "Shorts")))
        state = {"work": os.path.join(work_root(), f"{stamp}_{stem}"), "run_dir": os.path.join(root, f"{stamp}_{stem}"), "done": {}, "highlights": [stem]}
    os.makedirs(state["work"], exist_ok=True)
    os.makedirs(state["run_dir"], exist_ok=True)
    if a.resume:
        os.makedirs(os.path.dirname(os.path.abspath(a.resume)), exist_ok=True)
        with open(a.resume, "w", encoding="utf-8") as f:
            json.dump(state, f, ensure_ascii=False)
    print(f"[long] working in {state['work']}", flush=True)
    try:
        prepare(source, state["work"], os.getenv("LONG_FACTS", ""), os.getenv("LONG_NAMES", ""), a.reference, a.seconds)
        last = edit(state["work"], a.seconds)
    except SystemExit as e:
        text = str(e.code)
        print(text if text.startswith("FAILED:") else "FAILED: " + text, flush=True)
        return 1
    except Exception as e:  # noqa: BLE001
        import traceback

        traceback.print_exc()
        print(f"FAILED: {str(e)[-300:]}", flush=True)
        return 1
    made, folder = [], os.path.dirname(last)
    plain, games = os.path.join(folder, "final.mp4"), os.path.join(folder, "final_games.mp4")
    for path, name in ((games, f"{stem}.mp4"), (plain, f"{stem}_no_game_sound.mp4")) if os.path.isfile(games) else ((plain, f"{stem}.mp4"),):
        made.append(os.path.join(state["run_dir"], name))
        shutil.copyfile(path, made[-1])
    tidy_up(folder)
    print("[long] progress 100", flush=True)
    print(f"Shorts folder: {state['run_dir']}")
    for path in made:
        print(f"clip: {path}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
