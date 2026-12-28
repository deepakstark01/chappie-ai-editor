"""CLI entry point.

Usage:
    # YouTube video / ended live stream (VOD) / stream that is live right now
    python main.py "https://www.youtube.com/watch?v=..." --num-clips 3

    # Only part of a long stream
    python main.py "https://www.youtube.com/watch?v=..." --section 2:00:00-3:00:00

    # Local recording (OBS recording, any mp4/mkv)
    python main.py "D:\\Videos\\stream.mkv"

    # Watch the OBS replay-buffer / recording folder and auto-make shorts
    python main.py --watch "C:\\Users\\me\\Videos"
"""
import argparse
import json
import os
import sys
import time

# Windows uses 'charmap' by default, which can't encode Unicode characters
# like →. Reconfigure stdout/stderr to UTF-8 so output works on all platforms.
if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
if hasattr(sys.stderr, "reconfigure"):
    sys.stderr.reconfigure(encoding="utf-8", errors="replace")

from tools import style_ref


def _reference(argv: list) -> dict:
    """--reference URL: the style of that short as editor settings. Runs before the editor is loaded, because
    its settings are read when it loads. {} without a reference."""
    if "--reference" not in argv[:-1]:
        return {}
    try:
        crop = argv[argv.index("--crop") + 1] if "--crop" in argv[:-1] else ""
        look = style_ref.profile(argv[argv.index("--reference") + 1])
        env = style_ref.edit_env(look, not crop.startswith("face"))
        env.update(style_ref.design_env(look))  # Video edit: Gemma designs from this
        print(f"[reference] cards like '{env['STYLE_CARDS']}', a cut every {env['STYLE_PACE']} s, {style_ref.look_text(look)[:600]}", flush=True)
    except Exception as e:  # noqa: BLE001 - Chappie web shows this line
        print(f"FAILED: {e}", flush=True)
        sys.exit(1)
    os.environ.update(env)
    return env


REFERENCE = _reference(sys.argv) if __name__ == "__main__" else {}

from shorts_generator import generate_shorts
from shorts_generator.config import SOURCE_HEIGHT

VIDEO_EXTS = {".mp4", ".mkv", ".mov", ".flv", ".ts", ".webm"}


def _print_result(result: dict) -> None:
    print("\n" + "=" * 72)
    print(f"Mode:          {result.get('mode')}")
    print(f"Source video:  {result['source_video_url']}")
    if result.get("output_dir"):
        print(f"Shorts folder: {result['output_dir']}")
    print(f"Highlights:    {len(result['highlights'])} candidates → kept top {len(result['shorts'])}")
    print("=" * 72)
    for i, s in enumerate(result["shorts"], 1):
        print(f"\n#{i}  score={s.get('score')}  {s.get('start_time'):.1f}s → {s.get('end_time'):.1f}s")
        print(f"     title:  {s.get('title')}")
        if s.get("hook_sentence"):
            print(f"     hook:   {s.get('hook_sentence')}")
        if s.get("clip_url"):
            print(f"     clip:   {s['clip_url']}")
        else:
            print(f"     clip:   FAILED ({s.get('error')})")


def _run_one(source: str, args) -> dict:
    result = generate_shorts(
        youtube_url=source,
        num_clips=args.num_clips,
        aspect_ratio=args.aspect_ratio,
        download_format=args.format or SOURCE_HEIGHT,
        language=args.language,
        mode=args.mode,
        section=args.section,
        live_minutes=args.live_minutes,
        crop_mode=args.crop,
        audio_first=not args.full_download,
        resume_file=args.resume,
    )
    _print_result(result)
    return result


def _watch(folder: str, args) -> int:
    """Poll a folder (OBS replay buffer / recordings) and process each new video once it's finished writing."""
    folder = os.path.abspath(os.path.expanduser(folder))
    if not os.path.isdir(folder):
        print(f"Watch folder does not exist: {folder}", file=sys.stderr)
        return 1

    def videos():
        return {
            os.path.join(folder, name)
            for name in os.listdir(folder)
            if os.path.splitext(name)[1].lower() in VIDEO_EXTS
        }

    seen = videos()  # ignore whatever is already there
    sizes: dict = {}
    print(f"[watch] watching {folder} for new recordings / replay saves (Ctrl+C to stop)", flush=True)
    try:
        while True:
            for path in sorted(videos() - seen):
                try:
                    size = os.path.getsize(path)
                except OSError:
                    continue
                # Finished = size unchanged across two polls and non-trivial.
                if sizes.get(path) == size and size > 100_000:
                    seen.add(path)
                    sizes.pop(path, None)
                    print(f"\n[watch] new video: {path}", flush=True)
                    try:
                        _run_one(path, args)
                    except Exception as e:
                        print(f"[watch] FAILED on {path}: {e}", file=sys.stderr, flush=True)
                    print(f"\n[watch] waiting for the next video in {folder}", flush=True)
                else:
                    sizes[path] = size
            time.sleep(args.watch_interval)
    except KeyboardInterrupt:
        print("\n[watch] stopped", flush=True)
    return 0


