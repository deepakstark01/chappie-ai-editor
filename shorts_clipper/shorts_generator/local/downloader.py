"""Local YouTube download via yt-dlp.

Returns a local mp4 path so the rest of the local pipeline can read it
directly off disk.
"""
import json
import os
import re
import subprocess
import time
from pathlib import Path
from urllib.parse import parse_qs, unquote, urlparse
from typing import Dict, List, Optional, Tuple

from ..config import AUDIO_BITRATE, LIVE_RECORD_MINUTES, LOCAL_OUTPUT_DIR, SOURCE_HEIGHT
from ..url_validation import validate_youtube_url


def _import_ytdlp():
    try:
        import yt_dlp  # type: ignore
    except ImportError as e:
        raise RuntimeError(
            "yt-dlp is required for --mode local. Install it with:\n"
            "    pip install -r requirements-local.txt"
        ) from e
    return yt_dlp


def _format_for(fmt: str) -> str:
    """Map '720' / '1080' / '1440' to a yt-dlp format selector (best video at or below that height).

    AV1 is skipped: OpenCV (facecam detection) can't always decode it; VP9/H.264 give the same quality."""
    try:
        height = int(fmt)
    except ValueError:
        height = int(SOURCE_HEIGHT)
    return (
        f"bestvideo[height<={height}][vcodec!^=av01]+bestaudio/"
        f"bestvideo[height<={height}]+bestaudio/"
        f"best[height<={height}]/best"
    )


def _js_opts() -> Dict:
    """Let yt-dlp solve YouTube's JS challenges (deno if installed, else Node.js); without it formats go missing.
    YTDLP_COOKIES_BROWSER (firefox, or firefox:<profile name or folder>) sends that browser's YouTube login,
    for the "not a bot" check."""
    opts: Dict = {"js_runtimes": {"deno": {}, "node": {}}}
    browser, _, profile = os.getenv("YTDLP_COOKIES_BROWSER", "").strip().partition(":")
    if browser.strip():
        opts["cookiesfrombrowser"] = (browser.strip().lower(), profile.strip() or None, None, None)
    return opts


# Highest resolution, then frame rate, then bitrate (YouTube's HLS renditions often carry 3x the bits).
FORMAT_SORT = ["res", "fps", "tbr"]


def _section_encode_args() -> Dict[str, List[str]]:
    """yt-dlp re-encodes a section to cut on exact frames; without this it uses ffmpeg's defaults (crf 23)."""
    return {"ffmpeg_o": ["-c:v", "libx264", "-preset", "fast", "-crf", "12", "-pix_fmt", "yuv420p",
                         "-c:a", "aac", "-b:a", AUDIO_BITRATE]}


CHANNEL_FILE = "channel.json"
_job_channel: Optional[str] = None  # the channel of the link this run is clipping


def remember_channel(info: Dict, out_dir: Optional[str] = None) -> Optional[str]:
    """Save the video's channel handle (e.g. "@Name") so the watermark can use it."""
    global _job_channel
    _job_channel = None
    handle = str(info.get("uploader_id") or info.get("channel_handle") or "").strip()
    if handle and not handle.startswith("@"):
        handle = ""  # old-style channel ids (UC...) are not readable as a watermark
    handle = handle or ("@" + "".join(str(info.get("channel") or info.get("uploader") or "").split()))
    if len(handle) < 2:
        return None
    _job_channel = handle
    try:
        path = os.path.join(os.path.abspath(os.path.expanduser(out_dir or LOCAL_OUTPUT_DIR)), CHANNEL_FILE)
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, "w", encoding="utf-8") as f:
            json.dump({"handle": handle, "name": info.get("channel") or info.get("uploader") or ""}, f, ensure_ascii=False)
    except OSError:
        pass
    return handle


def job_channel() -> Optional[str]:
    """The channel of this run's own link; None for a local file. Never an earlier job's channel."""
    return _job_channel


