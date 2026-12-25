"""Local transcription via whisper.cpp (default) or faster-whisper.

Reads a local media file and returns the same shape the highlight generator
expects: {duration, segments[start, end, text]}.
"""
import json
import os
import re
import subprocess
import tempfile
import time
from pathlib import Path
from typing import Dict, Optional

from ..config import LOCAL_OUTPUT_DIR, LOCAL_WHISPER_DEVICE, LOCAL_WHISPER_MODEL


def _transcript_cache_path(media_path: str) -> Path:
    """Return the .srt cache path for a media file."""
    cache_dir = Path(LOCAL_OUTPUT_DIR)
    cache_dir.mkdir(parents=True, exist_ok=True)
    return cache_dir / (Path(media_path).stem + ".srt")


def _format_srt_timestamp(seconds: float) -> str:
    total_ms = max(0, int(round(seconds * 1000)))
    ms = total_ms % 1000
    total_s = total_ms // 1000
    s = total_s % 60
    total_m = total_s // 60
    m = total_m % 60
    h = total_m // 60
    return f"{h:02d}:{m:02d}:{s:02d},{ms:03d}"


def _parse_srt_timestamp(value: str) -> float:
    match = re.fullmatch(r"(\d{2}):(\d{2}):(\d{2}),(\d{3})", value.strip())
    if not match:
        raise ValueError(f"Invalid SRT timestamp: {value!r}")
    hours, minutes, seconds, millis = map(int, match.groups())
    return hours * 3600 + minutes * 60 + seconds + (millis / 1000.0)


def _write_srt_cache(media_path: str, transcript: Dict) -> Path:
    cache_path = _transcript_cache_path(media_path)
    lines = []
    for idx, segment in enumerate(transcript.get("segments", []), start=1):
        start = _format_srt_timestamp(float(segment["start"]))
        end = _format_srt_timestamp(float(segment["end"]))
        text = str(segment.get("text", "")).strip().replace("\r", "").replace("\n", " ")
        lines.append(str(idx))
        lines.append(f"{start} --> {end}")
        lines.append(text)
        lines.append("")

    cache_path.write_text("\n".join(lines), encoding="utf-8")
    return cache_path


def _load_srt_cache(cache_path: Path) -> Dict:
    content = cache_path.read_text(encoding="utf-8-sig").strip()
    if not content:
        return {"duration": 0.0, "segments": []}

    segments = []
    for block in re.split(r"\n\s*\n", content):
        lines = [line.strip("\ufeff") for line in block.splitlines() if line.strip()]
        if not lines:
            continue
        if "-->" not in lines[0] and len(lines) > 1 and "-->" in lines[1]:
            lines = lines[1:]
        if not lines or "-->" not in lines[0]:
            continue
        start_raw, end_raw = [part.strip() for part in lines[0].split("-->", 1)]
        text = "\n".join(lines[1:]).strip()
        segments.append(
            {
                "start": _parse_srt_timestamp(start_raw),
                "end": _parse_srt_timestamp(end_raw),
                "text": text,
            }
        )

    duration = segments[-1]["end"] if segments else 0.0
    return {"duration": duration, "segments": segments}


def _resolve_device() -> str:
    if LOCAL_WHISPER_DEVICE != "auto":
        return LOCAL_WHISPER_DEVICE
    try:
        import torch  # type: ignore
        if torch.cuda.is_available():
            # Test that CUDA actually works (catches missing cuBLAS/cuDNN libs)
            torch.zeros(1, device="cuda")
            return "cuda"
    except (ImportError, OSError, RuntimeError):
        pass
    return "cpu"


def _is_loop(text: str) -> bool:
    """Whisper hallucination: the same 1-3 words repeated over and over."""
    words = re.findall(r"\w+", text.lower())
    if len(words) < 12:
        return False
    return len(set(words)) / len(words) < 0.25


def clean_segments(transcript: Dict) -> Dict:
    """Remove whisper repetition loops and exact back-to-back duplicate lines."""
    out, prev = [], None
    for seg in transcript.get("segments", []):
        text = str(seg.get("text", "")).strip()
        if not text or _is_loop(text) or text == prev:
            continue
        out.append(seg)
        prev = text
    dropped = len(transcript.get("segments", [])) - len(out)
    if dropped:
        print(f"[transcribe/local] dropped {dropped} repeated/hallucinated segment(s)", flush=True)
    return {**transcript, "segments": out}


