"""Start CHAPPIE.

    python chappie.py           # voice mode (talk to Chappie)
    python chappie.py --text    # text mode (type, paste YouTube links)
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

from src.assistant.voice_assistant import Chappie

if __name__ == "__main__":
    text_mode = "--text" in sys.argv
    bot = Chappie(voice=not text_mode)
    if text_mode:
        bot.run_text()
    else:
        bot.run_voice()
