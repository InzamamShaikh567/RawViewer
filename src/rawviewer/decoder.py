"""Decoding pipeline.

Fast path: read the JPEG preview embedded in the RAW file (LibRaw ``extract_thumb``).
Fallback: half-size LibRaw demosaic (still very fast, ~10x cheaper than full).
Full path: full-resolution LibRaw render on demand.

All functions here are pure/thread-safe: they do not touch widgets and may run in
worker threads.  Images are returned as detached ``QImage`` objects (safe to send
across threads via queued signals).
"""

from __future__ import annotations

import io
import threading
import time
from dataclasses import dataclass
from pathlib import Path

import numpy as np
import rawpy
from PIL import Image, ImageOps
from PySide6.QtCore import QBuffer, QIODevice, QSize, Qt
from PySide6.QtGui import QImage, QImageReader

from . import config

def _thumb_format(raw) -> object:
    """rawpy renamed ThumbnailFormat -> ThumbFormat in 0.28; accept both."""
    fmt = getattr(rawpy, "ThumbFormat", None) or getattr(rawpy, "ThumbnailFormat", None)
    return fmt.JPEG if fmt is not None else None


# Allow very large panoramas / high-res RAWs without Pillow's decompression-bomb guard.
Image.MAX_IMAGE_PIXELS = 500_000_000

_RGB888 = QImage.Format.Format_RGB888

# Qt's image readers probe the global image-format plugin registry, which takes
# an internal QBasicMutex and may call back into Python (QIODevice virtuals).
# PySide6 can hold the GIL during those calls, so two worker threads decoding
# via QImageReader/QImage.fromData at once cause a lock-order deadlock
# (GIL <-> Qt image-format mutex) that also freezes the GUI thread. Serialize
# all Qt image-reader use behind this lock; LibRaw/Pillow work stays parallel.
QT_IMAGE_LOCK = threading.RLock()


class DecodeError(RuntimeError):
    """Raised when a file cannot be decoded."""


@dataclass
class PreviewResult:
    """Result of decoding a fast preview image."""

    image: QImage
    source: str                 # embedded-jpeg | embedded-bitmap | render-half | file
    native_width: int           # full image dimensions, display-oriented
    native_height: int
    preview_width: int
    preview_height: int
    elapsed_ms: float
    has_embedded_thumb: bool = False
    requested_source: str = ""  # cache key mode requested: raw | embedded | file
    jpeg_bytes: bytes | None = None
    hist: object | None = None      # (r, g, b) normalized float32 arrays, 64 bins
    hist_mode: str = ""            # "RAW" (sensor data) or "RGB" (preview pixels)
    clip_hi: float = 0.0            # fraction of clipped highlights
    clip_lo: float = 0.0            # fraction of crushed shadows

    @property
    def source_label(self) -> str:
        return {
            "embedded-jpeg": "embedded preview",
            "embedded-bitmap": "embedded preview",
            "render-half": "half-size render",
            "file": "image file",
        }.get(self.source, self.source)


HIST_BINS = 64


def rgb_array_from_qimage(img: QImage) -> np.ndarray:
    """Convert a QImage to an HxWx3 uint8 numpy array (a copy)."""
    img = img.convertToFormat(_RGB888)
    w, h = img.width(), img.height()
    bpl = img.bytesPerLine()
    buf = np.frombuffer(img.constBits(), dtype=np.uint8, count=bpl * h)
    return buf.reshape(h, bpl)[:, : w * 3].reshape(h, w, 3).copy()


def _normalize_hists(hists: list[np.ndarray]) -> tuple[np.ndarray, ...]:
    peak = max((float(x.max()) for x in hists), default=0.0) or 1.0
    out = [x.astype(np.float32) / peak for x in hists[:3]]
    while len(out) < 3:
        out.append(np.zeros(HIST_BINS, dtype=np.float32))
    return tuple(out)


