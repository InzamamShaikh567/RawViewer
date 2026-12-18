"""Non-destructive view adjustments: exposure, white balance, shadow boost.

Applied to the displayed preview and (optionally) to JPEG export.
Pure numpy on uint8 RGB images; no widgets, thread-safe.
"""

from __future__ import annotations

from dataclasses import dataclass

import numpy as np
from PIL import Image
from PySide6.QtGui import QImage

from . import decoder


@dataclass
class Adjustments:
    ev: float = 0.0          # exposure in EV, -2 .. +2
    temp: float = 0.0       # -100 (cooler/blue) .. +100 (warmer/red)
    tint: float = 0.0       # -100 (green) .. +100 (magenta)
    shadows: float = 0.0    # 0 .. 100
    highlights: float = 0.0  # -100 (expand) .. +100 (compress/recover)

    def active(self) -> bool:
        return (abs(self.ev) > 1e-6 or abs(self.temp) > 1e-6 or abs(self.tint) > 1e-6
                or self.shadows > 1e-6 or abs(self.highlights) > 1e-6)

    def gains(self) -> tuple[float, float, float]:
        t = max(-1.0, min(1.0, self.temp / 100.0))
        n = max(-1.0, min(1.0, self.tint / 100.0))
        r = 1.0 + 0.4 * t + 0.15 * n
        b = 1.0 - 0.4 * t + 0.15 * n
        g = 1.0 - 0.3 * n
        return r, g, b

    def summary(self) -> str:
        parts = []
        if abs(self.ev) > 1e-6:
            parts.append(f"{self.ev:+.1f}EV")
        if abs(self.temp) > 0.5 or abs(self.tint) > 0.5:
            parts.append(f"WB{self.temp:+.0f}/{self.tint:+.0f}")
        if self.shadows > 0.5:
            parts.append(f"Sh{self.shadows:.0f}")
        if abs(self.highlights) > 0.5:
            parts.append(f"HL{self.highlights:+.0f}")
        return " ".join(parts)


def apply_to_rgb(arr: np.ndarray, adj: Adjustments) -> np.ndarray:
    """Apply adjustments to an HxWx3 uint8 array. Returns a new uint8 array."""
    if not adj.active() or arr is None or arr.size == 0:
        return arr
    x = arr.astype(np.float32) / 255.0
    if abs(adj.ev) > 1e-6:
        x *= np.float32(2.0 ** adj.ev)
    r, g, b = adj.gains()
    if abs(r - 1.0) + abs(g - 1.0) + abs(b - 1.0) > 1e-6:
        x[..., 0] *= np.float32(r)
        x[..., 1] *= np.float32(g)
        x[..., 2] *= np.float32(b)
    if adj.shadows > 0.5:
        k = min(1.0, adj.shadows / 100.0) * 0.85
        lum = x[..., 0] * 0.299 + x[..., 1] * 0.587 + x[..., 2] * 0.114
        lift = (1.0 - lum) ** 2
        x = x * (1.0 + k * lift[..., None])
    if abs(adj.highlights) > 0.5:
        # Soft-knee highlight control: positive expands (brightens) bright
        # tones towards white, negative compresses (recovers) them.
        k = max(-1.0, min(1.0, adj.highlights / 100.0))
        knee = 0.55
        over = np.maximum(x - knee, 0.0)
        t = over / (1.0 - knee)
        factor = 1.0 + 1.2 * k * t if k > 0 else 1.0 - 0.65 * (-k) * t
        x = np.where(over > 0.0, knee + over * factor, x)
    np.clip(x, 0.0, 1.0, out=x)
    out = (x * 255.0 + 0.5).astype(np.uint8)
    return np.ascontiguousarray(out)


def apply_to_qimage(img: QImage, adj: Adjustments) -> QImage:
    if img is None or img.isNull() or not adj.active():
        return img
    arr = decoder.rgb_array_from_qimage(img)
    return decoder.qimage_from_rgb(apply_to_rgb(arr, adj))


def apply_to_pil(im: Image.Image, adj: Adjustments) -> Image.Image:
    if im is None or not adj.active():
        return im
    arr = np.asarray(im.convert("RGB"))
    return Image.fromarray(apply_to_rgb(arr, adj), "RGB")
