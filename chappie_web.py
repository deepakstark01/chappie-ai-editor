"""Start CHAPPIE's web interface (phone / browser).

    python chappie_web.py       # then open http://<this PC's IP>:8765
"""
import os
import sys

ROOT = os.path.dirname(os.path.abspath(__file__))
os.chdir(ROOT)  # logs/ and data/ are relative to the project root
sys.path.insert(0, ROOT)

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    sys.stderr.reconfigure(encoding="utf-8", errors="replace")

from dotenv import load_dotenv

load_dotenv()

from src.web.server import serve

if __name__ == "__main__":
    serve()