def main() -> int:
    parser = argparse.ArgumentParser(description="AI YouTube Shorts Generator (local Ollama + whisper.cpp)")
    parser.add_argument("url", nargs="?", help="YouTube URL (video, ended or live stream), file:// URL, or local file path")
    parser.add_argument(
        "--mode",
        choices=["api", "local"],
        default="local",
        help="local (default: yt-dlp + whisper.cpp + Ollama + ffmpeg, free) or api (MuAPI, paid).",
    )
    parser.add_argument("--num-clips", type=int, default=3, help="How many shorts to render (default: 3)")
    parser.add_argument("--aspect-ratio", default="9:16", help="Output aspect ratio (default: 9:16)")
    parser.add_argument("--format", default=None, help="Source download height: 720 / 1080 / 1440 / 2160 (default: SOURCE_HEIGHT or 1440)")
    parser.add_argument("--language", default=None, help="Force Whisper language code, e.g. 'hi' or 'en' (default: auto-detect)")
    parser.add_argument("--section", default=None, help="Only use part of a YouTube video, e.g. 1:00:00-1:45:00")
    parser.add_argument("--live-minutes", type=float, default=None, help="If the link is live right now, record this many minutes (default: LIVE_RECORD_MINUTES or 20)")
    parser.add_argument("--full-download", action="store_true", help="YouTube: download the whole video first (default: audio first, then only the chosen clips)")
    parser.add_argument("--no-edit", action="store_true", help="Plain cut + crop only (no captions, hook, zoom, music)")
    parser.add_argument("--crop", choices=["auto", "auto-pro", "auto-full", "auto-clean", "stack", "blur", "center", "face", "face-clean", "action", "raw", "pro", "face-pro", "action-pro", "clean"], default=None, help="Layout: auto-pro = pro; clean = captions + effects only, talking head or gaming found by itself; pro = Pro edit, talking head or gaming found by itself; face-pro = Pro edit for a talking head (b-roll, stickers and memes clear of the face); action-pro = action scenes with the Pro edit; raw = the chosen moments cut out in the original frame, no captions or effects, for manual editing; action = gaming, Gemma watches the video and clips only fist fights, gunfights and cutscenes (facecam on top like auto, same look); auto (default) = facecam on top + gameplay below if a webcam overlay is found, else blur; gaming uses the fun look (captions, keyword pop-ups, emoji bursts, stickers, screen effects; no cards); auto-full = the same plus cards; auto-clean = captions + effects only (no keyword pop-ups, emoji, stickers or cards); blur = full frame on blurred background; center; face = follow speaker; face-clean = follow speaker, only captions, hook, zoom, sound and face effects (no keyword pop-ups, emoji, stickers or cards)")
    parser.add_argument("--full", action="store_true", help="Edit the whole video as one short, nothing cut out (up to 3 minutes)")
    parser.add_argument("--one-short", action="store_true", help="Join the most entertaining moments of the video or --section (up to 20 minutes) into one short of 20-60 s")
    parser.add_argument("--raw-part", action="store_true", help="Also save the --section itself: horizontal, best quality, no captions or crop")
    parser.add_argument("--raw-only", action="store_true", help="Only save the --section itself like that, no shorts")
    parser.add_argument("--watch", default=None, metavar="FOLDER", help="Watch a folder (OBS replay buffer / recordings) and make shorts from every new video")
    parser.add_argument("--watch-interval", type=float, default=3.0, help="Seconds between folder checks in --watch mode")
    parser.add_argument("--style", choices=["auto", "hype", "meme", "clean"], default=None, help="Editing style tadka: clean (default) | auto (Gemma picks per short) | hype | meme")
    parser.add_argument("--broll", nargs="*", default=None, metavar="WHAT", help='Talking head: cut in footage of what the speaker names, found on YouTube. Give searches or YouTube links (a link may carry &t=45 = start there) to use only those, e.g. --broll "https://youtu.be/ID?t=40" "Wolverine PS5 gameplay trailer"')
    parser.add_argument("--summary-words", action="store_true", help="Big-word effects may sum up the point in 1-2 words instead of using only spoken words")
    parser.add_argument("--fix", default=None, metavar="PAIRS", help='Correct misheard words in the captions: "heard=meant; heard two=meant two" (same number of words on both sides)')
    parser.add_argument("--watermark", default=None, help="Channel handle for the watermark, e.g. @bishakhaplays (default: the YouTube link's own channel; none for a local file)")
    parser.add_argument("--hook", default=None, help='Hook title for every short, e.g. "Today Livestream Analysis" (default: the highlight title, or one Gemma writes from the words)')
    parser.add_argument("--reference", default=None, metavar="URL", help="YouTube Short / Instagram Reel whose look to follow (captions, colours, emoji, memes, cards, energy); not used with --crop raw")
    parser.add_argument("--resume", default=None, metavar="FILE", help="Save the run's progress in this file; if it already exists, go on from there and skip the shorts that are done")
    parser.add_argument("--output-json", default=None, help="Write the full result JSON to this path")
    args = parser.parse_args()
    # Gaming (facecam) and action scenes use the fun look: stickers, emoji bursts and keyword pop-ups, no cards.
    # "auto-full" adds the cards, "auto-clean" is captions + effects only.
    gaming = args.crop in ("auto", "action") or (args.crop is None and os.getenv("CROP_MODE", "auto").strip().lower() == "auto")
    if gaming and not os.getenv("EDIT_LOOK"):
        os.environ["EDIT_LOOK"] = "fun"
    # "auto-pro" = Pro edit v1: the fun look plus cold open + rewind, loop ending, per-emotion SFX pack, meme
    # cutaways, caption emphasis and varied motion-graphics themes. The other looks
    # keep the earlier edit (a setting in the environment still wins).
    if args.full:
        os.environ["FULL_VIDEO"] = "on"
    if args.raw_only or args.raw_part:
        os.environ["RAW_PART"] = "only" if args.raw_only else "also"
    if args.one_short:
        os.environ["ONE_SHORT"] = "on"
    # "auto-pro" looks at each short: a talking head gets the scenes, captions and b-roll of the Video edit, a stream the gaming edit.
    if args.crop in ("auto-pro", "pro", "face-pro", "action-pro"):
        if args.crop in ("auto-pro", "pro", "face-pro"):  # b-roll only shows on a talking head
            os.environ.setdefault("SHORTS_BROLL", "on")
        args.crop = {"face-pro": "face", "action-pro": "action"}.get(args.crop, "pro")
        os.environ["EDIT_LOOK"] = "fun"
        os.environ["PRO_EDIT"] = "on"
        for flag in ("COLD_OPEN", "LOOP_END", "SFX_PACK", "MEME_CUTAWAYS", "CAPTION_EMPHASIS"):
            os.environ.setdefault(flag, "on")
    else:
        os.environ.setdefault("PRO_EDIT", "off")
    if args.crop == "clean":
        args.crop = "pro"  # only the finding of the video type; PRO_EDIT stays off
        os.environ["EDIT_LOOK"] = "clean"
    if args.crop in ("auto-full", "auto-clean"):
        os.environ["EDIT_LOOK"] = "full" if args.crop == "auto-full" else "clean"
        args.crop = "auto"
    if args.crop == "action":
        args.crop = "auto"
        os.environ["SHORTS_PICK"] = "action"
        if not args.style and os.environ.get("EDIT_LOOK") != "clean":
            args.style = "hype"  # the clean look stays simple: captions + effects, no comic bursts / cards
    if args.crop == "face-clean":
        args.crop = "face"
        os.environ["EDIT_LOOK"] = "clean"
    if args.style:
        os.environ["SHORTS_STYLE"] = args.style
    if args.broll is not None:
        os.environ["SHORTS_BROLL"] = "on"
        if args.broll:
            os.environ["BROLL_QUERY"] = "||".join(b.strip() for b in args.broll)
    if args.summary_words:
        os.environ["FX_TEXT"] = "summary"
    if args.fix:
        os.environ["CAPTION_FIX"] = args.fix
    if args.watermark:
        os.environ["WATERMARK_TEXT"] = args.watermark.strip()
    if args.hook:
        os.environ["HOOK_TEXT"] = args.hook.strip()

    os.environ.update(REFERENCE)  # a reference wins over the look of the video type

    try:  # old download cache / temp folders: never let cleanup stop a job
        from shorts_generator.local.cache_cleanup import cleanup

        cleanup()
    except Exception as e:
        print(f"[cache] cleanup skipped: {e}", flush=True)

    if args.no_edit:
        import shorts_generator.config as cfg

        cfg.EDIT_ENABLED = False
    if args.watch:
        args.resume = None  # one file is one run
        return _watch(args.watch, args)
    if not args.url:
        parser.error("give a URL / file path, or --watch FOLDER")

    try:
        result = _run_one(args.url, args)
    except Exception as e:
        print(f"\nFAILED: {e}", file=sys.stderr)
        return 1

    if args.output_json:
        with open(args.output_json, "w", encoding="utf-8") as f:
            json.dump(result, f, indent=2, ensure_ascii=False)
        print(f"\nFull JSON written to {args.output_json}")

    return 0


if __name__ == "__main__":
    sys.exit(main())
