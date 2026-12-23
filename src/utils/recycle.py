"""Windows Recycle Bin: move a folder or file into it, list what came from a folder, put one back
or delete it for good.

Each binned item is a pair in <drive>:\\$Recycle.Bin\\<user SID>: $Rxxxxxx (the data) and
$Ixxxxxx (size, time deleted, original path). Explorer's own "Restore" works on the same items.
"""
import ctypes
import os
import re
import shutil
import stat
import struct
import winreg
from ctypes import wintypes
from typing import Dict, List, Optional

INFO_RE = re.compile(r"^\$I[A-Za-z0-9]{6}(\.[^\\/]*)?$")
VOLUMES = r"Software\Microsoft\Windows\CurrentVersion\Explorer\BitBucket\Volume"
FO_DELETE = 3
FLAGS = 0x0040 | 0x0010 | 0x0004 | 0x0400  # ALLOWUNDO, NOCONFIRMATION, SILENT, NOERRORUI


class _FileOp(ctypes.Structure):
    _fields_ = [("hwnd", wintypes.HWND), ("wFunc", wintypes.UINT), ("pFrom", ctypes.c_void_p),
                ("pTo", ctypes.c_void_p), ("fFlags", ctypes.c_uint16), ("fAnyOperationsAborted", wintypes.BOOL),
                ("hNameMappings", ctypes.c_void_p), ("lpszProgressTitle", wintypes.LPCWSTR)]


def _capacity(path: str) -> Optional[int]:
    """Bytes the bin of this drive may hold; 0 = the bin is off; None = not known."""
    guid = ctypes.create_unicode_buffer(64)
    root = os.path.splitdrive(os.path.abspath(path))[0] + "\\"
    if not ctypes.windll.kernel32.GetVolumeNameForVolumeMountPointW(root, guid, 64):
        return None
    try:
        key = VOLUMES + "\\" + guid.value[guid.value.index("{"):].rstrip("\\")
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, key) as k:
            if winreg.QueryValueEx(k, "NukeOnDelete")[0]:
                return 0
            return int(winreg.QueryValueEx(k, "MaxCapacity")[0]) * 1024 ** 2
    except (OSError, ValueError):
        return None


def send(path: str, size: int) -> None:
    """Move a folder or file to the Recycle Bin. OSError if that fails; ValueError if it does not fit
    (Windows would then delete it for good without a word)."""
    room = _capacity(path)
    if room is None:
        raise ValueError("The Recycle Bin of this drive could not be checked. Nothing was deleted.")
    if size >= room:
        raise ValueError("This does not fit in the Recycle Bin. Nothing was deleted.")
    names = ctypes.create_unicode_buffer(os.path.abspath(path) + "\0")  # double null at the end
    op = _FileOp(None, FO_DELETE, ctypes.addressof(names), None, FLAGS, False, None, None)
    shell = ctypes.windll.shell32.SHFileOperationW
    shell.argtypes, shell.restype = [ctypes.POINTER(_FileOp)], ctypes.c_int
    code = shell(ctypes.byref(op))
    if code or op.fAnyOperationsAborted or os.path.exists(path):
        raise OSError(f"recycle failed, code {code}")


def _read_info(path: str) -> Optional[Dict]:
    try:
        with open(path, "rb") as f:
            raw = f.read()
        version, size, when = struct.unpack_from("<qqq", raw)
        if version == 2:
            n = struct.unpack_from("<i", raw, 24)[0]
            name = raw[28:28 + 2 * n]
        elif version == 1:
            name = raw[24:]
        else:
            return None
        return {"original": name.decode("utf-16-le").split("\0")[0], "size": size,
                "deleted": when / 10_000_000 - 11644473600}
    except (OSError, struct.error, UnicodeDecodeError):
        return None


def items(root: str) -> List[Dict]:
    """Binned folders and .mp4 files that were inside `root`, newest first: id, original, size, deleted, data."""
    prefix = os.path.normcase(os.path.abspath(root)).rstrip("\\") + "\\"
    base = os.path.splitdrive(os.path.abspath(root))[0] + "\\$Recycle.Bin"
    out: List[Dict] = []
    try:
        users = [e.path for e in os.scandir(base) if e.is_dir()]
    except OSError:
        return out
    for user in users:
        try:
            names = os.listdir(user)
        except OSError:  # another user's bin
            continue
        for name in names:
            if not INFO_RE.match(name):
                continue
            info = _read_info(os.path.join(user, name))
            data = os.path.join(user, "$R" + name[2:])
            if info and (os.path.isdir(data) or (data.lower().endswith(".mp4") and os.path.isfile(data))) and os.path.normcase(os.path.normpath(info["original"])).startswith(prefix):
                out.append(dict(info, id=name, data=data, info=os.path.join(user, name)))
    return sorted(out, key=lambda i: -i["deleted"])


def restore(item_id: str, root: str) -> str:
    """Put a binned folder or video back where it was; returns its path. ValueError if it is no longer in the bin."""
    item = next((i for i in items(root) if i["id"] == item_id), None)
    if not item:
        raise ValueError("That item is no longer in the Recycle Bin.")
    target, n = os.path.normpath(item["original"]), 2
    stem, ext = os.path.splitext(target) if os.path.isfile(item["data"]) else (target, "")
    while os.path.exists(target):  # something new took the name: keep both
        target, n = f"{stem} ({n}){ext}", n + 1
    os.makedirs(os.path.dirname(target), exist_ok=True)
    os.rename(item["data"], target)
    try:
        os.remove(item["info"])
    except OSError:
        pass
    return target


def purge(item_id: str, root: str) -> Dict:
    """Delete a binned folder or video for good; returns its item. Only things that came from `root`.
    ValueError if it is no longer in the bin, OSError if a file is in use (it then stays listed)."""
    item = next((i for i in items(root) if i["id"] == item_id), None)
    if not item:
        raise ValueError("That item is no longer in the Recycle Bin.")

    def writable(func, path, _exc):  # a read-only file
        os.chmod(path, stat.S_IWRITE)
        func(path)

    if os.path.isdir(item["data"]):
        shutil.rmtree(item["data"], onerror=writable)
    else:
        os.remove(item["data"])
    try:
        os.remove(item["info"])
    except OSError:
        pass
    return item
