"""Chappie web interface: talk to Chappie from the phone or any browser.

    python chappie_web.py            # http://<this PC>:8765

One password (CHAPPIE_WEB_PASSWORD in .env, made on first start) protects everything.
Only the standard library is used. Shorts jobs started here run one at a time and
wait while another shorts run is busy on this PC (16 GB RAM).
"""
import glob
import hashlib
import hmac
import json
import os
import re
import secrets
import shutil
import socket
import subprocess
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from typing import Any, Dict, List, Optional
from urllib.parse import parse_qs, quote, unquote, urlparse

from src.assistant.voice_assistant import Chappie
from src.core.queue import JobStatus
from src.skills.shorts_skill import ShortsSkill, find_youtube_url, has_travel_clips, reference_link
from src.utils import recycle
from src.utils.config import PROJECT_ROOT, section
from src.utils.logger import get_logger
from src.web import bots, thumbs

logger = get_logger("web")

STATIC_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), "static")
STATIC_FILES = {  # page assets served from STATIC_DIR without login
    "/tailwind.js": "text/javascript; charset=utf-8",
    "/logo-192.png": "image/png",
    "/logo-512.png": "image/png",
    "/manifest.webmanifest": "application/manifest+json",
}
NIGHT_LOGS = os.path.join(PROJECT_ROOT, "night_logs")
COOKIE = "chappie_session"
MAX_BODY = 64 * 1024
MAX_MESSAGES = 300
INTERRUPTED = "Interrupted: Chappie web stopped while this job was running. Press Resume to go on."
UPLOAD_EXTS = (".mp4", ".mkv", ".mov", ".webm", ".m4v")
MAX_UPLOAD = 12 * 1024 ** 3   # one uploaded video
MAX_CLIPS = 30                # videos picked together for one long video
KEEP_FREE = 5 * 1024 ** 3     # disk space an upload must leave free
UPLOAD_KEEP_DAYS = 7          # uploaded sources older than this are removed at start
RUN_NAME = re.compile(r"\d{4}-?\d\d-?\d\d[ _]")  # "2026-12-26 16-51 — title", "20261226_135442_title"
SECOND_SHORTS = "D:\\Shorts"  # new shorts go here when the normal shorts disk is nearly full
SHORTS_FREE = 15 * 1024 ** 3  # free space the normal shorts disk needs to get a new job's shorts
LOGIN_TRIES = 5          # wrong passwords allowed ...
LOGIN_LOCK_SECONDS = 300  # ... before logins are refused for this long


SETTINGS_FILE = os.path.join(PROJECT_ROOT, "data", "web_settings.json")
# What each local model is good for (shown under the model pickers). Models not listed get their size only.
MODEL_INFO = {
    "gemma4:12b": "Recommended: the stable one. Hears audio, best Hinglish spelling, follows rules. ~9 GB, fast.",
    "gemma4:26b-a4b-it-qat": "Maybe better edit ideas, less stable. No audio, weaker Hinglish spelling. 15 GB, slower, needs free RAM.",
    "gpt-oss:20b": "OpenAI open model, text only. 13 GB. Test result unclear: no stickers, a misspelt keyword.",
}
# Star ratings (0-5) per skill, from the tests on 2026-12-08; the user can change them in the page.
SKILLS = {"edit": "Edit ideas", "hinglish": "Hinglish", "stable": "Stable", "audio": "Hears audio", "speed": "Speed"}
RATINGS = {
    "gemma4:12b": {"edit": 4, "hinglish": 4, "stable": 5, "audio": 4, "speed": 4},
    "gemma4:26b-a4b-it-qat": {"edit": 4, "hinglish": 2, "stable": 3, "audio": 0, "speed": 3},
    "gpt-oss:20b": {"edit": 2, "hinglish": 2, "stable": 3, "audio": 0, "speed": 3},
}
NON_CHAT = ("embed", "whisper", "minilm")  # models that cannot chat
ALLOWED_MODELS = ("gemma4:12b",)


def ollama_url() -> str:
    return str((section("ollama") or {}).get("base_url", "http://localhost:11434")).rstrip("/")


def list_models(user_ratings: Optional[Dict[str, Dict[str, int]]] = None) -> List[Dict[str, Any]]:
    """Local Ollama models that can chat: name, size, note, star ratings (the user's own edits win).
    [] when Ollama is not running."""
    import urllib.request

    try:
        with urllib.request.urlopen(ollama_url() + "/api/tags", timeout=5) as r:
            tags = json.loads(r.read().decode("utf-8")).get("models", [])
    except Exception:
        return []
    out = []
    for m in tags:
        name = str(m.get("name", ""))
        if not name or any(k in name.lower() for k in NON_CHAT) or name not in ALLOWED_MODELS:
            continue
        gb = round((m.get("size") or 0) / 1024 ** 3, 1)
        stars = dict(RATINGS.get(name, {}), **((user_ratings or {}).get(name) or {}))
        out.append({"name": name, "gb": gb, "note": MODEL_INFO.get(name, f"{gb} GB. No notes yet."), "stars": stars})
    known = list(MODEL_INFO)
    out.sort(key=lambda m: (known.index(m["name"]) if m["name"] in known else 99, m["name"]))
    return out


NAMES_FILE = os.path.join(PROJECT_ROOT, "data", "source_names.json")
YT_ID_RE = re.compile(r"(?:v=|youtu\.be/|/live/|/shorts/|/embed/)([A-Za-z0-9_-]{11})")


