"""JPEG export of previews (or full LibRaw renders)."""

from __future__ import annotations

import io
import os
import shutil
import threading
import time
from dataclasses import dataclass
from pathlib import Path

import rawpy
from PIL import Image, ImageOps

from . import config, decoder


@dataclass
class ExportOptions:
    quality: int = 92
    max_dim: int = 0            # 0 = original (as rendered / full file) long edge
    source: str = "preview"     # "preview" (fast) or "full" (LibRaw full render)
    overwrite: bool = False
    suffix: str = "_preview"
    out_dir: str = ""           # "" = folder of each source file
    adjustments: object | None = None   # rawviewer.adjustments.Adjustments


@dataclass
class ExportResult:
    src: str
    dst: str
    ok: bool
    error: str = ""
    width: int = 0
    height: int = 0
    nbytes: int = 0
    elapsed_ms: float = 0.0
    copied: bool = False


def _thumb_missing_types() -> tuple[type[BaseException], ...]:
    types = []
    for name in ("LibRawNoThumbnailError", "LibRawUnsupportedThumbnailError"):
        t = getattr(rawpy, name, None)
        if isinstance(t, type):
            types.append(t)
    return tuple(types) or (Exception,)


_THUMB_MISSING = _thumb_missing_types()


def _thumb_format(raw) -> object:
    fmt = getattr(rawpy, "ThumbFormat", None) or getattr(rawpy, "ThumbnailFormat", None)
    return fmt.JPEG if fmt is not None else None


_JPEG_FMT = _thumb_format(None)


def _render_pil(src: str, opts: ExportOptions) -> Image.Image:
    """Return a PIL RGB image for *src* according to export options."""
    if config.is_raw(src):
        with rawpy.imread(src) as raw:
            if opts.source == "preview":
                try:
                    thumb = raw.extract_thumb()
                    if thumb.format == _JPEG_FMT:
                        im = Image.open(io.BytesIO(bytes(thumb.data)))
                        return ImageOps.exif_transpose(im).convert("RGB")
                    im = Image.fromarray(thumb.data)
                    return im.convert("RGB")
                except _THUMB_MISSING:
                    pass
                rgb = raw.postprocess(
                    half_size=True,
                    use_camera_wb=True,
                    output_bps=8,
                    output_color=rawpy.ColorSpace.sRGB,
                )
                return Image.fromarray(rgb).convert("RGB")
            rgb = raw.postprocess(
                use_camera_wb=True,
                output_bps=8,
                output_color=rawpy.ColorSpace.sRGB,
            )
            return Image.fromarray(rgb).convert("RGB")

    with Image.open(src) as im:
        # DCT-scaled decode when the user asked for a smaller output.
        if opts.max_dim and im.format == "JPEG":
            im.draft("RGB", (opts.max_dim, opts.max_dim))
        work = ImageOps.exif_transpose(im)
        return work.convert("RGB")


def dest_path_for(src: str, opts: ExportOptions) -> str:
    """Compute the output path (without collision handling)."""
    p = Path(src)
    folder = Path(opts.out_dir) if opts.out_dir else p.parent
    suffix = opts.suffix
    stem = p.stem
    dst = folder / f"{stem}{suffix}.jpg"
    if os.path.normcase(str(dst)) == os.path.normcase(str(p)):
        dst = folder / f"{stem}_export.jpg"
    return str(dst)


def _unique_dest(dst: str, overwrite: bool) -> str:
    if overwrite or not os.path.exists(dst):
        return dst
    base, ext = os.path.splitext(dst)
    n = 2
    while os.path.exists(f"{base} ({n}){ext}"):
        n += 1
    return f"{base} ({n}){ext}"


def export_one(src: str, opts: ExportOptions, cancel: threading.Event | None = None) -> ExportResult:
    """Export a single image to JPEG. Never raises; errors land in the result."""
    t0 = time.perf_counter()
    src = str(src)
    dst = ""
    try:
        if cancel is not None and cancel.is_set():
            return ExportResult(src=src, dst="", ok=False, error="cancelled")
        os.makedirs(opts.out_dir, exist_ok=True) if opts.out_dir else None
        dst = _unique_dest(dest_path_for(src, opts), opts.overwrite)
        q = max(1, min(100, int(opts.quality)))
        ext = os.path.splitext(src)[1].lower()

        # Truly lossless copy: original JPEG, full quality, no resize requested.
        has_adjust = opts.adjustments is not None and getattr(opts.adjustments, "active", lambda: False)()
        if (ext in (".jpg", ".jpeg") and opts.max_dim == 0 and q >= 100 and not has_adjust
                and os.path.normcase(dst) != os.path.normcase(src)):
            shutil.copyfile(src, dst)
            with Image.open(dst) as im:
                w, h = im.size
            return ExportResult(
                src=src, dst=dst, ok=True, width=w, height=h,
                nbytes=os.path.getsize(dst),
                elapsed_ms=(time.perf_counter() - t0) * 1000.0, copied=True,
            )

        im = _render_pil(src, opts)
        if opts.max_dim and max(im.size) > opts.max_dim:
            im.thumbnail((opts.max_dim, opts.max_dim), Image.Resampling.LANCZOS)
        if has_adjust:
            from . import adjustments as adj_mod
            im = adj_mod.apply_to_pil(im, opts.adjustments)
        w, h = im.size
        tmp = dst + ".part"
        im.save(tmp, "JPEG", quality=q, optimize=True)
        os.replace(tmp, dst)
        return ExportResult(
            src=src, dst=dst, ok=True, width=w, height=h,
            nbytes=os.path.getsize(dst),
            elapsed_ms=(time.perf_counter() - t0) * 1000.0,
        )
    except Exception as exc:
        try:
            if dst and os.path.exists(dst + ".part"):
                os.remove(dst + ".part")
        except OSError:
            pass
        return ExportResult(src=src, dst=dst, ok=False, error=f"{type(exc).__name__}: {exc}",
                            elapsed_ms=(time.perf_counter() - t0) * 1000.0)
