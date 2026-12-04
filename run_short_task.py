"""Make shorts without the assistant.

    python run_short_task.py --input "https://www.youtube.com/watch?v=..." [--clips 3] [--section 1:00:00-1:30:00]
    python run_short_task.py --input "C:\\Users\\Deepak\\Videos\\recording.mkv"
"""
import argparse
import os
import sys

ROOT = os.path.dirname(os.path.abspath(__file__))
os.chdir(ROOT)
sys.path.insert(0, ROOT)
if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")

from src.core.workflow import WorkflowManager

if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("--input", required=True, help="YouTube link or local video path")
    p.add_argument("--clips", type=int, default=None)
    p.add_argument("--section", default=None, help="e.g. 1:00:00-1:30:00")
    a = p.parse_args()
    ok = WorkflowManager().process_video(a.input, num_clips=a.clips, section_range=a.section)
    sys.exit(0 if ok else 1)
