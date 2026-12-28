"""The picked part of a link as it is: wide, best quality, no captions, no crop, no AI (main.py --raw-part / --raw-only)."""
import os
import shutil
from typing import Dict, Optional

from ..config import LOCAL_OUTPUT_DIR, SHORTS_DIR, video_encode_args
from . import downloader as dl

HEIGHT = 2160  # the best the video has, up to 4K


def file_name(folder_name: str) -> str:
    """"2026-12-28 10-30 — Title [1h00-1h05]" -> "Horizontal 1h00-1h05.mp4": short, as Windows paths end at 260 letters."""
    part = folder_name.rsplit("[", 1)[-1].rstrip("]") if folder_name.endswith("]") else ""
    return f"Horizontal {part}".strip() + ".mp4"


def save(url: str, section: str, out: str, info: Optional[Dict] = None) -> str:
    """Download only `section` of the video to `out`, cut on the exact frames. Returns `out`."""
    if dl._usable(out):  # a resumed run
        print("[raw part] already saved", flush=True)
        return out
    yt_dlp = dl._import_ytdlp()
    from yt_dlp.utils import download_range_func  # type: ignore

    quiet = {"quiet": True, "no_warnings": True, "noprogress": True, "noplaylist": True, **dl._js_opts()}
    folder = os.path.join(os.path.abspath(os.path.expanduser(LOCAL_OUTPUT_DIR)), "clips_src")
    os.makedirs(folder, exist_ok=True)
    os.makedirs(os.path.dirname(out), exist_ok=True)
    with yt_dlp.YoutubeDL(quiet) as ydl:
        info = info or ydl.extract_info(url, download=False)
        start, end = dl.parse_section(dl.fit_section(section, info.get("duration")))
        stem = f"raw_{info['id']}_{int(start)}-{int(end)}_{os.getpid()}"
        made = os.path.join(folder, stem + ".mp4")
        print(f"[raw part] saving {(end - start) / 60:.1f} min as a horizontal video", flush=True)
        try:
            if info.get("live_status") == "post_live" and dl._pick_fragmented(info, HEIGHT)[0]:
                dl._download_fragment_ranges(ydl, info, [(start, end)], [made], HEIGHT)
            if not dl._usable(made):
                with yt_dlp.YoutubeDL({
                    **quiet, "format": dl._format_for(str(HEIGHT)), "format_sort": dl.FORMAT_SORT,
                    "outtmpl": os.path.join(folder, stem + ".%(ext)s"), "merge_output_format": "mp4",
                    "download_ranges": download_range_func(None, [(start, end)]), "force_keyframes_at_cuts": True,
                    "external_downloader_args": {"ffmpeg_o": [*video_encode_args("16"), "-c:a", "aac", "-b:a", "256k", "-movflags", "+faststart"]},
                }) as part:
                    part.download([url])
            if not dl._usable(made):
                raise RuntimeError("the download came back empty")
            shutil.move(made, out + ".cut.mp4")  # the page leaves half-made "x.mp4.cut.mp4" files out
            os.replace(out + ".cut.mp4", out)
        finally:
            for n in os.listdir(folder):
                if n.startswith(stem):
                    os.remove(os.path.join(folder, n))
    print(f"[raw part] saved ({os.path.getsize(out) / 1e6:.0f} MB)", flush=True)
    return out


def only(url: str, section: Optional[str]) -> Dict:
    """Just the part, no shorts: a run of its own."""
    from ..people import person_folder
    from ..pipeline import run_folder_name

    if dl._resolve_local_path(url) or not section:
        raise RuntimeError("The horizontal video needs a YouTube link and a picked part.")
    url = dl.validate_youtube_url(url)
    with dl._import_ytdlp().YoutubeDL({"quiet": True, "no_warnings": True, "noplaylist": True, **dl._js_opts()}) as ydl:
        info = ydl.extract_info(url, download=False)
    if info.get("live_status") in ("is_live", "is_upcoming"):
        raise RuntimeError("The stream is still live: a part can be saved once it has ended.")
    section = dl.fit_section(section, info.get("duration"))
    channel = dl.remember_channel(info)
    name = run_folder_name(info.get("title") or info["id"], section)
    run_dir = os.path.join(person_folder(SHORTS_DIR, channel or os.environ.get("WATERMARK_TEXT")), name)
    out = save(url, section, os.path.join(run_dir, file_name(name)), info)
    start, end = dl.parse_section(section)
    item = {"title": info.get("title") or "", "score": None, "start_time": start, "end_time": end, "clip_url": out}
    return {"mode": "local", "source_video_url": url, "output_dir": run_dir, "transcript": None, "highlights": [item], "shorts": [item]}