def transcribe_local(media_path: str, language: Optional[str] = None) -> Dict:
    """Run faster-whisper on a local file path, caching the result as .srt."""
    from .clipper import known_words

    segments: List[Dict] = []
    for w in known_words(media_path):  # a video the long edit made: its checked words, nothing to listen to again
        last = segments[-1] if segments else None
        if last and w["start"] - last["end"] < 0.6 and len(last["text"].split()) < 14:
            last.update(end=w["end"], text=last["text"] + " " + w["word"].strip())
        else:
            segments.append({"start": w["start"], "end": w["end"], "text": w["word"].strip()})
    if segments:
        print(f"[transcribe/local] {len(segments)} segments from the checked words of this video", flush=True)
        return {"duration": _media_duration(media_path), "segments": segments}
    cache_path = _transcript_cache_path(media_path)
    if cache_path.exists():
        source_mtime = os.path.getmtime(media_path)
        cache_mtime = cache_path.stat().st_mtime
        if cache_mtime >= source_mtime:
            print(f"[transcribe/local] reusing cached transcript: {cache_path}", flush=True)
            cached = _load_srt_cache(cache_path)
            # Treat empty cache as invalid (likely from a failed/partial run) — delete and re-transcribe
            if not cached["segments"] or cached["duration"] <= 0.0:
                print(f"[transcribe/local] cache is empty/invalid, deleting: {cache_path}", flush=True)
                cache_path.unlink(missing_ok=True)
            else:
                print(
                    f"[transcribe/local] {len(cached['segments'])} cached segments, "
                    f"{cached['duration']:.0f}s of audio",
                    flush=True,
                )
                return clean_segments(cached)

    from ..config import WHISPER_BACKEND

    if WHISPER_BACKEND in ("whispercpp", "whisper.cpp", "whisper-cpp"):
        transcript = _transcribe_whisper_cpp(media_path, language)
    elif WHISPER_BACKEND in ("faster-whisper", "faster_whisper", "fasterwhisper"):
        transcript = _transcribe_faster_whisper(media_path, language)
    else:
        raise RuntimeError(
            f"Unknown WHISPER_BACKEND={WHISPER_BACKEND!r}. Use 'whispercpp' or 'faster-whisper'."
        )

    print(
        f"[transcribe/local] {len(transcript['segments'])} segments, "
        f"{transcript['duration']:.0f}s of audio",
        flush=True,
    )
    cache_path = _write_srt_cache(media_path, transcript)
    print(f"[transcribe/local] wrote cache: {cache_path}", flush=True)
    return clean_segments(transcript)


def _media_duration(media_path: str) -> float:
    """Duration in seconds via ffprobe (0.0 if it can't be read)."""
    try:
        out = subprocess.run(
            [
                "ffprobe", "-v", "error", "-show_entries", "format=duration",
                "-of", "default=noprint_wrappers=1:nokey=1", media_path,
            ],
            capture_output=True, text=True, check=True,
        ).stdout.strip()
        return float(out)
    except (subprocess.CalledProcessError, ValueError, FileNotFoundError):
        return 0.0


