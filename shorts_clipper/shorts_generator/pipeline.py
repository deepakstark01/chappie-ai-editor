"""End-to-end orchestrator.

Two modes:
  * mode="api"              — MuAPI does download / transcribe / LLM / autocrop.
                              Fast, no local deps, pay-per-call.
  * mode="local"  (default) — yt-dlp + whisper.cpp + Ollama + ffmpeg/opencv.
                              Fully self-hosted and free; LLM_PROVIDER can also be
                              openai or gemini.
"""
import os
import re
import time
from pathlib import Path
from typing import Dict, List, Optional

from .clipper import crop_highlights
from .config import (
    FULL_VIDEO_MAX_SECONDS,
    LLM_PROVIDER,
    LOCAL_OUTPUT_DIR,
    SHORTS_DIR,
    SOURCE_HEIGHT,
    WHOLE_CLIP_MAX_SECONDS,
    CLIP_PAD_SECONDS,
    require_api_key,
    require_gemini_key,
    require_openai_key,
)
from .downloader import download_youtube
from .highlights import call_muapi_llm, get_highlights
from .transcriber import transcribe


def run_folder_name(title: str, section: Optional[str] = None) -> str:
    """Readable output folder: "2026-12-05 05-19 — <video title> [1h00-1h30]"."""
    title = re.sub(r'[\\/:*?"<>|\x00-\x1f]', " ", str(title or "shorts"))  # not allowed on Windows
    title = re.sub(r"^source_", "YouTube ", title)
    title = re.sub(r"\s+", " ", title).strip(" .") or "shorts"
    if len(title) > 70:
        title = title[:70].rsplit(" ", 1)[0].rstrip(" .,-|")
    label = ""
    if section:
        try:
            from .local.downloader import parse_section

            def hm(sec: float) -> str:
                h, m = int(sec // 3600), int(sec % 3600 // 60)
                return f"{h}h{m:02d}" if h else f"{m}m{int(sec % 60):02d}"

            a, b = parse_section(section)
            label = f" [{hm(a)}-{hm(b)}]"
        except Exception:
            label = ""
    return f"{time.strftime('%Y-%m-%d %H-%M')} — {title}{label}"


def demote_game_dialogue(transcript: Dict, highlights: List[Dict]) -> List[Dict]:
    """Clips that are mostly in-game NPC dialogue (not the streamer) drop to the bottom."""
    from .highlights import game_share

    out = []
    for h in highlights:
        share = game_share(transcript, float(h.get("start_time", 0)), float(h.get("end_time", 0)))
        if share > 0.4:
            print(f"[pipeline/local] skipping '{h.get('title')}': {share:.0%} game dialogue", flush=True)
            h = {**h, "score": int(h.get("score", 0)) - 100}
        out.append(h)
    return out


def _run_local(
    youtube_url: str,
    num_clips: int,
    aspect_ratio: str,
    download_format: str,
    language: Optional[str],
    section: Optional[str] = None,
    live_minutes: Optional[float] = None,
    crop_mode: Optional[str] = None,
    audio_first: bool = True,
    resume_file: Optional[str] = None,
) -> Dict:
    if os.getenv("RAW_PART", "") == "only":  # no shorts, just the picked part as it is
        from .local import raw_part

        return raw_part.only(youtube_url, section)
    from .local import editor, merge_shorts
    from .local.checkpoint import Checkpoint
    from .local.clipper import crop_highlights_local
    from .local.downloader import download_clip_ranges, job_channel, prepare_source
    from .local.llm import call_local_llm
    from .local.transcriber import _media_duration, transcribe_local

    saved = Checkpoint(resume_file)
    resuming = saved.load()
    if resuming:
        src = saved.data["src"]
        if src["kind"] == "video" and not os.path.isfile(src["video"]):
            raise RuntimeError(f"Cannot resume: the source video is gone ({src['video']})")
    elif merge_shorts.wanted():
        src = merge_shorts.build(merge_shorts.wanted(), download_format)
    else:
        src = prepare_source(
            youtube_url, fmt=download_format, section=section,
            live_minutes=live_minutes, audio_first=audio_first,
        )
    section = src.get("section", section)  # as corrected against the real length
    # Watermark "auto" = this job's own channel. channel.json may name an earlier or parallel job's channel,
    # so a local file (no channel known) gets no watermark instead of someone else's name.
    channel = saved.data.get("channel") if resuming else job_channel()
    if os.getenv("WATERMARK_TEXT", "auto").strip().lower() == "auto":
        os.environ["WATERMARK_TEXT"] = channel or "off"
    # What we transcribe: the audio file (YouTube, audio-first) or the video itself.
    media_path = src.get("audio") or src["video"]
    offset = float(src.get("offset", 0.0))  # where media_path starts in the original video
    name = Path(media_path).stem.replace(".audio", "")
    from .people import person_folder

    run_dir = saved.data["run_dir"] if resuming else os.path.join(
        person_folder(SHORTS_DIR, channel or os.environ.get("WATERMARK_TEXT")), run_folder_name(src.get("title") or name, section))

    if os.getenv("RAW_PART", "") == "also" and section and src.get("url"):
        from .local import raw_part

        try:  # the shorts are made even when this one fails
            raw_part.save(src["url"], section, os.path.join(run_dir, raw_part.file_name(os.path.basename(run_dir))))
        except Exception as e:
            print(f"[raw part] not saved: {e}", flush=True)

    def fetch_video_for(highlights: List[Dict]) -> List[Dict]:
        """Audio-first: download only the chosen ranges and point each highlight at its own clip file."""
        if src["kind"] != "audio":
            return highlights
        ranges = [
            (max(0.0, offset + h["start_time"] - CLIP_PAD_SECONDS), offset + h["end_time"] + CLIP_PAD_SECONDS)
            for h in highlights
        ]
        paths = download_clip_ranges(src["url"], src["id"], ranges, fmt=download_format)
        out = []
        for h, (rs, _re), path in zip(highlights, ranges, paths):
            abs_s, abs_e = offset + h["start_time"], offset + h["end_time"]
            item = {**h, "start_time": abs_s, "end_time": abs_e}
            if path:
                item.update({"_cut_source": path, "_cut_start": abs_s - rs, "_cut_end": abs_e - rs})
            else:
                item["_cut_error"] = "video download for this clip failed"
            out.append(item)
        return out

    def render(top: List[Dict]) -> List[Dict]:
        """Make the chosen shorts, leaving out the ones an earlier stopped run already finished."""
        done = saved.done
        todo = iter(fetch_video_for([h for i, h in enumerate(top, 1) if i not in done]))
        items = [h if i in done else next(todo) for i, h in enumerate(top, 1)]
        return crop_highlights_local(
            src.get("video"), items, aspect_ratio=aspect_ratio, out_dir=run_dir, crop_mode=crop_mode,
            language=language, done=done,
            on_done=lambda i, result: saved.finish(i, result, editor._COLD_OPEN_USED))

    if resuming:
        top = saved.data["highlights"]
        print(f"[resume] {len(saved.done)} of {len(top)} shorts are already made; going on with the rest", flush=True)
        editor._COLD_OPEN_USED = bool(saved.data.get("cold_open_used"))
        return {
            "mode": "local",
            "source_video_url": src.get("url") or media_path,
            "output_dir": run_dir,
            "transcript": None,
            "highlights": top,
            "shorts": render(top),
        }

    def choose(top: List[Dict]) -> List[Dict]:
        saved.begin(src, run_dir, top, channel)
        return render(top)

    # Short inputs (OBS replay-buffer saves, quick clips): the whole clip is the short.
    duration = _media_duration(media_path)
    if os.getenv("SHORTS_PICK", "").strip().lower() == "action":
        duration = 0  # action scan picks its own scenes, even from a short input
    full = os.getenv("FULL_VIDEO", "off").strip().lower() == "on"
    if full and duration > FULL_VIDEO_MAX_SECONDS + 1:
        raise RuntimeError(f"This video is {duration / 60:.1f} minutes long. The full edit without cuts takes up to "
                           f"{FULL_VIDEO_MAX_SECONDS / 60:.0f} minutes; use shorts for longer videos.")
    one = os.getenv("ONE_SHORT", "off").strip().lower() == "on"
    if full or (0 < duration <= WHOLE_CLIP_MAX_SECONDS and not one):
        print(
            f"[pipeline/local] input is {duration:.0f}s ({'full edit, no cuts' if full else 'short input'}) — "
            "reframing the whole clip as one short",
            flush=True,
        )
        whole = [{
            "title": src.get("title") or name,
            "start_time": 0.0,
            "end_time": duration,
            "score": None,
            "hook_sentence": "",
            "virality_reason": "whole clip (short input)",
        }]
        shorts = choose(whole)
        return {
            "mode": "local",
            "source_video_url": src.get("url") or media_path,
            "output_dir": run_dir,
            "transcript": None,
            "highlights": whole,
            "shorts": shorts,
        }

    if os.getenv("SHORTS_PICK", "").strip().lower() == "action":
        # Action scenes: Gemma watches the video for fights / gunfights / cutscenes; no transcript needed.
        from .local.action_scan import find_action_scenes
        from .local.downloader import parse_section

        span = parse_section(section) if src["kind"] == "audio" else None
        top = find_action_scenes(src, span, num_clips)
        if not top:
            raise RuntimeError("Gemma found no fight, gunfight or cutscene in this video.")
        print(f"[pipeline/local] cropping {len(top)} action scene(s)", flush=True)
        shorts = choose(top)
        return {
            "mode": "local",
            "source_video_url": src.get("url") or media_path,
            "output_dir": run_dir,
            "transcript": None,
            "highlights": top,
            "shorts": shorts,
        }

    if one:  # the best moments of this part, joined into one short
        from .local import one_short

        title, moments = one_short.pick(media_path, duration, language, call_local_llm)
        for m in moments:
            print(f"[one short] {offset + m['start']:.1f}s → {offset + m['end']:.1f}s  score={m['score']}  {m['why']}", flush=True)
        parts = fetch_video_for([{"start_time": m["start"], "end_time": m["end"]} for m in moments])
        cuts = [(p.get("_cut_source") or src.get("video"), p.get("_cut_start", p["start_time"]), p.get("_cut_end", p["end_time"]))
                for p in parts if not p.get("_cut_error")]
        if not cuts:
            raise RuntimeError("The video of the chosen moments could not be downloaded.")
        joined = one_short.join(cuts, f"one_{name}_{time.strftime('%H%M%S')}")
        length = _media_duration(joined)
        print(f"[one short] {len(cuts)} moments joined: {length:.0f}s", flush=True)
        # from here on it is a video of its own (a resumed run goes on with it too)
        src = {"kind": "video", "video": joined, "url": src.get("url"), "title": src.get("title"), "section": section}
        whole = [{"title": title or src.get("title") or name, "start_time": 0.0, "end_time": length,
                  "score": max(m["score"] for m in moments), "hook_sentence": "", "virality_reason": "best moments of the picked part"}]
        return {
            "mode": "local",
            "source_video_url": src.get("url") or media_path,
            "output_dir": run_dir,
            "transcript": None,
            "highlights": whole,
            "shorts": choose(whole),
        }

    transcript = transcribe_local(media_path, language=language)
    if not transcript["segments"]:
        raise RuntimeError(
            "Whisper produced no segments. The video may have no detectable speech."
        )

    highlights_result = get_highlights(transcript, num_clips=num_clips, llm_fn=call_local_llm)
    all_highlights: List[Dict] = highlights_result.get("highlights", [])
    if not all_highlights:
        raise RuntimeError("Highlight generator returned zero clips.")

    all_highlights = demote_game_dialogue(transcript, all_highlights)
    top = sorted(all_highlights, key=lambda h: int(h.get("score", 0)), reverse=True)[:num_clips]
    print(f"[pipeline/local] cropping {len(top)} of {len(all_highlights)} candidates", flush=True)

    shorts = choose(top)

    return {
        "mode": "local",
        "source_video_url": src.get("url") or media_path,
        "output_dir": run_dir,
        "transcript": transcript,
        "highlights": all_highlights,
        "shorts": shorts,
    }


def _run_api(
    youtube_url: str,
    num_clips: int,
    aspect_ratio: str,
    download_format: str,
    language: Optional[str],
) -> Dict:
    source_url = download_youtube(youtube_url, fmt=download_format)

    transcript = transcribe(source_url, language=language)
    if not transcript["segments"]:
        raise RuntimeError(
            "Whisper produced no segments. The video may have no detectable speech."
        )

    highlights_result = get_highlights(transcript, num_clips=num_clips, llm_fn=call_muapi_llm)
    all_highlights: List[Dict] = highlights_result.get("highlights", [])
    if not all_highlights:
        raise RuntimeError("Highlight generator returned zero clips.")

    top = sorted(all_highlights, key=lambda h: int(h.get("score", 0)), reverse=True)[:num_clips]
    print(f"[pipeline] cropping {len(top)} of {len(all_highlights)} candidates", flush=True)

    shorts = crop_highlights(source_url, top, aspect_ratio=aspect_ratio)

    return {
        "mode": "api",
        "source_video_url": source_url,
        "transcript": transcript,
        "highlights": all_highlights,
        "shorts": shorts,
    }


def generate_shorts(
    youtube_url: str,
    num_clips: int = 3,
    aspect_ratio: str = "9:16",
    download_format: str = SOURCE_HEIGHT,
    language: Optional[str] = None,
    mode: str = "local",
    section: Optional[str] = None,
    live_minutes: Optional[float] = None,
    crop_mode: Optional[str] = None,
    audio_first: bool = True,
    resume_file: Optional[str] = None,
) -> Dict:
    """Run the full pipeline and return a structured result.

    Args:
        youtube_url: source URL.
        num_clips: how many shorts to render.
        aspect_ratio: e.g. "9:16", "1:1".
        download_format: source height ("720" / "1080" / "1440"); default SOURCE_HEIGHT.
        language: ISO-639-1 to force Whisper language detection.
        mode: "api" (default, MuAPI) or "local" (yt-dlp + faster-whisper +
            OpenAI or Gemini + ffmpeg).
        resume_file: local mode saves its progress here; when the file already exists the run goes on from it.

    Returns:
        {
          "mode": "api" | "local",
          "source_video_url": str,   # hosted URL (api) or local path (local)
          "transcript": {...},
          "highlights": [...],       # all candidates ranked
          "shorts": [...],           # top `num_clips` with clip_url / local path
        }
    """
    mode = (mode or "local").lower()
    if mode == "local":
        provider = (LLM_PROVIDER or "ollama").strip().lower()
        if provider == "ollama":
            from .local.llm import check_ollama

            check_ollama()
        elif provider == "openai":
            require_openai_key()
        elif provider == "gemini":
            require_gemini_key()
        else:
            raise RuntimeError(
                f"Unknown LLM_PROVIDER={provider!r}. Use 'ollama', 'openai' or 'gemini'."
            )
        return _run_local(
            youtube_url, num_clips, aspect_ratio, download_format, language,
            section=section, live_minutes=live_minutes, crop_mode=crop_mode,
            audio_first=audio_first, resume_file=resume_file,
        )
    if mode == "api":
        require_api_key()
        return _run_api(youtube_url, num_clips, aspect_ratio, download_format, language)
    raise ValueError(f"Unknown mode: {mode!r}. Use 'api' or 'local'.")