def remembered_channel(out_dir: Optional[str] = None) -> Optional[str]:
    path = os.path.join(os.path.abspath(os.path.expanduser(out_dir or LOCAL_OUTPUT_DIR)), CHANNEL_FILE)
    try:
        with open(path, encoding="utf-8") as f:
            return json.load(f).get("handle") or None
    except (OSError, ValueError):
        return None


def _extract_youtube_video_id(source: str) -> Optional[str]:
    """Best-effort extraction of a YouTube video id from a URL."""
    parsed = urlparse(source)
    host = (parsed.hostname or "").lower()

    if host == "youtu.be":
        video_id = parsed.path.lstrip("/").split("/", 1)[0]
        return video_id or None

    if host in ("youtube.com", "www.youtube.com", "m.youtube.com", "music.youtube.com"):
        if parsed.path.startswith("/watch"):
            qs = parse_qs(parsed.query)
            video_id = qs.get("v", [""])[0]
            return video_id or None
        match = re.search(r"/(?:shorts|embed|live)/([^/?#&]+)", parsed.path)
        if match:
            return match.group(1)

    return None


def _resolve_local_path(source: str) -> Optional[str]:
    """Return a local filesystem path if the input already points at one."""
    parsed = urlparse(source)
    if parsed.scheme == "file":
        raw_path = unquote(parsed.path)
        if parsed.netloc and parsed.netloc not in ("", "localhost"):
            raw_path = f"//{parsed.netloc}{raw_path}"
        candidate = Path(raw_path).expanduser()
        if candidate.exists() and candidate.is_file():
            return str(candidate.resolve())
        raise RuntimeError(f"Local file URL does not exist: {source}")

    if parsed.scheme in ("http", "https"):
        return None

    candidate = Path(source).expanduser()
    if candidate.exists() and candidate.is_file():
        return str(candidate.resolve())

    if any(sep in source for sep in (os.sep, "/")) or source.startswith("~") or source.startswith("."):
        raise RuntimeError(f"Local file path does not exist: {source}")

    return None


def _existing_download(out_dir: str, video_id: str) -> Optional[str]:
    """Return a cached download path if we already have this YouTube id."""
    for ext in (".mp4", ".mkv", ".webm"):
        candidate = os.path.join(out_dir, f"source_{video_id}{ext}")
        if os.path.exists(candidate):
            return candidate
    return None


def parse_timestamp(value: str) -> float:
    """'1:30:05' / '90:05' / '5405' / '5405.5' → seconds."""
    value = value.strip()
    parts = value.split(":")
    if not 1 <= len(parts) <= 3:
        raise ValueError(f"Invalid timestamp: {value!r}")
    seconds = 0.0
    for part in parts:
        seconds = seconds * 60 + float(part)
    return seconds


def parse_section(section: Optional[str]) -> Optional[Tuple[float, float]]:
    """'1:00:00-1:45:00' → (3600.0, 6300.0)."""
    if not section:
        return None
    try:
        start_raw, end_raw = section.split("-", 1)
        start, end = parse_timestamp(start_raw), parse_timestamp(end_raw)
    except ValueError as e:
        raise ValueError(f"--section must look like 1:00:00-1:45:00, got {section!r}") from e
    if end <= start:
        raise ValueError(f"--section end must be after start, got {section!r}")
    return start, end