def _raw_histogram(raw: "rawpy.RawPy"):
    """Per-channel histogram of the visible RAW sensor data (real RAW values)."""
    data = raw.raw_image_visible
    white = float(raw.white_level)
    blacks = [float(b) for b in (raw.black_level_per_channel or [raw.black_level])]
    b0 = min(blacks) if blacks else 0.0

    h, w = data.shape
    # Derive the CFA colour masks from the pattern instead of subsampling
    # raw_colors_visible: a stride that is a multiple of the pattern period
    # would otherwise sample a single colour only.
    pattern = raw.raw_pattern
    ph, pw = pattern.shape

    per_color: dict[int, np.ndarray] = {}
    for idx in np.unique(pattern):
        idx = int(idx)
        mask = np.zeros((h, w), dtype=bool)
        for yy in range(ph):
            for xx in range(pw):
                if int(pattern[yy, xx]) == idx:
                    mask[yy::ph, xx::pw] = True
        black = blacks[idx] if idx < len(blacks) else b0
        scale = max(1.0, white - black)
        vals = (data[mask].astype(np.float32) - black) / scale
        np.clip(vals, 0.0, 1.0, out=vals)
        if vals.size > 1_000_000:
            vals = vals[:: int(np.ceil(vals.size / 1_000_000))]
        per_color[idx] = np.histogram(vals, bins=HIST_BINS, range=(0.0, 1.0))[0].astype(np.float32)

    zero = np.zeros(HIST_BINS, dtype=np.float32)
    red = per_color.get(0, zero)
    green = per_color.get(1, zero) + per_color.get(3, zero)
    blue = per_color.get(2, zero)

    clip_hi = float((data >= white - 1).mean())
    clip_lo = float((data <= b0 + 1).mean())
    return _normalize_hists([red, green, blue]), "RAW", clip_hi, clip_lo


def _rgb_histogram(img: QImage):
    """Per-channel histogram of an already-decoded preview image."""
    arr = rgb_array_from_qimage(img)
    hists = [np.histogram(arr[..., i], bins=HIST_BINS, range=(0, 256))[0].astype(np.float32)
             for i in range(3)]
    mx = arr.max(axis=2)
    clip_hi = float((mx >= 250).mean())
    clip_lo = float((mx <= 5).mean())
    return _normalize_hists(hists), "RGB", clip_hi, clip_lo


# ---------------------------------------------------------------------------
# helpers


def qimage_from_rgb(arr: np.ndarray) -> QImage:
    """Convert an HxWx3 (or HxWx4 / HxW) uint8 numpy array into a detached QImage."""
    if arr is None:
        raise DecodeError("no image data")
    arr = np.asarray(arr)
    if arr.dtype != np.uint8:
        if arr.dtype.kind == "f":
            arr = np.clip(arr * 255.0, 0, 255).astype(np.uint8)
        else:
            arr = np.clip(arr, 0, 255).astype(np.uint8)
    if arr.ndim == 2:
        arr = np.repeat(arr[:, :, None], 3, axis=2)
    arr = np.ascontiguousarray(arr)
    h, w, c = arr.shape
    if c >= 4:
        q = QImage(arr.data, w, h, 4 * w, QImage.Format.Format_RGBA8888)
    else:
        q = QImage(arr.data, w, h, 3 * w, _RGB888)
    if q.isNull():
        raise DecodeError("could not build QImage from decoded pixels")
    return q.copy()  # detach from the numpy buffer


def _qimage_from_jpeg_bytes(data: bytes, max_long: int = 0) -> QImage:
    """Decode JPEG bytes honouring EXIF orientation.

    When *max_long* is given the JPEG is DCT-scaled during decode
    (``QImageReader.setScaledSize``) instead of decoding full size then
    resampling — much faster for large embedded previews.
    """
    with QT_IMAGE_LOCK:
        buf = QBuffer()
        buf.setData(data)
        buf.open(QIODevice.OpenModeFlag.ReadOnly)
        reader = QImageReader(buf)
        reader.setAutoTransform(True)
        if max_long and max_long > 0:
            size = reader.size()
            if not size.isNull():
                longest = max(size.width(), size.height())
                if longest > max_long:
                    s = max_long / longest
                    reader.setScaledSize(
                        QSize(
                            max(1, round(size.width() * s)), max(1, round(size.height() * s))
                        )
                    )
        img = reader.read()
    if img.isNull():
        raise DecodeError(reader.errorString() or "could not decode JPEG preview")
    return img


def _pil_to_qimage(im: Image.Image) -> QImage:
    im = im.convert("RGB")
    w, h = im.size
    q = QImage(im.tobytes("raw", "RGB"), w, h, 3 * w, _RGB888)
    if q.isNull():
        raise DecodeError("could not build QImage from Pillow image")
    return q.copy()


