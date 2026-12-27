import os
import re
from urllib.parse import urlsplit

from dotenv import load_dotenv

load_dotenv()

MUAPI_API_KEY = os.getenv("MUAPI_API_KEY", "").strip()


def _muapi_base_url() -> str:
    value = os.getenv("MUAPI_BASE_URL", "https://api.muapi.ai/api/v1").strip().rstrip("/")
    try:
        parsed = urlsplit(value)
        host = parsed.hostname
        # Accessing .port also validates malformed port numbers.
        port = parsed.port
    except ValueError as exc:
        raise RuntimeError("MUAPI_BASE_URL must be a valid HTTPS URL.") from exc

    if (
        parsed.scheme.lower() != "https"
        or not host
        or parsed.username is not None
        or parsed.password is not None
        or parsed.query
        or parsed.fragment
        or port not in (None, 443)
    ):
        raise RuntimeError(
            "MUAPI_BASE_URL must be an HTTPS URL without credentials, query, fragment, "
            "or a non-standard port."
        )

    if host.lower() != "api.muapi.ai":
        raise RuntimeError(
            f"MUAPI_BASE_URL host {host!r} is not allowed. Requests include MUAPI_API_KEY; "
            "the host must be api.muapi.ai."
        )
    return value


MUAPI_BASE_URL = _muapi_base_url()

POLL_INTERVAL_SECONDS = float(os.getenv("MUAPI_POLL_INTERVAL", "5"))
POLL_TIMEOUT_SECONDS = float(os.getenv("MUAPI_POLL_TIMEOUT", "600"))

# Local-mode (--mode local) settings — only consulted when running offline.
OPENAI_API_KEY = os.getenv("OPENAI_API_KEY", "").strip()
OPENAI_MODEL = os.getenv("OPENAI_MODEL", "gpt-4o-mini")
GEMINI_API_KEY = os.getenv("GEMINI_API_KEY", "").strip()
GEMINI_MODEL = os.getenv("GEMINI_MODEL", "gemini-2.5-flash")
LLM_PROVIDER = os.getenv("LLM_PROVIDER", "ollama").strip().lower()

# Ollama (LLM_PROVIDER=ollama) — fully local, free.
OLLAMA_BASE_URL = os.getenv("OLLAMA_BASE_URL", "http://localhost:11434").strip().rstrip("/")
OLLAMA_MODEL = os.getenv("OLLAMA_MODEL", "gemma4:12b").strip()
OLLAMA_NUM_CTX = int(os.getenv("OLLAMA_NUM_CTX", "32768"))
OLLAMA_TIMEOUT = float(os.getenv("OLLAMA_TIMEOUT", "900"))

