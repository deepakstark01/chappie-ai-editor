"""python tools/long_edit.py <folder> [seconds]  - edits folder/work/joined.mp4 (or only its first seconds) with the local model. Can be stopped and started again."""
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
os.chdir(os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8")
from dotenv import load_dotenv  # noqa: E402

load_dotenv(os.path.join("..", ".env"))
load_dotenv(os.path.join("..", "..", "chappie", ".env"))  # a worktree beside the live copy uses its settings
from shorts_generator.local.long_edit import edit  # noqa: E402

if __name__ == "__main__":
    edit(sys.argv[1], float(sys.argv[2]) if len(sys.argv) > 2 else None)