def _oriented_native_dims(raw: rawpy.RawPy) -> tuple[int, int]:
    """Display-oriented full resolution of an opened RAW file."""
    sizes = raw.sizes
    w, h = int(sizes.width), int(sizes.height)
    # LibRaw flip codes 5, 6, 7 (bit 4 set) swap width and height.
    if int(getattr(sizes, "flip", 0)) & 4:
        w, h = h, w
    return w, h


def _downscale(qimg: QImage, max_long: int) -> QImage:
    if max_long <= 0:
        return qimg
    if max(qimg.width(), qimg.height()) <= max_long:
        return qimg
    return qimg.scaled(
        max_long, max_long,
        aspectMode=Qt.AspectRatioMode.KeepAspectRatio,
        mode=Qt.TransformationMode.SmoothTransformation,
    )


def _thumb_exception_types() -> tuple[type[BaseException], ...]:
    types: list[type[BaseException]] = []
    for name in ("LibRawNoThumbnailError", "LibRawUnsupportedThumbnailError"):
        t = getattr(rawpy, name, None)
        if isinstance(t, type):
            types.append(t)
    return tuple(types) or (Exception,)


_THUMB_MISSING = _thumb_exception_types()


# ---------------------------------------------------------------------------
# preview (loupe)


def decode_preview(
    path: str | Path,
    max_long: int = config.PREVIEW_MAX_LONG,
    source: str = "raw",
) -> PreviewResult:
    """Decode the fastest good preview for *path*.

    RAW with ``source="raw"``: half-size LibRaw render straight from the sensor
    data (accurate exposure, real RAW histogram).
    RAW with ``source="embedded"``: the JPEG preview embedded in the file
    (fastest), falling back to the half-size render when there is none.
    Ordinary images: the file itself (downscaled for on-screen display if huge).
    """
    path = str(path)
    requested_source = source
    t0 = time.perf_counter()
    hist = None
    hist_mode = ""
    clip_hi = 0.0
    clip_lo = 0.0

    if config.is_raw(path):
        try:
            with rawpy.imread(path) as raw:
                native_w, native_h = _oriented_native_dims(raw)
                qimg: QImage | None = None
                source_label = ""
                jpeg_bytes: bytes | None = None
                has_embedded = False
                did_render = False
                if source != "raw":
                    try:
                        thumb = raw.extract_thumb()
                        if thumb.format == _thumb_format(raw):
                            jpeg_bytes = bytes(thumb.data)
                            qimg = _qimage_from_jpeg_bytes(jpeg_bytes, max_long)
                            source_label = "embedded-jpeg"
                            has_embedded = True
                        else:
                            arr = thumb.data
                            qimg = qimage_from_rgb(arr)
                            source_label = "embedded-bitmap"
                            has_embedded = True
                    except _THUMB_MISSING:
                        qimg = None
                if qimg is None or qimg.isNull():
                    raw.unpack()  # explicit: keeps the raw buffer available for the histogram
                    try:
                        hist, hist_mode, clip_hi, clip_lo = _raw_histogram(raw)
                    except Exception:
                        hist, hist_mode = None, ""
                    rgb = raw.postprocess(
                        half_size=True,
                        use_camera_wb=True,
                        output_bps=8,
                        output_color=rawpy.ColorSpace.sRGB,
                    )
                    qimg = qimage_from_rgb(rgb)
                    source_label = "render-half"
                    has_embedded = False
                    jpeg_bytes = None
                    did_render = True
                if not did_render:
                    try:
                        hist, hist_mode, clip_hi, clip_lo = _rgb_histogram(qimg)
                    except Exception:
                        hist, hist_mode = None, ""
                source = source_label
        except DecodeError:
            raise
        except Exception as exc:  # rawpy raises several LibRaw* error classes
            raise DecodeError(f"{type(exc).__name__}: {exc}") from exc
    else:
        try:
            with Image.open(path) as im:
                ow, oh = im.size
                try:
                    orient = int(im.getexif().get(0x0112, 1))
                except Exception:
                    orient = 1
                native_w, native_h = (oh, ow) if orient in (5, 6, 7, 8) else (ow, oh)
                if im.format == "JPEG":
                    im.draft("RGB", (max_long, max_long))
                work = ImageOps.exif_transpose(im)
                work = work.convert("RGB")
                if max(work.size) > max_long:
                    work.thumbnail((max_long, max_long), Image.Resampling.LANCZOS)
                qimg = _pil_to_qimage(work)
                source = "file"
                has_embedded = False
                jpeg_bytes = None
                try:
                    hist, hist_mode, clip_hi, clip_lo = _rgb_histogram(qimg)
                except Exception:
                    hist, hist_mode = None, ""
        except Exception as exc:
            raise DecodeError(f"{type(exc).__name__}: {exc}") from exc

    qimg = _downscale(qimg, max_long)
    elapsed = (time.perf_counter() - t0) * 1000.0
    return PreviewResult(
        image=qimg,
        source=source,
        native_width=int(native_w),
        native_height=int(native_h),
        preview_width=qimg.width(),
        preview_height=qimg.height(),
        elapsed_ms=elapsed,
        has_embedded_thumb=has_embedded,
        requested_source=requested_source,
        jpeg_bytes=jpeg_bytes,
        hist=hist,
        hist_mode=hist_mode,
        clip_hi=clip_hi,
        clip_lo=clip_lo,
    )


