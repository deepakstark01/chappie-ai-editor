"""Sound design: a per-emotion sound-effect pack (assets/sfx_pack).

assets/sfx_pack/manifest.json has one entry per sound {file, emotions, hit, source, url, page, licence}.
Each emoji burst / sticker / ?! mark / keyword gets the sound of its emotion: 💀 vine-boom style bass hit,
🤡🤦😭 fail trombone, 😱🤯 riser / sting, 🔥💯😎 air horn / fanfare, 😂🤣 cartoon laugh / quack,
🤔 ? hmm / record scratch, 😡😤 angry hit, 😍🥺 sparkle, 👀😏 sus whoosh, keyword = impact, hook = pop.
A sound is never used twice in a row, the files of an emotion rotate (least used in this short first, then
ones the last shorts did not use), and a short gets at most SFX_MAX of them (default 6, SFX_GAP s apart).
Every file is stored at one common loudness; KIND_GAIN sets each emotion's level under the voice.
No background music (the owner wants SFX only). Rebuild the pack with tools/fetch_sfx.py.
"""
import json
import os
import random
import subprocess
from typing import Dict, List, Optional, Sequence, Tuple

import numpy as np

SR = 48000
_HERE = os.path.dirname(os.path.abspath(__file__))
ASSETS = os.path.abspath(os.path.join(_HERE, "..", "..", "assets"))
PACK_DIR = os.path.abspath(os.path.expanduser(os.getenv("SFX_PACK_DIR", "").strip()
                                              or os.path.join(ASSETS, "sfx_pack")))

# emoji / mark → emotion of the sound
EMOJI_EMOTION = {
    "💀": "dead",
    "🤡": "fail", "🤦": "fail", "😭": "fail", "😅": "fail", "😬": "fail", "🙄": "fail",
    "😱": "shock", "🤯": "shock", "😳": "shock", "🥶": "shock", "!": "shock",
    "🔥": "win", "💯": "win", "😎": "win", "👍": "win", "🫡": "win", "🤌": "win",
    "😂": "laugh", "🤣": "laugh",
    "🤔": "question", "?": "question",
    "😡": "angry", "😤": "angry",
    "😍": "love", "🥺": "love",
    "👀": "sus", "😏": "sus",
    "⏳": "wait",
}
# a reaction GIF's search words → emotion
GIF_WORDS = [("laugh", "laugh"), ("lol", "laugh"), ("shock", "shock"), ("surpris", "shock"), ("mind", "shock"),
             ("facepalm", "fail"), ("fail", "fail"), ("cry", "fail"), ("angry", "angry"), ("rage", "angry"),
             ("win", "win"), ("dance", "win"), ("think", "question"), ("confus", "question"), ("love", "love"),
             ("sus", "sus"), ("side eye", "sus"), ("dead", "dead")]
# relative level of each kind on the pack's common loudness (tuned by ear + ebur128 on test shorts)
KIND_GAIN = {
    "dead": 0.55, "glitch": 0.40, "fail": 0.45, "shock": 0.45, "win": 0.40, "laugh": 0.45, "question": 0.50,
    "angry": 0.45, "love": 0.40, "sus": 0.45, "wait": 0.40, "impact": 0.38, "pop": 0.30, "whoosh": 0.22,
}
def _env_float(name: str, default: float) -> float:
    try:
        return float(os.getenv(name, str(default)))
    except ValueError:
        return default


# ---------------------------------------------------------------------------
# Audio I/O and analysis (also used by tools/fetch_sfx.py)
# ---------------------------------------------------------------------------
def load(path: str, sr: int = SR, channels: int = 1, start: float = 0.0,
         length: Optional[float] = None) -> Optional[np.ndarray]:
    """Decode with ffmpeg → float32 (n,) mono or (n, 2) stereo. None on failure."""
    cmd = ["ffmpeg", "-v", "error"]
    if start > 0:
        cmd += ["-ss", f"{start:.3f}"]
    cmd += ["-i", path]
    if length:
        cmd += ["-t", f"{length:.3f}"]
    cmd += ["-ac", str(channels), "-ar", str(sr), "-f", "f32le", "-"]
    try:
        raw = subprocess.run(cmd, capture_output=True, check=True).stdout
    except (OSError, subprocess.CalledProcessError):
        return None
    a = np.frombuffer(raw, dtype=np.float32).copy()
    if not len(a):
        return None
    return a.reshape(-1, 2) if channels == 2 else a


def short_rms(a: np.ndarray, sr: int = SR, win: float = 0.05) -> np.ndarray:
    mono = a.mean(axis=1) if a.ndim == 2 else a
    n = max(1, int(sr * win))
    k = len(mono) // n
    if k == 0:
        return np.array([float(np.sqrt((mono ** 2).mean()))])
    return np.sqrt((mono[: k * n].reshape(k, n) ** 2).mean(axis=1))


def hit_time(a: np.ndarray, sr: int = SR) -> float:
    """Where the sound 'lands': the start of its loudest part (first 50 ms window ≥ 70% of the loudest).
    A riser lands at its end, a whoosh in its middle, a boom at once. The editor puts this on the moment."""
    r = short_rms(a, sr)
    if not len(r) or r.max() <= 0:
        return 0.0
    return round(float(np.argmax(r >= 0.7 * r.max())) * 0.05, 3)


