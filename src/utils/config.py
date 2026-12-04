"""Loads configs/config.yaml once, relative to the project root."""
import os
from functools import lru_cache
from typing import Any, Dict

import yaml

PROJECT_ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))


@lru_cache(maxsize=1)
def load_config() -> Dict[str, Any]:
    path = os.path.join(PROJECT_ROOT, "configs", "config.yaml")
    with open(path, "r", encoding="utf-8") as f:
        return yaml.safe_load(f) or {}


def section(name: str) -> Dict[str, Any]:
    return load_config().get(name) or {}
