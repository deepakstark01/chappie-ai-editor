"""Shorts skill: runs the shorts engine (shorts_clipper/ inside this project)
as a background process so Chappie stays responsive while shorts render.

Sources it understands:
  * a YouTube link (video, ended live stream, or a stream that is live right now)
  * "clipboard"        — the link/path currently copied
  * "latest_recording" — newest video in the OBS recording / replay-buffer folder
  * a local file path

It can also run short-clipper's --watch mode on the OBS folder so every new
replay-buffer save / recording automatically becomes shorts.
"""
import glob
import json
import os
import re
import subprocess
import threading
import time
from typing import Callable, Dict, List, Optional

from src.core.queue import JobManager, JobStatus
from src.utils.config import PROJECT_ROOT, section
from src.utils.logger import get_logger

logger = get_logger("shorts_skill")

PEOPLE_FILE = os.path.join(PROJECT_ROOT, "data", "people.json")
VIDEO_EXTS = {".mp4", ".mkv", ".mov", ".flv", ".ts", ".webm"}
OWN_VIDEO = {".mp4", ".mov", ".mkv", ".webm", ".m4v"}
YOUTUBE_URL_RE = re.compile(r"https?://(?:www\.|m\.)?(?:youtube\.com|youtu\.be)/\S+", re.IGNORECASE)
REFERENCE_RE = re.compile(r"^https://(?:(?:www\.|m\.)?youtube\.com|youtu\.be|(?:www\.)?instagram\.com)/[^\s\"'<>]{3,250}$", re.IGNORECASE)
SECTION_RE = re.compile(r"^\d{1,2}(?::\d{1,2}){0,2}-\d{1,2}(?::\d{1,2}){0,2}$")

Notify = Callable[[str], None]


def find_youtube_url(text: str) -> Optional[str]:
    m = YOUTUBE_URL_RE.search(text or "")
    return m.group(0).rstrip(".,)>\"'") if m else None


LOCAL_VIDEO_RE = re.compile(r'[A-Za-z]:[\\/][^"<>|?*\n]+?\.(?:mp4|mkv|mov|webm|m4v)', re.IGNORECASE)


def find_local_video(text: str) -> Optional[str]:
    """A video file path written in the message (quoted or not) that exists on disk."""
    for m in LOCAL_VIDEO_RE.finditer(text or ""):
        if os.path.isfile(m.group(0)):
            return os.path.abspath(m.group(0))
    return None


def broll_sources(broll, user_text: str, video: str) -> Optional[List[str]]:
    """What `--broll` gets: None = no b-roll, [] = Gemma searches by itself, else searches / links.
    YouTube links in the message that are not the video itself are footage links."""
    if isinstance(broll, str):
        low = broll.strip().lower()
        broll = (False if low in ("", "false", "no", "none", "off")
                 else True if low in ("true", "yes", "auto", "on") else [broll])
    items = [" ".join(str(x).split()) for x in broll] if isinstance(broll, (list, tuple)) else []
    asked = bool(broll) or any(w in (user_text or "").lower() for w in ("b-roll", "broll", "b roll"))
    if not asked:
        return None
    for m in YOUTUBE_URL_RE.finditer(user_text or ""):
        link = m.group(0).rstrip(".,)>\"'")
        if link != video and not any(link in x for x in items):
            items.append(link)
    out: List[str] = []
    for x in items:  # never the video itself, nothing twice, nothing that could be read as a flag
        if x and x != video and x not in out and not x.startswith("-"):
            out.append(x[:300])
    return out[:8]


def reference_link(text) -> str:
    """A YouTube Short / Instagram Reel link to copy the edit style from, "" when none. ValueError when it is another link."""
    link = str(text or "").strip()
    if link and not REFERENCE_RE.match(link):
        raise ValueError("The reference must be a YouTube Short or Instagram Reel link.")
    return link


def has_travel_clips(folder: str) -> bool:
    try:
        with os.scandir(folder) as it:
            return any(e.name.lower().endswith((".mp4", ".mov")) for e in it)
    except OSError:
        return False