def _transcribe_whisper_cpp(media_path: str, language: Optional[str]) -> Dict:
    """Run the whisper.cpp CLI (Vulkan build uses the AMD GPU) and parse its JSON output."""
    from ..config import (
        WHISPER_CPP_BIN,
        WHISPER_CPP_MODEL,
        WHISPER_CPP_THREADS,
        WHISPER_CPP_VAD_MODEL,
        WHISPER_LANGUAGE,
    )

    if not os.path.isfile(WHISPER_CPP_BIN):
        raise RuntimeError(
            f"whisper.cpp binary not found at {WHISPER_CPP_BIN}. Build it (see "
            "tools/whisper.cpp/build-vulkan.bat) or set WHISPER_CPP_BIN in .env."
        )
    if not os.path.isfile(WHISPER_CPP_MODEL):
        raise RuntimeError(
            f"whisper.cpp model not found at {WHISPER_CPP_MODEL}. Download a ggml model or "
            "set WHISPER_CPP_MODEL in .env."
        )

    duration = _media_duration(media_path)
    with tempfile.TemporaryDirectory(prefix="whispercpp_") as tmp:
        wav_path = os.path.join(tmp, "audio.wav")
        out_base = os.path.join(tmp, "transcript")
        print("[transcribe/local] extracting 16 kHz mono audio", flush=True)
        subprocess.run(
            [
                "ffmpeg", "-y", "-loglevel", "error", "-i", media_path,
                "-vn", "-ac", "1", "-ar", "16000", "-c:a", "pcm_s16le", wav_path,
            ],
            check=True,
        )

        language = language or WHISPER_LANGUAGE or "auto"
        cmd = [
            WHISPER_CPP_BIN,
            "-m", WHISPER_CPP_MODEL,
            "-f", wav_path,
            "-l", language,
            "-t", str(WHISPER_CPP_THREADS),
            # No carried-over context: stops the "same line repeated forever" hallucination loops.
            "-mc", "0",
            # Short segments, split on word boundaries → precise clip start/end points.
            "-ml", "80", "-sow",
            "-oj", "-of", out_base,
            "-np",
        ]
        if os.path.isfile(WHISPER_CPP_VAD_MODEL):
            # Only transcribe speech: skips music/game-audio-only stretches (fewer hallucinations, faster).
            cmd += [
                "--vad", "-vm", WHISPER_CPP_VAD_MODEL,
                "-vsd", "300", "-vp", "200", "-vmsd", "15",
            ]
        print(
            f"[transcribe/local] whisper.cpp (GPU) model={os.path.basename(WHISPER_CPP_MODEL)} "
            f"lang={language} vad={'on' if '--vad' in cmd else 'off'} "
            f"({duration / 60:.1f} min of audio)...",
            flush=True,
        )
        started = time.time()
        proc = subprocess.run(cmd, stdout=subprocess.DEVNULL, stderr=subprocess.PIPE)
        if proc.returncode != 0:
            tail = proc.stderr.decode("utf-8", errors="replace").strip().splitlines()[-15:]
            raise RuntimeError("whisper.cpp failed:\n" + "\n".join(tail))
        print(f"[transcribe/local] done in {time.time() - started:.0f}s", flush=True)

        with open(out_base + ".json", "r", encoding="utf-8", errors="replace") as f:
            data = json.load(f)

    segments = []
    for item in data.get("transcription", []):
        offsets = item.get("offsets") or {}
        text = (item.get("text") or "").strip()
        if not text or text in ("[BLANK_AUDIO]", "[Music]", "(music)"):
            continue
        segments.append({
            "start": float(offsets.get("from", 0)) / 1000.0,
            "end": float(offsets.get("to", 0)) / 1000.0,
            "text": text,
        })

    duration = duration or (segments[-1]["end"] if segments else 0.0)
    return {"duration": duration, "segments": segments}


def _transcribe_faster_whisper(media_path: str, language: Optional[str]) -> Dict:
    try:
        from faster_whisper import WhisperModel  # type: ignore
    except ImportError as e:
        raise RuntimeError(
            "faster-whisper is required for --mode local. Install it with:\n"
            "    pip install -r requirements-local.txt"
        ) from e

    device = _resolve_device()
    compute_type = "float16" if device == "cuda" else "int8"
    print(f"[transcribe/local] faster-whisper model={LOCAL_WHISPER_MODEL} device={device}", flush=True)

    from ..config import LOCAL_WHISPER_VAD_FILTER, LOCAL_WHISPER_VAD_PARAMETERS

    model = WhisperModel(LOCAL_WHISPER_MODEL, device=device, compute_type=compute_type)

    transcribe_kwargs = {
        "audio": media_path,
        "language": language,
        "beam_size": 5,
        "condition_on_previous_text": False,
    }
    if LOCAL_WHISPER_VAD_FILTER:
        transcribe_kwargs["vad_filter"] = True
        transcribe_kwargs["vad_parameters"] = LOCAL_WHISPER_VAD_PARAMETERS
    else:
        transcribe_kwargs["vad_filter"] = False

    segments_iter, info = model.transcribe(**transcribe_kwargs)

    segments = []
    for s in segments_iter:
        segments.append({
            "start": float(s.start),
            "end": float(s.end),
            "text": (s.text or "").strip(),
        })

    duration = float(getattr(info, "duration", 0.0)) or (segments[-1]["end"] if segments else 0.0)
    return {"duration": duration, "segments": segments}
