"""Short-form editing layer: turns a highlight into a finished, "edited" short.

Per short:
  jump cuts (pauses removed, using word timestamps)
  layout (facecam-on-top stack / blurred background / centre crop)
  + punch-in zoom on loud moments, tighter framing on alternate cuts, shake + flash on the big hit
  + whoosh / boom / pop sound effects
  + word-by-word karaoke captions (Hinglish Roman or Devanagari)
  + hook title for the first seconds
  + progress bar, white flash intro
  + background music (your tracks or a built-in beat), ducked under the voice, loudness -14 LUFS

Ported / adapted from MIT-licensed projects (see THIRD_PARTY_NOTICES.md):
  * OpenShorts (c) 2024 OpenShorts — karaoke ASS generation (subtitles.generate_ass),
    hook pill image (hooks.create_hook_image), camera inset geometry
    (camera_inset.inset_filtergraph), punch-in envelope (punch_in.py).
  * opensource-clipping (c) 2026 Muhammad Naufal Rizqullah — BGM ducking filter
    (studio/audio_bgm.build_bgm_filter), bounce-pop caption animation.
"""
import json
import os
import random
import re
import shutil
import subprocess
import tempfile
from typing import Dict, List, Optional, Tuple

import numpy as np

from ..config import (
    BGM_DIR,
    BGM_VOLUME,
    CAPTION_COLORS,
    CAPTION_EMPHASIS,
    CAPTION_MAX_WORDS,
    CAPTION_PRESET,
    CAPTION_SCRIPT,
    CAPTION_WORDS,
    FACE_MODEL_PATH,
    BGM_SYNTH,
    HOOK_SECONDS,
    JUMP_CUTS,
    MEME_SFX,
    SFX_VOLUME,
    WHOOSH_GAP,
    WHOOSH_MAX,
    WHOOSH_VOLUME,
    PUNCH_IN,
    AUDIO_BITRATE,
    MAX_FPS,
    MOTION_GFX,
    VIDEO_CRF,
    VIDEO_PRESET,
    SFX_ENABLED,
    SFX_PACK,
    WATERMARK_OPACITY,
    WATERMARK_TEXT,
    FX_EFFECTS,
    SHORTS_BROLL,
    SHORTS_STYLE,
    UI_CARDS,
    FUN_FX,
    MEME_CUTAWAYS,
    video_encode_args,
)
from . import sound

OUT_W, OUT_H = 1080, 1920
FONT_DIR = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "..", "assets", "fonts"))
DEVANAGARI_RE = re.compile(r"[\u0900-\u097F]")
EMOJI_RE = re.compile("[\U0001F000-\U0001FAFF\u2600-\u27BF\uFE0F\u200D]+")

# ---------------------------------------------------------------------------
# Caption presets (OpenShorts CAPTION_PRESETS, re-tuned for PlayRes 1080x1920)
# ---------------------------------------------------------------------------
CAPTION_PRESETS = {
    # White uppercase Anton, active word yellow + pop. OpenShorts' default look.
    "default": {"font": "Anton", "size": 124, "color": "#FFFFFF", "active": "#FFE500",
                "outline": 8, "shadow": 3, "effect": "pop", "upper": True, "max_chars": 18},
    # Words appear as they are spoken (Hormozi).
    "hormozi": {"font": "Montserrat ExtraBold", "size": 96, "color": "#FFFFFF", "active": "#FFE500",
                "outline": 7, "shadow": 3, "effect": "pop", "upper": True, "max_chars": 12, "reveal": True},
    # Solid box behind the active word (CapCut / Submagic).
    "pill": {"font": "Montserrat ExtraBold", "size": 92, "color": "#FFFFFF", "active": "#7C3AED",
             "outline": 5, "shadow": 0, "effect": "highlight", "upper": True, "max_chars": 12},
    # One big word at a time, bounce (opensource-clipping style).
    "oneword": {"font": "Anton", "size": 170, "color": "#FFFFFF", "active": "#FFE500",
                "outline": 8, "shadow": 3, "effect": "bounce", "upper": True, "max_chars": 1},
}
CAPTION_THEMES = {
    "classic": {"color": "#FFFFFF", "active": "#FFE500", "line": "#000000"},
    "lime": {"color": "#FFFFFF", "active": "#7CFF3B", "line": "#000000"},
    "cyan": {"color": "#FFFFFF", "active": "#22E4FF", "line": "#001A33"},
    "pink": {"color": "#FFFFFF", "active": "#FF4FB8", "line": "#1E0024"},
    "orange": {"color": "#FFF4E0", "active": "#FF8A1F", "line": "#000000"},
}
CAPTION_THEME_STATE = "caption_theme.json"
# Whole caption designs that take turns (CAPTION_PRESET=default and no reference): letters, size, line and movement; the colours come from the theme.
CAPTION_DESIGNS = {
    "anton": CAPTION_PRESETS["default"],
    "comic": {"font": "Bangers", "size": 132, "color": "#FFFFFF", "active": "#FFE500", "outline": 9, "shadow": 5, "effect": "bounce", "upper": True, "max_chars": 18},
    "chunky": {"font": "Lilita One", "size": 112, "color": "#FFFFFF", "active": "#FFE500", "outline": 10, "shadow": 4, "effect": "bounce", "upper": False, "max_chars": 16},
    "box": {"font": "Poppins ExtraBold", "size": 88, "color": "#FFFFFF", "active": "#7C3AED", "outline": 6, "shadow": 0, "effect": "highlight", "upper": False, "max_chars": 15},
    "sport": {"font": "Kanit ExtraBold Italic", "size": 112, "color": "#FFFFFF", "active": "#FFE500", "outline": 7, "shadow": 6, "effect": "pop", "upper": True, "max_chars": 16},
    "esport": {"font": "Russo One", "size": 98, "color": "#FFFFFF", "active": "#FFE500", "outline": 7, "shadow": 0, "effect": "pop", "upper": True, "max_chars": 14, "reveal": True},
    "poster": {"font": "Bebas Neue", "size": 146, "color": "#FFFFFF", "active": "#FFE500", "outline": 6, "shadow": 6, "effect": "pop", "upper": True, "max_chars": 18, "reveal": True},
    "heavy": {"font": "Archivo Black", "size": 92, "color": "#FFFFFF", "active": "#FFE500", "outline": 8, "shadow": 0, "effect": "bounce", "upper": False, "max_chars": 14},
}
CAPTION_PRESETS.update({f"design-{k}": v for k, v in CAPTION_DESIGNS.items()})
CAPTION_BOX = {"classic": "#E11D48", "lime": "#15803D", "cyan": "#1D4ED8", "pink": "#C026D3", "orange": "#D9480F"}  # behind a white word
CAPTION_DESIGN_STATE = "caption_designs.json"


def pick_caption_theme() -> str:
    """CAPTION_COLORS=rotate: the theme after the one the last short used (kept in the output folder, so
    the next run carries on); a theme name: always that one."""
    pick = (os.getenv("CAPTION_COLORS") or CAPTION_COLORS).strip().lower()
    names = list(CAPTION_THEMES)
    if pick in CAPTION_THEMES:
        return pick
    from ..config import LOCAL_OUTPUT_DIR

    state = os.path.join(LOCAL_OUTPUT_DIR, CAPTION_THEME_STATE)
    try:
        with open(state, encoding="utf-8") as f:
            last = json.load(f).get("last")
    except (OSError, ValueError, AttributeError):
        last = None
    name = names[(names.index(last) + 1) % len(names)] if last in names else names[0]
    try:
        os.makedirs(LOCAL_OUTPUT_DIR, exist_ok=True)
        with open(state, "w", encoding="utf-8") as f:
            json.dump({"last": name}, f)
    except OSError:
        pass
    return name


def pick_caption_design() -> str:
    """The preset for this short: a design that none of the last five had. A preset or colour the user or a reference asks for is kept."""
    if CAPTION_PRESET != "default" or (os.getenv("CAPTION_COLORS") or CAPTION_COLORS).strip().lower() != "rotate":
        return CAPTION_PRESET
    import random

    from ..config import LOCAL_OUTPUT_DIR

    state = os.path.join(LOCAL_OUTPUT_DIR, CAPTION_DESIGN_STATE)
    try:
        with open(state, encoding="utf-8") as f:
            last = [str(x) for x in json.load(f)][-5:]
    except (OSError, ValueError, TypeError):
        last = ["anton"]  # what every short had until now
    name = random.choice([n for n in CAPTION_DESIGNS if n not in last])
    try:
        os.makedirs(LOCAL_OUTPUT_DIR, exist_ok=True)
        with open(state, "w", encoding="utf-8") as f:
            json.dump(last + [name], f)
    except OSError:
        pass
    return f"design-{name}"


FONT_FILES = {
    "Bangers": "Bangers-Regular.ttf",
    "Lilita One": "LilitaOne-Regular.ttf",
    "Poppins ExtraBold": "Poppins-ExtraBold.ttf",
    "Kanit ExtraBold Italic": "Kanit-ExtraBoldItalic.ttf",
    "Russo One": "RussoOne-Regular.ttf",
    "Bebas Neue": "BebasNeue-Regular.ttf",
    "Archivo Black": "ArchivoBlack-Regular.ttf",
    "Anton": "Anton-Regular.ttf",
    "Montserrat ExtraBold": "Montserrat-ExtraBold.ttf",
    "Mukta ExtraBold": "Mukta-ExtraBold.ttf",
}


def _run(cmd: List[str], **kw) -> subprocess.CompletedProcess:
    return subprocess.run(cmd, check=True, **kw)


def _probe_size(path: str) -> Tuple[int, int, float]:
    out = subprocess.run(
        ["ffprobe", "-v", "error", "-select_streams", "v:0", "-show_entries",
         "stream=width,height,avg_frame_rate", "-of", "json", path],
        capture_output=True, text=True, check=True,
    ).stdout
    s = json.loads(out)["streams"][0]
    num, _, den = str(s.get("avg_frame_rate", "30/1")).partition("/")
    fps = float(num) / float(den or 1) if float(den or 1) else 30.0
    return int(s["width"]), int(s["height"]), fps or 30.0