def fit_section(section: Optional[str], duration: Optional[float]) -> Optional[str]:
    """The asked part, checked against the video's real length.

    '34:00:00-44:00:00' on a 2 hour video can only mean minutes 34 to 44; an end past the video stops at its end.
    """
    span = parse_section(section)
    if not span or not duration:
        return section
    if span[0] >= duration:
        parts = [x.strip().split(":") for x in section.split("-", 1)]
        if all(len(x) == 3 and float(x[2]) == 0 for x in parts):
            short = "-".join(":".join(x[:2]) for x in parts)
            if parse_section(short)[0] < duration:
                print(f"[section] {section} is past the end of the video; reading it as minutes: {short}", flush=True)
                return fit_section(short, duration)
        h, m, x = int(duration // 3600), int(duration % 3600 // 60), int(duration % 60)
        raise ValueError(f"The part {section} is outside the video, which is only {h}:{m:02d}:{x:02d} long. "
                         "Write it as hours:minutes:seconds, for example 0:34:00-0:44:00.")
    if span[1] > duration:
        return f"{section.split('-', 1)[0].strip()}-{int(duration)}"
    return section


def _pick_live_hls_url(info: Dict, fmt: str) -> Tuple[str, Dict[str, str]]:
    """Pick a muxed (video+audio) HLS rendition of a live stream at or below the target height."""
    try:
        max_h = int(fmt)
    except ValueError:
        max_h = int(SOURCE_HEIGHT)
    candidates = [
        f for f in info.get("formats") or []
        if str(f.get("protocol", "")).startswith("m3u8")
        and f.get("vcodec") not in (None, "none")
        and f.get("acodec") not in (None, "none")
        and f.get("url")
    ]
    if not candidates:
        raise RuntimeError("No HLS (video+audio) format found for this live stream.")
    under = [f for f in candidates if (f.get("height") or 0) <= max_h]
    chosen = max(under or candidates, key=lambda f: ((f.get("height") or 0), (f.get("tbr") or 0)))
    headers = chosen.get("http_headers") or info.get("http_headers") or {}
    print(f"[download/live] using {chosen.get('height')}p HLS rendition (format {chosen.get('format_id')})", flush=True)
    return chosen["url"], headers


def _record_live(info: Dict, fmt: str, out_dir: str, minutes: float) -> str:
    """Record `minutes` of a stream that is live right now, starting at the live edge."""
    url, headers = _pick_live_hls_url(info, fmt)
    stamp = time.strftime("%Y%m%d_%H%M%S")
    out_path = os.path.join(out_dir, f"source_live_{info.get('id', 'stream')}_{stamp}.mp4")
    seconds = int(minutes * 60)
    header_blob = "".join(f"{k}: {v}\r\n" for k, v in headers.items())
    cmd = ["ffmpeg", "-y", "-loglevel", "error", "-stats"]
    if header_blob:
        cmd += ["-headers", header_blob]
    cmd += ["-i", url, "-t", str(seconds), "-c", "copy", "-bsf:a", "aac_adtstoasc", out_path]
    print(
        f"[download/live] '{info.get('title', '')}' is LIVE — recording the next "
        f"{minutes:g} min (press Ctrl+C to stop early and use what was recorded)",
        flush=True,
    )
    try:
        subprocess.run(cmd, check=True)
    except KeyboardInterrupt:
        print("\n[download/live] recording stopped early", flush=True)
        time.sleep(1)  # let ffmpeg finalize the file
    if not os.path.exists(out_path) or os.path.getsize(out_path) < 100_000:
        raise RuntimeError("Live recording produced no usable video.")
    print(f"[download/live] recorded: {out_path}", flush=True)
    return out_path


def download_youtube_local(
    video_url: str,
    fmt: str = SOURCE_HEIGHT,
    out_dir: Optional[str] = None,
    section: Optional[str] = None,
    live_minutes: Optional[float] = None,
) -> str:
    """Download a remote URL (VOD, ended or still-live stream) or return a local file path unchanged.

    section:      "1:00:00-1:45:00" — only download that part of a VOD.
    live_minutes: how long to record when the link is live right now.
    """
    local_path = _resolve_local_path(video_url)
    if local_path:
        print(f"[download/local] using local file: {local_path}", flush=True)
        return local_path

    video_url = validate_youtube_url(video_url)
    span = parse_section(section)

    yt_dlp = _import_ytdlp()
    out_dir = os.path.abspath(os.path.expanduser(out_dir or LOCAL_OUTPUT_DIR))
    os.makedirs(out_dir, exist_ok=True)

    # Ask YouTube what this link is before downloading: live now / ended stream / normal video.
    with yt_dlp.YoutubeDL({"quiet": True, "no_warnings": True, "noplaylist": True, **_js_opts()}) as ydl:
        info = ydl.extract_info(video_url, download=False)
    remember_channel(info, out_dir)
    live_status = info.get("live_status") or ("is_live" if info.get("is_live") else "not_live")
    if live_status == "is_upcoming":
        raise RuntimeError("This live stream hasn't started yet.")
    if live_status == "is_live":
        return _record_live(info, fmt, out_dir, live_minutes or LIVE_RECORD_MINUTES)
    if live_status in ("was_live", "post_live"):
        print("[download/local] stream has ended — downloading the recording (VOD)", flush=True)
    section = fit_section(section, info.get("duration"))
    span = parse_section(section)

    video_id = info.get("id") or _extract_youtube_video_id(video_url)
    suffix = f"_{int(span[0])}-{int(span[1])}" if span else ""
    if video_id:
        cached = _existing_download(out_dir, f"{video_id}{suffix}")
        if cached:
            print(f"[download/local] reusing cached download: {cached}", flush=True)
            return cached

    print(f"[download/local] {video_url} @ {fmt}p → {out_dir}/", flush=True)
    ydl_opts = {
        "format": _format_for(fmt),
        "format_sort": FORMAT_SORT,
        "outtmpl": os.path.join(out_dir, f"source_%(id)s{suffix}.%(ext)s"),
        "merge_output_format": "mp4",
        "quiet": True,
        "no_warnings": True,
        "noprogress": False,
        "noplaylist": True,
    }
    if span:
        from yt_dlp.utils import download_range_func  # type: ignore

        print(f"[download/local] only downloading {section}", flush=True)
        ydl_opts["download_ranges"] = download_range_func(None, [span])
        ydl_opts["force_keyframes_at_cuts"] = True
        ydl_opts["external_downloader_args"] = _section_encode_args()

    with yt_dlp.YoutubeDL({**ydl_opts, **_js_opts()}) as ydl:
        info = ydl.extract_info(video_url, download=True)
        path = ydl.prepare_filename(info)
        # merge_output_format may rename the extension after merge
        if not os.path.exists(path):
            stem, _ = os.path.splitext(path)
            for ext in (".mp4", ".mkv", ".webm"):
                if os.path.exists(stem + ext):
                    path = stem + ext
                    break

    print(f"[download/local] ready: {path}", flush=True)
    return path


# ---------------------------------------------------------------------------
# Audio-first flow for YouTube links:
#   1. download only the audio (~50 MB/hour instead of ~1 GB/hour of video)
#   2. transcribe + pick highlights from the audio
#   3. download video for just the chosen clip ranges
# ---------------------------------------------------------------------------

def prepare_source(
    video_url: str,
    fmt: str = SOURCE_HEIGHT,
    out_dir: Optional[str] = None,
    section: Optional[str] = None,
    live_minutes: Optional[float] = None,
    audio_first: bool = True,
) -> Dict:
    """Decide how to fetch the input.

    Returns one of:
      {"kind": "video", "video": <local video path>}        local file, live recording, or full download
      {"kind": "audio", "audio": <local audio path>, "url": ..., "id": ...,
       "offset": <seconds the audio starts at in the original video>, "title": ...}
    """
    local_path = _resolve_local_path(video_url)
    if local_path:
        print(f"[download/local] using local file: {local_path}", flush=True)
        return {"kind": "video", "video": local_path}

    if not audio_first:
        return {"kind": "video", "video": download_youtube_local(
            video_url, fmt=fmt, out_dir=out_dir, section=section, live_minutes=live_minutes)}

    video_url = validate_youtube_url(video_url)
    span = parse_section(section)
    yt_dlp = _import_ytdlp()
    out_dir = os.path.abspath(os.path.expanduser(out_dir or LOCAL_OUTPUT_DIR))
    os.makedirs(out_dir, exist_ok=True)

    with yt_dlp.YoutubeDL({"quiet": True, "no_warnings": True, "noplaylist": True, **_js_opts()}) as ydl:
        info = ydl.extract_info(video_url, download=False)
    remember_channel(info, out_dir)
    live_status = info.get("live_status") or ("is_live" if info.get("is_live") else "not_live")
    if live_status == "is_upcoming":
        raise RuntimeError("This live stream hasn't started yet.")
    if live_status == "is_live":
        # Still live: there is nothing to pre-scan, record from the live edge.
        return {"kind": "video", "video": _record_live(info, fmt, out_dir, live_minutes or LIVE_RECORD_MINUTES)}

    section = fit_section(section, info.get("duration"))
    span = parse_section(section)
    video_id = info.get("id") or _extract_youtube_video_id(video_url) or "video"
    suffix = f"_{int(span[0])}-{int(span[1])}" if span else ""
    base = os.path.join(out_dir, f"source_{video_id}{suffix}.audio")
    result = {
        "kind": "audio", "url": video_url, "id": video_id, "title": info.get("title") or video_id,
        "offset": span[0] if span else 0.0, "duration": info.get("duration") or 0, "section": section,
    }

    for ext in (".m4a", ".webm", ".opus", ".mp3"):
        if os.path.exists(base + ext) and os.path.getsize(base + ext) < MIN_CLIP_BYTES:
            os.remove(base + ext)  # an empty shell from a failed section download
        if os.path.exists(base + ext):
            print(f"[download/audio] reusing cached audio: {base + ext}", flush=True)
            return {**result, "audio": base + ext}
    if span:
        # Live-stream archives give an empty file for a section download; cut it from the whole
        # audio instead (already cached from an earlier run, or downloaded once now).
        full = os.path.join(out_dir, f"source_{video_id}.audio")
        whole = next((full + e for e in (".m4a", ".webm", ".opus", ".mp3") if _usable(full + e)), None)
        if not whole and live_status == "post_live":
            print("[download/audio] live archive: downloading the whole audio, then cutting the section", flush=True)
            with yt_dlp.YoutubeDL({"format": "bestaudio[ext=m4a]/bestaudio", "outtmpl": full + ".%(ext)s",
                                   "quiet": True, "no_warnings": True, "noplaylist": True, **_js_opts()}) as ydl:
                ydl.download([video_url])
            whole = next((full + e for e in (".m4a", ".webm", ".opus", ".mp3") if _usable(full + e)), None)
        if whole:
            ext = os.path.splitext(whole)[1]
            subprocess.run(["ffmpeg", "-nostdin", "-v", "error", "-y", "-ss", str(span[0]), "-to", str(span[1]),
                            "-i", whole, "-c", "copy", base + ext], check=True)
            print(f"[download/audio] cut {section} from the cached whole audio", flush=True)
            return {**result, "audio": base + ext}

    what = f"{section} of " if span else ""
    hours = (span[1] - span[0]) / 3600 if span else (info.get("duration") or 0) / 3600
    print(f"[download/audio] downloading audio only ({what}{hours:.1f} h) — video comes later, only for the chosen clips", flush=True)
    ydl_opts = {
        "format": "bestaudio[ext=m4a]/bestaudio",
        "outtmpl": base + ".%(ext)s",
        "quiet": True, "no_warnings": True, "noprogress": False, "noplaylist": True,
    }
    if span:
        from yt_dlp.utils import download_range_func  # type: ignore

        ydl_opts["download_ranges"] = download_range_func(None, [span])
    with yt_dlp.YoutubeDL({**ydl_opts, **_js_opts()}) as ydl:
        ydl.download([video_url])

    for ext in (".m4a", ".webm", ".opus", ".mp3", ".mp4"):
        if os.path.exists(base + ext):
            size_mb = os.path.getsize(base + ext) / 1e6
            print(f"[download/audio] ready: {base + ext} ({size_mb:.0f} MB)", flush=True)
            return {**result, "audio": base + ext}
    raise RuntimeError("Audio download finished but no file was found.")


MIN_CLIP_BYTES = 50_000  # a failed section download leaves a ~260-byte mp4 shell


def _usable(path: Optional[str]) -> bool:
    return bool(path) and os.path.isfile(path) and os.path.getsize(path) >= MIN_CLIP_BYTES


def _probe_start(path: str) -> float:
    out = subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format=start_time", "-of", "csv=p=0", path],
                         capture_output=True, text=True).stdout.strip()
    try:
        return float(out)
    except ValueError:
        return 0.0