# Transcription backend for --mode local:
#   whispercpp     — whisper.cpp CLI (Vulkan build runs on AMD / any GPU)
#   faster-whisper — CTranslate2 (GPU only on NVIDIA CUDA, else CPU)
WHISPER_BACKEND = os.getenv("WHISPER_BACKEND", "whispercpp").strip().lower()
WHISPER_CPP_BIN = os.path.expanduser(
    os.getenv("WHISPER_CPP_BIN", r"~/tools/whisper.cpp/build/bin/whisper-cli.exe").strip()
)
WHISPER_CPP_MODEL = os.path.expanduser(
    os.getenv("WHISPER_CPP_MODEL", r"~/tools/whisper.cpp/models/ggml-large-v3-turbo-q5_0.bin").strip()
)
# Optional second model for the caption words of gameplay shorts: a Whisper trained on Hindi-English speech
# that writes Roman Hinglish itself (Oriserve Whisper-Hindi2Hinglish-Apex, ggml). Used only if the file is there.
WHISPER_CPP_CAPTION_MODEL = os.path.expanduser(
    os.getenv("WHISPER_CPP_CAPTION_MODEL", r"~/tools/whisper.cpp/models/ggml-apex-hinglish-q8_0.bin").strip()
)
# Which Whisper the caption model is built on (for exact word times): large.v3.turbo | large.v3 | large.v2 | "" = off
WHISPER_CPP_CAPTION_DTW = os.getenv("WHISPER_CPP_CAPTION_DTW", "large.v3.turbo").strip()
# Second opinion on gameplay caption words: a second Hinglish Whisper hears every piece too; where the two
# disagree the word is in doubt. off | hide (doubtful words are not shown) | gemma (Gemma listens to the
# piece too: two of the three must agree on the word, otherwise it is not shown).
CAPTION_CHECK = os.getenv("CAPTION_CHECK", "hide").strip().lower()
WHISPER_CPP_CHECK_MODEL = os.path.expanduser(
    os.getenv("WHISPER_CPP_CHECK_MODEL", r"~/tools/whisper.cpp/models/ggml-hindi2hinglish-prime-q8_0.bin").strip()
)
WHISPER_CPP_CHECK_DTW = os.getenv("WHISPER_CPP_CHECK_DTW", "large.v3").strip()
CAPTION_CHECK_LLM = os.getenv("CAPTION_CHECK_LLM", "").strip()  # Ollama model that can hear audio; "" = OLLAMA_MODEL
# Where the caption model drops a line, this one fills in (full large-v3 hears noisy speech better than the
# turbo model, 4x slower: fine for a few seconds of a short). Falls back to WHISPER_CPP_MODEL if the file is missing.
WHISPER_CPP_FALLBACK_MODEL = os.path.expanduser(
    os.getenv("WHISPER_CPP_FALLBACK_MODEL", r"~/tools/whisper.cpp/models/ggml-large-v3.bin").strip()
)
WHISPER_CPP_VAD_MODEL = os.path.expanduser(
    os.getenv("WHISPER_CPP_VAD_MODEL", r"~/tools/whisper.cpp/models/ggml-silero-v5.1.2.bin").strip()
)
# Default spoken language. "auto" mis-detects Hinglish as English and translates it,
# so default to Hindi; override per run with --language en.
WHISPER_LANGUAGE = os.getenv("WHISPER_LANGUAGE", "hi").strip().lower()
WHISPER_CPP_THREADS =int(os.getenv("WHISPER_CPP_THREADS", str(max(1, (os.cpu_count() or 4) // 2))))

# Live streams: how many minutes to record from the live edge when the link is still live.
LIVE_RECORD_MINUTES = float(os.getenv("LIVE_RECORD_MINUTES", "20"))

# Inputs shorter than this (e.g. OBS replay-buffer saves) skip highlight search
# and become a single short covering the whole clip.
WHOLE_CLIP_MAX_SECONDS = float(os.getenv("WHOLE_CLIP_MAX_SECONDS", "90"))

# FULL_VIDEO=on (main.py --full): edit the whole input as one video, nothing cut out (no highlight search, no
# jump cuts), up to this length (the longest YouTube Short).
FULL_VIDEO_MAX_SECONDS = float(os.getenv("FULL_VIDEO_MAX_SECONDS", "180"))
# Audio-first mode: extra seconds of video fetched around each clip (trimmed precisely afterwards).
CLIP_PAD_SECONDS = float(os.getenv("CLIP_PAD_SECONDS", "2"))

# Vertical layout:
#   auto   — facecam on top + gameplay below when a webcam overlay is found, else blur
#   stack  — same as auto (falls back to blur without a facecam)
#   blur   — whole frame + blurred background
#   center — plain centre crop
#   face   — follow the speaker's face (talking-head / podcast)
CROP_MODE = os.getenv("CROP_MODE", "auto").strip().lower()

# Output quality. Lower CRF = better (16 is visually lossless for 1080p); slower preset = sharper per bit.
VIDEO_CRF = os.getenv("VIDEO_CRF", "16").strip()
VIDEO_PRESET = os.getenv("VIDEO_PRESET", "slow").strip()
AUDIO_BITRATE = os.getenv("AUDIO_BITRATE", "320k").strip()
# Keep the source frame rate up to this (60 fps gameplay stays 60 fps).
MAX_FPS = int(os.getenv("MAX_FPS", "60"))
# Source download height for YouTube clips (1440 = sharpest crop for the 9:16 gameplay band).
SOURCE_HEIGHT = os.getenv("SOURCE_HEIGHT", "1440").strip()

# Motion graphics (Remotion, shorts_clipper/motion): keyword pop-ups, emoji bursts, cut streaks,
# shockwave on the big hit, follow card at the end. MOTION_GFX=false turns it off.
MOTION_GFX = os.getenv("MOTION_GFX", "true").strip().lower() != "false"
MOTION_DIR = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "motion"))
END_CARD_TEXT = os.getenv("END_CARD_TEXT", "FOLLOW KARO").strip()
# Who draws the overlay: pil (Pillow + numpy, no browser, open-edits style) or remotion (Node + Chrome).
MOTION_ENGINE = os.getenv("MOTION_ENGINE", "pil").strip().lower()

# Effects pass (external claude-video-effects tool, its own Python 3.12 env): giant word behind the
# head, fire word, stamps, punch-ins. auto = talking-head shorts only (one big face); on / off.
FX_EFFECTS = os.getenv("FX_EFFECTS", "auto").strip().lower()
# HTML/CSS UI cards (info / list / sticker / tag / comment bar) via Remotion: on / off
UI_CARDS = os.getenv("UI_CARDS", "on").strip().lower()
# Video encoder for the edit passes: libx264 (CPU) | amf (AMD GPU, ~5x faster, same look) | nvenc (NVIDIA GPU)
VIDEO_ENCODER = os.getenv("VIDEO_ENCODER", "libx264").strip().lower()


def video_encode_args(crf: str = "18", preset: str = "medium") -> list:
    """ffmpeg video-encoder arguments for VIDEO_ENCODER at about the quality of libx264 -crf `crf`."""
    q = str(crf)
    if VIDEO_ENCODER == "amf":
        return ["-c:v", "h264_amf", "-quality", "quality", "-rc", "cqp", "-qp_i", q, "-qp_p", str(int(q) + 2),
                "-qp_b", str(int(q) + 4), "-pix_fmt", "yuv420p"]
    if VIDEO_ENCODER == "nvenc":
        return ["-c:v", "h264_nvenc", "-preset", "p5", "-rc", "vbr", "-cq", q, "-b:v", "0", "-pix_fmt", "yuv420p"]
    return ["-c:v", "libx264", "-preset", preset, "-crf", q, "-pix_fmt", "yuv420p"]
# Fun layer (off until compared with the baseline): screen effects (impact lines, glitch, VHS, light leak,
# speed lines), animated emoji stickers (Google Noto, downloaded once) and, with a GIPHY_API_KEY, one reaction
# GIF when the moment clearly calls for it. Each short avoids the effects the last shorts used.
FUN_FX = os.getenv("FUN_FX", "off").strip().lower()
GIPHY_API_KEY = os.getenv("GIPHY_API_KEY", "").strip()
# Meme cutaways (gaming shorts, fun / full look): Gemma picks 0-2 meme moments from the words and a 2 s
# reaction meme from assets/memes (tools/fetch_memes.py) pops up over the gameplay: on / off
MEME_CUTAWAYS = os.getenv("MEME_CUTAWAYS", "on").strip().lower()
# Editing style (Opus Motion Library tadka): clean (default, off until tested) | auto (Gemma picks) | hype | meme
SHORTS_STYLE = os.getenv("SHORTS_STYLE", "clean").strip().lower()
# B-roll on talking-head shorts: footage of what the speaker names (found on YouTube), cut in over the voice: on / off
SHORTS_BROLL = os.getenv("SHORTS_BROLL", "off").strip().lower()
# Text of the big-word effects: said = only words actually spoken | summary = Gemma may sum the point up in 1-2 words
FX_TEXT = os.getenv("FX_TEXT", "said").strip().lower()
FX_DIR = os.path.abspath(os.path.expanduser(
    os.getenv("FX_DIR", os.path.join("~", "tools", "claude-video-effects")).strip()))
FX_PYTHON = os.getenv("FX_PYTHON", "").strip() or next(
    (p for p in (os.path.join(FX_DIR, "pyenv", "python.exe"), os.path.join(FX_DIR, ".venv", "Scripts", "python.exe"),
                 os.path.join(FX_DIR, ".venv", "bin", "python")) if os.path.isfile(p)),
    os.path.join(FX_DIR, "pyenv", "python.exe"))
FX_MAX = int(os.getenv("FX_MAX", "4"))  # effects per short at most (about one per 9 s)

# Channel watermark: faint vertical text on the right edge.
#   auto (default) — the YouTube channel handle of the video being clipped (local files: no watermark)
#   off / ""       — no watermark;  anything else — that exact text
WATERMARK_TEXT = os.getenv("WATERMARK_TEXT", "auto").strip()
WATERMARK_OPACITY = float(os.getenv("WATERMARK_OPACITY", "0.38"))

# Editing layer (captions, hook title, punch-in zoom, progress bar, music). EDIT=false = plain cut.
EDIT_ENABLED = os.getenv("EDIT", "true").strip().lower() != "false"
CAPTION_PRESET = os.getenv("CAPTION_PRESET", "default").strip().lower()  # default | hormozi | pill | oneword
CAPTION_COLORS = os.getenv("CAPTION_COLORS", "rotate").strip().lower()
CAPTION_SCRIPT = os.getenv("CAPTION_SCRIPT", "roman").strip().lower()    # roman (Hinglish) | devanagari
# Caption emphasis: loud / hype words, names and numbers get a pop, shake, bounce or glow (at most ~1 word in 4).
CAPTION_EMPHASIS = os.getenv("CAPTION_EMPHASIS", "on").strip().lower()   # on | off


def captions_on() -> bool:
    """NO_CAPTIONS=1: the video already has captions of its own, none are drawn over them (read at each use: set per job)."""
    return os.getenv("NO_CAPTIONS", "").strip().lower() not in ("1", "on", "true", "yes")


# At most this many words on a caption line.
CAPTION_MAX_WORDS = int(os.getenv("CAPTION_MAX_WORDS", "4"))
# Colour grade of the gameplay: on = one look per creator (kept in output/color_grade.json),
# off = no grade, or a look name: punchy | teal_orange | warm_vibrant | cool_neon.
COLOR_GRADE = os.getenv("COLOR_GRADE", "off").strip().lower()
HOOK_SECONDS = float(os.getenv("HOOK_SECONDS", "3"))
# Cold open: the clip's biggest moment (loudest peak, a reaction line) plays first for COLD_OPEN_SECONDS,
# a quick rewind (reverse scrub + rewind sound) runs back to the start, then the short plays as usual
# (hook title included). COLD_OPEN=on / off; read per render (main.py turns it on for gaming crops:
# auto, auto-full, auto-clean, action). Skipped when the short is under COLD_OPEN_MIN_CLIP seconds or no
# moment stands COLD_OPEN_MIN_PEAK times louder than the clip's typical level.
COLD_OPEN_SECONDS = float(os.getenv("COLD_OPEN_SECONDS", "1.3"))
COLD_OPEN_MIN_CLIP = float(os.getenv("COLD_OPEN_MIN_CLIP", "12"))
COLD_OPEN_MIN_PEAK = float(os.getenv("COLD_OPEN_MIN_PEAK", "1.8"))
REWIND_SECONDS = float(os.getenv("REWIND_SECONDS", "0.45"))
# Loop ending: the last LOOP_SECONDS crossfade into the short's first frame so it replays seamlessly; the
# follow card leaves before the seam and the outro sound is dropped. LOOP_END=on / off (main.py: on for gaming).
LOOP_SECONDS = float(os.getenv("LOOP_SECONDS", "0.5"))
PUNCH_IN = os.getenv("PUNCH_IN", "true").strip().lower() != "false"
# Background music: drop royalty-free tracks (mp3/m4a/wav) into this folder; empty = no music.
BGM_DIR = os.path.abspath(os.path.expanduser(
    os.getenv("BGM_DIR", os.path.join(os.path.dirname(__file__), "..", "assets", "bgm"))
))
BGM_VOLUME = float(os.getenv("BGM_VOLUME", "0.22"))
# BGM_SYNTH=true: use a simple built-in beat when BGM_DIR is empty (off by default: user wants SFX only).
BGM_SYNTH = os.getenv("BGM_SYNTH", "false").strip().lower() != "false"
# Drop the pauses between sentences (jump cuts).
# Gameplay caption words: speech = each stretch of speech transcribed on its own | classic = whole clip at once
CAPTION_WORDS = os.getenv("CAPTION_WORDS", "speech").strip().lower()
JUMP_CUTS = os.getenv("JUMP_CUTS", "true").strip().lower() != "false"
# Whoosh / boom / pop. Put your own whoosh*.wav, boom*.wav, pop*.wav in assets/sfx to override.
SFX_ENABLED = os.getenv("SFX", "true").strip().lower() != "false"
# Overall sound-effect level (1.0 = default mix). Lower it if effects feel loud.
SFX_VOLUME = float(os.getenv("SFX_VOLUME", "1.0"))
# Whoosh into punch-ins/cuts: its own level (0.20 was too loud) and at most WHOOSH_MAX per short,
# at least WHOOSH_GAP seconds apart.
WHOOSH_VOLUME = float(os.getenv("WHOOSH_VOLUME", "0.09"))
WHOOSH_GAP = float(os.getenv("WHOOSH_GAP", "4.0"))
WHOOSH_MAX = int(os.getenv("WHOOSH_MAX", "4"))
# Meme sounds (assets/sfx/funny*, meme*) placed where Gemma thinks they fit.
MEME_SFX = os.getenv("MEME_SFX", "true").strip().lower() != "false"
# Per-emotion sound pack (assets/sfx_pack, built by tools/fetch_sfx.py): each emoji / sticker / mark gets the
# sound of its emotion, keywords an impact. off = the old single "pop" for everything.
SFX_PACK = os.getenv("SFX_PACK", "on").strip().lower() != "off"
FACE_MODEL_PATH = os.path.expanduser(
    os.getenv("FACE_MODEL_PATH", r"~/tools/models/face_detection_yunet_2023mar.onnx").strip()
)

LOCAL_WHISPER_MODEL = os.getenv("LOCAL_WHISPER_MODEL", "base")
LOCAL_WHISPER_DEVICE = os.getenv("LOCAL_WHISPER_DEVICE", "auto")  # auto / cpu / cuda
_PROJECT_DIR = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
# Working cache: downloads, audio, transcripts, clip sources.
LOCAL_OUTPUT_DIR = os.path.abspath(os.path.join(
    _PROJECT_DIR, os.path.expanduser(os.getenv("LOCAL_OUTPUT_DIR", "output").strip() or "output")
))
# Downloaded clips/audio/sources and Chappie's temp folders older than this many days are deleted when a job
# starts (transcripts, JSON, b-roll, assets and live recordings are kept). 0 = never delete.
CACHE_KEEP_DAYS = float(os.getenv("CACHE_KEEP_DAYS", "7") or 0)
# Finished shorts land here (next to the OBS recordings by default).
SHORTS_DIR = os.path.abspath(os.path.expanduser(
    os.getenv("SHORTS_DIR", os.path.join("~", "Videos", "Shorts")).strip()
))

# VAD (Voice Activity Detection) settings for faster-whisper
# Default threshold is 0.5; lower = more sensitive, higher = less sensitive
# Default min_speech_duration_ms is 250ms; increase to avoid tiny false positives
# Default min_silence_duration_ms is 2000ms; increase to avoid splitting mid-sentence
# DISABLED by default because VAD is too aggressive on mixed speech/music content
LOCAL_WHISPER_VAD_FILTER = os.getenv("LOCAL_WHISPER_VAD_FILTER", "false").strip().lower() == "true"
_vad_params_env = os.getenv("LOCAL_WHISPER_VAD_PARAMETERS", "")
if _vad_params_env:
    import json
    LOCAL_WHISPER_VAD_PARAMETERS = json.loads(_vad_params_env)
else:
    # Match faster-whisper defaults when VAD is enabled
    LOCAL_WHISPER_VAD_PARAMETERS = {
        "threshold": 0.5,
        "min_speech_duration_ms": 250,
        "max_speech_duration_s": float("inf"),
        "min_silence_duration_ms": 2000,
        "speech_pad_ms": 400,
    }


_PLACEHOLDER_KEY = re.compile(
    r"^(?:your_[a-z0-9_-]*key_here|xxx+|x{4,}|changeme|change[-_ ]?me|"
    r"replace[-_ ]?me|placeholder|<[^>]+>)$",
    re.IGNORECASE,
)


def _require_key(
    value: str,
    name: str,
    setup_hint: str,
    expected_prefix: str = "",
) -> str:
    if not value:
        raise RuntimeError(f"{name} is not set. {setup_hint}")
    if _PLACEHOLDER_KEY.fullmatch(value.strip()):
        raise RuntimeError(
            f"{name} still contains a placeholder value. Replace it with a real key. {setup_hint}"
        )
    if len(value) < 16:
        raise RuntimeError(f"{name} looks too short to be a valid API key. {setup_hint}")
    if expected_prefix and not value.startswith(expected_prefix):
        raise RuntimeError(
            f"{name} must start with {expected_prefix!r}. Check that you supplied the right key. {setup_hint}"
        )
    return value


def require_api_key() -> str:
    return _require_key(
        MUAPI_API_KEY,
        "MUAPI_API_KEY",
        "Add it to your .env file or export it as an environment variable.",
    )


def require_openai_key() -> str:
    return _require_key(
        OPENAI_API_KEY,
        "OPENAI_API_KEY",
        "Local mode needs an OpenAI key for highlight ranking. Add it to your .env or export it, "
        "or switch back to --mode api.",
        expected_prefix="sk-",
    )


def require_gemini_key() -> str:
    return _require_key(
        GEMINI_API_KEY,
        "GEMINI_API_KEY",
        "Local mode needs a Gemini key when LLM_PROVIDER=gemini. Add it to your .env or export it, "
        "or switch LLM_PROVIDER back to openai.",
        expected_prefix="AIza",
    )
