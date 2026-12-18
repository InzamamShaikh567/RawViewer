"""Shared vector painting helpers (stars, flag chips, rounded thumbnails)."""

from __future__ import annotations

import math

from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import QColor, QFont, QFontMetricsF, QPainter, QPainterPath, QPen

from .. import theme


def star_path(cx: float, cy: float, r_outer: float, r_inner: float | None = None) -> QPainterPath:
    if r_inner is None:
        r_inner = r_outer * 0.45
    path = QPainterPath()
    for i in range(10):
        ang = -math.pi / 2 + i * math.pi / 5
        r = r_outer if i % 2 == 0 else r_inner
        pt = QPointF(cx + r * math.cos(ang), cy + r * math.sin(ang))
        if i == 0:
            path.moveTo(pt)
        else:
            path.lineTo(pt)
    path.closeSubpath()
    return path


def draw_stars(
    p: QPainter,
    x: float,
    y: float,
    rating: int,
    size: float = 11.0,
    count: int = 5,
    gap: float | None = None,
    filled_color: QColor | None = None,
    empty_color: QColor | None = None,
) -> float:
    """Draw a 5-star rating row anchored at top-left (x, y). Returns row width."""
    if gap is None:
        gap = size * 0.28
    filled = filled_color or theme.C["GOLD"]
    empty = empty_color or QColor(255, 255, 255, 42)
    empty_pen = QPen(empty, 1.1)
    r = size * 0.5
    for i in range(count):
        cx = x + i * (size + gap) + r
        cy = y + r
        path = star_path(cx, cy, r * 0.96, r * 0.44)
        if i < rating:
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(filled)
            p.drawPath(path)
        else:
            p.setPen(empty_pen)
            p.setBrush(Qt.BrushStyle.NoBrush)
            p.drawPath(path)
    p.setPen(Qt.PenStyle.NoPen)
    return count * size + (count - 1) * gap


_FLAG_STYLE = {
    "pick": (QColor(61, 220, 132, 36), theme.C["GREEN"], "PICK"),
    "reject": (QColor(255, 95, 95, 36), theme.C["RED"], "REJECT"),
}


def flag_text(flag: str) -> str:
    return _FLAG_STYLE.get(flag, ("", "", ""))[2]


def flag_chip_width(flag: str, font: QFont, pad_x: float = 7.0) -> float:
    if flag not in _FLAG_STYLE:
        return 0.0
    fm = QFontMetricsF(font)
    return fm.horizontalAdvance(_FLAG_STYLE[flag][2]) + pad_x * 2


def draw_flag_chip(p: QPainter, x: float, y: float, height: float, flag: str, font: QFont) -> float:
    """Draw a small pill for flag ('pick'/'reject') with top-left (x, y). Returns width."""
    if flag not in _FLAG_STYLE:
        return 0.0
    bg, fg, label = _FLAG_STYLE[flag]
    f = QFont(font)
    f.setPointSizeF(max(6.0, font.pointSizeF() * 0.74))
    f.setWeight(QFont.Weight.DemiBold)
    f.setCapitalization(QFont.Capitalization.AllUppercase)
    f.setLetterSpacing(QFont.SpacingType.AbsoluteSpacing, 0.6)
    fm = QFontMetricsF(f)
    w = fm.horizontalAdvance(label) + 14.0
    rect = QRectF(x, y, w, height)
    p.setPen(Qt.PenStyle.NoPen)
    p.setBrush(bg)
    p.drawRoundedRect(rect, height / 2, height / 2)
    p.setPen(QPen(fg, 1.0))
    p.setFont(f)
    p.drawText(rect, Qt.AlignmentFlag.AlignCenter, label)
    p.setPen(Qt.PenStyle.NoPen)
    return w


def rounded_clip(rect: QRectF, radius: float) -> QPainterPath:
    path = QPainterPath()
    path.addRoundedRect(rect, radius, radius)
    return path