class SourceNames:
    """"Channel → title" for a YouTube link (YouTube oEmbed, looked up once in the background, then kept
    in data/source_names.json); a file path shows its file name."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._asked: set = set()
        try:
            with open(NAMES_FILE, encoding="utf-8") as f:
                self.names: Dict[str, str] = json.load(f)
        except (OSError, ValueError):
            self.names = {}

    def label(self, source: str) -> str:
        source = str(source or "")
        m = YT_ID_RE.search(source)
        if not m:
            return os.path.basename(source.rstrip("/\\")) or source
        vid = m.group(1)
        with self._lock:
            if vid in self.names:
                return self.names[vid]
            if vid not in self._asked:
                self._asked.add(vid)
                threading.Thread(target=self._fetch, args=(vid,), daemon=True).start()
        return vid

    def _fetch(self, vid: str) -> None:
        import urllib.request

        url = "https://www.youtube.com/oembed?format=json&url=" + quote(f"https://www.youtube.com/watch?v={vid}")
        try:
            with urllib.request.urlopen(url, timeout=10) as r:
                d = json.loads(r.read().decode("utf-8"))
        except Exception:
            return
        title, channel = str(d.get("title") or "").strip(), str(d.get("author_name") or "").strip()
        if not title:
            return
        with self._lock:
            self.names[vid] = f"{channel} → {title}" if channel else title
            try:
                os.makedirs(os.path.dirname(NAMES_FILE), exist_ok=True)
                with open(NAMES_FILE, "w", encoding="utf-8") as f:
                    json.dump(self.names, f, ensure_ascii=False)
            except OSError:
                pass


def load_settings() -> Dict[str, Any]:
    try:
        with open(SETTINGS_FILE, encoding="utf-8") as f:
            data = json.load(f)
        return data if isinstance(data, dict) else {}
    except (OSError, ValueError):
        return {}


def save_settings(data: Dict[str, Any]) -> None:
    try:
        os.makedirs(os.path.dirname(SETTINGS_FILE), exist_ok=True)
        with open(SETTINGS_FILE, "w", encoding="utf-8") as f:
            json.dump(data, f, indent=2)
    except OSError:
        logger.error("could not save web settings")


WEB_CROPS = ("auto-pro", "action-pro", "clean", "raw", "auto", "auto-full", "auto-clean", "face", "face-clean", "blur", "action")


def footage_choice(on: Any, text: str):
    """What the b-roll box asks for: None = no b-roll, True = Gemma finds the footage itself,
    or the trailer / clip links and searches typed there (one per line, or comma)."""
    if str(on).strip().lower() not in ("1", "true", "on", "yes"):
        return None
    items = [" ".join(x.split()) for x in re.split(r"[\r\n,]+", text or "")]
    return [x[:300] for x in items if x][:8] or True


def footage_note(footage) -> str:
    if not footage:
        return ""
    return " (b-roll: AI finds footage)" if footage is True else f" (b-roll: {len(footage)} links)"


# --------------------------------------------------------------------------- progress
CLIP_RE = re.compile(r"\[clip/local\] (\d+)/(\d+)(?:: *([^\r\n]*))?")
FAILED_RE = re.compile(r"\[clip/local\] (\d+) failed")
AUDIO_RE = re.compile(r"\(([\d.]+) min of audio\)")
# what one short is at, by the last of these marks in its part of the log
CLIP_STEPS = [("[edit] caption check", 0.25, "Choosing effects and stickers"), ("[design]", 0.35, "Choosing the look"),
              ("[video edit]", 0.4, "Drawing captions and graphics"), ("[sound] sfx", 0.7, "Adding sounds and saving the video")]
LONG_RE = re.compile(r"\[long\] progress (\d+)([^\n]*)")
ACTION_RE = re.compile(r"\[action\] Gemma is watching part (\d+)/(\d+)")
SCAN_RE = re.compile(r"\[scan (\d+)/(\d+)\]")
CHUNK_RE = re.compile(r"\[highlights\] chunk (\d+)/(\d+)")


def folder_size(folder: str):
    """(files, bytes) in a folder and everything below it."""
    count = size = 0
    for root, _, files in os.walk(folder):
        for f in files:
            try:
                size += os.path.getsize(os.path.join(root, f))
                count += 1
            except OSError:
                pass
    return count, size


def read_tail(path: str, size: int = 300_000) -> str:
    try:
        with open(path, "rb") as f:
            f.seek(max(0, os.path.getsize(path) - size))
            return f.read().decode("utf-8", errors="replace")
    except OSError:
        return ""


def parse_progress(text: str) -> Dict[str, Any]:
    """Where a shorts run is, read from its log: stage, short i of n, rough percent."""
    steps = LONG_RE.findall(text)
    if steps:
        return {"stage": "long", "percent": min(99, int(steps[-1][0])), "what": steps[-1][1].strip()[:60]}
    text = text[max(0, text.rfind("[resume]")):]  # a resumed run goes on in the same log
    if text.rfind("[raw part] saving") > max(text.rfind("[raw part] saved"), text.rfind("[raw part] not saved")):
        return {"stage": "raw", "percent": 5}
    clips = list(CLIP_RE.finditer(text))
    if clips:
        i, n = int(clips[-1][1]), max(1, int(clips[-1][2]))
        now, part, doing = text[clips[-1].end():], 0.05, "Cutting the clip and reading the words"
        for mark, share, what in CLIP_STEPS:
            if mark in now:
                part, doing = share, what
        return {"stage": "clip", "clip": i, "total": n, "title": (clips[-1][3] or "").strip()[:80], "doing": doing,
                "failed": len(set(FAILED_RE.findall(text))), "percent": min(99, int(42 + 58 * (i - 1 + part) / n))}
    if "[download/clips]" in text or "[pipeline/local]" in text:
        return {"stage": "cut", "percent": 40}
    scans = SCAN_RE.findall(text)
    if scans:  # travel: Gemma labels every clip of the folder
        a, b = int(scans[-1][0]), max(1, int(scans[-1][1]))
        return {"stage": "travel", "percent": 2 + int(38 * a / b)}
    parts = ACTION_RE.findall(text)
    if parts:
        a, b = int(parts[-1][0]), max(1, int(parts[-1][1]))
        return {"stage": "action", "percent": 10 + int(29 * (a - 1) / b)}
    if "[action]" in text:
        return {"stage": "action", "percent": 5}
    chunks = CHUNK_RE.findall(text)
    if chunks:
        a, b = int(chunks[-1][0]), max(1, int(chunks[-1][1]))
        return {"stage": "highlights", "part": a, "parts": b, "percent": 30 + int(9 * (a - 1) / b)}
    if "[highlights]" in text or "[one short]" in text:
        return {"stage": "highlights", "percent": 30}
    if "[transcribe" in text:
        long = AUDIO_RE.search(text)
        return {"stage": "transcribe", "minutes": round(float(long[1])) if long else None, "percent": 10}
    return {"stage": "download", "percent": 2}


class ProgressTracker:
    """Remembers when each short of a run started, to say how long is left."""

    def __init__(self):
        self.runs: Dict[str, Dict[str, Any]] = {}

    def update(self, key: str, prog: Dict[str, Any], now: float) -> Dict[str, Any]:
        run = self.runs.get(key)
        clip = prog.get("clip")
        if run is None or (clip and run["clips"] and clip < max(run["clips"])):  # a new run on the same log
            run = self.runs[key] = {"first": now, "clips": {}}
        if clip:
            run["clips"].setdefault(clip, now)
        out = dict(prog, seen=int(now - run["first"]), eta=None)
        clips = run["clips"]
        if clip and len(clips) >= 2 and clip > min(clips):
            first = min(clips)
            per = (clips[clip] - clips[first]) / (clip - first)
            out["eta"] = max(0, int(per * (prog["total"] - clip + 1) - (now - clips[clip])))
        return out

    def forget(self, keep: List[str]) -> None:
        for key in [k for k in self.runs if k not in keep]:
            del self.runs[key]


# --------------------------------------------------------------------------- password
def load_password() -> str:
    """CHAPPIE_WEB_PASSWORD from the environment / .env; made and saved to .env on first start."""
    pw = os.getenv("CHAPPIE_WEB_PASSWORD", "").strip()
    if pw:
        return pw
    pw = secrets.token_urlsafe(9)
    env_path = os.path.join(PROJECT_ROOT, ".env")
    with open(env_path, "a", encoding="utf-8") as f:
        f.write(f"\nCHAPPIE_WEB_PASSWORD={pw}\n")
    print(f"New web password saved to {env_path}")
    return pw


def session_token(password: str) -> str:
    return hmac.new(password.encode("utf-8"), b"chappie-web-session-v1", hashlib.sha256).hexdigest()


# --------------------------------------------------------------------------- other shorts runs on this PC
class ExternalRuns:
    """Looks for shorts runs started outside this server (a .bat window, Chappie in a terminal)."""

    def __init__(self):
        self.own_pids: set = set()
        self.busy = False
        self.line = ""
        self.log = ""
        self.log_path = ""
        threading.Thread(target=self._loop, daemon=True).start()

    def check(self) -> bool:
        cmd = ("Get-CimInstance Win32_Process -Filter \"Name='python.exe'\" | "
               "Where-Object { $_.CommandLine -match 'main\\.py|travel_cinematic\\.py|long_(video|edit)\\.py' } | "
               "ForEach-Object { \"$($_.ProcessId) $($_.ParentProcessId)\" }")
        try:
            out = subprocess.run(
                ["powershell", "-NoProfile", "-Command", cmd],
                capture_output=True, text=True, timeout=60,
                creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
            ).stdout
        except Exception as e:
            logger.error(f"process check failed: {e}")
            return self.busy
        own = set(self.own_pids)
        found = False
        for row in out.split("\n"):
            parts = row.split()
            if len(parts) == 2 and parts[0].isdigit() and parts[1].isdigit():
                if int(parts[0]) not in own and int(parts[1]) not in own:
                    found = True
        self.busy = found
        self.line, self.log = self._last_log_line() if found else ("", "")
        self.log_path = os.path.join(NIGHT_LOGS, self.log) if self.log else ""
        return found

    @staticmethod
    def _last_log_line():
        try:
            logs = [os.path.join(NIGHT_LOGS, n) for n in os.listdir(NIGHT_LOGS) if n.endswith(".log")]
            newest = max(logs, key=os.path.getmtime)
            if time.time() - os.path.getmtime(newest) > 900:  # the log of an old run, not of the one that is going on
                return "", ""
            with open(newest, "rb") as f:
                f.seek(max(0, os.path.getsize(newest) - 4096))
                tail = f.read().decode("utf-8", errors="replace")
            lines = [s.strip() for s in re.split(r"[\r\n]+", tail) if s.strip()]
            return (lines[-1][:200] if lines else ""), os.path.basename(newest)
        except (OSError, ValueError):
            return "", ""

    def _loop(self):
        while True:
            self.check()
            time.sleep(20)


class QueuedShortsSkill(ShortsSkill):
    """Shorts jobs one after another, and never beside another shorts run on this PC."""

    def __init__(self, external: ExternalRuns, **kwargs):
        super().__init__(**kwargs)
        self.external = external
        self.waiting: List[str] = []
        self.started: Dict[str, float] = {}
        self.pick_folder = lambda: self.shorts_folder  # asked when a job starts, not when it is queued
        self._gate = threading.Lock()
        self._fetch_gate = threading.Lock()  # one prefetch download at a time

    def _spawn(self, args, extra_env=None):
        proc = super()._spawn(args, extra_env)
        self.external.own_pids.add(proc.pid)
        return proc

    def _prefetch(self, args: List[str]) -> None:
        """Download a waiting job's source audio while another job renders (only the download: transcription
        and rendering stay one job at a time). One download at a time; live / upcoming streams are skipped."""
        source = args[2] if len(args) > 2 else ""
        if not source.startswith("http"):
            return
        section = args[args.index("--section") + 1] if "--section" in args else ""
        with self._fetch_gate:
            try:
                proc = super()._spawn([self.python, os.path.join("tools", "prefetch_audio.py"), source, section])
                for line in proc.stdout:
                    if line.startswith("[prefetch]") or "[download/audio]" in line:
                        logger.info(line.strip())
                proc.wait()
            except Exception as e:  # the job downloads it itself then
                logger.warning(f"prefetch failed for {source}: {e}")

    def _run_job(self, job_id: str, args: List[str]) -> None:
        self.waiting.append(job_id)
        fetch = None
        if (self._gate.locked() or len(self.waiting) > 1) and not self.saved_progress(job_id):  # another job is ahead: get this one's audio now
            fetch = threading.Thread(target=self._prefetch, args=(args,), daemon=True)
            fetch.start()
        try:
            with self._gate:
                if fetch:
                    fetch.join()  # never two downloads of the same file
                while self.external.check():
                    if self._cancelled(job_id):
                        return
                    time.sleep(20)
                if self._cancelled(job_id):
                    return
                self.waiting.remove(job_id)
                self.started[job_id] = time.time()
                self.shorts_folder = self.pick_folder()
                super()._run_job(job_id, args)
        finally:
            self.started.pop(job_id, None)
            if job_id in self.waiting:
                self.waiting.remove(job_id)

    def _cancelled(self, job_id: str) -> bool:
        job = self.jobs.get_job(job_id)
        return bool(job and job.status == JobStatus.CANCELLED)

    def cancel(self, job_id: Optional[str] = None) -> int:
        stopped = super().cancel(job_id)
        for jid in ([job_id] if job_id else list(self.waiting)):
            if jid in self.waiting and not self._cancelled(jid):
                self.jobs.cancel_job(jid)
                stopped += 1
        return stopped

    def status(self) -> str:
        text = super().status()
        if self.waiting and not self._procs:
            text = f"{len(self.waiting)} shorts job line mein hai (PC par dusra run chal raha hai)."
        elif self.waiting:
            text += f" {len(self.waiting)} job line mein hai."
        elif self.external.busy and not self._procs:
            text = "PC par ek shorts run chal raha hai (Chappie ke bahar se start hua)."
        return text


# --------------------------------------------------------------------------- app state
class App:
    def __init__(self):
        self.password = load_password()
        self.token = session_token(self.password)
        self.external = ExternalRuns()
        self.bot = Chappie(voice=False)
        self.bot.shorts = QueuedShortsSkill(
            external=self.external, job_manager=self.bot.job_manager, notify=self.notify)
        self.shorts_root = os.path.realpath(self.bot.shorts.shorts_folder)
        upload_dir = os.path.expanduser(str((section("web") or {}).get("upload_dir", os.path.join("data", "uploads"))))
        self.upload_dir = upload_dir if os.path.isabs(upload_dir) else os.path.join(PROJECT_ROOT, upload_dir)
        os.makedirs(self.upload_dir, exist_ok=True)
        self._clean_uploads()
        self.messages: List[Dict[str, Any]] = []
        self._next_id = 1
        self._lock = threading.Lock()
        self._brain = threading.Lock()  # Chappie.handle is not thread-safe
        self.thinking = 0
        self._fails: List[float] = []
        self.tracker = ProgressTracker()
        self._progress_lock = threading.Lock()
        self.settings = load_settings()
        self.bot.shorts.pick_folder = self.pick_folder
        self.source_names = SourceNames()
        if self.settings.get("chat_model") not in (None, "", *ALLOWED_MODELS):
            self.settings["chat_model"] = ALLOWED_MODELS[0]
        if self.settings.get("edit_model") not in (None, "", *ALLOWED_MODELS):
            self.settings["edit_model"] = ""
        if self.settings.get("chat_model"):
            self.bot.ollama.model_name = self.settings["chat_model"]
        elif self.bot.ollama.model_name not in ALLOWED_MODELS:
            self.bot.ollama.model_name = ALLOWED_MODELS[0]
        threading.Thread(target=self._progress_loop, daemon=True).start()
        self._resume()

    def _resume(self) -> None:
        shorts = self.bot.shorts
        for job in shorts.interrupted():
            if job.status == JobStatus.IN_PROGRESS:
                shorts.jobs.update_status(job.id, JobStatus.FAILED, INTERRUPTED)
            else:
                shorts.start_saved(dict(job.params), job_id=job.id)
                logger.info(f"waiting job back in the queue: {job.id}")
        shorts._prune()

    # ---- disks
    @staticmethod
    def _drive(path: str) -> str:
        return os.path.splitdrive(path)[0][:1].upper()

    def second_root(self) -> str:
        """The shorts folder on the other disk, or "" when there is no such disk."""
        drive = self._drive(SECOND_SHORTS)
        return SECOND_SHORTS if drive != self._drive(self.shorts_root) and os.path.isdir(drive + ":\\") else ""

    def pick_folder(self) -> str:
        """Where the next job's shorts are saved: the normal folder (C:), or the second disk when the
        normal one is nearly full and the second has more room."""
        second = self.second_root()
        try:
            if second:
                free = shutil.disk_usage(os.path.splitdrive(self.shorts_root)[0] + "\\").free
                if free < SHORTS_FREE and shutil.disk_usage(os.path.splitdrive(second)[0] + "\\").free > free:
                    os.makedirs(second, exist_ok=True)
                    return second
        except OSError as e:
            logger.error(f"disk check failed: {e}")
        return self.shorts_root

    def _place(self, rel: str):
        """(shorts folder, path parts) of a page path; "@2/..." is the folder on the second disk."""
        parts = rel.split("/")
        if parts[0] == "@2":
            return self.second_root(), parts[1:]
        return self.shorts_root, parts

    def retry_job(self, job_id: str = "", fresh: bool = False) -> str:
        shorts = self.bot.shorts
        new_id = shorts.retry(job_id or None, fresh=fresh)
        saved = shorts.saved_progress(new_id)
        reply = self._queued_reply(f"Resuming: {saved['done']} of {saved['total']} shorts are already done."
                                   if saved else "Job added again.")
        self.add_message("chappie", reply)
        return reply

    def clear_history(self) -> str:
        n = self.bot.shorts.clear_history()
        reply = f"Cleared {n} old job{'s' if n != 1 else ''} and their logs." if n else "History is already empty."
        self.add_message("chappie", reply)
        return reply

    # ---- models
    def set_model(self, kind: str, name: str) -> str:
        """kind "chat" = Chappie's brain (takes effect now); "edit" = default for new shorts jobs."""
        names = [m["name"] for m in list_models()]
        if name and name not in names:
            raise ValueError(f"Model not found in Ollama: {name}")
        if kind == "chat":
            with self._brain:  # not while a chat answer is being made
                self.bot.ollama.model_name = name or "gemma4:12b"
        self.settings[f"{kind}_model"] = name
        save_settings(self.settings)
        return name

    def set_rating(self, model: str, skill: str, stars: int) -> None:
        if skill not in SKILLS or not 0 <= stars <= 5 or not model:
            raise ValueError("bad rating")
        self.settings.setdefault("ratings", {}).setdefault(model, {})[skill] = stars
        save_settings(self.settings)

    def models(self) -> List[Dict[str, Any]]:
        return list_models(self.settings.get("ratings"))

    # ---- chat
    def add_message(self, role: str, text: str, image: str = "") -> None:
        with self._lock:
            self.messages.append({"id": self._next_id, "role": role, "text": text, "ts": time.time(), **({"image": image} if image else {})})
            self._next_id += 1
            del self.messages[:-MAX_MESSAGES]

    def notify(self, text: str) -> None:
        """Job finished / failed: shown in the chat."""
        self.bot.memory.add_interaction("assistant", text)
        self.add_message("chappie", text)

    def make_thumbnail(self, text: str, words: str = "", no_text: bool = False, photo: bool = False) -> Dict[str, str]:
        name, words = thumbs.make(text, self.bot.ollama.model_name, words, no_text, photo)
        return {"name": name, "words": words}

    def chat(self, text: str) -> None:
        self.add_message("user", text)
        if thumbs.wanted(text):
            with self._lock:
                self.thinking += 1

            def draw():
                reply, image = "", ""
                try:
                    image = self.make_thumbnail(text, photo=bool(thumbs.MINE.search(text)))["name"]
                    reply = "Thumbnail ready. All of them are in the Thumbnail tab."
                except ValueError as e:
                    reply = str(e)
                except Exception:
                    logger.exception("thumbnail failed")
                    reply = "The thumbnail could not be made. Try again."
                finally:
                    with self._lock:
                        self.thinking -= 1
                self.add_message("chappie", reply, image)

            threading.Thread(target=draw, daemon=True).start()
            return
        with self._lock:
            self.thinking += 1

        def work():
            try:
                with self._brain:
                    reply = self.bot.handle(text)
                    self.bot.is_running = True  # "exit" must not stop the server
            except Exception as e:
                logger.exception("chat failed")
                reply = f"Something went wrong: {e}"
            finally:
                with self._lock:
                    self.thinking -= 1
            self.add_message("chappie", reply)

        threading.Thread(target=work, daemon=True).start()

    def _edit_model(self, model: str) -> Optional[str]:
        model = (model or self.settings.get("edit_model") or "").strip()
        if model and model not in [m["name"] for m in list_models()]:
            raise ValueError(f"Model not found in Ollama: {model}")
        return model or None

    def _queued_reply(self, first: str) -> str:
        if self.bot.shorts.waiting or self.external.busy:
            return first + " It is in the queue and starts when the current run finishes."
        return first + " Job started."

    def video_length(self, url: str) -> Dict:
        """{"title", "seconds", "live"} of a YouTube link, for the form's part slider."""
        link = find_youtube_url(url)
        if not link:
            raise ValueError("That is not a valid YouTube link.")
        known = self.__dict__.setdefault("_lengths", {})
        if link not in known:
            shorts = self.bot.shorts
            try:
                done = subprocess.run(
                    [shorts.python, os.path.join("tools", "video_length.py"), link], cwd=shorts.clipper_dir,
                    capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=60,
                    env={k: v for k, v in dict(os.environ, PYTHONIOENCODING="utf-8").items() if k != "PYTHONPATH"},
                    creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
                found = json.loads(done.stdout.strip().splitlines()[-1])
            except (subprocess.TimeoutExpired, IndexError, ValueError):
                raise ValueError("The video's length could not be read.") from None
            if found["live"] or not found["seconds"]:
                return found  # may be over in an hour: ask again then
            known[link] = found
        return known[link]

    def make_shorts(self, url: str, num_clips: int, watermark: str, section_range: str,
                    crop: str = "", footage=None, model: str = "", reference: str = "", one: bool = False, captions: bool = True, person: str = "", raw: str = "") -> str:
        link = find_youtube_url(url)
        if not link:
            raise ValueError("That is not a valid YouTube link.")
        model = self._edit_model(model)
        crop, no_broll = crop or "auto-pro", footage is None
        footage = footage if crop in ("auto-pro", "face", "face-clean") else None  # b-roll is for talking head only
        one = one and crop == "auto-pro" and bool(section_range)
        raw = raw if section_range and raw in ("also", "only") else ""
        self.add_message("user", (f"Horizontal video of {section_range}: {link}" if raw == "only" else
                                  (f"One short from {section_range}: {link}" if one else f"{num_clips} shorts: {link}") + footage_note(footage) + (" + horizontal video" if raw else ""))
                         + (f" (model: {model})" if model else ""))
        self.bot.shorts.make_shorts(
            no_broll=no_broll, source=link, num_clips=max(1, min(60, num_clips)),
            watermark=watermark or None, section_range=section_range or None,
            crop=crop or None, broll=footage, model=model, reference=reference, one=one, raw=raw, captions=captions, person=self.bot.shorts.add_person(person))
        reply = self._queued_reply("Shorts job added.")
        self.add_message("chappie", reply)
        return reply

    def make_travel(self, folder: str, num_clips: int, title: str, sub: str,
                    reference: str = "", ref_song: bool = True, style: str = "auto", person: str = "") -> str:
        self.bot.shorts.make_travel(folder, num_clips, title, sub, reference, ref_song, style, self.bot.shorts.add_person(person))
        self.add_message("user", f"{num_clips} travel shorts: {folder}")
        reply = self._queued_reply("Travel job added.")
        self.add_message("chappie", reply)
        return reply

    def finished_videos(self) -> List[Dict[str, str]]:
        """Finished video edits whose footage without captions is still there: shorts can be cut from them."""
        out = []
        roots = [glob.escape(r) for r in (self.shorts_root, self.second_root()) if r]
        for note in [n for r in roots for deep in (("*",), ("*", "*")) for n in glob.glob(os.path.join(r, *deep, "for_clips.json"))]:
            above = os.path.dirname(os.path.dirname(note))
            try:
                with open(note, encoding="utf-8") as f:
                    d = json.load(f)
                if os.path.isfile(d["source"]):
                    out.append((os.path.getmtime(note), {"id": os.path.basename(os.path.dirname(note)), "name": str(d["name"]), "source": d["source"],
                                                               "person": os.path.basename(above) if os.path.basename(above) in self.bot.shorts.people() else ""}))
            except (OSError, ValueError, KeyError, TypeError):
                continue
        return [x for _, x in sorted(out, key=lambda x: -x[0])][:30]

    def make_clips(self, video_id: str, *rest, captions: bool = True, person: str = "") -> str:
        """Shorts from the best moments of a finished video edit."""
        hit = next((v for v in self.finished_videos() if v["id"] == video_id), None)
        if not hit:
            raise ValueError("That video is not there any more. Upload it instead.")
        return self.make_from_file(hit["source"], *rest, name=hit["name"], captions=captions, person=person or hit["person"])

    def make_long(self, source: str, facts: str = "", names: str = "", reference: str = "", seconds: float = 0, short: bool = False, captions: bool = True, person: str = "") -> str:
        self.bot.shorts.make_long(source, facts, names, reference, seconds, short, captions, self.bot.shorts.add_person(person))
        self.add_message("user", f"{'Short' if short else 'Long'} video edit: {os.path.basename(source.rstrip(chr(92) + '/')) or source}")
        reply = self._queued_reply("Video job added.")
        self.add_message("chappie", reply)
        return reply

    @staticmethod
    def travel_folders() -> List[str]:
        """Folders with camera clips, one or two levels below the drives other than C: (to pick from the phone)."""
        found: List[str] = []

        def look(path: str, depth: int) -> None:
            try:
                with os.scandir(path) as it:
                    dirs = sorted(e.path for e in it if e.is_dir(follow_symlinks=False)
                                  and not e.name.startswith((".", "$")) and e.name != "node_modules")
            except OSError:
                return
            for d in dirs:
                if has_travel_clips(d):
                    found.append(d)
                if depth > 1:
                    look(d, depth - 1)

        for letter in "DEFGHIJ":
            if os.path.isdir(f"{letter}:\\"):
                look(f"{letter}:\\", 2)
        return found[:60]

    # ---- uploads
    def _clean_uploads(self) -> None:
        limit = time.time() - UPLOAD_KEEP_DAYS * 86400
        for name in os.listdir(self.upload_dir):
            full = os.path.join(self.upload_dir, name)
            try:
                if os.path.isfile(full) and (name.endswith(".part") or os.path.getmtime(full) < limit):
                    os.remove(full)
                elif re.fullmatch(r"[0-9]{8}_[0-9]{6}_[0-9]{3}_clips", name) and os.path.getmtime(full) < limit:  # videos picked together
                    shutil.rmtree(full, ignore_errors=True)
            except OSError:
                pass

    def upload_target(self, name: str, size: int, batch: str = "", nr: int = 0) -> str:
        """Where an uploaded video is saved: clips of one `batch` share a folder, numbered in the order the user chose. Raises ValueError with a message for the user."""
        base = os.path.basename(name.replace("\\", "/"))
        stem, ext = os.path.splitext(base)
        if ext.lower() not in UPLOAD_EXTS:
            raise ValueError("Only video files: " + ", ".join(UPLOAD_EXTS))
        if size <= 0:
            raise ValueError("The file is empty.")
        if size > MAX_UPLOAD:
            raise ValueError(f"The file is too big (limit {MAX_UPLOAD // 1024 ** 3} GB).")
        if shutil.disk_usage(self.upload_dir).free - size < KEEP_FREE:
            raise ValueError("Not enough free disk space on the PC.")
        stem = re.sub(r"[^A-Za-z0-9 _-]+", "_", stem).strip(" ._")[:60] or "video"
        if batch:
            if not re.fullmatch(r"[0-9]{8}_[0-9]{6}_[0-9]{3}", batch) or not 1 <= nr <= MAX_CLIPS:
                raise ValueError(f"Pick up to {MAX_CLIPS} videos.")
            folder = os.path.join(self.upload_dir, batch + "_clips")
            os.makedirs(folder, exist_ok=True)
            return os.path.join(folder, f"{nr:02d}_{stem}{ext.lower()}")
        return os.path.join(self.upload_dir, f"{time.strftime('%Y%m%d_%H%M%S')}_{stem}{ext.lower()}")

    def make_from_file(self, path: str, num_clips: int, crop: str, watermark: str,
                       footage=None, model: str = "", reference: str = "", name: str = "", whole: bool = False, captions: bool = True, person: str = "") -> str:
        model = self._edit_model(model)
        crop, no_broll = crop or "auto-pro", footage is None
        footage = footage if crop in ("auto-pro", "face", "face-clean") else None  # b-roll is for talking head only
        self.add_message("user", ("The whole video as one short: " if whole and crop == "auto-pro" else f"{num_clips} shorts: ") + (name or f"{os.path.basename(path)} (upload)")
                         + footage_note(footage) + (f" (model: {model})" if model else ""))
        self.bot.shorts.make_shorts(
            no_broll=no_broll, source=path, num_clips=max(1, min(60, num_clips)),
            crop=crop or None, watermark=watermark or None, broll=footage, model=model,
            reference=reference, whole=whole, captions=captions, person=self.bot.shorts.add_person(person))
        reply = self._queued_reply("Video received.")
        self.add_message("chappie", reply)
        return reply

    def cancel_jobs(self, job_id: Optional[str] = None) -> str:
        n = self.bot.shorts.cancel(job_id or None)
        if job_id:
            reply = "Job stopped." if n else "That job is not running any more."
        else:
            reply = f"Stopped {n} job{'s' if n != 1 else ''}." if n else "No Chappie job was running."
        self.add_message("chappie", reply)
        return reply

    def job_log(self, job_id: str, lines: int = 200) -> Dict[str, Any]:
        """Last lines of a job's log ("ext" = the run started outside Chappie)."""
        if job_id == "ext":
            path, title = self.external.log_path, self.external.log
        elif re.fullmatch(r"[0-9a-f-]{36}", job_id or ""):
            path, title = os.path.join(self.bot.shorts.log_dir, f"{job_id}.log"), job_id[:8]
        else:
            return {"title": "", "lines": []}
        text = read_tail(path, 200_000) if path else ""
        rows = [s.rstrip() for s in re.split(r"[\r\n]+", text) if s.strip()]
        # drop terminal control codes (progress bars) so the log reads clean
        rows = [re.sub(r"\x1b\[[0-9;?]*[A-Za-z]", "", s) for s in rows]
        return {"title": title, "lines": [s for s in rows if s.strip()][-lines:]}

    # ---- progress
    def progress(self) -> Dict[str, Dict[str, Any]]:
        """Progress of every running job ("ext" = a run started outside Chappie)."""
        shorts, now, out = self.bot.shorts, time.time(), {}
        with self._progress_lock:
            for jid in list(shorts._procs):
                text = read_tail(os.path.join(shorts.log_dir, f"{jid}.log"))
                out[jid] = self.tracker.update(jid, parse_progress(text), now)
                out[jid]["elapsed"] = int(now - shorts.started.get(jid, now))
            if self.external.busy and self.external.log_path:
                key = "ext:" + self.external.log_path
                out["ext"] = self.tracker.update(key, parse_progress(read_tail(self.external.log_path)), now)
                out[key] = out["ext"]
            self.tracker.forget(list(out))
            out.pop("ext:" + self.external.log_path, None)
        return out

    def _progress_loop(self) -> None:
        """Sample also while nobody has the page open, so the time left is known when they look."""
        while True:
            try:
                self.progress()
            except Exception:
                logger.exception("progress sample failed")
            time.sleep(10)

    # ---- status
    def state(self, after: int) -> Dict[str, Any]:
        shorts = self.bot.shorts
        progress = self.progress()
        jobs = []
        for jid in list(shorts._procs) + list(shorts.waiting):
            job = shorts.jobs.get_job(jid)
            if not job:
                continue
            running = jid in shorts._procs
            line = shorts._progress.get(jid, "")
            jobs.append({
                "id": jid,
                "source": str(job.params.get("source", "")),
                "label": self.source_names.label(job.params.get("source", "")),
                "num_clips": job.params.get("num_clips"),
                "crop": job.params.get("crop"),
                "short": bool(job.params.get("short")),
                "whole": bool(job.params.get("whole")),
                "merge": len(job.params.get("merge") or []),
                "raw": job.params.get("raw") or "",
                "person": job.params.get("person") or "",
                "reference": bool(job.params.get("reference")),
                "model": job.params.get("model") or self.settings.get("edit_model") or "default",
                "created": job.created_at.timestamp(),
                "state": "running" if running else "queued",
                "line": line[:200],
                "progress": progress.get(jid) if running else None,
            })
        live = {j["id"] for j in jobs}
        history = []
        for job in shorts.jobs.recent_jobs(30):
            if job.name != "Make Shorts" or job.id in live or job.status.value in ("pending", "in_progress"):
                continue
            history.append({
                "id": job.id, "source": str(job.params.get("source", "")), "num_clips": job.params.get("num_clips"),
                "label": self.source_names.label(job.params.get("source", "")),
                "model": job.params.get("model") or "default", "state": job.status.value,
                "created": job.created_at.timestamp(), "updated": job.updated_at.timestamp(),
                "error": (job.error_message or "")[:200], "made": len((job.result or {}).get("shorts", []) or []),
                "interrupted": job.error_message.startswith("Interrupted:"),
                "resume": shorts.saved_progress(job.id) if job.status != JobStatus.COMPLETED else None,
            })
            if len(history) >= 8:
                break
        with self._lock:
            messages = [m for m in self.messages if m["id"] > after]
            thinking = self.thinking > 0
        return {
            "messages": messages,
            "thinking": thinking,
            "jobs": jobs,
            "history": history,
            "watching": shorts.watching,
            "chat_model": self.bot.ollama.model_name,
            "edit_model": self.settings.get("edit_model", ""),
            "external": {"busy": self.external.busy, "line": self.external.line, "log": self.external.log,
                         "progress": progress.get("ext")},
        }

    def shorts_list(self) -> List[Dict[str, Any]]:
        folders = self._list_root(self.shorts_root, [])
        if self.second_root():
            folders += self._list_root(self.second_root(), ["@2"])
        return sorted(folders, key=lambda f: -f["run_mtime"])

    def _list_root(self, root: str, mark: List[str]) -> List[Dict[str, Any]]:
        folders = []
        try:
            names = [n for n in os.listdir(root) if os.path.isdir(os.path.join(root, n))]
        except OSError:
            return []
        def below(*parts):
            try:
                return sorted(d for d in os.listdir(os.path.join(root, *parts)) if os.path.isdir(os.path.join(root, *parts, d)))
            except OSError:
                return []

        runs = []  # a folder named after a date is one run; any other holds the runs of one person
        for n in names:
            runs += [(n,)] if RUN_NAME.match(n) else [(n,)] + [(n, d) for d in below(n)]
        runs.sort(key=lambda r: os.path.getmtime(os.path.join(root, *r)), reverse=True)
        for run in runs[:120]:
            person = "" if RUN_NAME.match(run[0]) else run[0]
            # the run's own shorts, then each folder inside it (a re-render such as "captions fixed")
            for parts in [list(run)] + ([[*run, d] for d in below(*run)] if len(run) == 2 or not person else []):
                folder = os.path.join(root, *parts)
                files = []
                for f in sorted(os.listdir(folder)):
                    if f.lower().endswith(".mp4") and ".mp4." not in f.lower():  # "x.mp4.cut.mp4" is a half-made file
                        files.append({
                            "name": f,
                            "mb": round(os.path.getsize(os.path.join(folder, f)) / 1048576, 1),
                            "url": "/video/" + "/".join(quote(p, safe="") for p in mark + parts + [f]),
                        })
                if files:
                    count, size = folder_size(folder)
                    folders.append({"name": " / ".join(parts[1:] if person and len(parts) > 1 else parts), "person": person, "path": "/".join(mark + parts), "drive": self._drive(root),
                                    "run_mtime": os.path.getmtime(os.path.join(root, *run)), "movable": bool(RUN_NAME.match(parts[-1])) and len(parts) <= 2, "count": count,
                                    "mb": round(size / 1048576), "mtime": os.path.getmtime(folder), "files": files})
        return folders

    def _own_folder(self, rel: str) -> str:
        """Full path of a Shorts tab folder that may be changed now. Raises ValueError for the user."""
        root, parts = self._place(rel)
        if not root or not 1 <= len(parts) <= 3 or any(p.strip(" .") == "" or re.search(r'[\\:*?"<>|]', p) for p in parts):
            raise ValueError("Bad folder name.")
        full = os.path.join(root, *parts)
        # a link inside the shorts folder must not lead the delete somewhere else
        if not os.path.isdir(full) or os.path.normcase(os.path.realpath(full)) != os.path.normcase(full):
            raise ValueError("Folder not found.")
        shorts = self.bot.shorts
        for jid in list(shorts._procs) + list(shorts.waiting):
            saved = shorts.saved_progress(jid)
            used = os.path.normcase(os.path.realpath(saved["folder"])) if saved else ""
            if used and (used + os.sep).startswith(os.path.normcase(full) + os.sep):
                raise ValueError("A job is making shorts in this folder. Stop it first.")
        return full

    def delete_videos(self, rel: str, names: List[Any]) -> str:
        """Move chosen videos of one folder to the Recycle Bin. Raises ValueError for the user."""
        full = self._own_folder(rel)
        have = {f for f in os.listdir(full) if f.lower().endswith(".mp4") and os.path.isfile(os.path.join(full, f))}
        chosen = list(dict.fromkeys(names))
        if not chosen or any(n not in have for n in chosen):
            raise ValueError("Those videos are not in the folder any more. Refresh and pick again.")
        gone = 0
        for n in chosen:
            path = os.path.join(full, n)
            try:
                recycle.send(path, os.path.getsize(path))
                gone += 1
            except (OSError, ValueError) as e:
                logger.error(f"video delete failed: {path}: {e}")
        logger.info(f"{gone} of {len(chosen)} videos moved to the Recycle Bin from {full}")
        if gone < len(chosen):
            raise ValueError(f"{gone} of {len(chosen)} videos moved to the Recycle Bin. The others could not be "
                             "deleted: close any video that is playing and try again.")
        return f"{gone} video{'s' if gone > 1 else ''} moved to the Recycle Bin. Recover under Recently deleted."

    def merge_videos(self, rel: str, names: List[Any]) -> str:
        """One new short out of chosen shorts of one folder. Raises ValueError for the user."""
        full = self._own_folder(rel)
        have = {f for f in os.listdir(full) if f.lower().endswith(".mp4") and os.path.isfile(os.path.join(full, f))}
        chosen = list(dict.fromkeys(names))
        if any(n not in have for n in chosen):
            raise ValueError("Those videos are not in the folder any more. Refresh and pick again.")
        if not 2 <= len(chosen) <= 30:
            raise ValueError("Pick 2 to 30 videos to merge.")
        parts = self._place(rel)[1]
        person = parts[0] if len(parts) > 1 and not RUN_NAME.match(parts[0]) else ""
        self.bot.shorts.make_merge(full, chosen, person, self._edit_model(""))
        self.add_message("user", f"Merge {len(chosen)} shorts into one: {os.path.basename(full)}")
        reply = self._queued_reply("Merge job added.")
        self.add_message("chappie", reply)
        return reply

    def delete_folder(self, rel: str) -> str:
        """Move one folder of the Shorts tab to the Recycle Bin. Raises ValueError for the user."""
        full = self._own_folder(rel)
        if len(self._place(rel)[1]) == 1 and not RUN_NAME.match(os.path.basename(full)) and any(e.is_dir() for e in os.scandir(full)):
            raise ValueError("This folder holds all videos of one person. Delete the folders inside it one by one.")
        size = folder_size(full)[1]
        try:
            recycle.send(full, size)
        except OSError as e:
            logger.error(f"folder delete failed: {full}: {e}")
            raise ValueError("Some files could not be deleted. Close any video that is playing and try again.")
        logger.info(f"shorts folder moved to the Recycle Bin: {full}")
        return "Moved to the Recycle Bin. You can recover it below, under Recently deleted."

    def move_folder(self, rel: str, person: str) -> str:
        """Put one run into a person's folder on the same disk. Raises ValueError for the user."""
        full, shorts = self._own_folder(rel), self.bot.shorts
        root, parts = self._place(rel)
        if len(parts) > 2 or not RUN_NAME.match(parts[-1]):
            raise ValueError("Only the folder of one job can be moved.")
        name = shorts.add_person(person)
        if not name:
            raise ValueError("Write a name first.")
        target = os.path.join(root, name, parts[-1])
        if os.path.normcase(target) == os.path.normcase(full):
            return f"It is already in {name}."
        if os.path.exists(target):
            raise ValueError(f"{name} already has a folder with this name.")
        os.makedirs(os.path.dirname(target), exist_ok=True)
        try:
            os.rename(full, target)
        except OSError as e:
            logger.error(f"folder move failed: {full}: {e}")
            raise ValueError("It could not be moved. Close any video that is playing and try again.")
        shorts.folder_moved(full, target)
        logger.info(f"shorts folder moved: {full} -> {target}")
        return f"Moved to {name}."

    def deleted_list(self) -> List[Dict[str, Any]]:
        """Shorts folders and videos that are in the Recycle Bin."""
        out = [{"id": i["id"], "name": os.path.relpath(i["original"], root).replace("\\", " / "),
                "mb": round(i["size"] / 1048576), "deleted": i["deleted"], "drive": self._drive(root)}
               for root in (self.shorts_root, self.second_root()) if root for i in recycle.items(root)]
        return sorted(out, key=lambda i: -i["deleted"])[:40]

    def recover_folder(self, item_id: str, drive: str = "") -> str:
        second = self.second_root()
        root = second if second and drive == self._drive(second) else self.shorts_root
        try:
            path = recycle.restore(item_id, root)
        except OSError as e:
            logger.error(f"folder recover failed: {item_id}: {e}")
            raise ValueError("It could not be recovered. Try Restore in the Windows Recycle Bin.")
        logger.info(f"shorts folder recovered: {path}")
        return f"Recovered: {os.path.basename(path)}"

    def purge_deleted(self, items: List[Dict[str, Any]]) -> str:
        """Delete chosen shorts folders / videos from the Recycle Bin for good. Raises ValueError for the user."""
        second, gone, freed = self.second_root(), 0, 0
        for i in items:
            root = second if second and i.get("drive") == self._drive(second) else self.shorts_root
            try:
                item = recycle.purge(str(i.get("id") or "")[:60], root)
                gone, freed = gone + 1, freed + item["size"]
                logger.info(f"deleted for good: {item['original']}")
            except (OSError, ValueError) as e:
                logger.error(f"delete for good failed: {i.get('id')}: {e}")
        if gone < len(items):
            raise ValueError(f"{gone} of {len(items)} deleted for good. The others are in use or no longer in the Recycle Bin.")
        return f"Deleted for good. {freed / 1024 ** 3:.1f} GB freed."

    def video_path(self, rel: str) -> Optional[str]:
        """A finished short inside the shorts folder, or None."""
        root, parts = self._place(rel)
        if not root:
            return None
        root = os.path.realpath(root)
        full = os.path.realpath(os.path.join(root, *parts))
        try:
            inside = os.path.commonpath([full, root]) == root
        except ValueError:
            inside = False
        if inside and full.lower().endswith(".mp4") and os.path.isfile(full):
            return full
        return None

    # ---- login
    def login(self, password: str) -> Optional[bool]:
        """True = ok, False = wrong, None = locked after too many wrong tries."""
        now = time.time()
        with self._lock:
            self._fails = [t for t in self._fails if now - t < LOGIN_LOCK_SECONDS]
            if len(self._fails) >= LOGIN_TRIES:
                return None
            ok = hmac.compare_digest(password.encode("utf-8"), self.password.encode("utf-8"))
            if not ok:
                self._fails.append(now)
            return ok


# --------------------------------------------------------------------------- http
class Handler(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"
    server_version = "Chappie"
    app: App = None  # set in serve()

    def log_message(self, fmt, *args):  # quiet: the phone polls every few seconds
        pass

    # ---- helpers
    def _send(self, code: int, body: bytes, ctype: str, headers: Optional[Dict[str, str]] = None):
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("X-Frame-Options", "DENY")
        self.send_header("Referrer-Policy", "no-referrer")
        for k, v in (headers or {}).items():
            self.send_header(k, v)
        self.end_headers()
        if self.command != "HEAD":
            self.wfile.write(body)

    def _json(self, data: Any, code: int = 200, headers: Optional[Dict[str, str]] = None):
        self._send(code, json.dumps(data, ensure_ascii=False).encode("utf-8"),
                   "application/json; charset=utf-8", headers)

    def _authed(self) -> bool:
        for part in (self.headers.get("Cookie") or "").split(";"):
            name, _, value = part.strip().partition("=")
            if name == COOKIE and hmac.compare_digest(value, self.app.token):
                return True
        return False

    def _body(self) -> Optional[Dict[str, Any]]:
        """JSON body of a same-site POST, or None (an answer was already sent)."""
        origin = self.headers.get("Origin")
        if origin and urlparse(origin).netloc != (self.headers.get("Host") or ""):
            self._json({"error": "bad origin"}, 403)
            return None
        if "application/json" not in (self.headers.get("Content-Type") or ""):
            self._json({"error": "json only"}, 415)
            return None
        try:
            length = int(self.headers.get("Content-Length") or 0)
        except ValueError:
            length = -1
        if length < 0 or length > MAX_BODY:
            self.close_connection = True
            self._json({"error": "too large"}, 413)
            return None
        try:
            data = json.loads(self.rfile.read(length).decode("utf-8") or "{}")
        except (ValueError, UnicodeDecodeError):
            data = None
        if not isinstance(data, dict):
            self._json({"error": "bad json"}, 400)
            return None
        return data

    # ---- routes
    def do_GET(self):
        url = urlparse(self.path)
        if url.path in ("/", "/index.html"):
            with open(os.path.join(STATIC_DIR, "index.html"), "rb") as f:
                return self._send(200, f.read(), "text/html; charset=utf-8")
        if url.path in STATIC_FILES:  # page assets (Tailwind), no login needed
            with open(os.path.join(STATIC_DIR, url.path.lstrip("/")), "rb") as f:
                return self._send(200, f.read(), STATIC_FILES[url.path],
                                  {"Cache-Control": "public, max-age=86400"})
        if not self._authed():
            return self._json({"error": "login"}, 401)
        if url.path == "/api/models":
            return self._json({"models": self.app.models(), "skills": SKILLS,
                               "chat_model": self.app.bot.ollama.model_name,
                               "edit_model": self.app.settings.get("edit_model", "")})
        if url.path == "/api/log":
            q = parse_qs(url.query)
            try:
                n = max(20, min(1000, int(q.get("lines", ["200"])[0])))
            except ValueError:
                n = 200
            return self._json(self.app.job_log(q.get("id", [""])[0], n))
        if url.path == "/api/state":
            try:
                after = int(parse_qs(url.query).get("after", ["0"])[0])
            except ValueError:
                after = 0
            return self._json(self.app.state(after))
        if url.path == "/api/video-length":
            try:
                return self._json(self.app.video_length(parse_qs(url.query).get("url", [""])[0][:300]))
            except ValueError as e:
                return self._json({"error": str(e)}, 400)
        if url.path == "/api/travel-folders":
            return self._json({"folders": self.app.travel_folders()})
        if url.path == "/api/thumbs":
            q = parse_qs(url.query)
            skip = q.get("skip", ["0"])[0]
            names, total = thumbs.page(int(skip) if re.fullmatch(r"[0-9]{1,6}", skip) else 0, q.get("find", [""])[0][:80])
            return self._json({"thumbs": names, "total": total, "photo": thumbs.has_photo()})
        if url.path == "/api/thumb-photo":
            if not thumbs.has_photo():
                return self._json({"error": "not found"}, 404)
            with open(thumbs.PHOTO, "rb") as f:
                return self._send(200, f.read(), "image/jpeg")
        if url.path == "/api/thumb":
            path = thumbs.path_of(parse_qs(url.query).get("name", [""])[0])
            if not path:
                return self._json({"error": "not found"}, 404)
            if "small" in parse_qs(url.query):
                return self._send(200, thumbs.small(path, os.path.getmtime(path)), "image/jpeg", {"Cache-Control": "private, max-age=86400"})
            with open(path, "rb") as f:
                return self._send(200, f.read(), "image/png")
        if url.path == "/api/bots":
            try:
                return self._json({"bots": bots.state()})
            except ValueError as e:
                return self._json({"error": str(e)}, 503)
        if url.path == "/api/people":
            return self._json({"people": sorted(self.app.bot.shorts.people())})
        if url.path == "/api/finished":
            return self._json({"videos": [{"id": v["id"], "name": v["name"]} for v in self.app.finished_videos()]})
        if url.path == "/api/shorts":
            return self._json({"folders": self.app.shorts_list(), "deleted": self.app.deleted_list(), "people": sorted(self.app.bot.shorts.people())})
        if url.path.startswith("/video/"):
            path = self.app.video_path(unquote(url.path[len("/video/"):]))
            if not path:
                return self._json({"error": "not found"}, 404)
            return self._video(path, download="dl" in parse_qs(url.query))
        self._json({"error": "not found"}, 404)

    do_HEAD = do_GET

    def do_POST(self):
        url = urlparse(self.path)
        if url.path == "/api/login":
            data = self._body()
            if data is None:
                return
            ok = self.app.login(str(data.get("password", "")))
            if ok is None:
                return self._json({"error": "Too many wrong tries. Try again in 5 minutes."}, 429)
            if not ok:
                time.sleep(1)
                return self._json({"error": "Wrong password."}, 401)
            cookie = f"{COOKIE}={self.app.token}; Path=/; Max-Age=2592000; HttpOnly; SameSite=Strict"
            return self._json({"ok": True}, headers={"Set-Cookie": cookie})
        if not self._authed():
            self.close_connection = True  # the body is not read
            return self._json({"error": "login"}, 401)
        if url.path == "/api/upload":
            return self._upload(parse_qs(url.query))
        if url.path == "/api/thumb-photo":
            return self._thumb_photo()
        data = self._body()
        if data is None:
            return
        if url.path == "/api/cancel":
            return self._json({"ok": True, "reply": self.app.cancel_jobs(str(data.get("job_id") or "")[:40])})
        if url.path == "/api/retry":
            try:
                return self._json({"ok": True, "reply": self.app.retry_job(
                    str(data.get("job_id") or "")[:40], fresh=data.get("fresh") is True)})
            except ValueError as e:
                return self._json({"error": str(e)}, 400)
        if url.path == "/api/delete-folder":
            try:
                return self._json({"ok": True, "reply": self.app.delete_folder(str(data.get("path") or ""))})
            except ValueError as e:
                return self._json({"error": str(e)}, 400)
        if url.path == "/api/move-folder":
            try:
                return self._json({"ok": True, "reply": self.app.move_folder(str(data.get("path") or ""), str(data.get("person") or "")[:60])})
            except ValueError as e:
                return self._json({"error": str(e)}, 400)
        if url.path == "/api/delete-videos":
            names = data.get("names")
            if not isinstance(names, list) or not all(isinstance(n, str) for n in names):
                return self._json({"error": "bad names"}, 400)
            try:
                return self._json({"ok": True, "reply": self.app.delete_videos(str(data.get("path") or ""), names)})
            except ValueError as e:
                return self._json({"error": str(e)}, 400)
        if url.path == "/api/merge":
            names = data.get("names")
            if not isinstance(names, list) or not all(isinstance(n, str) for n in names):
                return self._json({"error": "bad names"}, 400)
            try:
                return self._json({"ok": True, "reply": self.app.merge_videos(str(data.get("path") or ""), names)})
            except ValueError as e:
                return self._json({"error": str(e)}, 400)
        if url.path == "/api/recover-folder":
            try:
                return self._json({"ok": True, "reply": self.app.recover_folder(
                    str(data.get("id") or "")[:60], str(data.get("drive") or "")[:1])})
            except ValueError as e:
                return self._json({"error": str(e)}, 400)
        if url.path == "/api/purge-deleted":
            items = data.get("items")
            if not isinstance(items, list) or not items or not all(isinstance(i, dict) for i in items):
                return self._json({"error": "bad items"}, 400)
            try:
                return self._json({"ok": True, "reply": self.app.purge_deleted(items[:100])})
            except ValueError as e:
                return self._json({"error": str(e)}, 400)
        if url.path == "/api/delete-thumbs":
            names = data.get("names")
            if not isinstance(names, list) or not 0 < len(names) <= 500 or not all(isinstance(n, str) for n in names):
                return self._json({"error": "bad names"}, 400)
            try:
                return self._json({"ok": True, "reply": thumbs.delete(names)})
            except ValueError as e:
                return self._json({"error": str(e)}, 400)
        if url.path == "/api/thumb-photo-remove":
            thumbs.remove_photo()
            return self._json({"ok": True})
        if url.path == "/api/make-thumb":
            text = " ".join(str(data.get("text", "")).split())[:600]
            if not text:
                return self._json({"error": "Say what should be seen on it."}, 400)
            try:
                return self._json({"ok": True, **self.app.make_thumbnail(text, str(data.get("words", ""))[:60], data.get("no_text") is True,
                                                                       data.get("photo") is True)})
            except ValueError as e:
                return self._json({"error": str(e)}, 400)
            except Exception:
                logger.exception("thumbnail failed")
                return self._json({"error": "The thumbnail could not be made. Try again."}, 500)
        if url.path == "/api/bot":
            if not isinstance(data.get("on"), bool):
                return self._json({"error": "on must be true or false"}, 400)
            try:
                return self._json({"ok": True, "bots": bots.switch(str(data.get("name", "")), data["on"])})
            except ValueError as e:
                return self._json({"error": str(e)}, 400)
        if url.path == "/api/clear-history":
            return self._json({"ok": True, "reply": self.app.clear_history()})
        if url.path == "/api/rating":
            try:
                self.app.set_rating(str(data.get("model", ""))[:100], str(data.get("skill", "")), int(data.get("stars", -1)))
            except (TypeError, ValueError):
                return self._json({"error": "bad rating"}, 400)
            return self._json({"ok": True})
        if url.path == "/api/model":
            kind = str(data.get("kind", ""))
            if kind not in ("chat", "edit"):
                return self._json({"error": "kind must be chat or edit"}, 400)
            try:
                name = self.app.set_model(kind, str(data.get("model", "")).strip()[:100])
            except ValueError as e:
                return self._json({"error": str(e)}, 400)
            return self._json({"ok": True, "model": name})
        if url.path == "/api/chat":
            text = " ".join(str(data.get("text", "")).split())[:2000]
            if not text:
                return self._json({"error": "empty"}, 400)
            self.app.chat(text)
            return self._json({"ok": True})
        if url.path == "/api/make-travel":
            try:
                reply = self.app.make_travel(str(data.get("folder", "")).strip()[:300], int(data.get("num_clips") or 5),
                                             str(data.get("title", ""))[:60], str(data.get("sub", ""))[:60],
                                             str(data.get("reference") or "")[:300], data.get("ref_song") is not False,
                                             str(data.get("style") or "auto"), str(data.get("person") or "")[:60])
            except ValueError as e:
                return self._json({"error": str(e) if "invalid literal" not in str(e) else "bad number"}, 400)
            return self._json({"ok": True, "reply": reply})
        if url.path == "/api/make-long":
            try:
                reply = self.app.make_long(str(data.get("source", "")).strip()[:300], str(data.get("facts") or "")[:12000],
                                           str(data.get("names") or "")[:3000], str(data.get("reference") or "")[:300],
                                           float(data.get("seconds") or 0), data.get("short") is True, captions=str(data.get("captions", "1")) != "0", person=str(data.get("person") or "")[:60])
            except ValueError as e:
                return self._json({"error": str(e) if "could not convert" not in str(e) else "bad number"}, 400)
            return self._json({"ok": True, "reply": reply})
        if url.path == "/api/make-clips":
            try:
                reply = self.app.make_clips(
                    str(data.get("id", ""))[:200], int(data.get("num_clips") or 3), data.get("crop") if data.get("crop") in WEB_CROPS else "",
                    str(data.get("watermark", "")).strip()[:60], footage_choice(data.get("broll_on"), str(data.get("broll", ""))[:3000]),
                    str(data.get("model", "")).strip()[:100], str(data.get("reference") or "")[:300],
                    captions=str(data.get("captions", "1")) != "0", person=str(data.get("person") or "")[:60])
            except ValueError as e:
                return self._json({"error": str(e) if "invalid literal" not in str(e) else "bad number"}, 400)
            return self._json({"ok": True, "reply": reply})
        if url.path == "/api/make":
            try:
                num = int(data.get("num_clips") or 3)
                crop = str(data.get("crop", "")).strip()
                reply = self.app.make_shorts(
                    str(data.get("url", ""))[:300], num,
                    str(data.get("watermark", "")).strip()[:60],
                    str(data.get("section", "")).strip()[:30],
                    crop if crop in WEB_CROPS else "",
                    footage_choice(data.get("broll_on"), str(data.get("broll", ""))[:3000]),
                    str(data.get("model", "")).strip()[:100], str(data.get("reference") or "")[:300],
                    one=str(data.get("one", "")) == "1", raw=str(data.get("raw", "")), captions=str(data.get("captions", "1")) != "0", person=str(data.get("person") or "")[:60])
            except ValueError as e:
                return self._json({"error": str(e)}, 400)
            return self._json({"ok": True, "reply": reply})
        self._json({"error": "not found"}, 404)

    def _thumb_photo(self):
        """Raw picture in the body: the owner's photo for the thumbnails."""
        self.close_connection = True  # on an early answer the body is not read
        origin = self.headers.get("Origin")
        if origin and urlparse(origin).netloc != (self.headers.get("Host") or ""):
            return self._json({"error": "bad origin"}, 403)
        try:
            size = int(self.headers.get("Content-Length") or 0)
        except ValueError:
            size = 0
        if not 0 < size <= thumbs.MAX_PHOTO:
            return self._json({"error": f"The photo is too big (limit {thumbs.MAX_PHOTO // 1024 ** 2} MB)."}, 413)
        try:
            thumbs.save_photo(self.rfile.read(size))
        except ValueError as e:
            return self._json({"error": str(e)}, 400)
        except Exception:
            logger.exception("photo failed")
            return self._json({"error": "The photo could not be saved. Try again."}, 500)
        return self._json({"ok": True})

    def _upload(self, query: Dict[str, List[str]]):
        """Raw video in the body: saved to the upload folder, then a shorts job is started from it."""
        def arg(key: str, default: str = "") -> str:
            return (query.get(key) or [default])[0].strip()

        self.close_connection = True  # on an early answer the rest of the body is not read
        origin = self.headers.get("Origin")
        if origin and urlparse(origin).netloc != (self.headers.get("Host") or ""):
            return self._json({"error": "bad origin"}, 403)
        try:
            reference_link(arg("reference"))  # before the long upload
            size = int(self.headers.get("Content-Length") or 0)
            num = int(arg("num_clips", "3") or 3)
            target = self.app.upload_target(arg("name"), size, arg("batch"), int(arg("nr", "0") or 0))
        except ValueError as e:
            return self._json({"error": str(e) if "invalid literal" not in str(e) else "bad number"}, 400)
        part, left = target + ".part", size
        try:
            with open(part, "wb") as f:
                while left > 0:
                    chunk = self.rfile.read(min(1048576, left))
                    if not chunk:
                        break
                    f.write(chunk)
                    left -= len(chunk)
            if left:
                raise OSError("upload stopped")
            os.replace(part, target)
        except OSError as e:
            try:
                os.remove(part)
            except OSError:
                pass
            logger.error(f"upload failed: {e}")
            return self._json({"error": "The upload stopped halfway."}, 400)
        self.close_connection = False
        crop = arg("crop")
        if crop == "file-only":  # the page starts the long edit itself, with its longer texts
            return self._json({"ok": True, "path": target})
        try:
            reply = self.app.make_from_file(
                target, num, crop if crop in WEB_CROPS else "", arg("watermark")[:60],
                footage_choice(arg("broll_on"), arg("broll")[:3000]), arg("model")[:100], arg("reference")[:300], whole=arg("whole") == "1", captions=arg("captions", "1") != "0", person=arg("person")[:60])
        except ValueError as e:
            return self._json({"error": str(e)}, 400)
        self._json({"ok": True, "reply": reply})

    def _video(self, path: str, download: bool):
        size = os.path.getsize(path)
        start, end, code = 0, size - 1, 200
        m = re.match(r"bytes=(\d*)-(\d*)$", (self.headers.get("Range") or "").strip())
        if m and (m.group(1) or m.group(2)):
            if m.group(1):
                start = int(m.group(1))
                end = min(int(m.group(2)), size - 1) if m.group(2) else size - 1
            else:
                start = max(0, size - int(m.group(2)))
            if start > end or start >= size:
                return self._send(416, b"", "text/plain", {"Content-Range": f"bytes */{size}"})
            code = 206
        self.send_response(code)
        self.send_header("Content-Type", "video/mp4")
        self.send_header("Content-Length", str(end - start + 1))
        self.send_header("Accept-Ranges", "bytes")
        self.send_header("Cache-Control", "private, max-age=3600")
        if code == 206:
            self.send_header("Content-Range", f"bytes {start}-{end}/{size}")
        if download:
            name = quote(os.path.basename(path))
            self.send_header("Content-Disposition", f"attachment; filename*=UTF-8''{name}")
        self.end_headers()
        if self.command == "HEAD":
            return
        try:
            with open(path, "rb") as f:
                f.seek(start)
                left = end - start + 1
                while left > 0:
                    chunk = f.read(min(262144, left))
                    if not chunk:
                        break
                    self.wfile.write(chunk)
                    left -= len(chunk)
        except (ConnectionError, OSError):
            self.close_connection = True  # the phone stopped the video


class Server(ThreadingHTTPServer):
    daemon_threads = True

    def handle_error(self, request, client_address):
        """A browser that drops its connection is normal: no traceback for it."""
        import sys
        if isinstance(sys.exc_info()[1], (ConnectionError, TimeoutError)):
            return
        super().handle_error(request, client_address)


def lan_addresses() -> List[str]:
    found = []
    try:
        for info in socket.getaddrinfo(socket.gethostname(), None, socket.AF_INET):
            ip = info[4][0]
            if not ip.startswith("127.") and ip not in found:
                found.append(ip)
    except OSError:
        pass
    return found


def serve() -> None:
    cfg = section("web") or {}
    host = os.getenv("CHAPPIE_WEB_HOST", str(cfg.get("host", "0.0.0.0")))
    port = int(os.getenv("CHAPPIE_WEB_PORT", cfg.get("port", 8765)))
    Handler.app = App()
    server = Server((host, port), Handler)
    print("CHAPPIE web interface chalu hai.")
    print(f"  Is PC par:        http://localhost:{port}")
    for ip in lan_addresses():
        print(f"  Phone / network:  http://{ip}:{port}")
    print(f"  Password:         {Handler.app.password}   (.env: CHAPPIE_WEB_PASSWORD)")
    print("Band karne ke liye Ctrl+C.")
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        Handler.app.bot.shorts.stop_watch()
        server.server_close()