def decode_full(path: str | Path) -> QImage:
    """Full-resolution render (LibRaw full postprocess for RAW)."""
    path = str(path)
    try:
        if config.is_raw(path):
            with rawpy.imread(path) as raw:
                rgb = raw.postprocess(
                    use_camera_wb=True,
                    output_bps=8,
                    output_color=rawpy.ColorSpace.sRGB,
                )
                return qimage_from_rgb(rgb)
        with Image.open(path) as im:
            return _pil_to_qimage(ImageOps.exif_transpose(im))
    except Exception as exc:
        raise DecodeError(f"{type(exc).__name__}: {exc}") from exc


# ---------------------------------------------------------------------------
# thumbnails


def _pil_preview_for_thumb(path: str, box: int) -> tuple[Image.Image, bool]:
    """Return (PIL image no larger than box, had_embedded_thumb)."""
    if config.is_raw(path):
        try:
            with rawpy.imread(path) as raw:
                try:
                    thumb = raw.extract_thumb()
                    if thumb.format == _thumb_format(raw):
                        im = Image.open(io.BytesIO(bytes(thumb.data)))
                        im.draft("RGB", (box * 2, box * 2))
                        im = ImageOps.exif_transpose(im).convert("RGB")
                    else:
                        im = Image.fromarray(thumb.data)
                        if im.mode != "RGB":
                            im = im.convert("RGB")
                    im.thumbnail((box, box), Image.Resampling.LANCZOS)
                    return im, True
                except _THUMB_MISSING:
                    pass
                rgb = raw.postprocess(
                    half_size=True,
                    use_camera_wb=True,
                    output_bps=8,
                    output_color=rawpy.ColorSpace.sRGB,
                )
                im = Image.fromarray(rgb)
                im.thumbnail((box, box), Image.Resampling.LANCZOS)
                return im, False
        except Exception as exc:
            raise DecodeError(f"{type(exc).__name__}: {exc}") from exc
    try:
        with Image.open(path) as im:
            if im.format == "JPEG":
                im.draft("RGB", (box * 2, box * 2))
            work = ImageOps.exif_transpose(im).convert("RGB")
            work.thumbnail((box, box), Image.Resampling.LANCZOS)
            return work, False
    except Exception as exc:
        raise DecodeError(f"{type(exc).__name__}: {exc}") from exc


def make_thumbnail(path: str | Path, box: int = config.THUMB_BOX) -> tuple[bytes, QImage]:
    """Create a small JPEG thumbnail. Returns (jpeg_bytes, QImage)."""
    path = str(path)
    im, _embedded = _pil_preview_for_thumb(path, box)
    buf = io.BytesIO()
    im.save(buf, "JPEG", quality=84, optimize=True)
    data = buf.getvalue()
    with QT_IMAGE_LOCK:
        q = QImage.fromData(data)
    if q.isNull():
        raise DecodeError("thumbnail decode failed")
    return data, q


def make_thumbnail_jpeg(path: str | Path, box: int = config.THUMB_BOX) -> bytes:
    """Create a small JPEG thumbnail, returning the encoded bytes only."""
    return make_thumbnail(path, box)[0]
