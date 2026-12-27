"""One folder per person in the shorts folder: <shorts>/<person>/<run>/.

Chappie passes its list of people in SHORTS_PEOPLE ({"Name": ["part of a channel handle", ...]}) and, when the
user picked somebody on the page, the name in SHORTS_PERSON. Without SHORTS_PEOPLE nothing is grouped."""
import json
import os
import re
from typing import Optional


def clean_name(name: str) -> str:
    """A name that Windows accepts as one folder."""
    return re.sub(r"\s+", " ", re.sub(r'[\\/:*?"<>|\x00-\x1f]', " ", str(name or ""))).strip(" .@")[:40].strip(" .")


def person_of(channel: Optional[str], people: dict) -> str:
    """The person a channel handle belongs to; an unknown channel is its own person."""
    handle = re.sub(r"[^a-z0-9]", "", str(channel or "").lower())
    if handle in ("", "off", "auto"):
        return ""
    return next((name for name, parts in people.items() if any(p and p in handle for p in parts)), "") or clean_name(channel)


def person_folder(root: str, channel: Optional[str] = None, default: str = "Other") -> str:
    try:
        people = json.loads(os.getenv("SHORTS_PEOPLE") or "null")
    except ValueError:
        people = None
    if not isinstance(people, dict):
        return root
    return os.path.join(root, clean_name(os.getenv("SHORTS_PERSON", "")) or person_of(channel, people) or default)
