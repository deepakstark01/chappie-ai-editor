import logging
import os
import sys
from datetime import datetime

# Logs live in <project>/logs regardless of the current directory.
PROJECT_ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
LOG_DIR = os.path.join(PROJECT_ROOT, "logs")
os.makedirs(LOG_DIR, exist_ok=True)

LOG_FORMAT = "%(asctime)s [%(levelname)s] %(name)s: %(message)s"

_file_handler = logging.FileHandler(
    os.path.join(LOG_DIR, f"chappie_{datetime.now().strftime('%Y%m%d')}.log"), encoding="utf-8"
)
_file_handler.setLevel(logging.INFO)

# Console shows only warnings/errors so it doesn't drown the conversation.
_console_handler = logging.StreamHandler(sys.stderr)
_console_handler.setLevel(logging.WARNING)

logging.basicConfig(level=logging.INFO, format=LOG_FORMAT, handlers=[_file_handler, _console_handler])

logger = logging.getLogger("chappie")


def get_logger(name: str):
    return logging.getLogger(name)


if __name__ == "__main__":
    logger.info("Logging initialized successfully.")
