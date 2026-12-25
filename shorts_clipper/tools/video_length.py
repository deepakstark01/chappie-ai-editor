"""Title and length of a YouTube link, for the web form's part slider.

    python tools/video_length.py <link>     -> last line: {"title": ..., "seconds": ..., "live": ...}
"""
import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from shorts_generator.local.downloader import _import_ytdlp, _js_opts  # noqa: E402


def main() -> None:
    opts = {"quiet": True, "no_warnings": True, "noplaylist": True, "skip_download": True, **_js_opts()}
    with _import_ytdlp().YoutubeDL(opts) as ydl:
        info = ydl.extract_info(sys.argv[1], download=False, process=False)  # no formats needed: quicker
    print(json.dumps({"title": info.get("title") or "", "seconds": int(info.get("duration") or 0),
                      "live": info.get("live_status") in ("is_live", "is_upcoming")}))


if __name__ == "__main__":
    main()