def _pick_fragmented(info: Dict, height: int) -> Tuple[Optional[Dict], Optional[Dict]]:
    """Best video (≤ height, no AV1) and audio among formats served as numbered 1-s fragments (sq=N)."""
    frag = [f for f in info.get("formats") or [] if f.get("fragments") and "sq=" in str(f["fragments"][0].get("url", ""))]
    vids = [f for f in frag if f.get("vcodec") not in (None, "none") and (f.get("height") or 0) <= height
            and not str(f.get("vcodec")).startswith("av01")]
    auds = [f for f in frag if f.get("vcodec") in (None, "none") and f.get("acodec") not in (None, "none")]
    best_v = max(vids, key=lambda f: (f.get("height") or 0, f.get("fps") or 0, f.get("tbr") or 0), default=None)
    best_a = max(auds, key=lambda f: f.get("tbr") or 0, default=None)
    return best_v, best_a


def _fetch_fragments(ydl, fmt: Dict, first: int, last: int, path: str) -> None:
    """Download fragments first..last (inclusive) in parallel and concatenate them in order.

    YouTube live-archive fragments each carry their own headers, so plain concatenation plays."""
    from concurrent.futures import ThreadPoolExecutor
    from yt_dlp.networking import Request  # type: ignore

    frags = fmt["fragments"]
    headers = fmt.get("http_headers") or {}

    def get(sq: int) -> bytes:
        for attempt in range(4):
            try:
                return ydl.urlopen(Request(frags[sq]["url"], headers=headers)).read()
            except Exception:
                if attempt == 3:
                    raise
                time.sleep(1.5 * (attempt + 1))
        return b""

    with ThreadPoolExecutor(8) as pool, open(path, "wb") as fh:
        for chunk in pool.map(get, range(first, last + 1)):
            fh.write(chunk)


