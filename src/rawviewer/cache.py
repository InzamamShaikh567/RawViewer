"""On-disk thumbnail cache.

Key = sha1(path | mtime | size | cache-version), stored as a small JPEG under
%LOCALAPPDATA%/RawViewer/thumbcache.  Pure file I/O, thread-safe enough for
concurrent writes because each entry is written to a temp file then renamed.
"""

from __future__ import annotations

import hashlib
import os
from pathlib import Path

from PySide6.QtGui import QImage

from . import config
from .decoder import QT_IMAGE_LOCK


def cache_key(path: str, mtime: float, size: int) -> str:
    h = hashlib.sha1()
    h.update(f"{config.THUMB_CACHE_VERSION}|{os.path.normcase(path)}|{int(size)}|{int(mtime)}".encode("utf-8", "replace"))
    return h.hexdigest()


def _entry_path(key: str) -> Path:
    return config.thumb_cache_dir() / key[:2] / f"{key}.jpg"


def load_thumb(key: str) -> QImage | None:
    p = _entry_path(key)
    try:
        data = p.read_bytes()
    except OSError:
        return None
    if not data:
        return None
    with QT_IMAGE_LOCK:
        img = QImage.fromData(data)
    return img if not img.isNull() else None


def store_thumb(key: str, jpeg_bytes: bytes) -> None:
    p = _entry_path(key)
    try:
        p.parent.mkdir(parents=True, exist_ok=True)
        tmp = p.with_suffix(f".{os.getpid()}.tmp")
        tmp.write_bytes(jpeg_bytes)
        os.replace(tmp, p)
    except OSError:
        pass


def clear_cache() -> int:
    """Delete cached thumbnails. Returns number of files removed."""
    removed = 0
    root = config.thumb_cache_dir()
    for p in root.rglob("*.jpg"):
        try:
            p.unlink()
            removed += 1
        except OSError:
            pass
    return removed
