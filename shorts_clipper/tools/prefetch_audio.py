"""Download a queued job's source audio ahead of time (the web queue runs this while another job renders).

Usage: python tools/prefetch_audio.py <youtube url> [section]
Only the audio that prepare_source would fetch first; a stream that is live or upcoming is skipped (that
would mean recording it now). Local files need nothing. The job itself later finds the cached audio."""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from shorts_generator.local import downloader  # noqa: E402


def main() -> int:
    if len(sys.argv) < 2:
        print(__doc__)
        return 2
    url, section = sys.argv[1], (sys.argv[2] if len(sys.argv) > 2 and sys.argv[2] else None)
    if downloader._resolve_local_path(url):
        print("[prefetch] local file, nothing to download", flush=True)
        return 0
    yt_dlp = downloader._import_ytdlp()
    with yt_dlp.YoutubeDL({"quiet": True, "no_warnings": True, "noplaylist": True, **downloader._js_opts()}) as ydl:
        info = ydl.extract_info(downloader.validate_youtube_url(url), download=False)
    status = info.get("live_status") or ("is_live" if info.get("is_live") else "not_live")
    if status in ("is_live", "is_upcoming"):
        print(f"[prefetch] {status}: skipped (the job records it when it runs)", flush=True)
        return 0
    got = downloader.prepare_source(url, section=section)
    print(f"[prefetch] audio ready: {got.get('audio') or got.get('video')}", flush=True)
    return 0


if __name__ == "__main__":
    sys.exit(main())
