"""The Discord bot and the YouTube chat bot, switched on and off from the web page.

They run under pm2, which also makes sure that there is only ever one copy of each."""
import json
import os
import re
import shutil
import subprocess
import threading
from typing import Dict, List

from src.utils.logger import get_logger

logger = get_logger("bots")

BOTS = {  # pm2 name: what the page shows, and where it is started when pm2 does not know it (after a reboot)
    "chappie-discord": {"title": "Discord bot", "about": "Chat, music, games, images and thumbnails on the Discord servers", "cwd": r"D:\projects\chappie"},
    "chappie-yt": {"title": "YouTube chat bot", "about": "Answers in the YouTube live chat", "cwd": r"D:\projects\tubescribe\chat-worker"},
}
_lock = threading.Lock()


def _pm2(*args: str, cwd: str = "") -> str:
    exe = shutil.which("pm2.cmd") or shutil.which("pm2") or os.path.join(os.environ.get("APPDATA", ""), "npm", "pm2.cmd")
    if not os.path.exists(exe):
        raise ValueError("pm2 is not installed on this PC.")
    try:
        p = subprocess.run([exe, *args], capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=45,
                           cwd=cwd or None, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    except subprocess.TimeoutExpired:
        raise ValueError("The bots did not answer in time. Try again.")
    if p.returncode:
        logger.error(f"pm2 {args[0]} failed with code {p.returncode}")
        raise ValueError("That did not work. Try again.")
    return p.stdout


def _known() -> Dict[str, Dict]:
    out = _pm2("jlist")
    m = re.search(r"^\[(?:\{.*\})?\]\s*$", out, re.M)  # pm2 may print a line of its own first
    rows = json.loads(m.group(0)) if m else []
    # the rows hold the bots' whole environment, keys included: only these three facts leave this function
    return {r["name"]: {"status": r["pm2_env"].get("status"), "since": r["pm2_env"].get("pm_uptime"), "restarts": r["pm2_env"].get("unstable_restarts", 0)}
            for r in rows if r.get("name") in BOTS}


def state() -> List[Dict]:
    known = _known()
    return [{"name": n, "title": b["title"], "about": b["about"], "on": known.get(n, {}).get("status") in ("online", "launching"),
             "failed": known.get(n, {}).get("status") == "errored", "since": known.get(n, {}).get("since")} for n, b in BOTS.items()]


def switch(name: str, on: bool) -> List[Dict]:
    if name not in BOTS:
        raise ValueError("Unknown bot.")
    with _lock:
        known = _known().get(name)
        running = bool(known) and known["status"] in ("online", "launching")
        if on and not running:
            if known:
                _pm2("start", name)
            else:
                cwd = BOTS[name]["cwd"]
                if not os.path.isdir(cwd):
                    raise ValueError(f"The bot's folder is missing: {cwd}")
                _pm2("start", os.path.join("node_modules", "tsx", "dist", "cli.mjs"), "--name", name, "--", "src/index.ts", cwd=cwd)
        elif not on and running:
            _pm2("stop", name)
        logger.info(f"{name} switched {'on' if on else 'off'}")
        return state()