# ---------------------------------------------------------------------------
# Library
# ---------------------------------------------------------------------------
def _manifest(folder: str) -> List[Dict]:
    try:
        with open(os.path.join(folder, "manifest.json"), encoding="utf-8") as f:
            items = json.load(f).get("items", [])
    except (OSError, ValueError, AttributeError):
        return []
    return [i for i in items if os.path.isfile(os.path.join(folder, i.get("file", "")))]


def _history_path(name: str) -> str:
    from ..config import LOCAL_OUTPUT_DIR

    return os.path.join(LOCAL_OUTPUT_DIR, name)


def _read_history(name: str) -> List:
    try:
        with open(_history_path(name), encoding="utf-8") as f:
            return json.load(f)
    except (OSError, ValueError):
        return []


def _write_history(name: str, entry, keep: int = 4) -> None:
    try:
        old = _read_history(name)
        os.makedirs(os.path.dirname(_history_path(name)), exist_ok=True)
        with open(_history_path(name), "w", encoding="utf-8") as f:
            json.dump((old + [entry])[-keep:], f, ensure_ascii=False)
    except OSError:
        pass


class SfxPack:
    """Per-emotion sounds from assets/sfx_pack. pick() never returns the file used just before, prefers
    files not used yet in this short and not used in the last shorts."""

    def __init__(self, folder: str = PACK_DIR):
        self.folder = folder
        self.items = _manifest(folder)
        self.recent = {f for h in _read_history("sfx_history.json") for f in h}
        self.used: List[str] = []
        self._cache: Dict[str, np.ndarray] = {}

    def __bool__(self) -> bool:
        return bool(self.items)

    def has(self, kind: str) -> bool:
        return any(kind in i.get("emotions", []) for i in self.items)

    def pick(self, kind: str) -> Optional[Dict]:
        pool = [i for i in self.items if kind in i.get("emotions", [])]
        if not pool:
            return None
        last = self.used[-1] if self.used else None
        # the owner's pack first (priority 0); a downloaded fallback only when it has nothing else
        own = [i for i in pool if i.get("priority", 1) == 0]
        fresh = ([i for i in own if i["file"] != last] or [i for i in pool if i["file"] != last] or pool)
        # least used in this short first, then not heard in the last shorts, then random
        random.shuffle(fresh)
        fresh.sort(key=lambda i: (self.used.count(i["file"]), i["file"] in self.recent))
        item = fresh[0]
        self.used.append(item["file"])
        return item

    def audio(self, item: Dict) -> Optional[np.ndarray]:
        f = item["file"]
        if f not in self._cache:
            a = load(os.path.join(self.folder, f))
            if a is None:
                return None
            self._cache[f] = a
        return self._cache[f]

    def remember(self) -> None:
        if self.used:
            _write_history("sfx_history.json", sorted(set(self.used)))


def emotion_of(emoji: str) -> Optional[str]:
    return EMOJI_EMOTION.get((emoji or "").replace("️", "").strip())


def gif_emotion(query: str) -> Optional[str]:
    q = (query or "").lower()
    return next((emo for key, emo in GIF_WORDS if key in q), None)


def plan_events(moments: Dict[str, List[Dict]], stickers: Sequence[Dict], hook: bool,
                skip_times: Sequence[float] = (), max_events: Optional[int] = None,
                min_gap: Optional[float] = None) -> List[Dict]:
    """One sound per on-screen moment: [{t, kind, why}]. Emoji / sticker emotions beat a keyword impact at
    the same moment; at most SFX_MAX sounds (default 6), SFX_GAP s apart (default 0.9), so it stays tasteful."""
    max_events = int(_env_float("SFX_MAX", 6)) if max_events is None else max_events
    min_gap = _env_float("SFX_GAP", 0.9) if min_gap is None else min_gap
    cand: List[Tuple[int, Dict]] = []  # (priority, event): lower wins
    skip = [round(float(t), 2) for t in skip_times]
    for e in moments.get("emojis", []):
        kind = emotion_of(e.get("emoji", ""))
        if kind and kind != "wait" and round(float(e["t"]), 2) not in skip:
            cand.append((0, {"t": float(e["t"]), "kind": kind, "why": e.get("emoji", "")}))
    for s in stickers:
        kind = emotion_of(s.get("label", "")) if s.get("kind") == "lottie" else gif_emotion(s.get("label", ""))
        cand.append((0, {"t": float(s["t"]), "kind": kind or "pop", "why": f"sticker {s.get('label', '')}"}))
    for m in moments.get("marks", []):
        kind = emotion_of(m.get("mark", ""))
        if kind:
            cand.append((1, {"t": float(m["t"]), "kind": kind, "why": f"mark {m.get('mark')}"}))
    for k in moments.get("keywords", []):
        cand.append((2, {"t": float(k["t"]), "kind": "impact", "why": f"keyword {k.get('text', '')}"}))
    out: List[Dict] = []
    for _, ev in sorted(cand, key=lambda x: (x[0], x[1]["t"])):
        if len(out) >= max_events:
            break
        if all(abs(ev["t"] - o["t"]) >= min_gap for o in out):
            out.append(ev)
    if hook and all(o["t"] > 0.6 for o in out):
        out.append({"t": 0.05, "kind": "pop", "why": "hook title"})
    return sorted(out, key=lambda e: e["t"])


def write_wav(path: str, audio: np.ndarray) -> None:
    import wave

    ch = 2 if audio.ndim == 2 else 1
    pcm = (np.clip(audio, -1, 1) * 32767).astype(np.int16)
    with wave.open(path, "wb") as w:
        w.setnchannels(ch)
        w.setsampwidth(2)
        w.setframerate(SR)
        w.writeframes(pcm.tobytes())
