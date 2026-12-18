"""Per-folder rating/flag sidecar storage (`.rawviewer.json`)."""

from __future__ import annotations

import json
import os
from pathlib import Path
from typing import Iterable

from . import config


def sidecar_path(folder: str | os.PathLike[str]) -> Path:
    return Path(folder) / config.SIDECAR_NAME


def load_ratings(folder: str | os.PathLike[str]) -> dict[str, dict]:
    """Return {filename: {"rating": int, "flag": str}} (empty on any error)."""
    p = sidecar_path(folder)
    try:
        data = json.loads(p.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    if not isinstance(data, dict):
        return {}
    photos = data.get("photos", data)
    out: dict[str, dict] = {}
    if not isinstance(photos, dict):
        return out
    for name, entry in photos.items():
        if not isinstance(entry, dict):
            continue
        rating = entry.get("rating", 0)
        flag = entry.get("flag", "")
        try:
            rating = max(0, min(5, int(rating)))
        except (TypeError, ValueError):
            rating = 0
        if flag not in ("pick", "reject"):
            flag = ""
        if rating or flag:
            out[str(name)] = {"rating": rating, "flag": flag}
    return out


def save_ratings(folder: str | os.PathLike[str], items: Iterable[object]) -> bool:
    """Persist ratings/flags for *items* (objects with .name, .rating, .flag).

    Only non-default entries are written. Returns True on success.
    """
    photos: dict[str, dict] = {}
    for it in items:
        rating = int(getattr(it, "rating", 0) or 0)
        flag = getattr(it, "flag", "") or ""
        if rating or flag:
            photos[getattr(it, "name")] = {"rating": max(0, min(5, rating)), "flag": flag if flag in ("pick", "reject") else ""}
    p = sidecar_path(folder)
    try:
        if not photos:
            if p.exists():
                p.unlink()
            return True
        tmp = p.with_suffix(".json.tmp")
        tmp.write_text(json.dumps({"version": 1, "photos": photos}, indent=1, sort_keys=True), encoding="utf-8")
        os.replace(tmp, p)
        return True
    except OSError:
        return False