def _download_fragment_ranges(ydl, info: Dict, ranges: List[Tuple[float, float]], paths: List[str],
                              height: int) -> None:
    """Live-stream archives (live_status post_live): YouTube serves only 1-s DASH fragments, which
    ffmpeg can't seek in, so yt-dlp's section download writes empty files. Fetch just the fragments
    each range needs, then cut + merge frame-exactly with ffmpeg."""
    v, a = _pick_fragmented(info, height)
    if not v or not a:
        raise RuntimeError("no fragmented video+audio formats")
    n = len(v["fragments"])
    frag_len = float(info.get("duration") or n) / n
    print(f"[download/clips] live archive: fetching 1-s fragments ({v.get('height')}p{v.get('fps') or ''} "
          f"{v.get('vcodec', '').split('.')[0]} + audio)", flush=True)
    for (s, e), out in zip(ranges, paths):
        if _usable(out):
            continue
        first = max(0, int(s / frag_len) - 1)
        last = min(n - 1, int(e / frag_len) + 1)
        vtmp, atmp = out + ".v.part", out + ".a.part"
        try:
            _fetch_fragments(ydl, v, first, min(last, len(v["fragments"]) - 1), vtmp)
            _fetch_fragments(ydl, a, first, min(last, len(a["fragments"]) - 1), atmp)
            cmd = ["ffmpeg", "-y", "-v", "error",
                   "-ss", f"{max(0.0, s - _probe_start(vtmp)):.3f}", "-i", vtmp,
                   "-ss", f"{max(0.0, s - _probe_start(atmp)):.3f}", "-i", atmp,
                   "-t", f"{e - s:.3f}", "-map", "0:v:0", "-map", "1:a:0",
                   *_section_encode_args()["ffmpeg_o"], "-movflags", "+faststart", out]
            proc = subprocess.run(cmd, capture_output=True, text=True)
            if proc.returncode != 0 or not _usable(out):
                raise RuntimeError((proc.stderr or "empty output").strip()[-300:])
            print(f"[download/clips] {int(s)}-{int(e)}s ok ({os.path.getsize(out) / 1e6:.0f} MB)", flush=True)
        except Exception as ex:
            print(f"[download/clips] {int(s)}-{int(e)}s failed: {ex}", flush=True)
            if os.path.exists(out):
                os.remove(out)
        finally:
            for t in (vtmp, atmp):
                if os.path.exists(t):
                    os.remove(t)