# ---------------------------------------------------------------------------
# Words: whisper.cpp word timestamps for the clip, optional Hinglish romanisation
# ---------------------------------------------------------------------------
def clip_words(source: str, start: float, end: float, language: Optional[str], dense: bool = True) -> List[Dict]:
    """Word-level timestamps (relative to `start`) via whisper.cpp -ml 1 on just this clip.
    `dense` (talking head): transcribe in short pieces; False = the whole clip in one go (gameplay)."""
    from ..config import (CAPTION_CHECK, WHISPER_CPP_BIN, WHISPER_CPP_CAPTION_MODEL, WHISPER_CPP_CHECK_MODEL,
                          WHISPER_CPP_FALLBACK_MODEL, WHISPER_CPP_MODEL, WHISPER_CPP_THREADS, WHISPER_CPP_VAD_MODEL,
                          WHISPER_LANGUAGE)

    if not (os.path.isfile(WHISPER_CPP_BIN) and os.path.isfile(WHISPER_CPP_MODEL)):
        return []
    words = []
    with tempfile.TemporaryDirectory(prefix="words_") as tmp:
        wav = os.path.join(tmp, "a.wav")
        _run(["ffmpeg", "-y", "-loglevel", "error", "-ss", f"{start:.3f}", "-i", source,
              "-t", f"{end - start:.3f}", "-vn", "-ac", "1", "-ar", "16000", "-c:a", "pcm_s16le", wav])
        # Whisper works in 30 s windows with a cap on the text per window: fast, dense speech (a scripted
        # talking head) overflows it and seconds of words go missing. Short pieces cut at pauses never do.
        # Gameplay (game sound, several voices): one pass over the whole clip skips half the lines or loops
        # on one word, and the words it does keep drift seconds away from the voice. Each stretch of speech
        # on its own keeps every line, and a word can never be shown outside the stretch it was said in.
        speech = [] if dense or CAPTION_WORDS != "speech" else _speech_pieces(wav, end - start)
        pieces = _speech_chunks(wav, end - start) if dense else (speech or [(0.0, end - start)])
        # A Whisper trained on Hindi-English speech (writes Roman Hinglish itself) hears gameplay talk better;
        # where it drops a line, the main model fills in.
        hinglish = bool(speech) and os.path.isfile(WHISPER_CPP_CAPTION_MODEL)
        backup = WHISPER_CPP_FALLBACK_MODEL if hinglish and os.path.isfile(WHISPER_CPP_FALLBACK_MODEL) \
            else WHISPER_CPP_MODEL
        check = hinglish and CAPTION_CHECK in ("hide", "gemma") and os.path.isfile(WHISPER_CPP_CHECK_MODEL)
        doubtful = []  # (piece wav, its words) to settle once the whole clip's text is known
        for k, (a, b) in enumerate(pieces):
            part = wav
            if (a, b) != (0.0, end - start):
                part = os.path.join(tmp, f"p{k}.wav")
                _run(["ffmpeg", "-y", "-loglevel", "error", "-ss", f"{a:.3f}", "-t", f"{b - a:.3f}", "-i", wav,
                      "-c:a", "pcm_s16le", part])
            def heard(model: str, tag: str) -> List[Dict]:
                base = os.path.join(tmp, f"w{k}{tag}")
                # Whisper's own word times are a guess spread over the text (a line said at 1.0 s can be stamped
                # 0.0 s). Its attention knows when each token was really said: use that for the speech pieces.
                align = _dtw_preset(model) if speech else ""
                cmd = [WHISPER_CPP_BIN, "-m", model, "-f", part,
                       "-l", language or WHISPER_LANGUAGE or "auto", "-t", str(WHISPER_CPP_THREADS),
                       "-mc", "0", "-ml", "1", "-sow", "-of", base, "-np"]
                cmd += ["-dtw", align, "-nfa", "-ojf"] if align else ["-oj"]
                if os.path.isfile(WHISPER_CPP_VAD_MODEL) and not speech:
                    # Speech only: without it whisper "hears" a phrase over and over in game audio / music.
                    cmd += ["--vad", "-vm", WHISPER_CPP_VAD_MODEL, "-vsd", "300", "-vp", "200", "-vmsd", "15"]
                if words and not speech:  # the words just before: keeps names and the Hindi/English mix consistent
                    cmd += ["--prompt", " ".join(w["word"] for w in words[-14:])]
                _run(cmd, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
                try:
                    with open(base + ".json", encoding="utf-8", errors="replace") as f:
                        data = json.load(f)
                except (OSError, ValueError):
                    return []
                got = []
                for item in data.get("transcription", []):
                    text = (item.get("text") or "").strip()
                    if not text or text.startswith(("[", "(")) or "\ufffd" in text:
                        continue
                    off = item.get("offsets") or {}
                    s, e = off.get("from", 0) / 1000.0 + a, off.get("to", 0) / 1000.0 + a
                    if e <= s:
                        e = s + 0.12
                    said = [t.get("t_dtw", -1) for t in item.get("tokens", [])
                            if not str(t.get("text", "")).startswith("[_")]
                    if align and said and said[0] >= 0:
                        t0 = max(said[0] / 100.0 + a, got[-1]["start"] if got else 0.0)
                        s, e = t0, t0 + (e - s)
                    # whisper stretches a word over the pause after it: keep a caption word ~as long as it's said
                    e = min(e, s + 0.3 + 0.08 * len(text), s + 1.2)
                    got.append({"word": text, "start": s, "end": e})
                return got

            if not speech:
                words += heard(WHISPER_CPP_MODEL, "")
                continue
            got, second = [], []
            if hinglish:
                got = drop_word_loops(_tidy_hinglish(heard(WHISPER_CPP_CAPTION_MODEL, "h")))
            if check:
                second = drop_word_loops(_tidy_hinglish(_latin_only(heard(WHISPER_CPP_CHECK_MODEL, "c"))))
            if len(got) < 0.8 * (b - a):  # under a word a second in a stretch of speech: it lost the line
                other = second if len(second) > len(got) else drop_word_loops(heard(backup, ""))
                got = other if len(other) > len(got) else got
            elif second and _mark_doubts(got, second):
                doubtful.append((part, got))
            words += _spread_pileups(got, b)
        if doubtful:
            _settle_doubts(doubtful, words)
    if speech:  # pieces overlap by their padding: keep the words in order, one at a time
        words.sort(key=lambda w: w["start"])
        for w, nxt in zip(words, words[1:]):
            w["end"] = max(w["start"] + 0.08, min(w["end"], nxt["start"]))
    return drop_word_loops(words)


# The Hinglish model spells the textbook way; captions use the spelling people type.
CASUAL = {
    "aavaaz": "awaaz", "nahin": "nahi", "ham": "hum", "hamen": "humein", "hamaara": "humara", "hamaari": "humari",
    "hamaare": "humare", "tumhaara": "tumhara", "tumhaari": "tumhari", "tumhaare": "tumhare", "kuchh": "kuch",
    "gae": "gaye", "gai": "gayi", "aae": "aaye", "aai": "aayi", "jae": "jaye", "pae": "paye", "karen": "karein",
    "vah": "woh", "yah": "yeh", "mainne": "maine", "kahaan": "kahan", "yahaan": "yahan", "vahaan": "wahan",
    "vahi": "wahi", "vaise": "waise", "mithi": "meethi", "mithaas": "mithas", "paribhaasha": "paribhasha",
    "aasha": "asha", "banaaya": "banaya", "doosra": "dusra", "doosre": "dusre", "doosri": "dusri", "poore": "pure",
    "poora": "pura", "boodhe": "buddhe", "boodha": "buddha", "chaaloo": "chalu", "zyaada": "zyada",
    "achchha": "accha", "achchhe": "acche", "achchhi": "acchi", "rah": "reh", "kyon": "kyun",
    "unhen": "unhein", "inhen": "inhein", "tumhen": "tumhein", "lie": "liye", "kie": "kiye", "die": "diye",
    "chaahie": "chahiye", "chaahiye": "chahiye", "pahle": "pehle", "bahan": "behen", "kahna": "kehna",
    "rahna": "rehna", "vaala": "wala", "vaali": "wali", "vaale": "wale", "vo": "woh", "ve": "woh",
    "isalie": "isliye", "kyonki": "kyunki",
}


def _tidy_hinglish(words: List[Dict]) -> List[Dict]:
    """Words of the Hinglish model, ready for captions: its sentence punctuation and filler tokens
    go, textbook spellings become the casual ones."""
    out = []
    for n, w in enumerate(words):
        text = w["word"].strip().strip(".,…;:\"'")
        if not text or (n == 0 and text.lower() == "on"):  # it often opens a piece with a stray "on"
            continue
        core = text.rstrip("?!")
        fixed = CASUAL.get(core.lower())
        if fixed:
            text = (fixed.capitalize() if core[:1].isupper() else fixed) + text[len(core):]
        out.append({**w, "word": text})
    return out


def _speech_pieces(wav: str, duration: float, max_len: float = 10.0) -> List[Tuple[float, float]]:
    """Stretches of speech (Silero VAD) to transcribe one by one: long ones split, close ones joined
    while the piece stays under `max_len` seconds. Empty when the VAD tool is not there."""
    pieces: List[List[float]] = []
    for s, e in vad_ranges(wav, 0.0, duration):
        n = max(1, int(np.ceil((e - s) / max_len)))
        step = (e - s) / n
        for k in range(n):
            a, b = s + k * step, s + (k + 1) * step
            if pieces and a - pieces[-1][1] < 0.8 and b - pieces[-1][0] <= max_len:
                pieces[-1][1] = b
            else:
                pieces.append([a, b])
    return [(max(0.0, a - 0.15), min(duration, b + 0.2)) for a, b in pieces if b - a >= 0.3]


def _dtw_preset(model: str) -> str:
    """whisper.cpp alignment-heads preset for a model file ("" = unknown model, plain word times)."""
    from ..config import (WHISPER_CPP_CAPTION_DTW, WHISPER_CPP_CAPTION_MODEL, WHISPER_CPP_CHECK_DTW,
                          WHISPER_CPP_CHECK_MODEL)

    name = os.path.basename(model).lower()
    if os.path.normcase(model) == os.path.normcase(WHISPER_CPP_CAPTION_MODEL):
        return WHISPER_CPP_CAPTION_DTW
    if os.path.normcase(model) == os.path.normcase(WHISPER_CPP_CHECK_MODEL):
        return WHISPER_CPP_CHECK_DTW
    for key, preset in (("large-v3-turbo", "large.v3.turbo"), ("large-v3", "large.v3"), ("large-v2", "large.v2"),
                        ("medium", "medium"), ("small", "small")):
        if key in name:
            return preset
    return ""


def _latin_only(words: List[Dict]) -> List[Dict]:
    """The check model sometimes opens a piece with a stray token in another script (它的, 伜:): drop those."""
    return [w for w in words if all(ord(c) < 0x2000 for c in w["word"])]


def _norm_word(text: str) -> str:
    """Comparison key: the same word in two Roman spellings gets the same key. Words of five letters or
    more are compared by their consonants (chhaapriya = chhapriya, meethi = mithi); short ones keep their
    vowels, which tell them apart (hai / ho, to / tu)."""
    core = re.sub(r"[^\w]+", "", str(text).lower())
    core = CASUAL.get(core, core)
    core = re.sub(r"(.)\1+", r"\1", core.replace("w", "v").replace("z", "j").replace("ph", "f"))
    if len(core) >= 5:
        core = core[0] + re.sub(r"[aeiouyh]", "", core[1:])
    return core


def _mark_doubts(base: List[Dict], other: List[Dict]) -> bool:
    """Words of `base` the second model heard differently get "doubt" (and "alt": what it heard there).
    Extra words only the second model has are not added. True when any word is in doubt."""
    import difflib

    a, b = [_norm_word(w["word"]) for w in base], [_norm_word(w["word"]) for w in other]
    found = False
    for tag, i1, i2, j1, j2 in difflib.SequenceMatcher(None, a, b, autojunk=False).get_opcodes():
        if tag in ("replace", "delete"):
            alts = [w["word"] for w in other[j1:j2]]
            for k in range(i1, i2):
                base[k]["doubt"], base[k]["alt"], base[k]["alts"] = True, " ".join(alts), alts
                found = True
    return found


def _settle_doubts(pieces: List[Tuple[str, List[Dict]]], words: List[Dict]) -> None:
    """CAPTION_CHECK=hide: every word in doubt is hidden. gemma: Gemma listens to the piece, with the whole
    clip's text for context, and picks each doubtful word; when it is not sure (or can't be asked) the word
    is hidden. One word in, one word out: it never adds or drops words, so the timing stays."""
    from ..config import CAPTION_CHECK, CAPTION_CHECK_LLM, OLLAMA_BASE_URL, OLLAMA_MODEL

    context = " ".join(w["word"] for w in words)
    fixed = hidden = 0
    for wav, ws in pieces:
        idx = [n for n, w in enumerate(ws) if w.get("doubt")]
        if not idx:
            continue
        picks: Dict[int, str] = {}
        if CAPTION_CHECK == "gemma":
            line = " ".join(f"[{n}:{w['word']}]" if w.get("doubt") else w["word"] for n, w in enumerate(ws))
            asks = "\n".join(f"- {n}: first model \"{ws[n]['word']}\", second model \"{ws[n].get('alt', '')}\""
                             for n in idx)
            prompt = (
                "This audio is a few seconds of an Indian gaming stream (Hinglish, game sound behind, sometimes "
                "several people). Two speech-to-text models wrote this line; the words in [number:word] are "
                f"where they disagree.\nLine: {line}\nDisagreements:\n{asks}\n"
                f"Whole clip, for context (same speakers): {context[:1500]}\n"
                "Listen to the audio. For each numbered word give the ONE word that was said there, in casual "
                "Roman Hinglish (English words in English spelling). It may be either model's word or another "
                "one. If you can not hear it clearly, give \"?\". Never merge or split words.\n"
                'JSON: {"words": {"<number>": "<word or ?>", ...}}')
            try:
                import base64

                import requests

                audio = base64.b64encode(open(wav, "rb").read()).decode()
                r = requests.post(f"{OLLAMA_BASE_URL}/api/chat", timeout=180, json={
                    "model": CAPTION_CHECK_LLM or OLLAMA_MODEL, "stream": False, "think": False, "format": "json",
                    "options": {"temperature": 0, "num_predict": 300},
                    "messages": [{"role": "user", "content": prompt, "images": [audio]}]})
                got = json.loads(r.json()["message"]["content"]).get("words", {})
                picks = {int(k): str(v).strip() for k, v in got.items() if str(k).strip().isdigit()}
            except Exception as e:
                print(f"[edit] caption check: Gemma could not be asked ({str(e)[:80]}); hiding doubtful words",
                      flush=True)
        for n in idx:
            # Two of three must agree: Gemma's word stands only when one of the two Whispers heard it too.
            # Gemma alone (a word neither model wrote) is a guess, and a guess is not shown.
            pick = picks.get(n, "?").strip(".,!\"'")
            heard = _norm_word(pick)
            if heard and pick != "?" and heard == _norm_word(ws[n]["word"]):
                continue
            if heard and pick != "?" and heard in {_norm_word(x) for x in ws[n].get("alts", [])}:
                ws[n]["word"] = pick
                fixed += 1
            else:
                ws[n]["hide"] = True
                hidden += 1
    print(f"[edit] caption check ({CAPTION_CHECK}): {fixed} words changed, {hidden} not shown", flush=True)


def _spread_pileups(words: List[Dict], piece_end: float) -> List[Dict]:
    """A run of words stamped with the same instant would all flash at once. Two or three: spread them up
    to the next word that has a time of its own. A long run is text with no sound behind it (the model
    wrote a line twice): only as many of its last words stay as there is time to show."""
    i = 0
    while i < len(words):
        j = i
        while j + 1 < len(words) and words[j + 1]["start"] - words[j]["start"] < 0.06:
            j += 1
        if j > i:
            t0 = words[i]["start"]
            t1 = words[j + 1]["start"] if j + 1 < len(words) else piece_end
            room = max(0.0, t1 - t0)
            keep = j - i + 1
            if keep > 3 or room / keep < 0.07:
                keep = max(1, min(keep, int(room / 0.12)))
                del words[i:j + 1 - keep]
                j = i + keep - 1
            step = min(0.45, room / keep) if room > 0 else 0.0
            for n in range(i, j + 1):
                words[n]["start"] = t0 + (n - i) * step
                words[n]["end"] = max(words[n]["start"] + 0.08,
                                      min(words[n]["start"] + step, max(words[n]["end"], words[n]["start"] + 0.12)))
        i = j + 1
    return words


def _speech_chunks(wav: str, duration: float, target: float = 13.0, search: float = 3.0) -> List[Tuple[float, float]]:
    """Cut points for transcription: about every `target` seconds, at the quietest moment within
    +-`search` seconds (a pause between phrases). One chunk when the clip is short."""
    if duration <= target + search + 4.0:
        return [(0.0, duration)]
    try:
        import wave

        with wave.open(wav, "rb") as f:
            rate = f.getframerate()
            pcm = np.frombuffer(f.readframes(f.getnframes()), dtype=np.int16).astype(np.float32)
    except Exception:
        return [(0.0, duration)]
    win = int(rate * 0.1)
    n = len(pcm) // win
    if n < 10:
        return [(0.0, duration)]
    rms = np.sqrt((pcm[: n * win].reshape(n, win) ** 2).mean(axis=1))
    rms = np.convolve(rms, np.ones(3) / 3, mode="same")  # a pause, not one quiet sample
    cuts, t = [0.0], target
    while t < duration - 5.0:
        lo, hi = int(max(cuts[-1] + 4.0, t - search) * 10), int(min(duration - 3.0, t + search) * 10)
        if hi <= lo:
            break
        cut = (lo + int(np.argmin(rms[lo:hi]))) / 10.0 + 0.05
        cuts.append(cut)
        t = cut + target
    cuts.append(duration)
    return list(zip(cuts[:-1], cuts[1:]))


def drop_word_loops(words: List[Dict], max_repeats: int = 2) -> List[Dict]:
    """Cut whisper loops: a 1-4 word phrase said more than `max_repeats` times back to back
    ("complete karne ki complete karne ki complete ...") keeps only its first `max_repeats`."""
    norm = [re.sub(r"\W+", "", w["word"].lower()) for w in words]
    keep = [True] * len(words)
    i = 0
    while i < len(words):
        best = None
        for n in range(1, 5):
            reps = 1
            while i + (reps + 1) * n <= len(words) and norm[i + reps * n:i + (reps + 1) * n] == norm[i:i + n]:
                reps += 1
            if reps > max_repeats and (best is None or reps * n > best[0] * best[1]):
                best = (reps, n)
        if best:
            reps, n = best
            for j in range(i + max_repeats * n, i + reps * n):
                keep[j] = False
            i += reps * n
        else:
            i += 1
    return [w for w, k in zip(words, keep) if k]


def romanize_words(words: List[Dict], names: bool = True) -> List[Dict]:
    """Devanagari → casual Hinglish Roman, word for word (Gemma via Ollama). Keeps timing."""
    if not words or not any(DEVANAGARI_RE.search(w["word"]) for w in words):
        return words
    from .llm import call_local_llm

    out = [dict(w) for w in words]
    # names whisper already wrote in Latin somewhere in the clip: a misheard one elsewhere is one of these
    latin = []
    for w in (words if names else []):
        t = str(w["word"]).strip(".,!?\"'")
        if len(t) >= 2 and t.isascii() and t[0].isalpha() and t not in latin:
            latin.append(t)
    for i in range(0, len(words), 60):
        chunk = [w["word"] for w in words[i:i + 60]]
        prompt = (
            "Transliterate each Hindi word into casual Hinglish (Roman/Latin script) the way Indian "
            "YouTubers write it (e.g. मुझे→mujhe, पता→pata, नहीं→nahi, भाई→bhai, यार→yaar). "
            "English words written in Devanagari go back to their normal English spelling "
            "(बट→but, गेम→game). Words already in Latin script stay as they are. "
            + ("" if names else
               "The words are one spoken passage, in order: read it as sentences first, the meaning shows "
               "which words are English said in a Hindi sentence (चूज/चूस next to 'English word' or "
               "'pick karo' is choose, माइंड→mind, डर्टी→dirty, सिलेक्ट→select, व्यूस→views). "
               "The speech-to-text mishears over game sound. Where a word is clearly a common word heard "
               "wrong, write the word that was said: बाई/बई/वाई→bhai (never bye or bai), आवत/आवद/आवाद→awaaz, "
               "रड़ी/रेडी→ready, बोड़→bol, बुड़े→buddhe, तुमारी→tumhari. Standard spellings: awaaz, bhai, "
               "yaar, nahi, kya, hai. Only fix what the sentence makes obvious; never add or drop a word. ")
            + (f"These names / English words are already written in Latin elsewhere in the same clip: "
               f"{', '.join(latin[:40])}. A Devanagari word that is one of them spoken again or misheard "
               "(कोली when Kohli is in the list; आरन मैं when Iron Man is) is written as that name, still one "
               "output word per input word. " if latin else "") +
            "Return JSON {\"words\": [...]} with EXACTLY the same number of items, in the same order.\n"
            f"Input ({len(chunk)} words): {json.dumps(chunk, ensure_ascii=False)}"
        )
        try:
            roman = json.loads(call_local_llm(prompt)).get("words", [])
        except Exception:
            roman = []
        if len(roman) == len(chunk):
            for j, r in enumerate(roman):
                if isinstance(r, str) and r.strip():
                    out[i + j]["word"] = r.strip()
        else:
            print(f"[edit] romanize: got {len(roman)} words for {len(chunk)}, keeping Devanagari for this part", flush=True)
    return out


# ---------------------------------------------------------------------------
# Facecam detection (static webcam overlay on gameplay)
# ---------------------------------------------------------------------------
_STREAM_FRAMES: Dict[Tuple, List] = {}  # one main.py run edits many clips of one stream: read them once


def _stream_frames(source: str, size: Tuple[int, int], small: Tuple[int, int], yunet, face) -> List:
    """Frames of other clips of the same stream with the face in the same place. The webcam stays where it is
    for the whole stream, a wall or a menu of the game does not: together they leave only the webcam's sides."""
    import cv2  # type: ignore
    import glob

    m = re.search(r"_([\w-]{11})_\d+-\d+", os.path.basename(source))
    if not m:
        return []
    key = (os.path.dirname(os.path.abspath(source)), m.group(1), size)
    if key not in _STREAM_FRAMES:
        found = _STREAM_FRAMES[key] = []
        files = sorted(glob.glob(os.path.join(glob.escape(key[0]), f"*_{m.group(1)}_*.mp4")))
        for f in files[::max(1, -(-len(files) // 10))]:
            cap = cv2.VideoCapture(f)
            if (int(cap.get(cv2.CAP_PROP_FRAME_WIDTH)), int(cap.get(cv2.CAP_PROP_FRAME_HEIGHT))) == size:
                for part in (0.3, 0.7):
                    cap.set(cv2.CAP_PROP_POS_FRAMES, int(cap.get(cv2.CAP_PROP_FRAME_COUNT) * part))
                    ok, frame = cap.read()
                    if ok:
                        frame = cv2.resize(frame, small)
                        _, faces = yunet.detect(frame)
                        found.append((cv2.cvtColor(frame, cv2.COLOR_BGR2GRAY).astype(np.float32),
                                      [] if faces is None else [g[:4] for g in faces]))
            cap.release()
    return [gray for gray, faces in _STREAM_FRAMES[key]
            if any(abs(g[0] - face[0]) < face[2] and abs(g[1] - face[1]) < face[3] for g in faces)]


def _webcam_box(grays: List, face: Tuple[float, float, float, float]) -> Optional[Tuple[int, int, int, int]]:
    """The rectangle around the face whose sides are sharp lines along their whole length in most frames
    (a side may be the edge of the picture). A shelf or a poster in the room is a line too, but a short one.
    None when no rectangle is clear enough."""
    import cv2  # type: ignore

    fx, fy, fw, fh = face
    dh, dw = grays[0].shape
    line = lambda dx, dy: np.median([np.abs(cv2.Sobel(g, cv2.CV_32F, dx, dy, ksize=3)) for g in grays], axis=0)
    gx, gy = line(1, 0), line(0, 1)
    v, h = (gx > 20).astype(np.float32), (gy > 20).astype(np.float32)
    v, h = cv2.dilate(v, np.ones((1, 3))), cv2.dilate(h, np.ones((3, 1)))  # a border can sit between two pixels
    vs = np.vstack([np.zeros((1, dw)), v.cumsum(axis=0)])  # vs[b, x] - vs[a, x]: sharp pixels of column x in a..b
    hs = np.hstack([np.zeros((dh, 1)), h.cumsum(axis=1)])
    # second sign of a real side: the picture changes more outside (the game) than inside (the room)
    std = np.stack(grays).std(axis=0).astype(np.float32)

    def calmer(axis, sign):
        """0..1 per pixel: how much calmer it is 2-6 pixels to the inside than to the outside, summed along the side."""
        near = cv2.blur(std, (5, 1) if axis == 1 else (1, 5))
        d = np.clip((np.roll(near, 4 * sign, axis) - np.roll(near, -4 * sign, axis)) / 25.0, 0, 1)
        return np.vstack([np.zeros((1, dw)), d.cumsum(axis=0)]) if axis == 1 else np.hstack([np.zeros((dh, 1)), d.cumsum(axis=1)])

    cl, cr, ct, cb = calmer(1, 1), calmer(1, -1), calmer(0, 1), calmer(0, -1)

    def best(score, lo, hi, edge):
        lo, hi = int(max(2, lo)), int(min(len(score) - 2, hi))
        found: List[int] = []
        for i in sorted(range(lo, hi), key=lambda i: -score[i]):
            if len(found) == 14:
                break
            if all(abs(i - j) > 2 for j in found):  # a line is a few pixels wide: take it once
                found.append(i)
        return found + ([edge] if lo <= 2 or hi >= len(score) - 2 else [])

    ya, yb, xa, xb = int(max(0, fy)), int(min(dh, fy + fh)), int(max(0, fx)), int(min(dw, fx + fw))
    cols = v[ya:yb].mean(axis=0) + gx[ya:yb].mean(axis=0) / 1e4  # equally long lines: the sharper one first
    rows = h[:, xa:xb].mean(axis=1) + gy[:, xa:xb].mean(axis=1) / 1e4
    down, across = (lambda m: (m[yb] - m[ya]) / max(1, yb - ya)), (lambda m: (m[:, xb] - m[:, xa]) / max(1, xb - xa))
    lefts = best(cols + down(cl), fx - 4 * fw, fx + 0.1 * fw, 0)
    rights = best(cols + down(cr), fx + 0.9 * fw, fx + 5 * fw, dw)
    tops = best(rows + across(ct), fy - 2.5 * fh, fy + 0.1 * fh, 0)
    bottoms = best(rows + across(cb), fy + 0.6 * fh, fy + 4 * fh, dh)
    top_score, out = 0.0, None
    for t in tops:
        for b in bottoms:
            for l in lefts:
                for r in rights:
                    w, k = r - l, max(1, b - t)
                    if k < 1.5 * fh or w < 2 * fw or not 0.9 <= w / k <= 2.4 or w > dw * 0.6 or k > dh * 0.7:
                        continue
                    sides = [(vs[b, x] - vs[t, x] + 0.8 * (m[b, x] - m[t, x])) / k for x, e, m in ((l, 0, cl), (r, dw, cr)) if x != e]
                    sides += [(hs[y, r] - hs[y, l] + 0.8 * (m[y, r] - m[y, l])) / w for y, e, m in ((t, 0, ct), (b, dh, cb)) if y != e]
                    if len(sides) < 2 or min(sides) < 0.6:
                        continue
                    score = sum(sides) + 0.97 * (4 - len(sides)) + 0.3 * min(sides)
                    if score > top_score:
                        top_score, out = score, (l, t, w, k)
    if not out:
        return None
    # A line inside the room can win over the real side. At a real corner the lines stop: where both of them
    # run on to a further side, the webcam does too.
    l, t, r, b = out[0], out[1], out[0] + out[2], out[1] + out[3]
    along_x = lambda y, a, c: y in (0, dh) or (hs[y, c] - hs[y, a]) / max(1, c - a) >= 0.85
    along_y = lambda x, a, c: x in (0, dw) or (vs[c, x] - vs[a, x]) / max(1, c - a) >= 0.85
    for x in sorted(lefts):
        if x < l - 4 and along_x(t, x, l) and along_x(b, x, l) and (x == 0 or (vs[b, x] - vs[t, x]) / (b - t) >= 0.6):
            l = x
            break
    for x in sorted(rights, reverse=True):
        if x > r + 4 and along_x(t, r, x) and along_x(b, r, x) and (x == dw or (vs[b, x] - vs[t, x]) / (b - t) >= 0.6):
            r = x
            break
    for y in sorted(tops):
        if y < t - 4 and along_y(l, y, t) and along_y(r, y, t) and (y == 0 or (hs[y, r] - hs[y, l]) / (r - l) >= 0.6):
            t = y
            break
    for y in sorted(bottoms, reverse=True):
        if y > b + 4 and along_y(l, b, y) and along_y(r, b, y) and (y == dh or (hs[y, r] - hs[y, l]) / (r - l) >= 0.6):
            b = y
            break
    l, t, r, b = l + (l > 0), t + (t > 0), r - (r < dw), b - (b < dh)  # not one line of the game
    return l, t, r - l, b - t


def detect_facecam(source: str, start: float, end: float, samples: int = 12) -> Optional[Tuple[int, int, int, int]]:
    """Find a streamer's webcam overlay: a face that stays put across frames, then the
    overlay's rectangle from edges that stay put while the game moves.

    Returns (x, y, w, h) in source pixels, or None if there is no facecam.
    """
    try:
        import cv2  # type: ignore
    except ImportError:
        return None
    if not (hasattr(cv2, "FaceDetectorYN") and os.path.isfile(FACE_MODEL_PATH)):
        return None

    cap = cv2.VideoCapture(source)
    if not cap.isOpened():
        return None
    src_w = int(cap.get(cv2.CAP_PROP_FRAME_WIDTH))
    src_h = int(cap.get(cv2.CAP_PROP_FRAME_HEIGHT))
    scale = 640.0 / src_w
    dw, dh = 640, int(round(src_h * scale))
    yunet = cv2.FaceDetectorYN.create(FACE_MODEL_PATH, "", (dw, dh), 0.6, 0.3, 50)

    faces_per_frame, grays = [], []
    for t in np.linspace(start + 0.5, max(start + 0.6, end - 0.5), samples):
        cap.set(cv2.CAP_PROP_POS_MSEC, float(t) * 1000)
        ok, frame = cap.read()
        if not ok:
            continue
        small = cv2.resize(frame, (dw, dh))
        _, faces = yunet.detect(small)
        faces_per_frame.append([] if faces is None else [f[:4] for f in faces])
        grays.append(cv2.cvtColor(small, cv2.COLOR_BGR2GRAY).astype(np.float32))
    cap.release()
    if len(grays) < 4:
        return None

    # A facecam face sits in the same place in most frames; game characters move.
    all_faces = [f for fr in faces_per_frame for f in fr]
    best, best_hits = None, 0
    for f in all_faces:
        cx, cy = f[0] + f[2] / 2, f[1] + f[3] / 2
        hits = sum(
            any(abs((g[0] + g[2] / 2) - cx) < f[2] * 0.6 and abs((g[1] + g[3] / 2) - cy) < f[3] * 0.6 for g in fr)
            for fr in faces_per_frame
        )
        if hits > best_hits:
            best, best_hits = f, hits
    if best is None or best_hits < max(3, int(0.6 * len(faces_per_frame))):
        return None
    fx, fy, fw, fh = [float(v) for v in best]
    # The webcam is an overlay in a corner/side, not the middle of the game.
    if dw * 0.3 < fx + fw / 2 < dw * 0.7 and dh * 0.3 < fy + fh / 2 < dh * 0.7:
        return None

    box = _webcam_box(grays + _stream_frames(source, (src_w, src_h), (dw, dh), yunet, best), (fx, fy, fw, fh))
    if box:
        x, y, w, h = [int(v / scale) for v in box]
        return x - x % 2, y - y % 2, w - w % 2, h - h % 2

    # The overlay border is a persistent straight edge with a still picture (webcam) on
    # one side and the moving game on the other. Score candidate lines by both.
    std = np.stack(grays).std(axis=0)
    gx = np.mean([np.abs(cv2.Sobel(g, cv2.CV_32F, 1, 0, ksize=3)) for g in grays], axis=0)
    gy = np.mean([np.abs(cv2.Sobel(g, cv2.CV_32F, 0, 1, ksize=3)) for g in grays], axis=0)
    r0, r1 = max(0, int(fy - 0.5 * fh)), min(dh, int(fy + 1.8 * fh))
    c0, c1 = max(0, int(fx - 0.8 * fw)), min(dw, int(fx + 1.8 * fw))
    col_edge, row_edge = gx[r0:r1].mean(axis=0), gy[:, c0:c1].mean(axis=1)
    col_std, row_std = std[r0:r1].mean(axis=0), std[:, c0:c1].mean(axis=1)

    def border(edge, var, lo, hi, outward, frame_edge, fallback):
        """Best line in [lo, hi); outward=+1 means the game lies at higher indexes."""
        n = len(edge)
        lo, hi = max(0, lo), min(n, hi)
        best, best_score = None, 0.0
        for c in range(lo, hi):
            a, b = (c - 6, c - 1) if outward > 0 else (c + 2, c + 7)   # inside
            o1, o2 = (c + 2, c + 7) if outward > 0 else (c - 6, c - 1)  # outside
            if min(a, o1) < 0 or max(b, o2) > n:
                continue
            contrast = float(var[o1:o2].mean() - var[a:b].mean())
            score = float(edge[c]) * max(0.0, contrast)
            if contrast > 6 and score > best_score:
                best, best_score = c, score
        if best is not None:
            return best
        # No border found: the overlay probably runs to the frame edge, if the face is close to it.
        return frame_edge if abs(fallback - frame_edge) < 0.25 * n else fallback

    left = border(col_edge, col_std, int(fx - 3 * fw), int(fx - 0.1 * fw), -1, 0, max(0, int(fx - 1.2 * fw)))
    right = border(col_edge, col_std, int(fx + 1.1 * fw), int(fx + 4 * fw), +1, dw, min(dw, int(fx + 2.2 * fw)))
    top = border(row_edge, row_std, int(fy - 2.5 * fh), int(fy - 0.1 * fh), -1, 0, max(0, int(fy - 0.9 * fh)))
    bottom = border(row_edge, row_std, int(fy + 1.1 * fh), int(fy + 3.5 * fh), +1, dh, min(dh, int(fy + 2.4 * fh)))

    x, y = int(left / scale), int(top / scale)
    w, h = int((right - left) / scale), int((bottom - top) / scale)
    if w < 40 or h < 40 or w > src_w * 0.6 or h > src_h * 0.7:
        return None
    return x - x % 2, y - y % 2, w - w % 2, h - h % 2


# ---------------------------------------------------------------------------
# Punch-in zoom (OpenShorts punch_in.py: loud beats → short eased push)
# ---------------------------------------------------------------------------
# Snappy punch: fast push in, short hold, quick release (shorts-style, not documentary).
PUNCH_ZOOM, RISE, HOLD, FALL = 1.25, 0.12, 0.90, 0.30
CUT_ZOOM = 1.08      # every other jump-cut segment is framed tighter (hides the cut)
SHAKE_PX, SHAKE_LEN = 16, 0.40


def emphasis_times(source: str, start: float, end: float, min_gap: float = 4.0,
                   prominence: float = 0.45, skip_first: float = 1.0) -> List[float]:
    """Seconds (relative to clip) where loudness jumps well above the clip's baseline."""
    try:
        raw = subprocess.run(
            ["ffmpeg", "-v", "error", "-ss", f"{start:.3f}", "-i", source, "-t", f"{end - start:.3f}",
             "-vn", "-ac", "1", "-ar", "8000", "-f", "s16le", "-"],
            capture_output=True, check=True,
        ).stdout
    except subprocess.CalledProcessError:
        return []
    pcm = np.frombuffer(raw, dtype=np.int16).astype(np.float32)
    win = 1600  # 0.2 s at 8 kHz
    n = len(pcm) // win
    if n < 5:
        return []
    rms = np.sqrt((pcm[: n * win].reshape(n, win) ** 2).mean(axis=1))
    base, peak = float(np.median(rms)), float(rms.max())
    if peak - base < 1e-3:
        return []
    thr = base + (peak - base) * prominence
    times, last = [], -1e9
    for i, v in enumerate(rms):
        t = i * 0.2
        if t >= skip_first and v >= thr and t - last >= min_gap and t < (end - start) - 1.0:
            times.append(round(t, 2))
            last = t
    return times


def _zoom_expr(beats: List[float], tight_segments: Optional[List[Tuple[float, float]]] = None) -> str:
    """Zoom factor over time: punch-ins on loud beats × tighter framing on alternate jump cuts."""
    factors = []
    if beats:
        parts = []
        for b in beats:
            parts.append(
                f"if(between(t,{b:.2f},{b + RISE:.2f}),(t-{b:.2f})/{RISE},"
                f"if(between(t,{b + RISE:.2f},{b + RISE + HOLD:.2f}),1,"
                f"if(between(t,{b + RISE + HOLD:.2f},{b + RISE + HOLD + FALL:.2f}),"
                f"1-(t-{b + RISE + HOLD:.2f})/{FALL},0)))"
            )
        amount = parts[0]
        for p in parts[1:]:
            amount = f"max({amount},{p})"
        factors.append(f"(1+{PUNCH_ZOOM - 1:.3f}*{amount})")
    if tight_segments:
        on = "+".join(f"between(t,{a:.3f},{b - 0.001:.3f})" for a, b in tight_segments)
        factors.append(f"(1+{CUT_ZOOM - 1:.3f}*min(1,{on}))")
    return "*".join(factors) if factors else "1"


def _shake_expr(hits: List[float], freq: float = 71.0) -> str:
    """Decaying camera shake (pixels, oscillating) starting at each impact time."""
    if not hits:
        return "0"
    terms = [f"between(t,{h:.2f},{h + SHAKE_LEN:.2f})*(1-(t-{h:.2f})/{SHAKE_LEN})" for h in hits]
    return f"{SHAKE_PX}*sin(t*{freq})*({'+'.join(terms)})"


def _zoomed(w: int, h: int, motion) -> str:
    """Scale up per frame by the zoom expression, then crop back to w x h (with optional shake).

    `motion` is a zoom expression string or a (zoom, shake_x, shake_y) tuple."""
    zexpr, sx, sy = (motion, "0", "0") if isinstance(motion, str) else motion
    if zexpr == "1" and sx == "0":
        return f"scale={w}:{h}:flags=lanczos"
    if zexpr == "1":
        zexpr = "1.04"  # leave room for the shake
    crop = f"crop={w}:{h}"
    if sx != "0":
        crop += f":x='(iw-ow)/2+{sx}':y='(ih-oh)/2+{sy}'"
    return (f"scale=w='trunc({w}*{zexpr}/2)*2':h='trunc({h}*{zexpr}/2)*2':eval=frame:flags=lanczos,{crop}")


# ---------------------------------------------------------------------------
# Jump cuts: drop the pauses between phrases (uses the word timestamps)
# ---------------------------------------------------------------------------
# Only pauses longer than this are cut (gameplay keeps going while you are quiet).
JUMP_MIN_GAP, JUMP_PAD_BEFORE, JUMP_PAD_AFTER = 0.80, 0.10, 0.25
# Pauses longer than this are gameplay, not dead air: never cut.
JUMP_MAX_GAP = 3.0


def vad_ranges(source: str, start: float, end: float) -> List[Tuple[float, float]]:
    """Speech ranges (clip-relative seconds) from Silero VAD via whisper.cpp. Empty if unavailable.

    whisper's word timestamps run back-to-back through pauses, so they can't find the gaps."""
    from ..config import WHISPER_CPP_BIN, WHISPER_CPP_VAD_MODEL

    tool = os.path.join(os.path.dirname(WHISPER_CPP_BIN), "whisper-vad-speech-segments.exe")
    if not (os.path.isfile(tool) and os.path.isfile(WHISPER_CPP_VAD_MODEL)):
        return []
    with tempfile.TemporaryDirectory(prefix="vad_") as tmp:
        wav = os.path.join(tmp, "a.wav")
        _run(["ffmpeg", "-y", "-loglevel", "error", "-ss", f"{start:.3f}", "-i", source,
              "-t", f"{end - start:.3f}", "-vn", "-ac", "1", "-ar", "16000", wav])
        out = subprocess.run([tool, "-vm", WHISPER_CPP_VAD_MODEL, "-f", wav, "-vsd", "250", "-vp", "60", "-np"],
                             capture_output=True, text=True, errors="replace").stdout
    ranges = []
    for m in re.finditer(r"start\s*=\s*([\d.]+),\s*end\s*=\s*([\d.]+)", out):
        ranges.append((float(m.group(1)) / 100.0, float(m.group(2)) / 100.0))  # centiseconds
    return ranges


def speech_segments(words: List[Dict], duration: float,
                    speech: Optional[List[Tuple[float, float]]] = None) -> List[Tuple[float, float]]:
    """Ranges to keep: speech (VAD ranges, else words) merged across short gaps, padded."""
    items = speech if speech else [(w["start"], w["end"]) for w in words]
    if not items:
        return [(0.0, duration)]
    segs: List[List[float]] = []
    for a, b in sorted(items):
        s = max(0.0, a - JUMP_PAD_BEFORE)
        e = min(duration, b + JUMP_PAD_AFTER)
        if segs and s - segs[-1][1] < JUMP_MIN_GAP:
            segs[-1][1] = max(segs[-1][1], e)
        else:
            segs.append([s, e])
    # Long quiet stretches in a game are usually action (chase, fight, crash): keep them.
    joined: List[List[float]] = [segs[0]]
    for a, b in segs[1:]:
        if a - joined[-1][1] > JUMP_MAX_GAP:
            joined[-1][1] = b
        else:
            joined.append([a, b])
    segs = joined
    # Keep the very start (hook) and let the last line breathe.
    segs[0][0] = 0.0 if segs[0][0] < 0.6 else segs[0][0]
    segs[-1][1] = min(duration, segs[-1][1] + 0.25)
    return [(round(a, 3), round(b, 3)) for a, b in segs if b - a > 0.15]


def apply_jump_cuts(source: str, start: float, end: float, words: List[Dict], out: str,
                    fps: int = 30) -> Tuple[List[Dict], List[Tuple[float, float]], float]:
    """Write `out` containing only the kept speech ranges of source[start:end].

    Returns (words retimed to the new clip, kept segments in new-clip time, new duration).
    If cutting would save less than a second it does nothing and returns ([], [], 0)."""
    duration = end - start
    keep = speech_segments(words, duration, vad_ranges(source, start, end))
    kept_total = sum(b - a for a, b in keep)
    if duration - kept_total < 1.0 or len(keep) < 2:
        return [], [], 0.0
    sel = "+".join(f"between(t,{a:.3f},{b:.3f})" for a, b in keep)
    vf = f"fps={fps},select='{sel}',setpts=N/{fps}/TB"
    af = f"aselect='{sel}',asetpts=N/SR/TB,aresample=async=1"
    _run(["ffmpeg", "-y", "-loglevel", "error", "-ss", f"{start:.3f}", "-t", f"{duration:.3f}",
          "-i", source, "-vf", vf, "-af", af,
          "-c:v", "libx264", "-preset", "veryfast", "-crf", "10", "-c:a", "pcm_s16le", out])

    # Map old clip time → new clip time.
    new_segs, offsets, acc = [], [], 0.0
    for a, b in keep:
        new_segs.append((acc, acc + (b - a)))
        offsets.append((a, b, acc))
        acc += b - a

    def remap(t: float) -> Optional[float]:
        for a, b, off in offsets:
            if t <= b + 1e-3:  # inside this segment, or in the dropped pause before it
                return off + max(t, a) - a
        return None

    retimed = []
    for w in words:
        s, e = remap(w["start"]), remap(w["end"])
        if s is None:
            continue
        retimed.append({**w, "start": s, "end": e if e is not None and e > s else s + 0.15})
    return retimed, new_segs, acc


# ---------------------------------------------------------------------------
# Sound design: synthesized whoosh / boom / pop (or your own in assets/sfx) + music bed
# ---------------------------------------------------------------------------
SR = 48000
SFX_DIR = os.path.abspath(os.path.expanduser(os.getenv("SFX_DIR", "").strip()) or os.path.join(
    os.path.dirname(__file__), "..", "..", "assets", "sfx"))  # SFX_DIR: your own sound pack


def _load_audio(path: str) -> Optional[np.ndarray]:
    try:
        raw = subprocess.run(["ffmpeg", "-v", "error", "-i", path, "-ac", "1", "-ar", str(SR), "-f", "f32le", "-"],
                             capture_output=True, check=True).stdout
        a = np.frombuffer(raw, dtype=np.float32).copy()
        return a / (np.abs(a).max() + 1e-6) if len(a) else None
    except Exception:
        return None


def _user_sfx(name: str, max_len: Optional[float] = None) -> Optional[np.ndarray]:
    """A random file from assets/sfx whose name starts with `name`, trimmed to max_len with a fade."""
    if not os.path.isdir(SFX_DIR):
        return None
    files = sorted(f for f in os.listdir(SFX_DIR)
                   if f.lower().startswith(name) and f.lower().endswith((".wav", ".mp3", ".ogg", ".m4a")))
    if not files:
        return None
    a = _load_audio(os.path.join(SFX_DIR, random.choice(files)))
    if a is not None and max_len and len(a) > int(max_len * SR):
        a = a[: int(max_len * SR)].copy()
        fade = int(0.35 * SR)
        a[-fade:] *= np.linspace(1, 0, fade, dtype=np.float32)
    return a


SFX_MOMENTS_PROMPT = """You add meme sound effects to a short gaming clip (Hindi/Hinglish streamer).
Below are the spoken lines with their start time in seconds.

Pick moments ONLY if they clearly fit, otherwise return empty lists (most clips need none):
- "funny": a fail, a dumb mistake, an awkward or silly moment, a joke landing -> a duck "quack" plays.
- "wait": someone waited a long time / "kitna time laga" / "finally" / time passing -> "2000 years later" plays.
At most 1 of each. Use the start time of the line where it happens.

Lines:
{lines}

Return JSON: {{"funny": [seconds], "wait": [seconds]}}"""


def pick_sfx_moments(words: List[Dict], duration: float) -> Dict[str, List[float]]:
    """Ask Gemma where meme sounds fit (quack, 2000-years-later). Empty when nothing fits."""
    if not words:
        return {"funny": [], "wait": []}
    lines, cur, cur_t = [], [], None
    for w in words:
        if cur_t is None:
            cur_t = w["start"]
        cur.append(w["word"])
        if len(cur) >= 8:
            lines.append(f"{cur_t:.1f}: {' '.join(cur)}")
            cur, cur_t = [], None
    if cur:
        lines.append(f"{cur_t:.1f}: {' '.join(cur)}")
    try:
        from .llm import call_local_llm

        data = json.loads(call_local_llm(SFX_MOMENTS_PROMPT.format(lines="\n".join(lines))))
    except Exception:
        return {"funny": [], "wait": []}
    out = {}
    for key in ("funny", "wait"):
        vals = data.get(key) if isinstance(data, dict) else None
        times = []
        for v in (vals or [])[:1]:
            try:
                t = float(v)
            except (TypeError, ValueError):
                continue
            if 0.5 <= t <= duration - 1.0:
                times.append(round(t, 2))
        out[key] = times
    return out


def _whoosh(length: float = 0.45) -> np.ndarray:
    n = int(SR * length)
    rng = np.random.default_rng(7)
    noise = rng.standard_normal(n).astype(np.float32)
    # Swept one-pole low-pass: cutoff rises then falls → "air rushing past".
    t = np.linspace(0, 1, n, dtype=np.float32)
    cutoff = 300 + 5200 * np.sin(np.pi * t) ** 2
    alpha = 1 - np.exp(-2 * np.pi * cutoff / SR)
    out = np.empty(n, dtype=np.float32)
    y = 0.0
    for i in range(n):
        y += alpha[i] * (noise[i] - y)
        out[i] = y
    env = np.sin(np.pi * np.clip(t / 0.75, 0, 1)) ** 2 * np.where(t > 0.75, np.exp(-(t - 0.75) * 12), 1)
    out *= env
    return out / (np.abs(out).max() + 1e-6)


def _boom(length: float = 0.9) -> np.ndarray:
    t = np.arange(int(SR * length), dtype=np.float32) / SR
    phase = 2 * np.pi * (95 * t - 38 * t * t)  # pitch drops ~95 → 30 Hz
    body = np.sin(phase) * np.exp(-4.5 * t)
    click = np.random.default_rng(3).standard_normal(len(t)).astype(np.float32) * np.exp(-60 * t) * 0.5
    out = np.tanh(2.2 * (body + click))
    return (out / (np.abs(out).max() + 1e-6)).astype(np.float32)


def _pop(length: float = 0.16) -> np.ndarray:
    t = np.arange(int(SR * length), dtype=np.float32) / SR
    out = np.sin(2 * np.pi * (520 * t + 2600 * t * t)) * np.exp(-28 * t)
    return out.astype(np.float32)


def build_sfx_track(duration: float, whooshes: List[float], booms: List[float], pops: List[float],
                    funny: List[float] = (), wait: List[float] = (), outro: bool = True,
                    events: Optional[List[Dict]] = None,
                    pack: Optional["sound.SfxPack"] = None) -> Tuple[np.ndarray, List[str]]:
    """Sound-effect layer. Your files in assets/sfx (boom*, whoosh*, pop*, funny*, meme*, outro*)
    win over the pack and the synthesized ones. With the per-emotion pack, `events` ([{t, kind}] from
    sound.plan_events) replace `pops`: each lands with the sound of its emotion, the sound's own "hit"
    (the top of a riser, the middle of a whoosh) on the moment. Returns (track, list of sounds used)."""
    track = np.zeros(int(SR * duration) + SR, dtype=np.float32)
    used: List[str] = []

    def put(clip: np.ndarray, t: float, gain: float, lead: float) -> None:
        i = int((t - lead) * SR)
        if i < 0:  # the lead-in would start before the short: drop its head
            clip, i = clip[-i:], 0
        seg = clip[: max(0, len(track) - i)]
        track[i:i + len(seg)] += gain * seg

    pack = pack if pack else None
    if pack is not None and events:
        log = []
        for ev in events:
            item = pack.pick(ev["kind"]) or pack.pick("pop")
            clip = pack.audio(item) if item else None
            if clip is None:
                continue
            put(clip, ev["t"], sound.KIND_GAIN.get(ev["kind"], 0.4), float(item.get("hit", 0.0)))
            ev["file"] = item["file"]
            log.append(f"{ev['kind']}:{item['file'].rsplit('.', 1)[0]}@{ev['t']:.2f}")
        used.append(f"{len(log)} emotion ({', '.join(log)})")
        pops = []
    # kind: (user-file prefix, max seconds, synth fallback, gain, lead-in seconds, times)
    plan = [
        ("whoosh", 1.0, _whoosh, WHOOSH_VOLUME, 0.30, whooshes),
        ("boom", 2.0, _boom, 0.32, 0.0, booms),
        ("pop", 0.6, _pop, 0.25, 0.0, pops),
        ("funny", 1.5, None, 0.40, 0.0, list(funny)),
        ("meme", 4.0, None, 0.45, 0.0, list(wait)),
    ]
    for kind, max_len, synth, gain, lead, times in plan:
        if not times:
            continue
        clip = _user_sfx(kind, max_len)
        if clip is None and pack is not None and kind == "whoosh" and pack.has("whoosh"):
            names = []
            for t in times:  # a different whoosh each time
                item = pack.pick("whoosh")
                w = pack.audio(item)
                if w is not None:
                    put(w, t, sound.KIND_GAIN["whoosh"] * WHOOSH_VOLUME / 0.09, float(item.get("hit", 0.0)))
                    names.append(f"{item['file'].rsplit('.', 1)[0]}@{t:.2f}")
            used.append(f"{len(names)} whoosh ({', '.join(names)})")
            continue
        if clip is None:
            if synth is None:
                continue
            clip = synth()
        for t in times:
            put(clip, t, gain, lead)
        used.append(f"{len(times)} {kind}")
    if outro:
        clip = _user_sfx("outro", 2.0)
        if clip is not None and duration > len(clip) / SR + 2:
            i = int(duration * SR) - len(clip)
            track[i:i + len(clip)] += 0.35 * clip
            used.append("outro")
    return track[: int(SR * duration)], used


def synth_music_bed(duration: float, bpm: int = 96) -> np.ndarray:
    """Simple royalty-free beat (kick, hats, sub bass) used when assets/bgm is empty."""
    n = int(SR * duration)
    out = np.zeros(n + SR, dtype=np.float32)
    beat = 60.0 / bpm
    kt = np.arange(int(SR * 0.35), dtype=np.float32) / SR
    kick = np.sin(2 * np.pi * (110 * kt - 120 * kt * kt)) * np.exp(-9 * kt)
    ht = np.arange(int(SR * 0.05), dtype=np.float32) / SR
    hat = np.random.default_rng(11).standard_normal(len(ht)).astype(np.float32) * np.exp(-90 * ht)
    hat = np.diff(hat, prepend=0) * 0.6  # crude high-pass
    roots = [55.0, 43.65, 65.41, 49.0]  # A1 F1 C2 G1
    bar = 4 * beat
    b = 0
    t0 = 0.0
    while t0 < duration:
        i = int(t0 * SR)
        if b % 4 in (0, 2) or b % 8 == 7:
            out[i:i + len(kick)] += 0.9 * kick[: max(0, len(out) - i)]
        j = int((t0 + beat / 2) * SR)
        out[j:j + len(hat)] += 0.35 * hat[: max(0, len(out) - j)]
        if b % 4 == 0:
            f = roots[(b // 4) % len(roots)]
            st = np.arange(int(SR * bar), dtype=np.float32) / SR
            bass = 0.35 * np.sin(2 * np.pi * f * st) * np.minimum(1, st * 20) * np.exp(-0.6 * st)
            out[i:i + len(bass)] += bass[: max(0, len(out) - i)]
        b += 1
        t0 += beat
    out = out[:n]
    fade = min(n, SR)
    out[-fade:] *= np.linspace(1, 0, fade, dtype=np.float32)
    return out / (np.abs(out).max() + 1e-6)


def write_wav(path: str, mono: np.ndarray) -> None:
    import wave

    pcm = (np.clip(mono, -1, 1) * 32767).astype(np.int16)
    with wave.open(path, "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(SR)
        w.writeframes(pcm.tobytes())


# ---------------------------------------------------------------------------
# Layouts
# ---------------------------------------------------------------------------
def _g(f: str) -> str:
    """A grade filter as a chain piece (leading comma), or nothing."""
    return f",{f}" if f else ""


def black_rows(source: str, start: float, end: float) -> Tuple[int, int]:
    """Rows of the stream that stay black above and below the game (a capture a little too small for the
    canvas): only thin ones, 0 when the picture is simply dark there."""
    import cv2  # type: ignore

    cap, rows = cv2.VideoCapture(source), []
    for t in np.linspace(start + 0.3, max(start + 0.4, end - 0.3), 6):
        cap.set(cv2.CAP_PROP_POS_MSEC, float(t) * 1000)
        ok, frame = cap.read()
        if ok:
            rows.append(np.percentile(frame.max(axis=2), 95, axis=1))
    cap.release()
    if len(rows) < 3:
        return 0, 0
    lit = np.max(rows, axis=0) > 28
    out = []
    for side in (lit, lit[::-1]):
        n = int(np.argmax(side))
        out.append(n + n % 2 + 2 if 0 < n <= 0.03 * len(lit) else 0)
    return out[0], out[1]


def stack_layout(src_w: int, src_h: int, cam: Tuple[int, int, int, int], zexpr: str,
                 grade: str = "", cam_grade: str = "", black: Tuple[int, int] = (0, 0)) -> Tuple[str, Dict]:
    """Facecam band on top (its own aspect, max 40%), centre-cropped gameplay below.

    Camera geometry from OpenShorts camera_inset.inset_filtergraph (widen the crop to
    the band's aspect so faces are never stretched)."""
    cx, cy, cw, ch = cam
    cam_h = int(round(OUT_W * ch / float(cw)))
    cam_h = max(int(OUT_H * 0.30), min(cam_h, int(OUT_H * 0.40)))
    cam_h -= cam_h % 2
    band_aspect = OUT_W / float(cam_h)
    trim_h, trim_w = int(round(cw / band_aspect)), int(round(ch * band_aspect))
    if ch * 0.8 <= trim_h <= ch:  # stay inside the webcam: widening it shows a strip of the game beside the face
        cy, ch = cy + (ch - trim_h) // 4, trim_h  # most of it comes off below (desk, mic), not off the head
    elif cw * 0.8 <= trim_w <= cw:
        cx, cw = cx + (cw - trim_w) // 2, trim_w
    elif cw / float(ch) < band_aspect:
        want = min(src_w, int(round(ch * band_aspect)))
        cx, cw = int(round(cx + cw / 2 - want / 2)), want
    else:
        want = min(src_h, int(round(cw / band_aspect)))
        cy, ch = int(round(cy + ch / 2 - want / 2)), want
    cx, cy = max(0, min(cx, src_w - cw)), max(0, min(cy, src_h - ch))
    cx, cy, cw, ch = cx - cx % 2, cy - cy % 2, cw - cw % 2, ch - ch % 2

    game_h = OUT_H - cam_h
    gh = src_h - black[0] - black[1]
    gw = int(round(gh * OUT_W / float(game_h)))
    gw = min(src_w, gw - gw % 2)
    gx = (src_w - gw) // 2
    # If the centre crop would swallow the webcam, slide away from it.
    cam_mid = cam[0] + cam[2] / 2
    if gx < cam[0] + cam[2] and cam[0] < gx + gw:
        gx = min(src_w - gw, cam[0] + cam[2]) if cam_mid < src_w / 2 else max(0, cam[0] - gw)
    graph = (
        f"[0:v]split=2[g][c];"
        f"[c]crop={cw}:{ch}:{cx}:{cy},scale={OUT_W}:{cam_h}:flags=lanczos{_g(cam_grade)},setsar=1[cam];"
        f"[g]crop={gw}:{gh}:{gx}:{black[0]}{_g(grade)},{_zoomed(OUT_W, game_h, zexpr)},setsar=1[game];"
        f"[cam][game]vstack[base]"
    )
    return graph, {"caption_y": cam_h + int(game_h * 0.62), "hook_y": cam_h + 50, "game": (cam_h, game_h)}


def blur_layout(src_w: int, src_h: int, zexpr: str, grade: str = "") -> Tuple[str, Dict]:
    fg_h = int(round(OUT_W * src_h / float(src_w)))
    fg_h = min(OUT_H, fg_h - fg_h % 2)
    top = (OUT_H - fg_h) // 2
    graph = (
        f"[0:v]{grade + ',' if grade else ''}split=2[bg][fg];"
        f"[bg]scale={OUT_W}:{OUT_H}:force_original_aspect_ratio=increase,crop={OUT_W}:{OUT_H},boxblur=25:3[bgb];"
        f"[fg]{_zoomed(OUT_W, fg_h, zexpr)}[fgs];"
        f"[bgb][fgs]overlay=0:{top},setsar=1[base]"
    )
    return graph, {"caption_y": min(OUT_H - 380, top + fg_h + 170), "hook_y": max(80, top - 330), "game": (top, fg_h)}


def center_layout(src_w: int, src_h: int, zexpr: str, grade: str = "") -> Tuple[str, Dict]:
    r = OUT_W / OUT_H
    graph = (f"[0:v]crop='min(iw,ih*{r:.6f})':'min(ih,iw/{r:.6f})',"
             f"{_g(grade)},{_zoomed(OUT_W, OUT_H, zexpr)},setsar=1[base]")
    return graph, {"caption_y": int(OUT_H * 0.70), "hook_y": int(OUT_H * 0.12), "game": (0, OUT_H)}


def vertical_layout(zexpr: str, grade: str = "") -> Tuple[str, Dict]:
    """Input is already 9:16 (e.g. face-tracked render)."""
    return (f"[0:v]{grade + ',' if grade else ''}{_zoomed(OUT_W, OUT_H, zexpr)},setsar=1[base]",
            {"caption_y": int(OUT_H * 0.70), "hook_y": int(OUT_H * 0.12), "game": (0, OUT_H)})


# ---------------------------------------------------------------------------
# Caption emphasis: the words an editor would punch (hype words, names, numbers, shouted words)
# ---------------------------------------------------------------------------
# word (lower case, letters only) → how strongly it asks for emphasis
HYPE_WORDS = {
    **dict.fromkeys(("bhai", "bhaiya", "bro", "bhava", "bawa"), 2.5),
    **dict.fromkeys(("kya", "kyaa", "kyaaa", "kaise", "kaun", "kidhar", "kahan"), 2.0),
    **dict.fromkeys(("arre", "arey", "are", "oye", "oy", "abe", "abey", "oh", "ohh", "ohhh", "ooh", "oho",
                     "wow", "waah", "wah", "omg", "damn", "yes", "yess", "no", "noo", "nooo", "wait", "what",
                     "whaat", "bas", "ruk", "ruko", "bhaag", "bhago", "jaldi", "chalo", "help", "bachao",
                     "sorry", "seriously", "really", "pakka", "sach", "haha", "hahaha", "lol"), 2.0),
    **dict.fromkeys(("kill", "kills", "killed", "headshot", "clutch", "boom", "insane", "crazy", "pagal",
                     "dead", "died", "maro", "maaro", "maara", "mara", "goli", "finish", "finished", "khatam",
                     "booyah", "op", "legend", "legendary", "epic", "gg", "win", "won", "winner", "victory",
                     "chicken", "dinner", "boss", "mvp", "ace", "knock", "knocked", "rush", "revive",
                     "bachke", "bach", "bomb", "blast", "lag", "hacker", "noob", "pro", "first", "last",
                     "zinda", "jeet", "jeete", "haar", "hare", "gajab", "zabardast", "mast", "kamaal",
                     "khatarnak", "bawal", "bhayankar", "hundred", "thousand", "lakh", "crore", "hazaar"), 2.5),
    "yaar": 1.0, "nahi": 1.0, "haan": 1.0, "chal": 1.0,
}
# two-word shouts: the first word carries the emphasis ("MAR gaya")
HYPE_PAIRS = {("mar", "gaya"), ("mar", "gya"), ("mar", "gaye"), ("mar", "gayi"), ("mara", "gaya"),
              ("bach", "gaya"), ("bach", "gya"), ("ho", "gaya"), ("khatam", "ho"), ("le", "liya"),
              ("kya", "baat"), ("chicken", "dinner"), ("game", "over"), ("oh", "my"), ("oh", "no")}
# abuse is never punched (bigger + coloured would only make it louder); it is shown as transcribed
GAALI_RE = re.compile(r"(^|[^a-z])(madar|maadar|bhosd|bhosad|chut|chod|gand|gaand|lund|lavd|lawd|laud|randi|"
                      r"harami|haraami|kamin|kutt|saal[ae]|bsdk|mc|bc|behench|bhench|fuck|shit|bitch)", re.I)
# small glue words are never punched, however loud the game was when they were said
FILLER_WORDS = {"hai", "hain", "hi", "ho", "ka", "ki", "ke", "ko", "to", "toh", "na", "ne", "se", "me", "mein",
                "main", "ye", "yeh", "wo", "woh", "the", "a", "an", "is", "it", "at", "in", "on", "of", "and",
                "aur", "bhi", "tha", "thi", "par", "pe", "ek", "jo", "kar", "ja", "de", "le", "raha", "rahi"}
EMPHASIS_STYLES = ("pop", "bounce", "shake", "glow")
# accent for an emphasised word: a colour that is not the theme's karaoke colour
EMPHASIS_ACCENTS = {"classic": "#FF3B3B", "lime": "#FF4FB8", "cyan": "#FFE500", "pink": "#FFE500",
                    "orange": "#22E4FF"}


def _bare(text: str) -> str:
    return re.sub(r"[^a-z0-9]+", "", str(text).lower())


def word_loudness(source: str, start: float, duration: float, words: List[Dict]) -> None:
    """Marks each word with "loud": its RMS level over the clip's median word level (1.0 = typical)."""
    if not words:
        return
    try:
        raw = subprocess.run(
            ["ffmpeg", "-v", "error", "-ss", f"{start:.3f}", "-i", source, "-t", f"{duration:.3f}",
             "-vn", "-ac", "1", "-ar", "8000", "-f", "s16le", "-"], capture_output=True, check=True).stdout
    except (subprocess.CalledProcessError, OSError):
        return
    pcm = np.frombuffer(raw, dtype=np.int16).astype(np.float32)
    levels = []
    for w in words:
        a, b = int(max(0.0, w["start"]) * 8000), int(max(w["start"] + 0.08, w["end"]) * 8000)
        seg = pcm[a:b]
        levels.append(float(np.sqrt((seg ** 2).mean())) if len(seg) > 40 else 0.0)
    ok = [v for v in levels if v > 0]
    med = float(np.median(ok)) if ok else 0.0
    if med <= 1e-3:
        return
    for w, v in zip(words, levels):
        w["loud"] = round(v / med, 2)


def pick_emphasis(words: List[Dict], keywords: Optional[List[str]] = None, every: int = 4) -> Dict[int, str]:
    """Index → emphasis style for the few words worth punching: at most one in `every` words, never two
    within `every` words of each other (so never two on one caption line), styles varied."""
    kw = {_bare(x) for k in (keywords or []) for x in str(k).split() if len(_bare(x)) >= 3}
    bare = [_bare(w["word"]) for w in words]
    # Whisper capitalises the first word of each piece: a word also written in lower case is no name
    lower_seen = {bare[i] for i, w in enumerate(words) if str(w["word"])[:1].islower()}
    scored = []
    for i, w in enumerate(words):
        raw, b = str(w["word"]), bare[i]
        if (len(b) < 2 and not b.isdigit()) or b in FILLER_WORDS or GAALI_RE.search(raw) or "*" in raw:
            continue
        score, why = 0.0, []
        if b in HYPE_WORDS:
            score += HYPE_WORDS[b]
            why.append("hype")
        if i + 1 < len(words) and (b, bare[i + 1]) in HYPE_PAIRS:
            score += 3.0
            why.append("hype")
        if "!" in raw:
            score += 2.0
            why.append("hype")
        if any(ch.isdigit() for ch in b):
            score += 2.5
            why.append("number")
        # a capitalised word inside a sentence (not after a full stop or a pause): a name
        mid_sentence = i > 0 and not str(words[i - 1]["word"]).rstrip().endswith((".", "?", "!", ",")) \
            and w["start"] - words[i - 1]["end"] < 0.25 and b not in lower_seen
        if (mid_sentence and raw[:1].isupper() and raw[:1].isascii() and not raw.isupper() and len(b) >= 3
                and b not in HYPE_WORDS):
            score += 2.5
            why.append("name")
        if b in kw:
            score += 3.0
            why.append("keyword")
        loud = float(w.get("loud") or 0.0)
        if loud >= 2.0:
            score += 2.5
            why.append("loud")
        elif loud >= 1.5:
            score += 1.5
            why.append("loud")
        elif why and 0 < loud < 0.7:  # a hype word mumbled is not a shout
            score -= 1.0
        # loudness alone is not enough ("hoon", "thik" shouted): the word itself must matter
        if set(why) - {"loud"} and (score >= 2.5 or (score >= 2.0 and loud >= 1.2)):
            scored.append((score + 0.3 * loud, i, why))
    # only the few strongest words of the whole short (owner: 2-3 at most), spread out in time
    budget = min(int(os.getenv("CAPTION_EMPHASIS_MAX", "3")), max(1, len(words) // every)) if scored else 0
    chosen: Dict[int, List[str]] = {}
    for _, i, why in sorted(scored, key=lambda x: -x[0]):
        if len(chosen) >= budget:
            break
        if all(abs(i - j) >= every and abs(words[i]["start"] - words[j]["start"]) >= 4.0 for j in chosen):
            chosen[i] = why
    # one look per reason, but never the same look twice in a row
    prefer = {"loud": "shake", "hype": "pop", "number": "glow", "name": "glow", "keyword": "bounce"}
    out, last = {}, None
    for n, i in enumerate(sorted(chosen)):
        why = chosen[i]
        style = prefer[why[-1] if "loud" not in why else "loud"] if why else EMPHASIS_STYLES[n % 4]
        if style == last:
            style = EMPHASIS_STYLES[(EMPHASIS_STYLES.index(style) + 1 + n) % 4]
            if style == last:
                style = EMPHASIS_STYLES[(EMPHASIS_STYLES.index(style) + 1) % 4]
        out[i] = last = style
    return out


def _emphasis_tag(style: str, accent: str, outline: int, org: Tuple[int, int], box: bool = False) -> str:
    """ASS override tags for an emphasised word while it is spoken (accent = inline colour)."""
    if box:  # pill preset: the box itself pops
        return "{\\rActive\\fscx80\\fscy80\\t(0,90,\\fscx135\\fscy135)\\t(90,200,\\fscx122\\fscy122)}"
    if style == "bounce":  # squash, stretch up, settle
        return (f"{{\\c{accent}\\fscx110\\fscy55\\t(0,80,\\fscx112\\fscy150)\\t(80,160,\\fscx134\\fscy112)"
                f"\\t(160,240,\\fscx126\\fscy126)}}")
    if style == "shake":  # quick wobble about the word's own centre
        return (f"{{\\org({org[0]},{org[1]})\\c{accent}\\fscx128\\fscy128\\frz-8\\t(0,45,\\frz7)\\t(45,90,\\frz-6)"
                f"\\t(90,140,\\frz4)\\t(140,190,\\frz-2)\\t(190,240,\\frz0)}}")
    if style == "glow":  # white word, soft accent glow round it
        return (f"{{\\c&HFFFFFF&\\3c{accent}\\bord{outline + 4}\\blur4\\fscx80\\fscy80"
                f"\\t(0,110,\\fscx136\\fscy136)\\t(110,230,\\fscx124\\fscy124)}}")
    # pop: overshoot, settle big
    return f"{{\\c{accent}\\fscx80\\fscy80\\t(0,90,\\fscx148\\fscy148)\\t(90,200,\\fscx128\\fscy128)}}"


# ---------------------------------------------------------------------------
# Captions: karaoke ASS (OpenShorts generate_ass, PlayRes = output pixels)
# ---------------------------------------------------------------------------
def _ass_color(hex_color: str, alpha: int = 0) -> str:
    h = hex_color.lstrip("#")
    return f"&H{alpha:02X}{h[4:6]}{h[2:4]}{h[0:2]}".upper()


def _inline_color(hex_color: str) -> str:
    h = hex_color.lstrip("#")
    return f"&H{h[4:6]}{h[2:4]}{h[0:2]}&".upper()


def _ass_time(s: float) -> str:
    s = max(0.0, s)
    cs = int(round(s * 100))
    return f"{cs // 360000}:{(cs // 6000) % 60:02d}:{(cs // 100) % 60:02d}.{cs % 100:02d}"


def _esc(text: str) -> str:
    return str(text).replace("\\", "/").replace("{", "(").replace("}", ")").replace("\n", " ")


def _measure(font_name: str, size: int):
    try:
        from PIL import ImageFont

        f = ImageFont.truetype(os.path.join(FONT_DIR, FONT_FILES[font_name]), size)
        return lambda text: f.getlength(text)
    except Exception:
        return lambda text: len(text) * size * 0.55


def _blocks(words: List[Dict], max_chars: int, max_dur: float, fits, max_words: int = 99) -> List[List[Dict]]:
    blocks, cur = [], []
    for w in words:
        if cur:
            text_len = sum(len(x["word"]) + 1 for x in cur) + len(w["word"])
            gap = w["start"] - cur[-1]["end"]
            if (text_len > max_chars or w["end"] - cur[0]["start"] > max_dur or gap > 0.8
                    or len(cur) >= max_words or not fits(cur + [w])):
                blocks.append(cur)
                cur = []
        cur.append(w)
    if cur:
        blocks.append(cur)
    return blocks


def write_captions(words: List[Dict], path: str, y: int, preset_name: str,
                   lift: Optional[List[Tuple[float, float]]] = None, lift_px: int = 230,
                   theme: Optional[str] = None, keywords: Optional[List[str]] = None) -> bool:
    """`lift`: time ranges when something sits where the captions are (a glass card under the chin):
    the caption lines that show then are drawn `lift_px` higher. `keywords`: words to punch (CAPTION_EMPHASIS);
    loud words are known from each word's "loud" level (word_loudness)."""
    from ..config import captions_on

    if not captions_on():
        return False
    words = [w for w in words if not w.get("hide")]  # a word no model was sure of: better no caption than a wrong one
    if not words:
        return False
    p = dict(CAPTION_PRESETS.get(preset_name, CAPTION_PRESETS["default"]))
    colors = CAPTION_THEMES.get(theme or "")
    if colors:
        p.update(color=colors["color"], active=CAPTION_BOX.get(theme, colors["active"]) if p["effect"] == "highlight" else colors["active"])
    line = _ass_color(colors["line"]) if colors else "&H00000000"
    if any(DEVANAGARI_RE.search(w["word"]) for w in words):
        # Latin display fonts have no Devanagari glyphs; Mukta does, and has no uppercase.
        p.update(font="Mukta ExtraBold", upper=False, size=int(p["size"] * 0.8))
    font, size, upper = p["font"], p["size"], p["upper"]
    measure = _measure(font, size)
    budget = OUT_W * 0.88 - 2 * p["outline"]
    show = (lambda s: s.upper()) if upper else (lambda s: s)

    emph: Dict[int, str] = {}
    pro = os.getenv("PRO_EDIT", "off").strip().lower() == "on"
    if pro and (os.getenv("CAPTION_EMPHASIS") or CAPTION_EMPHASIS).strip().lower() not in ("off", "false", "0", "no"):
        emph = pick_emphasis(words, keywords)
    emph_ids = {id(words[i]): st for i, st in emph.items()}
    big = 1.42  # an emphasised word at its largest

    def width(ws):
        return sum(measure(show(x["word"])) * (big if id(x) in emph_ids else 1.0) for x in ws) \
            + measure(" ") * (len(ws) - 1)

    def fits(ws):
        return len(ws) < 2 or width(ws) * 1.1 <= budget

    blocks = _blocks(words, p["max_chars"], 1.6, fits, max(1, CAPTION_MAX_WORDS) if pro else 99)
    hi = _inline_color(p["active"])
    accent = _inline_color(EMPHASIS_ACCENTS.get(theme or "", "#FF3B3B"))
    if emph:
        print("[edit] caption emphasis: " + ", ".join(f"{words[i]['word']}={st}" for i, st in sorted(emph.items())),
              flush=True)
    effect = p["effect"]
    if effect == "pop":
        active = f"{{\\c{hi}\\fscx90\\fscy90\\t(0,110,\\fscx112\\fscy112)}}"
    elif effect == "bounce":  # opensource-clipping bounce_pop: 70% → 115% → 100%
        active = f"{{\\c{hi}\\fscx70\\fscy70\\t(0,80,\\fscx115\\fscy115)\\t(80,150,\\fscx100\\fscy100)}}"
    elif effect == "highlight":
        active = "{\\rActive}"
    else:
        active = f"{{\\c{hi}}}"

    margin_v = max(40, OUT_H - y)
    styles = (
        f"Style: Default,{font},{size},{_ass_color(p['color'])},{_ass_color(p['color'])},"
        f"{line},&H80000000,1,0,0,0,100,100,0,0,1,{p['outline']},{p['shadow']},2,40,40,{margin_v},1\n"
    )
    if effect == "highlight":
        pad = max(6, size // 7)
        styles += (f"Style: Active,{font},{size},&H00FFFFFF,&H00FFFFFF,{_ass_color(p['active'])},"
                   f"{_ass_color(p['active'])},1,0,0,0,100,100,0,0,3,{pad},0,2,40,40,{margin_v},1\n")
    header = (
        "[Script Info]\nScriptType: v4.00+\n"
        f"PlayResX: {OUT_W}\nPlayResY: {OUT_H}\nWrapStyle: 2\nScaledBorderAndShadow: yes\n\n"
        "[V4+ Styles]\nFormat: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, "
        "BackColour, Bold, Italic, Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, "
        "Outline, Shadow, Alignment, MarginL, MarginR, MarginV, Encoding\n"
        f"{styles}\n[Events]\nFormat: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text\n"
    )
    events = []
    for bi, block in enumerate(blocks):
        # A block must be gone before the next one appears (same screen position).
        next_start = blocks[bi + 1][0]["start"] if bi + 1 < len(blocks) else float("inf")
        for i, w in enumerate(block):
            s = block[0]["start"] if i == 0 else w["start"]
            e = block[i + 1]["start"] if i < len(block) - 1 else min(block[-1]["end"] + 0.15, next_start)
            if e <= s:
                continue
            up = margin_v + lift_px if any(s < b and a < e for a, b in (lift or [])) else 0
            parts = []
            for j, o in enumerate(block):
                t = _esc(show(o["word"]))
                st = emph_ids.get(id(o))
                if j == i and st:
                    # the word's centre on screen (line centred, bottom at the margin): the shake turns about it
                    left = OUT_W / 2 - width(block) / 2 + width(block[:j]) + (measure(" ") if j else 0)
                    cx = int(left + measure(show(o["word"])) * big / 2)
                    cy = int(OUT_H - (up or margin_v) - size * 0.45)
                    parts.append(f"{_emphasis_tag(st, accent, p['outline'], (cx, cy), effect == 'highlight')}"
                                 f"{t}{{\\r}}")
                elif j == i:
                    parts.append(f"{active}{t}{{\\r}}")
                elif st and j < i:  # said: stays in the accent colour, a little bigger
                    parts.append(f"{{\\c{accent}\\fscx114\\fscy114}}{t}{{\\r}}")
                elif p.get("reveal") and j > i:
                    parts.append(f"{{\\alpha&HFF&}}{t}{{\\r}}")
                else:
                    parts.append(t)
            events.append(f"Dialogue: 0,{_ass_time(s)},{_ass_time(e)},Default,,0,0,{up},,{' '.join(parts)}")
    with open(path, "w", encoding="utf-8-sig") as f:
        f.write(header + "\n".join(events) + "\n")
    return bool(events)


# ---------------------------------------------------------------------------
# Channel watermark: small vertical handle, faint, hugging the right edge
# ---------------------------------------------------------------------------
def watermark_text() -> Optional[str]:
    """WATERMARK_TEXT (--watermark), or with "auto" the channel handle of the last YouTube video clipped."""
    WATERMARK_TEXT = os.getenv("WATERMARK_TEXT", "auto").strip()  # read now: --watermark sets it after import
    if WATERMARK_TEXT.lower() in ("", "off", "none", "false"):
        return None
    if WATERMARK_TEXT.lower() != "auto":
        return WATERMARK_TEXT
    from .downloader import remembered_channel

    handle = remembered_channel()
    if not handle:
        print("[edit] no channel known yet for the watermark (clip a YouTube link once, "
              "or set WATERMARK_TEXT=@yourchannel)", flush=True)
    return handle


def make_watermark_image(text: str, path: str, opacity: float = WATERMARK_OPACITY) -> Optional[Tuple[int, int]]:
    from PIL import Image, ImageDraw, ImageFont

    text = " ".join(str(text or "").split())
    if not text:
        return None
    font = ImageFont.truetype(os.path.join(FONT_DIR, "Montserrat-ExtraBold.ttf"), 34)
    l, t, r, b = font.getbbox(text, stroke_width=2)
    pad = 6
    im = Image.new("RGBA", (r - l + 2 * pad, b - t + 2 * pad), (0, 0, 0, 0))
    ImageDraw.Draw(im).text((pad - l, pad - t), text, font=font, fill=(255, 255, 255, 255),
                            stroke_width=2, stroke_fill=(0, 0, 0, 255))
    a = max(0.0, min(1.0, opacity))
    im.putalpha(im.getchannel("A").point(lambda v: int(v * a)))
    im = im.rotate(90, expand=True)  # reads bottom-to-top along the edge
    im.save(path)
    return im.size


# ---------------------------------------------------------------------------
# Hook title image (OpenShorts hooks "pill" style: one white rounded box per line)
# ---------------------------------------------------------------------------
def make_hook_image(text: str, path: str) -> Optional[Tuple[int, int]]:
    from PIL import Image, ImageDraw, ImageFont

    text = " ".join(str(text or "").split())
    if not text:
        return None
    font_file = "Mukta-ExtraBold.ttf" if DEVANAGARI_RE.search(text) else "Montserrat-ExtraBold.ttf"
    size = 66
    font = ImageFont.truetype(os.path.join(FONT_DIR, font_file), size)
    emoji_font = None
    seg = r"C:\Windows\Fonts\seguiemj.ttf"
    if EMOJI_RE.search(text):
        if os.path.isfile(seg):
            emoji_font = ImageFont.truetype(seg, int(size * 0.9))
        else:
            text = EMOJI_RE.sub("", text).strip()

    def runs(s: str):
        out, cur, cur_emoji = [], "", None
        for ch in s:
            is_e = bool(EMOJI_RE.match(ch)) and emoji_font is not None
            if cur and is_e != cur_emoji:
                out.append((cur, cur_emoji))
                cur = ""
            cur += ch
            cur_emoji = is_e
        if cur:
            out.append((cur, cur_emoji))
        return out

    probe = ImageDraw.Draw(Image.new("RGBA", (1, 1)))

    def width(s: str) -> float:
        return sum(probe.textlength(r, font=emoji_font if e else font) for r, e in runs(s))

    max_w = OUT_W * 0.86 - 2 * int(size * 0.48)
    lines, cur = [], []
    for word in text.split():
        if cur and width(" ".join(cur + [word])) > max_w:
            lines.append(" ".join(cur))
            cur = []
        cur.append(word)
    if cur:
        lines.append(" ".join(cur))
    lines = lines[:3]

    pad_x, pad_y, radius = int(size * 0.48), int(size * 0.26), int(size * 0.36)
    top, bottom = probe.textbbox((0, 0), "AgjpqyÁ", font=font)[1::2]
    line_h = (bottom - top) + 2 * pad_y
    widths = [int(width(ln)) for ln in lines]
    cw, chh = max(widths) + 2 * pad_x + 20, line_h * len(lines) + 20
    img = Image.new("RGBA", (cw, chh), (0, 0, 0, 0))
    draw = ImageDraw.Draw(img)
    for i, (ln, w) in enumerate(zip(lines, widths)):
        bw = w + 2 * pad_x
        x0, y0 = (cw - bw) // 2, 10 + i * line_h
        draw.rounded_rectangle([x0, y0, x0 + bw, y0 + line_h - 4], radius=radius, fill=(255, 255, 255, 250))
        x = x0 + pad_x
        for r, is_e in runs(ln):
            f = emoji_font if is_e else font
            draw.text((x, y0 + pad_y - top), r, font=f, fill=(0, 0, 0), embedded_color=bool(is_e))
            x += probe.textlength(r, font=f)
    img.save(path)
    return cw, chh


# ---------------------------------------------------------------------------
# Background music (opensource-clipping audio_bgm: random track + sidechain ducking)
# ---------------------------------------------------------------------------
def pick_bgm() -> Optional[str]:
    if not os.path.isdir(BGM_DIR):
        return None
    tracks = []
    for root, _dirs, files in os.walk(BGM_DIR):
        if "travel" in _dirs:  # songs of the travel vlogs, not a bed for talking / gaming shorts
            _dirs.remove("travel")
        tracks += [os.path.join(root, f) for f in files if f.lower().endswith((".mp3", ".m4a", ".wav", ".ogg"))]
    return random.choice(tracks) if tracks else None


def audio_filter(voice: str, music: Optional[str], sfx: Optional[str], music_volume: float) -> str:
    """Voice first: music and sound effects both duck under the voice (sidechain), then loudness-normalise.

    Ducking idea from opensource-clipping's audio_bgm; here the SFX duck too, so a gong or a quack
    never covers what the creator is saying."""
    fmt = "aformat=sample_fmts=fltp:sample_rates=48000:channel_layouts=stereo"
    # Gentle compression lifts quiet words so speech stays in front of the effects.
    g = (f"{voice}{fmt},highpass=f=70,"
         f"acompressor=threshold=0.08:ratio=3:attack=5:release=120:makeup=1.6[voc]")
    others = []
    if music:
        g += f";{music}{fmt},volume={music_volume}[bgm]"
        others.append(("bgm", "threshold=0.03:ratio=10:attack=15:release=350"))
    if sfx:
        g += f";{sfx}{fmt},volume={SFX_VOLUME}[fx]"
        # Effects dip only a little under speech (~3-5 dB): an emoji's sound lands while the line is
        # said, it must still be heard (per-emotion levels in sound.KIND_GAIN keep them under the voice).
        others.append(("fx", "threshold=0.05:ratio=2.5:attack=5:release=200"))
    if not others:
        return g + ";[voc]loudnorm=I=-14:TP=-1.5:LRA=11,aresample=48000[aout]"
    g += f";[voc]asplit={len(others) + 1}[voc_mix]" + "".join(f"[sc{i}]" for i in range(len(others)))
    mix = ["[voc_mix]"]
    for i, (name, params) in enumerate(others):
        g += f";[{name}][sc{i}]sidechaincompress={params}:makeup=1[{name}_d]"
        mix.append(f"[{name}_d]")
    g += f";{''.join(mix)}amix=inputs={len(mix)}:duration=first:normalize=0[premix]"
    g += ";[premix]loudnorm=I=-14:TP=-1.5:LRA=11,aresample=48000[aout]"
    return g


# ---------------------------------------------------------------------------
# The render
# ---------------------------------------------------------------------------
HOOK_TITLE_PROMPT = """Write the on-screen hook title for this short video (Hindi/Hinglish creator).
It shows for the first 3 seconds and must make people stay: curiosity, a bold claim or a question.
3-6 words, Roman script Hinglish (never Devanagari), no emoji, no hashtags, no slurs.
What is said in the video:
{text}

Return JSON: {{"title": "..."}}"""


def auto_hook_title(words: List[Dict]) -> str:
    """A hook title from the spoken words, for inputs that come without one (whole clips, OBS saves)."""
    text = " ".join(str(w["word"]).strip() for w in words)[:1500]
    if len(text.split()) < 6:
        return ""
    try:
        from .llm import call_local_llm

        title = str(json.loads(call_local_llm(HOOK_TITLE_PROMPT.format(text=text))).get("title") or "")
    except Exception as e:
        print(f"[edit] hook title failed: {e}", flush=True)
        return ""
    title = " ".join("".join(ch for ch in title if ch.isascii() and ch.isprintable()).split())
    return title if 2 <= len(title.split()) <= 8 else ""


def render_short(
    source: str,
    start: float,
    end: float,
    out_path: str,
    title: str = "",
    layout: str = "auto",
    language: Optional[str] = None,
    words: Optional[List[Dict]] = None,
    caption_preset: Optional[str] = None,
    caption_script: Optional[str] = None,
    punch_in: bool = True,
    music: bool = True,
) -> Dict:
    """Edit one short. Returns what was applied."""
    src_w, src_h, src_fps = _probe_size(source)
    fps = MAX_FPS if src_fps >= 50 and MAX_FPS >= 50 else 30
    applied: Dict = {"fps": fps}
    work = tempfile.mkdtemp(prefix="edit_")
    try:
        # 1. words → captions
        if words is None:
            # talking head (vertical source) only: gameplay keeps the transcription it always had
            # (a full video too: its words get the doubt check, wrong ones are not shown)
            words = clip_words(source, start, end, language, dense=src_h > src_w and os.getenv("FULL_VIDEO", "off") != "on")
        script = (caption_script or CAPTION_SCRIPT or "roman").lower()
        if words and script == "roman":
            words = romanize_words(words, names=src_h > src_w)
        words = fix_words(words, os.getenv("CAPTION_FIX", ""))
        if os.getenv("HOOK_TEXT", "").strip():  # --hook: the user's own hook wins
            title = os.environ["HOOK_TEXT"].strip()
        if not title and words:
            title = auto_hook_title(words)
            if title:
                applied["auto_title"] = title

        # 2. layout geometry from the original footage (facecam needs the full context)
        vertical = src_h > src_w
        cam = None
        if not vertical and layout in ("auto", "stack"):
            cam = detect_facecam(source, start, end)

        # 3. jump cuts: drop the pauses, retime the words
        clip_src, clip_start, duration = source, start, end - start
        segments: List[Tuple[float, float]] = []
        full = os.getenv("FULL_VIDEO", "off").strip().lower() == "on"  # --full: nothing is cut out
        if JUMP_CUTS and words and not full:
            tight = os.path.join(work, "tight.mkv")
            retimed, segments, new_dur = apply_jump_cuts(source, start, end, words, tight, fps)
            if segments:
                applied["jump_cuts"] = f"{len(segments) - 1} cuts, {duration:.1f}s → {new_dur:.1f}s"
                words, clip_src, clip_start, duration = retimed, tight, 0.0, new_dur
        applied["caption_words"] = len(words)

        # 4. motion: punch-ins on loud moments, tighter framing on alternate cuts, shake on the biggest hit
        beats = emphasis_times(clip_src, clip_start, clip_start + duration) if punch_in and PUNCH_IN else []
        tight_segs = segments[1::2]
        loudest = _loudest(clip_src, clip_start, duration, beats)
        hits = [loudest] if loudest is not None else []
        zexpr = _zoom_expr(beats, tight_segs)
        motion = (zexpr, _shake_expr(hits, 71.0), _shake_expr(hits, 53.0))
        applied["punch_ins"] = beats
        applied["shake"] = hits

        # 4'. retention: cold open on the biggest moment (added in front at the very end, so nothing here
        # moves) and a loop ending (no outro sound, follow card leaves before the seam, no white flash in)
        loop_on = os.getenv("LOOP_END", "off").strip().lower() == "on"
        if full and loop_on and words and float(words[-1]["end"]) > duration - 0.45:
            loop_on = False  # the loop fades the last 0.4 s out: never over the last word of a full video
        cold = None
        # once per job (one main.py run): a rewind in every short reads as a gimmick (owner: Pro edit must
        # never repeat a style). The shorts come best first, so the first strong moment gets it.
        if os.getenv("COLD_OPEN", "off").strip().lower() == "on" and not _COLD_OPEN_USED \
                and not any(_cold_open_history()[-COLD_OPEN_REST:]):
            cold = pick_cold_open(clip_src, clip_start, duration, words, beats,
                                  not_before=(min(HOOK_SECONDS, duration) + 0.2) if title else 0.5)

        # colour grade: one stable look per creator, on the footage only (talking head stays as filmed)
        from .grade import FACECAM_STRENGTH, grade_filter, pick_look

        mark_text = watermark_text()
        pro = os.getenv("PRO_EDIT", "off").strip().lower() == "on"  # Pro edit v1 (crop auto-pro) only
        grade_look = pick_look(mark_text) if pro else None  # not `look`: that is the edit look below
        grade = grade_filter(grade_look)
        if grade_look:
            applied["grade"] = grade_look
        if vertical:
            graph, pos = vertical_layout(motion, grade_filter(grade_look, FACECAM_STRENGTH))  # gentle on skin
            applied["layout"] = "vertical"
        elif cam:
            graph, pos = stack_layout(src_w, src_h, cam, motion, grade, grade_filter(grade_look, FACECAM_STRENGTH),
                                      black_rows(source, start, end))
            applied["layout"] = f"stack (facecam {cam})"
        elif layout == "center":
            graph, pos = center_layout(src_w, src_h, motion, grade)
            applied["layout"] = "center"
        else:
            graph, pos = blur_layout(src_w, src_h, motion, grade)
            applied["layout"] = "blur"

        # libass on Windows: keep the subtitle + fonts paths relative to ffmpeg's cwd
        # (absolute "C:\..." paths need fragile escaping inside a filtergraph).
        shutil.copytree(FONT_DIR, os.path.join(work, "fonts"))
        cap_theme = pick_caption_theme()
        cap_preset = caption_preset or pick_caption_design()
        applied.update(caption_theme=cap_theme, caption_design=cap_preset)
        from ..config import captions_on

        print(f"[edit] captions: {cap_preset}, colours {cap_theme}" if captions_on() else "[edit] captions: none, the video has its own", flush=True)
        word_loudness(clip_src, clip_start, duration, words)  # shouted words get caption emphasis
        cap_args = dict(theme=cap_theme)  # rewritten below with the same settings when a card / keyword needs it
        has_caps = write_captions(words, os.path.join(work, "subs.ass"), pos["caption_y"],
                                  cap_preset, **cap_args)
        hook = make_hook_image(title, os.path.join(work, "hook.png")) if title else None
        mark = make_watermark_image(mark_text, os.path.join(work, "mark.png")) if mark_text else None

        # a word no model was sure of is not captioned: the big texts and stickers must not be made from it either
        heard = [w for w in words if not w.get("hide")] or words

        # 4b. motion graphics (Remotion): keyword pop-ups, emoji bursts, cut streaks, shockwave, end card
        # 4a. effects pass plan (talking head: one big face; gaming keeps the built-in layer)
        # (captions are rewritten below when an effect needs their place)
        # b-roll (talking head): footage of what the speaker names, cut in over the voice
        broll_items: List[Dict] = []
        if (os.getenv("SHORTS_BROLL") or SHORTS_BROLL).strip().lower() == "on" and vertical and words:
            from . import broll

            picked = broll.plan(words, duration, (min(HOOK_SECONDS, duration) + 0.3) if title else 1.5,
                                only=os.getenv("BROLL_QUERY", "").split("||"))
            for k, it in enumerate(broll.fetch(picked, spoken=" ".join(str(w["word"]).strip() for w in words))):
                ok = broll.prepare(it, os.path.join(work, f"broll_{k}.mp4"), (OUT_W, OUT_H), fps)
                for _ in range(2):  # nothing to be seen in that video: another one
                    if ok or it.get("id") not in broll.REFUSED:
                        break
                    other = broll.fetch([it], spoken=" ".join(str(w["word"]).strip() for w in words))
                    if not other:
                        break
                    it = other[0]
                    ok = broll.prepare(it, os.path.join(work, f"broll_{k}.mp4"), (OUT_W, OUT_H), fps)
                if ok:
                    broll_items.append(dict(it, file=f"broll_{k}.mp4"))
            if broll_items:
                applied["broll"] = [f"{b['label'] or b['query']}@{b['t']:.1f}s" for b in broll_items]

        # the teaser shows the creator, never the b-roll: look for another moment when they meet
        shown = [(b["t"] - 0.1, b["t"] + b["d"] + 0.1) for b in broll_items]
        if cold and any(cold["start"] < b1 and cold["end"] > b0 for b0, b1 in shown):
            cold = pick_cold_open(clip_src, clip_start, duration, words, beats,
                                  not_before=(min(HOOK_SECONDS, duration) + 0.2) if title else 0.5, blocked=shown)

        # Pro edit on a talking head: stickers, memes and keywords stay off the face and the b-roll
        face_occ: List[tuple] = []
        key_y: Optional[int] = None
        if pro and vertical:
            from .faces import face_track, keyword_y

            face_occ = face_track(clip_src, clip_start, duration, (OUT_W, OUT_H))
            key_y = keyword_y(face_occ, int(OUT_H * 0.40))
        clear = face_occ + [(b["t"] - 0.2, b["t"] + b["d"] + 0.2, 0, 0, OUT_W, OUT_H, "b-roll") for b in broll_items]

        # Video edit: scenes, captions and look of its own (video_edit.py); the layers below are for shorts
        if pro and vertical and words and os.getenv("VIDEO_EDIT", "on").strip().lower() == "on":
            from . import video_edit

            clips = [dict(b, file=os.path.join(work, b["file"])) for b in broll_items]
            if video_edit.render(clip_src, clip_start, duration, words, clips, fps, out_path, work,
                                 grade_filter(grade_look, FACECAM_STRENGTH), os.path.join(work, "mark.png") if mark else None,
                                 mark_text or "", face_occ, applied):
                applied["duration"] = duration
                moved = [(a - 0.1, b + 0.1) for a, b in applied.get("footage_at", [])]  # the edit placed the footage anew
                if cold and any(cold["start"] < b1 and cold["end"] > b0 for b0, b1 in moved):
                    cold = pick_cold_open(clip_src, clip_start, duration, words, beats, not_before=0.5, blocked=moved)
                if cold:
                    done = hook_loop_pass(os.path.abspath(out_path), work, fps, cold, False)
                    if done:
                        globals()["_COLD_OPEN_USED"] = True
                        applied.update(cold_open=f"peak {cold['peak']:.1f}s + rewind", timeline_shift=done["shift"],
                                       duration=done["duration"])
                if pro:
                    _remember_cold_open(bool(applied.get("cold_open")))
                return applied
            print("[video edit] not possible here: edited like a short instead", flush=True)

        fx_plan: List[Dict] = []
        if FX_EFFECTS in ("on", "auto"):  # talking head and the facecam of gaming shorts
            from . import fx_pass

            if fx_pass.available():
                fx_plan = fx_pass.pick_fx(heard, duration,
                                          not_before=(min(HOOK_SECONDS, duration) + 0.3) if title else 0.5,
                                          blocked=[(b["t"] - 0.4, b["t"] + b["d"] + 0.4) for b in broll_items],
                                          front=bool(broll_items),
                                          headroom=not (vertical and not cam) or _headroom(clip_src, clip_start, duration))
                if has_caps and fx_pass.lift_windows(fx_plan):  # a glass card under the chin: captions go up
                    cap_args["lift"] = fx_pass.lift_windows(fx_plan)
                    write_captions(words, os.path.join(work, "subs.ass"), pos["caption_y"],
                                   cap_preset, **cap_args)
            else:
                print("[fx] effects tool not set up (FX_DIR); skipping", flush=True)

        # 4a'. editing style (Opus Motion Library): hook slam, comic bursts, reaction caption, kinetic
        # statement, electric arcs, subscribe card — planned now so the cards keep clear of them
        style, opus_items = "clean", []
        style_pick = (os.getenv("SHORTS_STYLE") or SHORTS_STYLE).strip().lower()
        if style_pick != "clean" and words:
            from . import opus_pass

            if opus_pass.available():
                style, opus_items = opus_pass.plan(
                    heard, duration, style=style_pick, gaming=bool(cam), title=title or "", hits=hits,
                    busy=[p["start"] + 0.5 for p in fx_plan],
                    not_before=(min(HOOK_SECONDS, duration) + 0.3) if title else 0.5, size=(OUT_W, OUT_H),
                    game=pos["game"], caption_y=pos["caption_y"], channel=mark_text)
        applied["style"] = style

        # looks: clean = captions + effects; fun = + keyword pop-ups, emoji bursts, stickers (no cards); full = + cards
        look = os.getenv("EDIT_LOOK", "").strip().lower()
        look = look if look in ("clean", "fun") else "full"
        clean_look = look == "clean"
        applied["look"] = look
        props: Dict = {}
        motion_segs, moments = [], {"keywords": [], "emojis": [], "marks": []}
        fun: Dict[str, List[Dict]] = {"fx": [], "stickers": []}  # FUN_FX: screen effects + animated stickers
        memes = pick_sfx_moments(heard, duration) if SFX_ENABLED and MEME_SFX else {"funny": [], "wait": []}
        if MOTION_GFX:
            from . import motion as mg

            if mg.available():
                hook_end = min(HOOK_SECONDS, duration) + 0.3 if hook else 0.5
                theme = mg.pick_theme() if pro else "classic"  # style theme of this short's graphics (not one of the last few shorts')
                moments = mg.pick_motion_moments(heard, duration, not_before=hook_end, meme_sfx=memes)
                if has_caps and moments["keywords"]:  # Gemma's keywords are the words to punch in the captions too
                    cap_args["keywords"] = [k["text"] for k in moments["keywords"]]
                    write_captions(words, os.path.join(work, "subs.ass"), pos["caption_y"],
                                   cap_preset, **cap_args)
                if not captions_on():  # big spoken words would repeat the video's own captions
                    moments["keywords"] = []
                if clean_look:
                    moments = {"keywords": [], "emojis": [], "marks": []}
                elif pro and vertical:  # big words above the head, one at a time, not over b-roll
                    busy_at = [(p["start"], p["end"]) for p in fx_plan] + [(b["t"], b["t"] + b["d"]) for b in broll_items]
                    moments["keywords"] = [] if key_y is None else [
                        k for k in moments["keywords"] if all(not (a - 1.5 < k["t"] < b + 0.5) for a, b in busy_at)]
                    for kind in ("emojis", "marks"):
                        moments[kind] = [m for m in moments[kind] if all(
                            not (b["t"] - 1.4 < m["t"] < b["t"] + b["d"]) for b in broll_items)]
                elif fx_plan and vertical and not cam:  # talking head: effects are the big words, keywords would cover the face
                    moments["keywords"] = []
                elif fx_plan:  # gaming: one big word at a time
                    moments["keywords"] = [k for k in moments["keywords"]
                                           if all(not (p["start"] - 1.5 < k["t"] < p["end"] + 1.0) for p in fx_plan)]
                if opus_items:  # one big thing at a time: no keyword pop-up while a style motion plays
                    moments["keywords"] = [k for k in moments["keywords"] if all(
                        not (i["start"] - 1.2 < k["t"] < i["start"] + i["frames"] / 30 + 0.6) for i in opus_items)]
                # clean look keeps the gaming screen effects (impact, glitch, …) but no stickers / GIFs
                if (os.getenv("FUN_FX") or FUN_FX) == "on" and (cam or pro) and UI_CARDS == "on" and mg.available("remotion"):
                    from . import fun_pass

                    # fun layer (drawn with the cards later). A new sticker and an old emoji burst do the same job,
                    # so only one of them at a time: the sticker gets a free place on screen (captions, keywords,
                    # marks, face effects) and the emoji burst that would overlap it is dropped.
                    lay = mg.build_props(fps, duration, pos["game"], pos["caption_y"], dict(moments, emojis=[]),
                                         [], hits, (OUT_W, OUT_H), theme=theme)
                    if key_y:
                        lay["keywordY"] = key_y
                    spans = [(p["start"], p["end"]) for p in fx_plan]
                    fun = fun_pass.plan(heard, duration, not_before=hook_end, busy=[a + 0.5 for a, _ in spans]
                                        + [b["t"] + b["d"] * k / 2 for b in broll_items for k in range(3)], keep_clear=clear,
                                        layout=lay, cards=[], spans=spans,
                                        avoid=[e["emoji"] for e in moments["emojis"]])
                    if clean_look:
                        fun["stickers"] = []
                    gone = [e for e in moments["emojis"]
                            if any(s["t"] - 1.6 < e["t"] < s["t"] + s["d"] + 0.2 for s in fun["stickers"])]
                    if gone:
                        moments["emojis"] = [e for e in moments["emojis"] if e not in gone]
                        print(f"[fun] stickers replace emoji bursts {[e['emoji'] for e in gone]}", flush=True)
                mg.remember([e["emoji"] for e in moments["emojis"]]
                            + [s["label"] for s in fun["stickers"] if s.get("kind") == "lottie"])
                props = mg.build_props(fps, duration, pos["game"], pos["caption_y"], moments,
                                       [a for a, _ in segments[1:]], hits, (OUT_W, OUT_H), theme=theme)
                if key_y:
                    props["keywordY"] = key_y
                if loop_on and props.get("endCard"):  # lighter: shorter, and gone before the loop seam
                    props.update(endCardAt=round(duration - 0.8 - 1.8, 3), endCardLen=1.8)
                motion_segs = mg.render_overlay(props, os.path.join(work, "motion"))
                if motion_segs:
                    if theme != "classic":
                        mg.remember_theme(theme)
                    applied["motion"] = (f"theme {theme}: {len(moments['keywords'])} keywords "
                                         f"{[(k['text'], k.get('variant')) for k in props['keywords']]}, "
                                         f"{len(moments['emojis'])} emojis "
                                         f"{[(e['emoji'], e.get('variant')) for e in props['emojis']]}, "
                                         f"cuts {props['cutVariants']}, hit {props['hitVariants']}, "
                                         f"end {props['endVariant']}, "
                                         f"{len(moments['marks'])} marks {[m['mark'] for m in moments['marks']]}, "
                                         f"{max(0, len(segments) - 1)} cut streaks, end card")
            else:
                print("[motion] Remotion not installed (npm install in shorts_clipper/motion); skipping", flush=True)

        # 4c. meme cutaways (gaming, fun / full look): a 2 s reaction meme over the gameplay where the words call
        # for it, on a free spot (not over captions, keyword pop-ups, emoji bursts, marks, stickers, face effects)
        meme_items: List[Dict] = []
        if pro and (os.getenv("MEME_CUTAWAYS") or MEME_CUTAWAYS) == "on" and look in ("fun", "full") and words:
            from . import fun_pass, meme_pass

            lay = props or {"width": OUT_W, "height": OUT_H, "gameTop": pos["game"][0],
                            "gameHeight": pos["game"][1], "captionY": pos["caption_y"]}
            occ = fun_pass._occupied(lay, [], [(p["start"], p["end"]) for p in fx_plan]) + clear
            for st in fun["stickers"]:
                if "x" in st:
                    sh = int(st["size"] * (st.get("h") or 1) / (st.get("w") or 1)) if st["kind"] == "gif" else st["size"]
                    occ.append((st["t"], st["t"] + st["d"], st["x"], st["y"], st["x"] + st["size"], st["y"] + sh,
                                "sticker"))
            from . import opus_pass

            busy = ([s["t"] for s in fun["stickers"]] + [f["t"] for f in fun["fx"]] + [p["start"] for p in fx_plan]
                    + [i["start"] + k * 0.5 for i in opus_items for k in range(int(i["frames"] / 15) + 1)])
            meme_items = meme_pass.plan(heard, duration, not_before=(min(HOOK_SECONDS, duration) + 0.3) if hook else 0.5,
                                        layout=lay, occ=occ, busy=busy)
            if meme_items:
                applied["memes"] = [f"{m['label']} ({m['tag']})@{m['t']:.1f}s: {m['why']}" for m in meme_items]

        # 4d. Instagram, YouTube, "subscribe karo" ... said by name: a small sign at the top of the game, at most two a short
        sign_items: List[Dict] = []
        if pro and not clean_look and words and MOTION_GFX:
            from . import fun_pass, signs as sg

            lay = props or {"width": OUT_W, "height": OUT_H, "gameTop": pos["game"][0], "gameHeight": pos["game"][1], "captionY": pos["caption_y"]}
            occ = fun_pass._occupied(lay, [], [(p["start"], p["end"]) for p in fx_plan]) + clear
            occ += [(s["t"], s["t"] + s["d"], s["x"], s["y"], s["x"] + s["size"], s["y"] + s["size"] * 1.4) for s in fun["stickers"] if "x" in s]
            y = int(pos["game"][0] + 30) if cam else 420
            sign_items = sg.for_short(heard, duration, [(OUT_W - 400, y, 0.55), (15, y, 0.55), (int(OUT_W / 2 - 192), y, 0.55)], occ, work, most=2,
                                      blocked=[(0, (min(HOOK_SECONDS, duration) + 0.3) if hook else 0.5)] + [(m["t"], m["t"] + m["d"]) for m in meme_items]
                                      + [(i["start"], i["start"] + i["frames"] / 30) for i in opus_items])
            if sign_items:
                applied["signs"] = [f"{s['key']}@{s['t']:.1f}s" for s in sign_items]

        # 5. sound: whoosh into each punch-in, boom on the big hit, the emotion's sound on each emoji /
        # sticker / mark, an impact on each keyword
        sfx_path = None
        if SFX_ENABLED:
            whooshes = []  # punch-ins first, then cuts; spaced out so it doesn't whoosh every second
            for t in [b["t"] for b in broll_items] + list(beats) + [a for a, _ in tight_segs]:
                if len(whooshes) < WHOOSH_MAX and all(abs(t - w) >= WHOOSH_GAP for w in whooshes):
                    whooshes.append(t)
            whooshes.sort()
            meme_times = {round(t, 2) for t in memes["funny"] + memes["wait"]}  # these already have their sound
            pack = sound.SfxPack() if SFX_PACK and pro else None
            events = None
            if pack:
                events = sound.plan_events(moments, fun["stickers"], bool(hook), skip_times=sorted(meme_times))
            pops = (([0.05] if hook else []) + [k["t"] for k in moments["keywords"]]
                    + [e["t"] for e in moments["emojis"] if e["t"] not in meme_times]
                    + [m["t"] for m in moments["marks"]] + [s["t"] for s in fun["stickers"]]
                    + [m["t"] for m in meme_items] + [s["t"] for s in sign_items])
            fx, used = build_sfx_track(duration, whooshes, hits, pops,
                                       funny=memes["funny"], wait=memes["wait"], events=events, pack=pack,
                                       outro=not loop_on)
            write_wav(os.path.join(work, "sfx.wav"), fx)
            sfx_path = "sfx.wav"
            applied["sfx"] = ", ".join(used)
            if events:
                applied["sfx_events"] = [f"{e['kind']}:{e.get('file', '-')}@{e['t']:.2f}s ({e['why']})"
                                         for e in events]
            if pack:
                pack.remember()
            print(f"[sound] sfx: {applied['sfx']}", flush=True)
        track = pick_bgm() if music else None
        if music and track is None and BGM_SYNTH:
            write_wav(os.path.join(work, "bed.wav"), synth_music_bed(duration))
            track = "bed.wav"
        applied.update(captions=has_caps, hook=bool(hook), watermark=mark_text if mark else None,
                       music=("built-in beat" if track == "bed.wav" else os.path.basename(track)) if track else None)

        inputs = ["-ss", f"{clip_start:.3f}", "-t", f"{duration:.3f}", "-i", os.path.abspath(clip_src)]
        idx = 1
        hook_idx = music_idx = sfx_idx = mark_idx = None
        motion_inputs = []  # (input index, start seconds)
        if hook:
            hs = min(HOOK_SECONDS, duration)
            n_frames = _hook_frames(os.path.join(work, "hook.png"), os.path.join(work, "hook_%03d.png"), hs, fps)
            inputs += ["-framerate", str(fps), "-i", "hook_%03d.png"]
            hook_idx, idx = idx, idx + 1
        if mark:
            inputs += ["-loop", "1", "-framerate", str(fps), "-i", "mark.png"]
            mark_idx, idx = idx, idx + 1
        for seg in motion_segs:
            inputs += ["-i", seg["file"]]
            motion_inputs.append((idx, seg["start"]))
            idx += 1
        broll_inputs = []  # (input index, item)
        for b in broll_items:
            inputs += ["-i", b["file"]]
            broll_inputs.append((idx, b))
            idx += 1
        meme_inputs = []
        for m in meme_items:
            inputs += ["-i", m["path"]]
            meme_inputs.append(idx)
            idx += 1
        sign_idx = idx
        for s in sign_items:
            inputs += ["-i", s["file"]]
            idx += 1
        inputs += ["-f", "lavfi", "-i", f"color=c=0xFFE500:s={OUT_W}x12:r={fps}:d={duration:.3f}"]
        bar_idx, idx = idx, idx + 1
        if track:
            inputs += ["-stream_loop", "-1", "-i", track]
            music_idx, idx = idx, idx + 1
        if sfx_path:
            inputs += ["-i", sfx_path]
            sfx_idx, idx = idx, idx + 1

        chain = graph
        last = "base"
        for k, (bi, b) in enumerate(broll_inputs):  # under the captions, hook and graphics
            chain += (f";[{bi}:v]setpts=PTS-STARTPTS+{b['t']:.3f}/TB[brs{k}]"
                      f";[{last}][brs{k}]overlay=0:0:eof_action=pass"
                      f":enable='between(t,{b['t']:.3f},{b['t'] + b['d']:.3f})'[br{k}]")
            last = f"br{k}"
        if has_caps:
            chain += f";[{last}]ass=subs.ass:fontsdir=fonts[cap]"
            last = "cap"
        if hook:
            # Title slams in (1.3x → 1x) and fades out: pre-rendered frames on a fixed canvas.
            pad_y = int(hook[1] * HOOK_SLAM / 2)
            chain += (f";[{hook_idx}:v]format=rgba[hk]"
                      f";[{last}][hk]overlay=x=(W-w)/2:y={pos['hook_y'] - pad_y}:eof_action=pass[hooked]")
            last = "hooked"
        if mark:
            # Right edge, upper third: clear of the Shorts like/comment buttons lower down.
            chain += f";[{mark_idx}:v]format=rgba[wm];[{last}][wm]overlay=x=W-w-14:y=330:shortest=1[marked]"
            last = "marked"
        for n, (mi, start_s) in enumerate(motion_inputs):
            # each stretch starts at 0 in its own file: shift it to where it belongs in the short
            chain += (f";[{mi}:v]setpts=PTS+{start_s:.4f}/TB[mgs{n}]"
                      f";[{last}][mgs{n}]overlay=0:0:format=auto:eof_action=pass[mg{n}]")
            last = f"mg{n}"
        if meme_items:  # over the graphics (they keep clear of each other), under the progress bar
            from . import meme_pass

            piece, last = meme_pass.filters(meme_items, meme_inputs, last)
            chain += piece
        if sign_items:
            piece, last = sg.overlay(sign_items, sign_idx, last)
            chain += piece
        flash = "".join(f",eq=brightness=0.35:enable='between(t,{h:.2f},{h + 0.07:.2f})'" for h in hits)
        # white flash in; a looping short without a cold open starts on a real frame (it is the loop seam)
        flash_in = "" if loop_on and not cold else ",fade=in:st=0:d=0.25:color=white"
        chain += (f";[{last}][{bar_idx}:v]overlay=x='-w+w*t/{duration:.3f}':y=H-12:shortest=1"
                  f"{flash}{flash_in},format=yuv420p[v]")
        chain += ";" + audio_filter(
            "[0:a]",
            f"[{music_idx}:a]" if music_idx is not None else None,
            f"[{sfx_idx}:a]" if sfx_idx is not None else None,
            BGM_VOLUME,
        )
        maps = ["-map", "[v]", "-map", "[aout]"]

        cmd = (["ffmpeg", "-y", "-loglevel", "error"] + inputs +
               ["-filter_complex", chain] + maps +
               ["-t", f"{duration:.3f}", "-r", str(fps)] + video_encode_args(VIDEO_CRF, VIDEO_PRESET) +
               ["-profile:v", "high", "-c:a", "aac", "-b:a", AUDIO_BITRATE,
                "-ar", "48000", "-movflags", "+faststart", os.path.abspath(out_path)])
        proc = subprocess.run(cmd, cwd=work, capture_output=True, text=True, encoding="utf-8", errors="replace")
        if proc.returncode != 0:
            raise RuntimeError("ffmpeg edit failed: " + proc.stderr.strip()[-800:])

        # 6. effects pass on the finished short
        if fx_plan:
            from . import fx_pass

            fx_out = os.path.join(work, "fx.mp4")
            if fx_pass.render_fx(os.path.abspath(out_path), fx_plan, fx_out, width=OUT_W):
                shutil.move(fx_out, os.path.abspath(out_path))
                applied["fx"] = [f"{p['fx']}@{p['start']:.1f}s" + (f" {p['text']}" if p.get("text") else "")
                                 for p in fx_plan]

        # 7. HTML/CSS UI cards (Remotion) on top, clear of the effects and keyword pop-ups
        if UI_CARDS == "on" and props and (not clean_look or fun["fx"]):
            from . import cards_pass, motion as mg

            if mg.available("remotion"):
                from . import opus_pass

                busy = ([p["start"] + 0.5 for p in fx_plan] + [k["t"] for k in moments["keywords"]]
                        + opus_pass.busy_times(opus_items)
                        # cards stay clear of the fun stickers (whole time on screen) and screen effects
                        + [s["t"] + s["d"] * k / 2 for s in fun["stickers"] for k in range(3)]
                        + [f["t"] for f in fun["fx"]]
                        + [m["t"] + m["d"] * k / 2 for m in meme_items for k in range(3)])
                cards = [] if look != "full" else cards_pass.pick_cards(
                    words, duration, not_before=(min(HOOK_SECONDS, duration) + 0.3) if title else 0.5,
                    busy=busy, gaming=bool(cam))
                cards_out = os.path.join(work, "cards.mp4")
                if (cards or fun["fx"] or fun["stickers"]) and cards_pass.render_cards(
                        os.path.abspath(out_path), props, cards, cards_out, work, fun=fun):
                    shutil.move(cards_out, os.path.abspath(out_path))
                    applied["cards"] = [f"{c['kind']}@{c['t']:.1f}s" for c in cards]
                    if fun["fx"] or fun["stickers"]:
                        applied["fun"] = [f"{f['fx']}@{f['t']:.1f}s" for f in fun["fx"]] + \
                                         [f"{s['kind']} {s['label']}@{s['t']:.1f}s" for s in fun["stickers"]]
            else:
                print("[cards] Remotion not installed (npm install in shorts_clipper/motion): no cards, stickers "
                      "or screen effects", flush=True)

        # 8. style tadka (Opus Motion Library) on top of everything
        if opus_items:
            from . import opus_pass

            opus_out = os.path.join(work, "opus.mp4")
            if opus_pass.render(os.path.abspath(out_path), opus_items, opus_out, os.path.join(work, "opus"),
                                (OUT_W, OUT_H)):
                shutil.move(opus_out, os.path.abspath(out_path))
                applied["opus"] = [f"{i['label']}@{i['start']:.1f}s" for i in opus_items]

        # 9. cold open in front + loop ending (the short itself plays unchanged after the cold open, so
        # captions, effects and sounds keep their sync; everything is shifted by applied["timeline_shift"])
        if cold or loop_on:
            done = hook_loop_pass(os.path.abspath(out_path), work, fps, cold, loop_on)
            if done:
                if cold:
                    globals()["_COLD_OPEN_USED"] = True
                    applied["cold_open"] = (f"peak {cold['peak']:.1f}s ({cold['score']}x typical), "
                                            f"{cold['start']:.2f}-{cold['end']:.2f}s + rewind")
                applied["timeline_shift"] = done["shift"]
                applied["loop"] = loop_on
                applied["duration"] = done["duration"]
        if pro:
            _remember_cold_open(bool(applied.get("cold_open")))
    finally:
        shutil.rmtree(work, ignore_errors=True)
    return applied


def fix_words(words: List[Dict], fixes: str) -> List[Dict]:
    """--fix "heard=meant; heard two=meant two": put right what whisper misheard (names, English words).
    Both sides must have the same number of words; matching ignores case and punctuation."""
    def key(s: str) -> str:
        return "".join(ch for ch in s.lower() if ch.isalnum())

    for pair in fixes.split(";"):
        heard, sep, meant = pair.partition("=")
        h, m = heard.split(), meant.split()
        if not sep or not h or len(h) != len(m):
            continue
        hk = [key(x) for x in h]
        for i in range(len(words) - len(h) + 1):
            if [key(str(w["word"])) for w in words[i:i + len(h)]] == hk:
                for j, new in enumerate(m):
                    tail = str(words[i + j]["word"])[len(str(words[i + j]["word"]).rstrip(".,!?")):]
                    words[i + j] = dict(words[i + j], word=new + tail)
    return words


def _headroom(source: str, start: float, duration: float) -> bool:
    """Talking head: is there free space above the speaker's head for a word (at least ~12% of the height)?
    True when the face can't be found."""
    from . import cards_pass

    probes = [{"t": start + duration * k, "d": 0.6} for k in (0.15, 0.4, 0.65, 0.9)]
    try:
        cards_pass.face_boxes(source, probes)
        _, h, _ = _probe_size(source)
    except Exception:
        return True
    tops = [p["face"][1] / float(h) for p in probes if p.get("face")]  # face box is already padded upwards
    if not tops:
        return True
    ok = sorted(tops)[len(tops) // 2] >= 0.12
    print(f"[fx] head top at {sorted(tops)[len(tops) // 2] * 100:.0f}% of the frame: "
          f"{'room' if ok else 'no room'} for words behind the head", flush=True)
    return ok


HOOK_SLAM = 0.30  # title starts 30% bigger


def _hook_frames(png: str, pattern: str, seconds: float, fps: int = 30) -> int:
    """Animated title: slam-in (scale) for 0.18 s, hold, fade-out for 0.3 s; fixed canvas size."""
    from PIL import Image

    img = Image.open(png).convert("RGBA")
    w, h = img.size
    cw, ch = int(w * (1 + HOOK_SLAM)) // 2 * 2, int(h * (1 + HOOK_SLAM)) // 2 * 2
    n = max(1, int(seconds * fps))
    cache = {}
    for k in range(n):
        t = k / fps
        sc = 1 + HOOK_SLAM * max(0.0, 1 - t / 0.18) ** 2
        alpha = min(1.0, max(0.0, (seconds - t) / 0.3), t / 0.06 if t < 0.06 else 1.0)
        key = (round(sc, 3), round(alpha, 2))
        if key not in cache:
            frame = Image.new("RGBA", (cw, ch), (0, 0, 0, 0))
            im = img.resize((max(1, int(w * sc)), max(1, int(h * sc))), Image.LANCZOS)
            if alpha < 1:
                a = im.getchannel("A").point(lambda v: int(v * alpha))
                im.putalpha(a)
            frame.alpha_composite(im, ((cw - im.width) // 2, (ch - im.height) // 2))
            cache[key] = frame
        cache[key].save(pattern % k, compress_level=1)
    return n


# ---------------------------------------------------------------------------
# Cold open (biggest moment first, rewind to the start) and loop ending
# ---------------------------------------------------------------------------
# Words that mark a reaction worth opening on ("bhai ye kya hua", "oh no", "headshot").
REACTION_WORDS = {
    "bhai", "bro", "kya", "kyaa", "oh", "ohh", "ooh", "arre", "arey", "abe", "oye", "nahi", "nahin", "no", "what",
    "wow", "omg", "bc", "gaya", "gaye", "mar", "maar", "mara", "maara", "mardiya", "headshot", "kill", "killed",
    "clutch", "bhaag", "bachao", "dekh", "dekho", "hua", "yes", "yesss", "lets", "go", "wtf", "kaise", "pagal",
}
COLD_OPEN_PRE = 0.4    # the cold open starts this long before the peak (the build-up)
COLD_OPEN_TAIL = 2.9   # ... and ends before the follow card / loop seam


def pick_cold_open(source: str, start: float, duration: float, words: List[Dict], beats: List[float],
                   not_before: float, blocked: Optional[List[tuple]] = None) -> Optional[Dict]:
    """The clip's single biggest moment for the cold open, from what is already known: the loudness peaks
    (`beats`, plus the envelope's own maxima) scored by how far they stand above the clip's typical level,
    a bit more when a reaction line is said there. None when the short is too short or nothing stands out.
    `blocked` [(t0, t1)]: other footage (b-roll) is on screen there, so the teaser may not touch it.
    Returns {"peak", "start", "end", "score"} in short time."""
    from ..config import COLD_OPEN_MIN_CLIP, COLD_OPEN_MIN_PEAK, COLD_OPEN_SECONDS

    if duration < COLD_OPEN_MIN_CLIP:
        return None
    lo, hi = not_before + COLD_OPEN_PRE, duration - COLD_OPEN_TAIL - (COLD_OPEN_SECONDS - COLD_OPEN_PRE)
    if hi <= lo:
        return None
    try:
        raw = subprocess.run(
            ["ffmpeg", "-v", "error", "-ss", f"{start:.3f}", "-i", source, "-t", f"{duration:.3f}",
             "-vn", "-ac", "1", "-ar", "8000", "-f", "s16le", "-"], capture_output=True, check=True).stdout
    except subprocess.CalledProcessError:
        return None
    pcm = np.frombuffer(raw, dtype=np.int16).astype(np.float32)
    n = len(pcm) // 800  # 0.1 s windows
    if n < 20:
        return None
    rms = np.sqrt((pcm[: n * 800].reshape(n, 800) ** 2).mean(axis=1))
    typical = max(1.0, float(np.median(rms)))

    def level(t: float) -> float:
        i = int(t * 10)
        seg = rms[i:i + 5]  # the half second from the peak on
        return float(seg.mean()) if len(seg) else 0.0

    cands = {round(b, 1) for b in beats}
    smooth = np.convolve(rms, np.ones(3) / 3, mode="same")
    for i in np.argsort(smooth)[::-1][:40]:  # the envelope's own loudest spots (beats need PUNCH_IN on)
        t = round(i / 10.0, 1)
        if all(abs(t - c) >= 1.0 for c in cands):
            cands.add(t)
    best = None
    for t in sorted(cands):
        if not lo <= t <= hi:
            continue
        if any(t - COLD_OPEN_PRE < b1 and t - COLD_OPEN_PRE + COLD_OPEN_SECONDS > b0 for b0, b1 in blocked or []):
            continue
        score = level(t) / typical
        said = [re.sub(r"[^\w]", "", str(w["word"]).lower()) for w in words if t - 0.6 <= w["start"] <= t + 1.0]
        if any(s in REACTION_WORDS for s in said) or any(str(w["word"]).endswith(("!", "?")) for w in words
                                                         if t - 0.6 <= w["start"] <= t + 1.0):
            score *= 1.25
        if best is None or score > best[1]:
            best = (t, score)
    if best is None or best[1] < COLD_OPEN_MIN_PEAK:
        print(f"[edit] cold open: no clear peak "
              f"({'none in range' if best is None else f'best {best[1]:.1f}x at {best[0]:.1f}s'}); skipped", flush=True)
        return None
    peak = float(best[0])
    a = round(peak - COLD_OPEN_PRE, 3)
    return {"peak": peak, "start": a, "end": round(a + COLD_OPEN_SECONDS, 3), "score": round(float(best[1]), 2)}


def _rewind_sound(length: float) -> np.ndarray:
    """Tape rewind: a warbling chirp climbing in pitch over hiss (or your assets/sfx/rewind* file)."""
    n = int(SR * length)
    clip = _user_sfx("rewind", length)
    if clip is not None:
        out = np.zeros(n, dtype=np.float32)
        out[: min(n, len(clip))] = clip[:n]
        return out * 0.6
    t = np.arange(n, dtype=np.float32) / SR
    u = t / max(length, 1e-3)
    freq = (380 + 2400 * u ** 1.5) * (1 + 0.22 * np.sin(2 * np.pi * 26 * t))
    tone = np.tanh(2.5 * np.sin(2 * np.pi * np.cumsum(freq) / SR))
    hiss = np.diff(np.random.default_rng(5).standard_normal(n + 1).astype(np.float32))
    env = np.minimum(1, t / 0.03) * np.minimum(1, (length - t) / 0.06).clip(0, 1)
    out = (0.55 * tone + 0.25 * hiss) * env
    return (0.6 * out / (np.abs(out).max() + 1e-6)).astype(np.float32)


def _rewind_icon(path: str) -> None:
    """◀◀ REWIND badge for the reverse scrub."""
    from PIL import Image, ImageDraw, ImageFont

    im = Image.new("RGBA", (360, 230), (0, 0, 0, 0))
    d = ImageDraw.Draw(im)
    for dx in (0, 110):
        tri = [(70 + dx, 80), (170 + dx, 20), (170 + dx, 140)]
        d.polygon([(x + 5, y + 6) for x, y in tri], fill=(0, 0, 0, 150))
        d.polygon(tri, fill=(255, 255, 255, 245))
    font = ImageFont.truetype(os.path.join(FONT_DIR, "Montserrat-ExtraBold.ttf"), 46)
    l, _, r, _ = font.getbbox("REWIND")
    d.text(((360 - (r - l)) / 2 - l, 160), "REWIND", font=font, fill=(255, 255, 255, 245),
           stroke_width=3, stroke_fill=(0, 0, 0, 200))
    im.save(path)


def _frame_count(path: str, fps: int) -> int:
    try:
        out = subprocess.run(["ffprobe", "-v", "error", "-select_streams", "v:0", "-show_entries",
                              "stream=nb_frames,duration", "-of", "json", path],
                             capture_output=True, text=True, check=True).stdout
        s = json.loads(out)["streams"][0]
        if str(s.get("nb_frames", "")).isdigit():
            return int(s["nb_frames"])
        return int(round(float(s["duration"]) * fps))
    except Exception:
        return 0


COLD_OPEN_REST = 11  # after a cold open the next 11 shorts go without, whatever job they come from (owner: once in 10 to 12 videos)


def _cold_open_file() -> str:
    from ..config import LOCAL_OUTPUT_DIR

    return os.path.join(LOCAL_OUTPUT_DIR, "cold_open_history.json")


def _cold_open_history() -> List[bool]:
    """Did the last shorts open with the teaser + rewind? Oldest first."""
    try:
        with open(_cold_open_file(), encoding="utf-8") as f:
            data = json.load(f)
        return [bool(x) for x in data] if isinstance(data, list) else []
    except (OSError, ValueError):
        return []


def _remember_cold_open(used: bool) -> None:
    if used:
        print("[edit] cold open: the loudest moment first, then the rewind", flush=True)
    history = _cold_open_history()[-29:] + [used]
    try:
        with open(_cold_open_file(), "w", encoding="utf-8") as f:
            json.dump(history, f)
    except OSError:
        pass


_COLD_OPEN_USED = False  # set once a short of this run got the cold open + rewind


def _file_fps(path: str) -> int:
    """Frame rate of a video file (rounded), 0 when it can't be read."""
    try:
        out = subprocess.run(["ffprobe", "-v", "error", "-select_streams", "v:0", "-show_entries",
                              "stream=r_frame_rate", "-of", "csv=p=0", path],
                             capture_output=True, text=True, check=True).stdout.strip()
        num, _, den = out.partition("/")
        return int(round(float(num) / float(den or 1)))
    except Exception:
        return 0


def hook_loop_pass(path: str, work: str, fps: int, cold: Optional[Dict], loop: bool) -> Optional[Dict]:
    """On the finished short: put the cold open + rewind in front (everything of the short itself, captions
    and effects included, plays unchanged after it) and/or crossfade the last LOOP_SECONDS into the first
    frame so the Short loops. Returns {"duration", "shift"} or None when ffmpeg failed (short left as is)."""
    from ..config import COLD_OPEN_SECONDS, LOOP_SECONDS, REWIND_SECONDS

    src = os.path.abspath(path)
    fps = _file_fps(src) or fps  # the finished short's own rate: frame maths must match the file
    main_frames = _frame_count(src, fps)
    if main_frames < fps * 2:
        return None
    inputs, fc = [], []
    first = 0  # frame of the short the finished video opens on
    if cold:
        a = int(round(cold["start"] * fps))
        b = a + int(round(COLD_OPEN_SECONDS * fps))
        n = max(6, int(round(REWIND_SECONDS * fps)))
        # reverse scrub from the end of the cold open back to frame 0: slow at first, then racing back
        picks = sorted({int(round((b - 1) * (1 - (k / (n - 1)) ** 1.6))) for k in range(n)})
        rw_len = len(picks) / fps
        write_wav(os.path.join(work, "rewind.wav"), _rewind_sound(rw_len))
        _rewind_icon(os.path.join(work, "rewind.png"))
        inputs += ["-ss", f"{a / fps:.4f}", "-t", f"{(b - a) / fps + 0.5:.4f}", "-i", src,   # 0 cold open
                   "-t", f"{b / fps + 0.5:.4f}", "-i", src,                                  # 1 scrub source
                   "-loop", "1", "-framerate", str(fps), "-i", "rewind.png",                 # 2
                   "-i", "rewind.wav",                                                       # 3
                   "-i", src]                                                                # 4 the short
        sel = "+".join(f"eq(n\\,{p})" for p in picks)
        fmt = "aformat=sample_fmts=fltp:sample_rates=48000:channel_layouts=stereo"
        fc += [
            f"[0:v]trim=end_frame={b - a},setpts=PTS-STARTPTS[co]",
            f"[0:a]{fmt},atrim=end={(b - a) / fps:.4f},asetpts=PTS-STARTPTS,"
            f"afade=t=out:st={(b - a) / fps - 0.08:.4f}:d=0.08[coa]",
            f"[1:v]select='{sel}',reverse,setpts=N/{fps}/TB,eq=saturation=0.35:contrast=1.2:brightness=0.03,"
            f"rgbashift=rh=-10:bh=10,noise=alls=22:allf=t[rw0]",
            f"[2:v]format=rgba[ic]",
            f"[rw0][ic]overlay=x=(W-w)/2:y=H*0.40-h/2:shortest=1,trim=end_frame={len(picks)}[rw]",
            f"[3:a]{fmt},apad,atrim=end={rw_len:.4f}[rwa]",
            "[4:v]setpts=PTS-STARTPTS[mn]",
            f"[4:a]{fmt},asetpts=PTS-STARTPTS[mna]",
        ]
        fc.append("[co][coa][rw][rwa][mn][mna]concat=n=3:v=1:a=1[cv][ca]")
        first, total = a, (b - a) + len(picks) + main_frames
        shift = (b - a + len(picks)) / fps
    else:
        inputs += ["-i", src]
        fc += ["[0:v]null[cv]", "[0:a]anull[ca]"]
        total, shift = main_frames, 0.0
    t_total = total / fps
    if loop:
        lf = max(2, int(round(LOOP_SECONDS * fps)))
        lsec = lf / fps
        still = len([x for x in inputs if x == "-i"])
        inputs += ["-ss", f"{first / fps:.4f}", "-t", "1", "-i", src]
        fc += [
            f"[{still}:v]trim=end_frame=1,setpts=PTS-STARTPTS,loop=loop={lf + 2}:size=1:start=0,"
            f"setpts=N/{fps}/TB,fps={fps},format=yuv420p,settb=AVTB[still]",
            f"[cv]fps={fps},format=yuv420p,settb=AVTB[cvf]",
            f"[cvf][still]xfade=transition=fade:duration={lsec:.4f}:offset={t_total - lsec:.4f},"
            f"trim=end_frame={total}[v]",
            f"[ca]afade=t=out:st={max(0.0, t_total - 0.4):.4f}:d=0.4,atrim=end={t_total:.4f}[a]",
        ]
    else:
        fc += [f"[cv]format=yuv420p[v]", "[ca]anull[a]"]
    out = os.path.join(work, "hookloop.mp4")
    cmd = (["ffmpeg", "-y", "-loglevel", "error"] + inputs + ["-filter_complex", ";".join(fc),
           "-map", "[v]", "-map", "[a]", "-r", str(fps)] + video_encode_args(VIDEO_CRF, VIDEO_PRESET) +
           ["-c:a", "aac", "-b:a", AUDIO_BITRATE, "-ar", "48000", "-movflags", "+faststart", out])
    proc = subprocess.run(cmd, cwd=work, capture_output=True, text=True, encoding="utf-8", errors="replace")
    if proc.returncode != 0 or not os.path.isfile(out) or os.path.getsize(out) < 50_000:
        print(f"[edit] cold open / loop pass failed: {proc.stderr.strip()[-600:]}", flush=True)
        return None
    shutil.move(out, src)
    return {"duration": round(t_total, 3), "shift": round(shift, 3)}


def _loudest(source: str, start: float, duration: float, beats: List[float]) -> Optional[float]:
    """The single biggest moment (for boom + shake + flash): the loudest punch-in beat."""
    if not beats:
        return None
    try:
        raw = subprocess.run(
            ["ffmpeg", "-v", "error", "-ss", f"{start:.3f}", "-i", source, "-t", f"{duration:.3f}",
             "-vn", "-ac", "1", "-ar", "8000", "-f", "s16le", "-"],
            capture_output=True, check=True,
        ).stdout
    except subprocess.CalledProcessError:
        return beats[0]
    pcm = np.abs(np.frombuffer(raw, dtype=np.int16).astype(np.float32))

    def level(t: float) -> float:
        i = int(t * 8000)
        seg = pcm[i:i + 4000]
        return float(seg.mean()) if len(seg) else 0.0

    return max(beats, key=level)
