"""Decoder tests against real LibRaw data."""

from __future__ import annotations

import time
from pathlib import Path

import pytest
from PIL import Image

from rawviewer import decoder


@pytest.mark.parametrize("which", ["nef", "dng"])
def test_make_thumbnail(request, which, nef_sample, dng_sample):
    path = nef_sample if which == "nef" else dng_sample
    data, img = decoder.make_thumbnail(path)
    assert data[:2] == b"\xff\xd8"  # JPEG SOI
    assert len(data) > 1000
    assert not img.isNull()
    assert max(img.width(), img.height()) <= 320


def test_preview_embedded_nef(nef_sample):
    res = decoder.decode_preview(nef_sample, source="embedded")
    assert res.source == "embedded-jpeg"
    assert res.requested_source == "embedded"
    assert res.has_embedded_thumb
    assert res.native_width > 0 and res.native_height > 0
    assert max(res.preview_width, res.preview_height) <= 3200
    assert res.elapsed_ms < 1500


def test_embedded_request_dng_falls_back_with_requested_key(dng_sample):
    res = decoder.decode_preview(dng_sample, source="embedded")
    assert res.source == "render-half"
    assert res.requested_source == "embedded"


def test_raw_histogram_dng(dng_sample):
    res = decoder.decode_preview(dng_sample, source="raw")
    assert res.source == "render-half"
    assert res.hist_mode == "RAW"
    assert res.hist is not None and len(res.hist) == 3
    assert all(len(h) == decoder.HIST_BINS for h in res.hist)
    assert 0.0 <= res.clip_hi <= 1.0 and 0.0 <= res.clip_lo <= 1.0


def test_adjustments_math():
    import numpy as np

    from rawviewer.adjustments import Adjustments, apply_to_rgb

    arr = np.array([[[100, 100, 100], [10, 20, 30]]], dtype=np.uint8)
    ident = Adjustments()
    assert not ident.active()
    assert apply_to_rgb(arr, ident) is arr
    brighter = apply_to_rgb(arr, Adjustments(ev=1.0))
    assert brighter[0, 0, 0] > arr[0, 0, 0]
    warmer = apply_to_rgb(arr, Adjustments(temp=100.0))
    assert int(warmer[0, 0, 0]) > int(warmer[0, 0, 2])
    lifted = apply_to_rgb(arr, Adjustments(shadows=100.0))
    assert lifted[0, 1, 0] > arr[0, 1, 0]
    assert Adjustments(ev=0.5, temp=10).summary()

    bright = np.array([[[220, 220, 220]]], dtype=np.uint8)
    mid = np.array([[[100, 100, 100]]], dtype=np.uint8)
    hl = Adjustments(highlights=100.0)
    assert int(apply_to_rgb(bright, hl)[0, 0, 0]) >= 220       # expanded/brightened
    assert int(apply_to_rgb(mid, hl)[0, 0, 0]) == 100          # below knee untouched
    assert int(apply_to_rgb(bright, Adjustments(highlights=-100.0))[0, 0, 0]) < 220  # recovered
    assert "HL" in hl.summary()


def test_export_applies_adjustments(nef_sample, tmp_path):
    from rawviewer import export as export_mod
    from rawviewer.adjustments import Adjustments

    plain = export_mod.export_one(
        str(nef_sample),
        export_mod.ExportOptions(quality=90, source="preview", suffix="_plain", out_dir=str(tmp_path)),
    )
    adjusted = export_mod.export_one(
        str(nef_sample),
        export_mod.ExportOptions(quality=90, source="preview", suffix="_adj", out_dir=str(tmp_path),
                                 adjustments=Adjustments(ev=1.0)),
    )
    assert plain.ok and adjusted.ok
    with Image.open(plain.dst) as a, Image.open(adjusted.dst) as b:
        assert a.size == b.size
        assert b.tobytes()[:300] != a.tobytes()[:300]


def test_preview_fallback_dng(dng_sample):
    res = decoder.decode_preview(dng_sample)
    assert res.source == "render-half"
    assert res.preview_width == 1736 and res.preview_height == 2320
    assert (res.native_width, res.native_height) == (3472, 4640)
    assert res.elapsed_ms < 3000


def test_export_preview_nef(nef_sample, tmp_path):
    from rawviewer import export as export_mod

    res = export_mod.export_one(
        str(nef_sample),
        export_mod.ExportOptions(quality=90, source="preview", suffix="_t", out_dir=str(tmp_path)),
    )
    assert res.ok, res.error
    assert res.width > 0 and res.height > 0
    with open(res.dst, "rb") as f:
        assert f.read(2) == b"\xff\xd8"


def test_export_dng_half_and_resize(dng_sample, tmp_path):
    from rawviewer import export as export_mod

    res = export_mod.export_one(
        str(dng_sample),
        export_mod.ExportOptions(quality=90, source="preview", max_dim=1024,
                                 suffix="_small", out_dir=str(tmp_path)),
    )
    assert res.ok, res.error
    assert max(res.width, res.height) == 1024


def test_qt_image_reads_share_serialization_lock(tmp_path):
    """Qt image-reader calls from workers must be serialized.

    Running QImageReader / QImage.fromData concurrently from QThreadPool
    workers deadlocks the GIL against Qt's image-format mutex (white frozen
    window while opening a RAW in a folder with thumbnails). Both cache
    thumbnails and embedded previews must take the same lock.
    """
    import io
    import threading

    from rawviewer import cache

    buf = io.BytesIO()
    Image.new("RGB", (8, 8), (40, 80, 120)).save(buf, "JPEG")
    data = buf.getvalue()

    class TrackingLock:
        def __init__(self):
            self._lock = threading.RLock()
            self.entries = 0

        def __enter__(self):
            self._lock.acquire()
            self.entries += 1
            return self

        def __exit__(self, *exc):
            self._lock.release()

    lock = TrackingLock()
    monkeypatch = pytest.MonkeyPatch()
    try:
        monkeypatch.setattr(decoder, "QT_IMAGE_LOCK", lock)
        monkeypatch.setattr(cache, "QT_IMAGE_LOCK", lock)
        img = decoder._qimage_from_jpeg_bytes(data)  # noqa: SLF001
        assert not img.isNull()
        entry = tmp_path / "cached.jpg"
        entry.write_bytes(data)
        monkeypatch.setattr(cache, "_entry_path", lambda key: entry)
        thumb = cache.load_thumb("dummy")
        assert thumb is not None and not thumb.isNull()
    finally:
        monkeypatch.undo()

    assert lock.entries == 2


def test_no_network_code():
    """The app must be fully offline: no socket/HTTP usage anywhere."""
    src = Path(__file__).resolve().parents[1] / "src" / "rawviewer"
    banned = ("import socket", "urllib", "http.client", "requests.", "urlopen",
              "http://", "https://", "QNetworkAccessManager")
    for py in src.rglob("*.py"):
        text = py.read_text(encoding="utf-8")
        for needle in banned:
            assert needle not in text, f"{py.name}: found {needle!r}"