def download_clip_ranges(
    video_url: str,
    video_id: str,
    ranges: List[Tuple[float, float]],
    fmt: str = SOURCE_HEIGHT,
    out_dir: Optional[str] = None,
) -> List[Optional[str]]:
    """Download video for each (start, end) range of a YouTube video, in one yt-dlp session.

    Returns local paths in the same order (None where a range failed).
    """
    yt_dlp = _import_ytdlp()
    from yt_dlp.utils import download_range_func  # type: ignore

    out_dir = os.path.abspath(os.path.expanduser(out_dir or LOCAL_OUTPUT_DIR))
    clip_dir = os.path.join(out_dir, "clips_src")
    os.makedirs(clip_dir, exist_ok=True)

    def path_for(s: float, e: float) -> str:
        return os.path.join(clip_dir, f"clip_{video_id}_{int(s)}-{int(e)}_{fmt}p.mp4")

    for s, e in ranges:  # an empty shell from an earlier failed run must not count as cached
        p = path_for(s, e)
        if os.path.exists(p) and not _usable(p):
            os.remove(p)

    todo = [(s, e) for s, e in ranges if not os.path.exists(path_for(s, e))]
    if todo:
        total = sum(e - s for s, e in todo)
        print(f"[download/clips] downloading video for {len(todo)} clip(s), {total / 60:.1f} min total", flush=True)
        try:
            height = int(fmt)
        except ValueError:
            height = int(SOURCE_HEIGHT)
        with yt_dlp.YoutubeDL({"quiet": True, "no_warnings": True, "noplaylist": True, **_js_opts()}) as ydl:
            info = ydl.extract_info(video_url, download=False)
            if info.get("live_status") == "post_live" and _pick_fragmented(info, height)[0]:
                try:
                    _download_fragment_ranges(ydl, info, todo, [path_for(s, e) for s, e in todo], height)
                except Exception as ex:
                    print(f"[download/clips] fragment download failed ({ex}); trying yt-dlp sections", flush=True)
        todo = [(s, e) for s, e in todo if not _usable(path_for(s, e))]
    if todo:
        ydl_opts = {
            "format": _format_for(fmt),
            "outtmpl": os.path.join(clip_dir, f"clip_%(id)s_%(section_start)d-%(section_end)d_{fmt}p.%(ext)s"),
            "merge_output_format": "mp4",
            "download_ranges": download_range_func(None, todo),
            "format_sort": FORMAT_SORT,
            "force_keyframes_at_cuts": True,  # frame-accurate starts
            "external_downloader_args": _section_encode_args(),
            "quiet": True, "no_warnings": True, "noprogress": True, "noplaylist": True, **_js_opts(),
        }
        try:
            with yt_dlp.YoutubeDL(ydl_opts) as ydl:
                ydl.download([video_url])
        except Exception as e:
            print(f"[download/clips] some clip downloads failed: {e}", flush=True)

    paths: List[Optional[str]] = []
    for s, e in ranges:
        p = path_for(s, e)
        if not os.path.exists(p):
            # yt-dlp may round section_start/end differently or pick another container
            stem = os.path.join(clip_dir, f"clip_{video_id}_{int(s)}-")
            match = [
                os.path.join(clip_dir, n) for n in os.listdir(clip_dir)
                if os.path.join(clip_dir, n).startswith(stem)
                and os.path.splitext(n)[0].endswith(f"_{fmt}p")
                and os.path.splitext(n)[1] in (".mp4", ".mkv", ".webm")
            ]
            p = match[0] if match else None
        if p and not _usable(p):
            print(f"[download/clips] {int(s)}-{int(e)}s: download came back empty", flush=True)
            os.remove(p)
            p = None
        paths.append(p)
    return paths
