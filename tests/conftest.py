"""Shared test fixtures: offscreen Qt app + locating sample RAW files."""

from __future__ import annotations

import os
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
RAWS_DIR = ROOT / "testdata" / "raws"


@pytest.fixture(scope="session", autouse=True)
def qapp():
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    from PySide6.QtWidgets import QApplication

    app = QApplication.instance() or QApplication(sys.argv[:1])
    yield app


def sample_raws() -> list[Path]:
    return sorted(RAWS_DIR.glob("*")) if RAWS_DIR.is_dir() else []


def find_sample(name_part: str) -> Path | None:
    for p in sample_raws():
        if name_part.casefold() in p.name.casefold():
            return p
    return None


@pytest.fixture()
def nef_sample() -> Path:
    p = find_sample(".nef")
    if p is None:
        pytest.skip("no NEF sample in testdata/raws")
    return p


@pytest.fixture()
def dng_sample() -> Path:
    p = find_sample("ShadowIQ")
    if p is None:
        pytest.skip("no ShadowIQ DNG sample in testdata/raws")
    return p
