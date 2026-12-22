"""Progress of one shorts run, saved to a JSON file so a stopped run can go on where it was.

Written once the clips are chosen and again after every finished short. A short counts as done only when it
is in this file: the .mp4 of a short that was being made when the run stopped may exist but be half edited.
"""
import json
import os
from typing import Any, Dict, List, Optional

VERSION = 1


class Checkpoint:
    """path None = nothing is saved (a run started without --resume)."""

    def __init__(self, path: Optional[str] = None):
        self.path = os.path.abspath(path) if path else None
        self.data: Dict[str, Any] = {}

    def load(self) -> bool:
        """True when there is a usable earlier run to go on with."""
        if not self.path:
            return False
        try:
            with open(self.path, encoding="utf-8") as f:
                data = json.load(f)
        except (OSError, ValueError):
            return False
        if not isinstance(data, dict) or data.get("version") != VERSION or not data.get("highlights"):
            return False
        self.data = data
        if not os.path.isdir(data["run_dir"]):  # the folder was deleted: its shorts are made again
            data["done"] = {}
        return True

    def begin(self, src: Dict, run_dir: str, highlights: List[Dict], channel: Optional[str]) -> None:
        self.data = {"version": VERSION, "src": src, "run_dir": run_dir, "channel": channel,
                     "highlights": highlights, "done": {}, "cold_open_used": False}
        self._save()

    @property
    def done(self) -> Dict[int, Dict]:
        return {int(i): r for i, r in self.data.get("done", {}).items()}

    def finish(self, i: int, result: Dict, cold_open_used: bool) -> None:
        self.data["done"][str(i)] = result
        self.data["cold_open_used"] = cold_open_used
        self._save()

    def _save(self) -> None:
        if not self.path:
            return
        try:  # never let a full disk or a locked file stop the run itself
            os.makedirs(os.path.dirname(self.path), exist_ok=True)
            with open(self.path + ".tmp", "w", encoding="utf-8") as f:
                json.dump(self.data, f, ensure_ascii=False, indent=1, default=str)
            os.replace(self.path + ".tmp", self.path)
        except OSError as e:
            print(f"[resume] could not save progress: {e}", flush=True)
