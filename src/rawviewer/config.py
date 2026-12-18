"""Static configuration for RawViewer."""

from __future__ import annotations

import os
from pathlib import Path

APP_NAME = "RawViewer"
APP_TITLE = "RawViewer"
APP_TAGLINE = "Offline RAW Culler"
APP_VERSION = "1.0.0"
ORG_NAME = "RawViewer"

# Camera RAW formats handled by LibRaw.
RAW_EXTS = frozenset({
    ".cr2", ".cr3", ".crw", ".nef", ".nrw", ".arw", ".srf", ".sr2", ".dng",
    ".raf", ".orf", ".rw2", ".pef", ".srw", ".3fr", ".erf", ".kdc", ".mrw",
    ".x3f", ".iiq", ".rwl", ".raw", ".cap", ".dcr", ".rwz", ".mef", ".mos",
    ".mdc", ".pxn", ".bay", ".fff", ".gpr", ".braw",
})

# Ordinary image formats loaded directly.
IMAGE_EXTS = frozenset({
    ".jpg", ".jpeg", ".png", ".tif", ".tiff", ".webp", ".bmp",
})

SUPPORTED_EXTS = RAW_EXTS | IMAGE_EXTS

# Thumbnail / preview sizing.
THUMB_BOX = 300            # max long edge of cached thumbnails (px)
PREVIEW_MAX_LONG = 3200    # max long edge kept for the loupe display image
PREVIEW_SOURCE_DEFAULT = "raw"   # "raw" = LibRaw render, "embedded" = in-file preview
PREVIEW_CACHE_SIZE = 6     # number of preview images kept in RAM
FULL_CACHE_SIZE = 3        # number of full renders kept in RAM
THUMB_CACHE_VERSION = 3

# Grid tiles.
TILE_W = 236
TILE_H = 256

# Sidecar file written next to the photos (one per folder).
SIDECAR_NAME = ".rawviewer.json"

# Network is never used. This constant exists only so tests can assert on it.
NETWORK_ENABLED = False


def data_dir() -> Path:
    base = os.environ.get("LOCALAPPDATA") or os.path.expanduser("~")
    p = Path(base) / APP_NAME
    p.mkdir(parents=True, exist_ok=True)
    return p


def thumb_cache_dir() -> Path:
    p = data_dir() / "thumbcache"
    p.mkdir(parents=True, exist_ok=True)
    return p


def is_raw(path: str | os.PathLike[str]) -> bool:
    return Path(path).suffix.lower() in RAW_EXTS


def is_supported(path: str | os.PathLike[str]) -> bool:
    return Path(path).suffix.lower() in SUPPORTED_EXTS


def format_bytes(n: float) -> str:
    if n < 1024:
        return f"{int(n)} B"
    if n < 1024 * 1024:
        return f"{n / 1024:.1f} KB"
    if n < 1024 * 1024 * 1024:
        return f"{n / (1024 * 1024):.1f} MB"
    return f"{n / (1024 * 1024 * 1024):.2f} GB"
