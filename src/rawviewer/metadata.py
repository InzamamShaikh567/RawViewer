"""Best-effort camera metadata readers (purely local; no network)."""

from __future__ import annotations

import os
from dataclasses import dataclass, field
from fractions import Fraction

from PIL import Image

from . import config


@dataclass
class PhotoMeta:
    make: str = ""
    model: str = ""
    lens: str = ""
    iso: str = ""
    exposure: str = ""
    aperture: str = ""
    focal: str = ""
    taken: str = ""
    raw_width: int = 0
    raw_height: int = 0
    extra: dict = field(default_factory=dict)

    def camera_line(self) -> str:
        parts = []
        cam = " ".join(x for x in (self.make, self.model) if x)
        # Avoid "NIKON CORPORATION NIKON D750" style duplication
        if cam.lower().startswith("nikon") and self.model.upper().startswith("NIKON"):
            cam = self.model
        if cam:
            parts.append(cam)
        return " · ".join(parts)

    def shot_line(self) -> str:
        parts = []
        if self.focal:
            parts.append(self.focal)
        if self.aperture:
            parts.append(self.aperture)
        if self.exposure:
            parts.append(self.exposure)
        if self.iso:
            parts.append(self.iso)
        if self.lens:
            parts.append(self.lens)
        return " · ".join(parts)


def _clean(value: object) -> str:
    if value is None:
        return ""
    s = str(value).strip()
    if s.startswith("[") and s.endswith("]") and len(s) > 2:
        # exifread prints undefined values as "[0x12, 0x34]"
        s = s[1:-1].strip()
    return s


def _ratio_from_exifread(tag: object) -> float | None:
    try:
        v = tag.values[0]  # type: ignore[attr-defined]
        if hasattr(v, "num") and hasattr(v, "den"):
            if v.den == 0:
                return None
            return float(v.num) / float(v.den)
        return float(v)
    except Exception:
        return None


def _read_with_exifread(path: str) -> PhotoMeta:
    import exifread

    meta = PhotoMeta()
    with open(path, "rb") as f:
        tags = exifread.process_file(f, details=False, strict=False)

    meta.make = _clean(tags.get("Image Make"))
    meta.model = _clean(tags.get("Image Model"))
    meta.lens = _clean(tags.get("EXIF LensModel")) or _clean(tags.get("MakerNote LensType"))
    iso = _clean(tags.get("EXIF ISOSpeedRatings") or tags.get("EXIF PhotographicSensitivity") or tags.get("MakerNote ISOSetting"))
    if iso:
        meta.iso = f"ISO {iso}"
    exp = tags.get("EXIF ExposureTime")
    if exp is not None:
        ev = _ratio_from_exifread(exp)
        if ev:
            if ev >= 1:
                meta.exposure = f"{ev:g} s"
            else:
                meta.exposure = f"1/{round(1 / ev)} s"
        else:
            meta.exposure = f"{_clean(exp)} s"
    fnum = _ratio_from_exifread(tags.get("EXIF FNumber"))
    if fnum:
        meta.aperture = f"f/{fnum:g}"
    flen = _ratio_from_exifread(tags.get("EXIF FocalLength"))
    if flen:
        meta.focal = f"{flen:g} mm"
    taken = _clean(tags.get("EXIF DateTimeOriginal") or tags.get("Image DateTime"))
    if taken and taken != "0000:00:00 00:00:00":
        meta.taken = taken
    try:
        meta.raw_width = int(tags["EXIF ExifImageWidth"]) if "EXIF ExifImageWidth" in tags else 0
        meta.raw_height = int(tags["EXIF ExifImageLength"]) if "EXIF ExifImageLength" in tags else 0
    except Exception:
        pass
    return meta


def _read_with_pillow(path: str) -> PhotoMeta:
    meta = PhotoMeta()
    try:
        with Image.open(path) as im:
            exif = im.getexif()
            meta.make = _clean(exif.get(0x010F))
            meta.model = _clean(exif.get(0x0110))
            # DateTimeOriginal lives in the EXIF IFD
            try:
                sub = exif.get_ifd(0x8769)
            except Exception:
                sub = {}
            iso = sub.get(0x8827)
            if iso:
                meta.iso = f"ISO {iso}"
            exp = sub.get(0x829A)
            if exp is not None:
                try:
                    ev = float(exp)
                except Exception:
                    ev = None
                if ev:
                    meta.exposure = f"{ev:g} s" if ev >= 1 else f"1/{round(1 / ev)} s"
            fn = sub.get(0x829D)
            if fn is not None:
                try:
                    meta.aperture = f"f/{float(fn):g}"
                except Exception:
                    pass
            fl = sub.get(0x920A)
            if fl is not None:
                try:
                    meta.focal = f"{float(fl):g} mm"
                except Exception:
                    pass
            meta.lens = _clean(sub.get(0xA434))
            dt = sub.get(0x9003) or exif.get(0x0132)
            if dt:
                meta.taken = _clean(dt)
    except Exception:
        pass
    return meta


def read_metadata(path: str) -> PhotoMeta:
    """Read camera metadata for a RAW or ordinary image. Never raises."""
    path = str(path)
    try:
        if config.is_raw(path):
            try:
                meta = _read_with_exifread(path)
            except Exception:
                meta = PhotoMeta()
            if not meta.make and not meta.model:
                fallback = _read_with_pillow(path)
                meta.make = meta.make or fallback.make
                meta.model = meta.model or fallback.model
                meta.taken = meta.taken or fallback.taken
            return meta
        return _read_with_pillow(path)
    except Exception:
        return PhotoMeta()


def file_times(path: str) -> tuple[float, int]:
    try:
        st = os.stat(path)
        return st.st_mtime, st.st_size
    except OSError:
        return 0.0, 0


def format_taken(taken: str) -> str:
    """'2026:12:14 17:42:58' -> '2026-12-14 17:42'."""
    if not taken:
        return ""
    s = taken.replace(":", "-", 2)
    return s[:16]