def read_clipboard() -> str:
    try:
        out = subprocess.run(
            ["powershell", "-NoProfile", "-Command", "Get-Clipboard -Raw"],
            capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=10,
        )
        return (out.stdout or "").strip()
    except Exception as e:
        logger.error(f"Clipboard read failed: {e}")
        return ""


def _friendly_step(line: str) -> str:
    """Turn a short-clipper progress line into a speakable Hinglish phrase."""
    m = re.match(r"\[([\w/]+)\]\s*(.*)", line or "")
    if not m:
        return "kaam shuru ho raha hai"
    tag, rest = m.group(1), m.group(2)
    if tag == "download/live":
        return "live stream record ho rahi hai"
    if tag.startswith("download"):
        return "video download ho rahi hai"
    if tag.startswith("transcribe"):
        return "awaaz se text ban raha hai"
    if tag.startswith("highlights"):
        return "Gemma best moments dhoondh raha hai"
    if tag.startswith("pipeline"):
        return "best clips select ho gaye, cutting shuru"
    if tag.startswith("clip"):
        n = re.match(r"(\d+)/(\d+)", rest)
        return f"short {n.group(1)} of {n.group(2)} cut ho raha hai" if n else "shorts cut ho rahe hain"
    return "kaam chal raha hai"


def repoint(value, old: str, new: str):
    """`value` with every path inside the folder `old` changed to the folder `new`."""
    if isinstance(value, dict):
        return {k: repoint(v, old, new) for k, v in value.items()}
    if isinstance(value, list):
        return [repoint(v, old, new) for v in value]
    if isinstance(value, str) and os.path.normcase(value + os.sep).startswith(os.path.normcase(old) + os.sep):
        return new + value[len(old):]
    return value


class ShortsSkill:
    def __init__(self, job_manager: Optional[JobManager] = None, notify: Optional[Notify] = None):
        cfg = section("shorts")
        def _abs(path: str) -> str:
            path = os.path.expanduser(path)
            return path if os.path.isabs(path) else os.path.join(PROJECT_ROOT, path)

        self.clipper_dir = _abs(cfg.get("clipper_dir", "shorts_clipper"))
        self.python = _abs(cfg.get("python", r".venv\Scripts\python.exe"))
        self.shorts_folder = _abs(cfg.get("shorts_folder", os.path.join("~", "Videos", "Shorts")))
        self.obs_folder = cfg.get("obs_folder", os.path.expanduser(r"~\Videos"))
        self.defaults = {
            "num_clips": int(cfg.get("num_clips", 3)),
            "crop": cfg.get("crop", "auto"),
            "language": cfg.get("language", "hi"),
            "live_minutes": float(cfg.get("live_minutes", 20)),
            "style": str(cfg.get("style", "clean")).lower(),
        }
        self.open_folder = bool(cfg.get("open_folder_when_done", True))
        self.jobs = job_manager or JobManager()
        self.notify: Notify = notify or (lambda msg: print(f"[chappie] {msg}"))
        self._procs: Dict[str, subprocess.Popen] = {}
        self._job_env: Dict[str, Dict[str, str]] = {}  # per-job environment (e.g. the edit model)
        self._progress: Dict[str, str] = {}
        self._watch_proc: Optional[subprocess.Popen] = None
        self.log_dir = os.path.join(PROJECT_ROOT, "logs", "shorts")
        os.makedirs(self.log_dir, exist_ok=True)
        self.resume_dir = os.path.join(PROJECT_ROOT, "data", "resume")  # progress of each run, by job id

    # ------------------------------------------------------------------ sources
    def latest_recording(self) -> Optional[str]:
        if not os.path.isdir(self.obs_folder):
            return None
        videos = [
            os.path.join(self.obs_folder, n)
            for n in os.listdir(self.obs_folder)
            if os.path.splitext(n)[1].lower() in VIDEO_EXTS
        ]
        return max(videos, key=os.path.getmtime) if videos else None

    def resolve_source(self, source: Optional[str], user_text: str = "") -> str:
        """Turn what the user said into a URL or a file path. Raises ValueError with a speakable message."""
        src = (source or "").strip().strip('"')
        url_in_text = find_youtube_url(user_text)
        # "<my file> pe b-roll lagao, footage <youtube link>": the file is the video, the link is footage
        file_in_text = find_local_video(user_text)
        if file_in_text and not os.path.isfile(src) and src.lower() in ("", "url", "link"):
            return file_in_text

        if src.lower() in ("", "url", "link") and url_in_text:
            return url_in_text
        if src.lower() == "clipboard" or (not src and not url_in_text and "clipboard" in user_text.lower()):
            clip = read_clipboard()
            url = find_youtube_url(clip)
            if url:
                return url
            if clip and os.path.isfile(clip.strip('"')):
                return clip.strip('"')
            raise ValueError("Clipboard mein koi YouTube link ya video file nahi mili. Pehle link copy karo.")
        if src.lower() in ("latest_recording", "latest", "last_recording", "last_replay", "recording"):
            latest = self.latest_recording()
            if not latest:
                raise ValueError(f"OBS folder {self.obs_folder} mein koi recording nahi mili.")
            return latest
        if find_youtube_url(src):
            return find_youtube_url(src)
        if src and os.path.isfile(src):
            return os.path.abspath(src)
        if url_in_text:
            return url_in_text
        raise ValueError(
            "Video kaunsi hai? YouTube link paste karo, 'clipboard wala link' bolo, "
            "ya 'latest recording' bolo."
        )

    # ------------------------------------------------------------------ make shorts
    def make_shorts(
        self,
        source: Optional[str] = None,
        user_text: str = "",
        num_clips: Optional[int] = None,
        section_range: Optional[str] = None,
        live_minutes: Optional[float] = None,
        crop: Optional[str] = None,
        language: Optional[str] = None,
        wait: bool = False,
        style: Optional[str] = None,
        hook: Optional[str] = None,
        watermark: Optional[str] = None,
        broll=None,
        model: Optional[str] = None,
        reference: str = "",
        no_broll: bool = False,
        whole: bool = False,
        one: bool = False,
        raw: str = "",
        captions: bool = True,
        person: str = "",
    ) -> str:
        """Start a shorts job. Returns the job id (raises ValueError if the source is unclear).
        `model`: the Ollama model that plans the edit (OLLAMA_MODEL for main.py); None = the .env default."""
        resolved = self.resolve_source(source, user_text)
        if section_range and not SECTION_RE.match(section_range.replace(" ", "")):
            section_range = None
        params = {
            "source": resolved,
            "num_clips": int(num_clips or self.defaults["num_clips"]),
            "crop": crop if crop in ("auto", "auto-pro", "auto-full", "auto-clean", "stack", "blur", "center", "face", "face-clean", "action", "action-pro", "clean", "raw") else self.defaults["crop"],
            "language": language or self.defaults["language"],
            "live_minutes": float(live_minutes or self.defaults["live_minutes"]),
            "section": section_range.replace(" ", "") if section_range else None,
            "style": str(style or self.defaults["style"]).strip().lower(),
            "hook": " ".join(str(hook or "").split())[:60],
            "watermark": str(watermark or "").strip().split(" ")[0],
            "broll": broll_sources(broll, user_text, resolved),
            "model": model or "",
            "reference": reference_link(reference),
            "no_broll": bool(no_broll),
            "no_captions": not captions,
            "person": person,
        }
        if whole and params["crop"] == "auto-pro" and not params["section"]:  # the whole file as one short, nothing cut out (main.py --full)
            params.update(whole=True, num_clips=1)
        if one and params["crop"] == "auto-pro" and params["section"]:  # the best moments of the picked part, joined (main.py --one-short)
            params.update(one=True, num_clips=1)
        if raw in ("also", "only") and params["section"]:  # the picked part itself, horizontal and unedited (main.py --raw-part / --raw-only)
            params.update(raw=raw, **({"num_clips": 1} if raw == "only" else {}))
        return self.start_saved(params, wait=wait)

    def make_travel(self, folder: str, num_clips: int = 5, title: str = "", sub: str = "",
                    reference: str = "", ref_song: bool = True, style: str = "auto", person: str = "") -> str:
        """Cinematic travel shorts from a folder of camera clips on this PC (tools/travel_cinematic.py)."""
        folder = (folder or "").strip().strip('"')
        # a drive path only: no network share, nothing that reads as a flag
        if not re.match(r"^[A-Za-z]:[\\/]", folder) or not os.path.isdir(folder):
            raise ValueError("Folder not found on the PC. Example: E:\\landsdowne")
        folder = os.path.abspath(folder)
        if not has_travel_clips(folder):
            raise ValueError("No .mp4 / .mov clips directly in that folder.")
        return self.start_saved({"source": folder, "num_clips": max(1, min(20, int(num_clips))), "crop": "travel",
                                 "title": " ".join(title.split())[:40], "sub": " ".join(sub.split())[:40],
                                 "reference": reference_link(reference), "ref_song": bool(ref_song),
                                 "travel_style": "classic" if style == "classic" else "auto", "person": person})

    def make_long(self, source: str, facts: str = "", names: str = "", reference: str = "", seconds: float = 0, short: bool = False, captions: bool = True, person: str = "") -> str:
        """The user's own long talking video (one file, or a folder of clips) edited as a wide video (tools/long_video.py)."""
        source = (source or "").strip().strip('"')
        if not re.match(r"^[A-Za-z]:[\\/]", source) or not os.path.exists(source):
            raise ValueError("Video or folder not found on the PC. Example: D:\\my video")
        source = os.path.abspath(source)
        if os.path.isdir(source):
            if not any(os.path.splitext(n)[1].lower() in OWN_VIDEO for n in os.listdir(source)):
                raise ValueError("No video directly in that folder.")
        elif os.path.splitext(source)[1].lower() not in OWN_VIDEO:
            raise ValueError("That is not a video file.")
        return self.start_saved({"source": source, "num_clips": 1, "crop": "long", "short": bool(short), "facts": str(facts or "").strip()[:12000],
                                 "names": str(names or "").strip()[:3000], "reference": reference_link(reference),
                                 "seconds": max(0, min(600, int(seconds or 0))), "no_captions": not captions, "person": person})

    def origins(self) -> Dict[str, Dict]:
        """{finished short: where its footage without captions is}, for every run whose progress is still saved."""
        out: Dict[str, Dict] = {}
        for path in glob.glob(os.path.join(glob.escape(self.resume_dir), "*.json")):
            try:
                with open(path, encoding="utf-8") as f:
                    data = json.load(f)
                src = data["src"]
                for i, made in data["done"].items():
                    h = data["highlights"][int(i) - 1]
                    d = {"title": str(h.get("title") or "")[:90], "score": h.get("score") or 0, "start": float(h["start_time"]),
                         "end": float(h["end_time"]), "channel": data.get("channel") or ""}
                    if src["kind"] == "audio":  # the times of a link's shorts count from the start of the part that was heard
                        off = float(src.get("offset") or 0)
                        d.update(url=src["url"], id=src["id"], start=d["start"] + off, end=d["end"] + off)
                    else:
                        d["video"] = src["video"]
                    out[os.path.normcase(made["clip_url"])] = d
            except (OSError, ValueError, KeyError, TypeError, IndexError, AttributeError):
                continue
        return out

    def make_merge(self, folder: str, names: List[str], person: str = "", model: str = "") -> str:
        """Finished shorts of one folder joined into one new short, in the order of `names`."""
        known = self.origins()
        parts = [{"title": os.path.splitext(n)[0].replace("_", " ")[:90], **known.get(os.path.normcase(os.path.join(folder, n)), {}),
                  "file": os.path.join(folder, n)} for n in names]
        # a file that is gone from the disk cannot be cut again, a link can
        clean = all(p.get("id") or os.path.isfile(p.get("video") or "") for p in parts)
        if not clean:
            parts = [{k: v for k, v in p.items() if k not in ("id", "url", "video")} for p in parts]
        total = sum(p["end"] - p["start"] for p in parts) if clean else 0
        if total > 180:  # nothing is cut out, and a short can be up to 3 minutes
            raise ValueError(f"These shorts are {total / 60:.1f} minutes together. Pick fewer: one short can be up to 3 minutes.")
        return self.start_saved({"source": folder, "num_clips": 1, "crop": "auto-pro" if clean else "raw", "merge": parts, "model": model or "",
                                 "watermark": next((p["channel"] for p in parts if p.get("channel")), ""), "person": person})

    def _args_for(self, p: Dict) -> List[str]:
        if p.get("crop") == "long":
            args = [self.python, os.path.join("tools", "long_video.py"), p["source"]]
            if p.get("seconds"):
                args += ["--seconds", str(p["seconds"])]
            if p.get("reference"):
                args += ["--reference", p["reference"]]
            return args
        if p.get("crop") == "travel":
            # "--title=..." so a title that starts with "-" is not read as a flag
            args = [self.python, os.path.join("tools", "travel_cinematic.py"), p["source"],
                    "--shorts", str(p.get("num_clips") or 5),  # saved in SHORTS_DIR, set by _spawn
                    "--title=" + (p.get("title") or os.path.basename(p["source"])), "--sub=" + (p.get("sub") or ""),
                    "--style", p.get("travel_style") or "classic"]  # jobs from before the styles stay classic
            if p.get("reference"):
                args += ["--reference", p["reference"]] + ([] if p.get("ref_song", True) else ["--no-ref-song"])
            return args
        args = [
            self.python, "main.py", p["source"],
            "--num-clips", str(p.get("num_clips") or self.defaults["num_clips"]),
            "--crop", p.get("crop") or self.defaults["crop"],
            "--language", p.get("language") or self.defaults["language"],
            "--live-minutes", str(p.get("live_minutes") or self.defaults["live_minutes"]),
        ]
        if p.get("whole"):
            args += ["--full"]
        if p.get("one"):
            args += ["--one-short"]
        if p.get("raw"):
            args += ["--raw-only" if p["raw"] == "only" else "--raw-part"]
        if p.get("section"):
            args += ["--section", p["section"]]
        if p.get("style") in ("auto", "hype", "meme", "clean"):
            args += ["--style", p["style"]]
        if p.get("hook"):
            args += ["--hook", p["hook"]]
        wm = p.get("watermark") or ""
        if wm:
            args += ["--watermark", wm if wm.startswith("@") else "@" + wm]
        if p.get("reference") and p.get("crop") != "raw":
            args += ["--reference", p["reference"]]
        if p.get("broll") is not None:
            args += ["--broll"] + list(p["broll"])
        return args

    def _env_for(self, p: Dict) -> Optional[Dict[str, str]]:
        plain = {**({"NO_CAPTIONS": "1"} if p.get("no_captions") else {}), **({"SHORTS_PERSON": p["person"]} if p.get("person") else {})}
        if p.get("crop") == "long":
            return {**plain, "LONG_KIND": "short" if p.get("short") else "", "LONG_FACTS": p.get("facts") or "", "LONG_NAMES": p.get("names") or ""}
        env = {**plain, **({"SHORTS_BROLL": "off"} if p.get("no_broll") else {}),
               **({"MERGE_SHORTS": json.dumps(p["merge"], ensure_ascii=False)} if p.get("merge") else {})}
        if p.get("model") != "gemma4:12b":
            return env or None
        return {**env, "OLLAMA_MODEL": p["model"], "CAPTION_CHECK_LLM": os.getenv("CAPTION_CHECK_LLM") or "gemma4:12b"}

    def start_saved(self, params: Dict, wait: bool = False, job_id: Optional[str] = None) -> str:
        if job_id is None:
            src = params["source"]
            job_id = self.jobs.create_job(name="Make Shorts", description=f"Shorts from {src}",
                                          params=params, priority=10).id
            self._prune()
        self._job_env[job_id] = self._env_for(params) or {}
        args = self._args_for(params) + ["--resume", self.resume_path(job_id)]
        thread = threading.Thread(target=self._run_job, args=(job_id, args), daemon=True)
        thread.start()
        if wait:
            thread.join()
        return job_id

    # ------------------------------------------------------------------ resume
    def resume_path(self, job_id: str) -> str:
        return os.path.join(self.resume_dir, f"{job_id}.json")

    def folder_moved(self, old: str, new: str) -> None:
        """A run's folder has a new place: the saved progress and the job list follow it."""
        for path in glob.glob(os.path.join(glob.escape(self.resume_dir), "*.json")):
            try:
                with open(path, encoding="utf-8") as f:
                    data = json.load(f)
                changed = repoint(data, old, new)
                if changed != data:
                    with open(path + ".part", "w", encoding="utf-8") as f:
                        json.dump(changed, f, ensure_ascii=False)
                    os.replace(path + ".part", path)
            except (OSError, ValueError) as e:
                logger.error(f"saved progress not updated: {path}: {e}")
        for job in self.jobs.jobs.values():
            job.result = repoint(job.result, old, new)
        self.jobs.save_jobs()

    def saved_progress(self, job_id: str) -> Optional[Dict]:
        """{"done", "total", "folder"} of a run that can go on where it stopped, else None."""
        try:
            with open(self.resume_path(job_id), encoding="utf-8") as f:
                data = json.load(f)
            folder = data["run_dir"]
            return {"done": len(data["done"]) if os.path.isdir(folder) else 0,
                    "total": len(data["highlights"]), "folder": folder}
        except (OSError, ValueError, KeyError, TypeError):
            return None

    def retry(self, job_id: Optional[str] = None, fresh: bool = False) -> str:
        """Run a stopped / failed job again: from where it stopped when its progress was saved,
        else (or with `fresh`) from the beginning as a new job."""
        done = (JobStatus.FAILED, JobStatus.CANCELLED)
        if job_id:
            job = self.jobs.get_job(job_id)
        else:
            job = next((j for j in self.jobs.recent_jobs(50) if j.name == "Make Shorts" and j.status in done), None)
        if not job or job.name != "Make Shorts" or job.status not in done:
            raise ValueError("Dobara chalane layak koi ruka ya fail job nahi mila.")
        src = job.params.get("source", "")
        if not src.startswith("http") and not os.path.exists(src):
            raise ValueError(f"Us job ki video ab PC par nahi hai: {os.path.basename(src)}")
        if not fresh and self.saved_progress(job.id):
            if job.id in self._procs:
                raise ValueError("Job abhi band ho raha hai. Thodi der mein dobara try karo.")
            self.jobs.update_status(job.id, JobStatus.PENDING)
            return self.start_saved(dict(job.params), job_id=job.id)
        return self.start_saved(dict(job.params))

    def _finished(self) -> List:
        return [j for j in self.jobs.recent_jobs(10_000) if j.name == "Make Shorts" and j.status in
                (JobStatus.COMPLETED, JobStatus.FAILED, JobStatus.CANCELLED)]

    def _forget(self, jobs: List) -> int:
        for j in jobs:
            for path in (os.path.join(self.log_dir, f"{j.id}.log"), self.resume_path(j.id)):
                try:
                    os.remove(path)
                except OSError:
                    pass
        return self.jobs.remove([j.id for j in jobs])

    def _prune(self, keep: int = 100) -> None:
        old = self._finished()[keep:]
        if old:
            self._forget(old)

    def clear_history(self) -> int:
        return self._forget(self._finished())

    def interrupted(self) -> List:
        live = (JobStatus.IN_PROGRESS, JobStatus.PENDING)
        return sorted((j for j in self.jobs.jobs.values() if j.name == "Make Shorts" and j.status in live),
                      key=lambda j: j.created_at)

    # ------------------------------------------------------------------ people
    @staticmethod
    def people() -> Dict[str, List[str]]:
        """{"Name": ["part of a channel handle", ...]}: whose videos are kept in a folder of their own."""
        try:
            with open(PEOPLE_FILE, encoding="utf-8") as f:
                data = json.load(f)
            return {str(k): [str(p) for p in v] for k, v in data.items()}
        except (OSError, ValueError, AttributeError, TypeError):
            return {}

    def add_person(self, name: str) -> str:
        """The folder name for `name`, remembered for the page's list. "" stays "" (the link's channel decides)."""
        name = re.sub(r"\s+", " ", re.sub(r'[\\/:*?"<>|\x00-\x1f]', " ", str(name or ""))).strip(" .@")[:40].strip(" .")
        if not name:
            return ""
        if re.match(r"\d{4}-?\d\d", name):
            raise ValueError("A person's name cannot start with a date.")
        people = self.people()
        known = next((k for k in people if k.lower() == name.lower()), None)
        if known or name.lower() in ("other", "travel"):
            return known or name.capitalize()
        people[name] = [p for p in [re.sub(r"[^a-z0-9]", "", name.lower())] if len(p) > 3]
        with open(PEOPLE_FILE + ".part", "w", encoding="utf-8") as f:
            json.dump(people, f, ensure_ascii=False, indent=1)
        os.replace(PEOPLE_FILE + ".part", PEOPLE_FILE)
        return name

    def _spawn(self, args: List[str], extra_env: Optional[Dict[str, str]] = None) -> subprocess.Popen:
        env = dict(os.environ, PYTHONIOENCODING="utf-8", PYTHONUNBUFFERED="1", **(extra_env or {}))
        # Don't leak Chappie's venv into the clipper's interpreter.
        env.pop("PYTHONPATH", None)
        env["SHORTS_DIR"] = self.shorts_folder
        env["SHORTS_PEOPLE"] = json.dumps(self.people())  # each person has a folder in there
        return subprocess.Popen(
            args,
            cwd=self.clipper_dir,
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            text=True,
            encoding="utf-8",
            errors="replace",
            env=env,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
        )

    def _run_job(self, job_id: str, args: List[str]) -> None:
        log_path = os.path.join(self.log_dir, f"{job_id}.log")
        shorts: List[str] = []
        folder = None
        failure = None
        started = time.time()
        self.jobs.update_status(job_id, JobStatus.IN_PROGRESS)
        try:
            proc = self._spawn(args, self._job_env.pop(job_id, None))
            self._procs[job_id] = proc
            # a resumed run adds to its log
            with open(log_path, "a" if self.saved_progress(job_id) else "w", encoding="utf-8") as log:
                for line in proc.stdout:
                    log.write(line)
                    log.flush()
                    s = line.strip()
                    if s.startswith("["):
                        self._progress[job_id] = s
                    if s.startswith("Shorts folder:"):
                        folder = s.split(":", 1)[1].strip()
                    elif s.startswith("clip:"):
                        val = s.split(":", 1)[1].strip()
                        if not val.startswith("FAILED"):
                            shorts.append(val)
                    elif s.startswith("FAILED:"):
                        failure = s.split(":", 1)[1].strip()
            code = proc.wait()
        except Exception as e:
            code, failure = -1, str(e)
        finally:
            self._procs.pop(job_id, None)
            self._progress.pop(job_id, None)

        job = self.jobs.get_job(job_id)
        if job and job.status == JobStatus.CANCELLED:
            return
        minutes = (time.time() - started) / 60
        if code == 0 and shorts:
            self.jobs.complete_job(job_id, result={"folder": folder, "shorts": shorts, "log": log_path})
            self.notify(f"Horizontal video ready hai, {minutes:.0f} minute lage." if "--raw-only" in args
                        else f"{len(shorts)} shorts ready ho gaye, {minutes:.0f} minute lage.")
            if self.open_folder and folder and os.path.isdir(folder):
                os.startfile(folder)
        else:
            msg = failure or f"short-clipper exit code {code}"
            self.jobs.update_status(job_id, JobStatus.FAILED, error_message=msg, result={"log": log_path})
            logger.error(f"Shorts job {job_id} failed: {msg} (log: {log_path})")
            self.notify(f"Shorts nahi ban paaye. Problem: {msg[:150]}")

    def cancel(self, job_id: Optional[str] = None) -> int:
        """Cancel one running job, or all of them. Returns how many were stopped."""
        ids = [job_id] if job_id else list(self._procs)
        stopped = 0
        for jid in ids:
            proc = self._procs.get(jid)
            if proc and proc.poll() is None:
                self.jobs.cancel_job(jid)
                self._kill_tree(proc)
                stopped += 1
        return stopped

    @staticmethod
    def _kill_tree(proc: subprocess.Popen) -> None:
        """Stop a run with its ffmpeg / node children, so none of them still writes when it is resumed."""
        try:
            subprocess.run(["taskkill", "/T", "/F", "/PID", str(proc.pid)], capture_output=True, timeout=20,
                           creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        except (OSError, subprocess.SubprocessError):
            pass
        if proc.poll() is None:
            proc.terminate()

    # ------------------------------------------------------------------ OBS watch
    def start_watch(self, folder: Optional[str] = None) -> str:
        if self._watch_proc and self._watch_proc.poll() is None:
            return f"Main pehle se {self.obs_folder} folder dekh raha hoon."
        folder = folder if folder and os.path.isdir(folder) else self.obs_folder
        args = [
            self.python, "main.py", "--watch", folder,
            "--num-clips", str(self.defaults["num_clips"]),
            "--crop", self.defaults["crop"],
            "--language", self.defaults["language"],
        ]
        self._watch_proc = self._spawn(args)
        threading.Thread(target=self._watch_reader, args=(self._watch_proc,), daemon=True).start()
        return f"Theek hai, OBS folder {folder} dekh raha hoon. Har naye replay ya recording ke shorts bana dunga."

    def _watch_reader(self, proc: subprocess.Popen) -> None:
        log_path = os.path.join(self.log_dir, f"watch_{time.strftime('%Y%m%d_%H%M%S')}.log")
        with open(log_path, "w", encoding="utf-8") as log:
            for line in proc.stdout:
                log.write(line)
                log.flush()
                s = line.strip()
                if s.startswith("[watch] new video:"):
                    name = os.path.basename(s.split(":", 1)[1].strip())
                    self.notify(f"Naya video mila: {name}. Shorts bana raha hoon.")
                elif s.startswith("Shorts folder:"):
                    folder = s.split(":", 1)[1].strip()
                    self.notify("Replay ka short ready hai.")
                    if self.open_folder and os.path.isdir(folder):
                        os.startfile(folder)
                elif s.startswith("[watch] FAILED"):
                    self.notify("Ek replay ka short fail ho gaya, log check karo.")

    def stop_watch(self) -> str:
        if self._watch_proc and self._watch_proc.poll() is None:
            self._watch_proc.terminate()
            self._watch_proc = None
            return "OBS folder watch band kar diya."
        return "Watch mode chal hi nahi raha tha."

    @property
    def watching(self) -> bool:
        return bool(self._watch_proc and self._watch_proc.poll() is None)

    # ------------------------------------------------------------------ status
    def status(self) -> str:
        parts = []
        for jid in list(self._procs):
            job = self.jobs.get_job(jid)
            src = os.path.basename(job.params.get("source", "")) if job else ""
            step = _friendly_step(self._progress.get(jid, ""))
            parts.append(f"Shorts ban rahe hain ({src[:60]}). Abhi {step}.")
        if self.watching:
            parts.append(f"OBS folder watch on hai ({self.obs_folder}).")
        if not parts:
            last = next((j for j in self.jobs.recent_jobs(10) if j.name == "Make Shorts"), None)
            if last:
                parts.append(f"Abhi koi kaam nahi chal raha. Pichla shorts job: {last.status.value}.")
            else:
                parts.append("Abhi koi kaam nahi chal raha.")
        return " ".join(parts)

    def open_last_folder(self) -> str:
        for job in self.jobs.recent_jobs(20):
            folder = (job.result or {}).get("folder")
            if job.name == "Make Shorts" and folder and os.path.isdir(folder):
                os.startfile(folder)
                return "Shorts folder khol diya."
        shorts_root = self.shorts_folder
        if os.path.isdir(shorts_root):
            os.startfile(shorts_root)
            return "Shorts folder khol diya."
        return "Abhi tak koi shorts nahi bane."
