"""Loupe / single-image view with zoom, pan and an information HUD."""

from __future__ import annotations

from collections import OrderedDict

from PySide6.QtCore import QPointF, QRectF, QSize, Qt, Signal
from PySide6.QtGui import (
    QColor, QFont, QFontMetricsF, QImage, QLinearGradient, QPainter, QPainterPath, QPen,
)
from PySide6.QtWidgets import QWidget

import numpy as np

from .. import adjustments as adj_mod
from .. import theme
from ..decoder import PreviewResult, rgb_array_from_qimage
from . import painters

_MIN_SCALE = 0.02
_MAX_SCALE = 16.0
# Bounded LRU of adjusted previews/full renders (source identity + sliders).
_ADJ_CACHE_MAX_ENTRIES = 8
_ADJ_CACHE_MAX_PIXELS = 40_000_000  # ~120 MB of RGB data


def _font(size_pt: float, weight: QFont.Weight = QFont.Weight.Normal) -> QFont:
    f = QFont("Segoe UI")
    f.setPointSizeF(size_pt)
    f.setWeight(weight)
    return f


class ImageView(QWidget):
    """Displays one image with fit / free zoom / pan and an overlay HUD."""

    zoomChanged = Signal()
    toggleZoomRequested = Signal()

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setObjectName("imageView")
        self.setMouseTracking(True)
        self.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.setMinimumSize(320, 240)

        self._image: QImage | None = None
        self._original: QImage | None = None
        self._placeholder: QImage | None = None
        self._error = ""
        self._loading = False

        # analysis / adjustments state
        self._adjust = None                 # Adjustments instance or None
        self._hist: tuple | None = None
        self._hist_mode = ""
        self._clip_hi = 0.0
        self._clip_lo = 0.0
        self._show_hist = True
        self._show_clipping = False
        self._clip_overlay: QImage | None = None
        self._clip_overlay_dirty = True
        self._adj_cache: OrderedDict[tuple, QImage] = OrderedDict()

        self._fit = True
        self._scale = 1.0
        self._pan = QPointF(0.0, 0.0)

        self._drag_active = False
        self._drag_start = QPointF()
        self._drag_pan = QPointF()

        self._hud_visible = True
        self._name = ""
        self._meta_line = ""
        self._shot_line = ""
        self._index_text = ""
        self._rating = 0
        self._flag = ""
        self._status_chip = ""
        self._native_text = ""

    # ------------------------------------------------------------------ data

    def clear(self) -> None:
        self._image = None
        self._original = None
        self._placeholder = None
        self._error = ""
        self._loading = False
        self._name = ""
        self._meta_line = ""
        self._shot_line = ""
        self._index_text = ""
        self._rating = 0
        self._flag = ""
        self._status_chip = ""
        self._native_text = ""
        self._hist = None
        self._hist_mode = ""
        self._clip_hi = 0.0
        self._clip_lo = 0.0
        self._clip_overlay = None
        self._clip_overlay_dirty = True
        self._reset_zoom()
        self.update()

    def set_loading(self, name: str, placeholder=None, meta_line: str = "", index_text: str = "") -> None:
        self._image = None
        self._original = None
        self._error = ""
        self._loading = True
        self._placeholder = placeholder if (placeholder is not None and not placeholder.isNull()) else None
        self._name = name
        self._meta_line = meta_line
        self._shot_line = ""
        self._index_text = index_text
        self._status_chip = "Rendering preview…"
        self._reset_zoom()
        self._update_cursor()
        self.update()

    def set_failed(self, name: str, message: str, index_text: str = "") -> None:
        self._image = None
        self._original = None
        self._placeholder = None
        self._loading = False
        self._error = message
        self._name = name
        self._index_text = index_text
        self._status_chip = ""
        self.update()

    def set_preview(self, result: PreviewResult, keep_zoom: bool = False) -> None:
        # Compute the framing before swapping the image: the state is stored
        # as fractions relative to fit, so it can be re-applied to a new image
        # of different dimensions (preview vs full render) without jumping.
        preserved = self.view_state() if keep_zoom else None
        self._placeholder = None
        self._error = ""
        self._loading = False
        self._original = result.image
        self._hist = result.hist
        self._hist_mode = result.hist_mode
        self._clip_hi = result.clip_hi
        self._clip_lo = result.clip_lo
        self._reapply_adjustments()
        if preserved is not None:
            self._set_view_state(preserved)
        else:
            self._reset_zoom()
        self._status_chip = f"{result.source_label} · {result.elapsed_ms:.0f} ms"
        self._native_text = f"{result.native_width} × {result.native_height}"
        self._update_cursor()
        self.update()
        self.zoomChanged.emit()

    def set_full_render(self, image, elapsed_ms: float) -> None:
        if image is None or image.isNull():
            return
        # Preserve the current framing across the preview -> full render swap.
        preserved = self.view_state()
        self._original = image
        self._placeholder = None
        self._error = ""
        self._loading = False
        self._status_chip = f"full LibRaw render · {elapsed_ms:.0f} ms"
        self._reapply_adjustments()
        self._set_view_state(preserved)
        self._update_cursor()
        self.update()
        self.zoomChanged.emit()

    def has_image(self) -> bool:
        return self._image is not None and not self._image.isNull()

    def image(self):
        return self._image

    # --------------------------------------------- adjustments / analysis

    def set_adjustments(self, adj, reapply: bool = True) -> None:
        self._adjust = adj
        if reapply:
            self._reapply_adjustments()
            self.update()

    def adjustments(self):
        return self._adjust

    def _reapply_adjustments(self) -> None:
        if self._original is None or self._original.isNull():
            self._image = None
            return
        if self._adjust is not None and self._adjust.active():
            self._image = self._adjusted_original(self._original, self._adjust)
        else:
            self._image = self._original
        self._clip_overlay_dirty = True

    def _adjusted_original(self, original: QImage, adj):
        """Return *original* with *adj* applied, reusing an LRU result.

        Slider values are remembered per photo, so revisiting a photo used to
        re-run the numpy adjustment on its full preview every time. Cache the
        adjusted QImage by source image identity + slider values (bounded by
        entry count and total pixels).
        """
        key = (
            original.cacheKey(),
            round(float(adj.ev), 6),
            round(float(adj.temp), 6),
            round(float(adj.tint), 6),
            round(float(adj.shadows), 6),
            round(float(adj.highlights), 6),
        )
        cached = self._adj_cache.get(key)
        if cached is not None:
            self._adj_cache.move_to_end(key)
            return cached
        adjusted = adj_mod.apply_to_qimage(original, adj)
        pixels = original.width() * original.height()
        if pixels <= _ADJ_CACHE_MAX_PIXELS:
            self._adj_cache[key] = adjusted
            self._adj_cache.move_to_end(key)
            while (
                len(self._adj_cache) > _ADJ_CACHE_MAX_ENTRIES
                or sum(q.width() * q.height() for q in self._adj_cache.values())
                > _ADJ_CACHE_MAX_PIXELS
            ):
                self._adj_cache.popitem(last=False)
        return adjusted

    def toggle_histogram(self) -> bool:
        self._show_hist = not self._show_hist
        self.update()
        return self._show_hist

    def toggle_clipping(self) -> bool:
        self._show_clipping = not self._show_clipping
        self._clip_overlay_dirty = True
        self.update()
        return self._show_clipping

    def has_histogram(self) -> bool:
        return self._hist is not None

    def _rebuild_clip_overlay(self) -> None:
        self._clip_overlay_dirty = False
        self._clip_hi_px = self._clip_lo_px = 0.0
        if self._image is None or self._image.isNull():
            self._clip_overlay = None
            return
        arr = rgb_array_from_qimage(self._image)
        mx = arr.max(axis=2)
        hi = mx >= 250
        lo = mx <= 5
        h, w = mx.shape
        overlay = np.zeros((h, w, 4), dtype=np.uint8)
        overlay[hi] = (255, 64, 64, 120)
        overlay[lo] = (70, 120, 255, 120)
        self._clip_overlay = QImage(
            overlay.data, w, h, 4 * w, QImage.Format.Format_RGBA8888
        ).copy()
        self._clip_hi_px = float(hi.mean())
        self._clip_lo_px = float(lo.mean())

    # ------------------------------------------------------------------ hud

    def set_hud_visible(self, visible: bool) -> None:
        self._hud_visible = visible
        self.update()

    def hud_visible(self) -> bool:
        return self._hud_visible

    def set_selection_hud(
        self,
        name: str,
        meta_line: str,
        shot_line: str,
        index_text: str,
        rating: int,
        flag: str,
    ) -> None:
        self._name = name
        self._meta_line = meta_line
        self._shot_line = shot_line
        self._index_text = index_text
        self._rating = rating
        self._flag = flag
        self.update()

    # ------------------------------------------------------------------ zoom

    def _reset_zoom(self) -> None:
        self._fit = True
        self._scale = 1.0
        self._pan = QPointF(0.0, 0.0)

    # View state is size-independent: (fit, rel_scale, cx, cy) where rel_scale
    # is zoom as a multiple of the fit scale and (cx, cy) is the image point
    # (0..1) currently sitting at the centre of the viewport. That lets the
    # same framing survive widget resize, fullscreen and preview <-> full
    # render resolution changes.

    def view_state(self) -> tuple[bool, float, float, float]:
        """Current zoom/pan as size-independent fractions."""
        if self._fit or not self.has_image():
            return (True, 1.0, 0.5, 0.5)
        fit = self._fit_scale()
        rel = (self._scale / fit) if fit > 0 else 1.0
        img = self._image
        iw, ih = img.width(), img.height()
        s = self._scale
        if iw <= 0 or ih <= 0 or s <= 0:
            return (False, rel, 0.5, 0.5)
        # paint places the image centre at (view/2 + pan); invert that to find
        # which image fraction is at the viewport centre.
        cx = 0.5 - self._pan.x() / (iw * s)
        cy = 0.5 - self._pan.y() / (ih * s)
        return (False, rel, max(0.0, min(1.0, cx)), max(0.0, min(1.0, cy)))

    def apply_view_state(self, state: tuple[bool, float, float, float] | None) -> None:
        """Restore zoom/pan from view_state(); None means default fit."""
        self._set_view_state(state)
        self._update_cursor()
        self.update()
        self.zoomChanged.emit()

    def _set_view_state(self, state: tuple[bool, float, float, float] | None) -> None:
        if state is None or state[0] or not self.has_image():
            self._fit = True
            self._scale = 1.0
            self._pan = QPointF(0.0, 0.0)
            return
        _fit, rel, cx, cy = state
        fit = self._fit_scale()
        scale = max(fit, min(_MAX_SCALE, fit * float(rel)))
        self._fit = False
        self._scale = scale
        img = self._image
        iw, ih = img.width(), img.height()
        # Inverse of the paint mapping: centre fraction = 0.5 - pan/(img*scale)
        self._pan = QPointF((0.5 - float(cx)) * iw * scale,
                            (0.5 - float(cy)) * ih * scale)
        self._clamp_pan()

    def _fit_scale(self) -> float:
        if self._image is None or self._image.isNull():
            return 1.0
        iw, ih = self._image.width(), self._image.height()
        if iw <= 0 or ih <= 0:
            return 1.0
        return min(self.width() / iw, self.height() / ih, 1.0)

    def effective_scale(self) -> float:
        if self._fit:
            return self._fit_scale()
        return self._scale

    def is_fit(self) -> bool:
        return self._fit

    def zoom_percent(self) -> int:
        return int(round(self.effective_scale() * 100.0))

    def zoom_to_fit(self) -> None:
        self._fit = True
        self._pan = QPointF(0.0, 0.0)
        self._update_cursor()
        self.update()
        self.zoomChanged.emit()

    def zoom_to_actual(self) -> None:
        if not self.has_image():
            return
        self._fit = False
        self._scale = 1.0
        self._pan = QPointF(0.0, 0.0)
        self._clamp_pan()
        self._update_cursor()
        self.update()
        self.zoomChanged.emit()

    def zoom_at(self, anchor: QPointF | None, factor: float) -> None:
        if not self.has_image():
            return
        iw, ih = self._image.width(), self._image.height()
        w, h = self.width(), self.height()
        if anchor is None:
            anchor = QPointF(w / 2.0, h / 2.0)
        fit = self._fit_scale()
        old = self.effective_scale()
        new = max(fit, min(_MAX_SCALE, old * factor))
        if new <= fit * 1.001:
            self.zoom_to_fit()
            return
        # image point currently under the anchor
        top_left = QPointF(w / 2.0 + self._pan.x() - iw * old / 2.0,
                           h / 2.0 + self._pan.y() - ih * old / 2.0)
        img_pt = QPointF((anchor.x() - top_left.x()) / old, (anchor.y() - top_left.y()) / old)
        # new pan so that img_pt stays under the anchor
        pan = QPointF(
            anchor.x() - w / 2.0 + iw * new / 2.0 - img_pt.x() * new,
            anchor.y() - h / 2.0 + ih * new / 2.0 - img_pt.y() * new,
        )
        self._fit = False
        self._scale = new
        self._pan = pan
        self._clamp_pan()
        self._update_cursor()
        self.update()
        self.zoomChanged.emit()

    def _clamp_pan(self) -> None:
        if not self.has_image() or self._fit:
            self._pan = QPointF(0.0, 0.0)
            return
        s = self._scale
        iw, ih = self._image.width() * s, self._image.height() * s
        w, h = self.width(), self.height()
        max_x = max(0.0, (iw - w) / 2.0)
        max_y = max(0.0, (ih - h) / 2.0)
        x = max(-max_x, min(max_x, self._pan.x())) if max_x > 0 else 0.0
        y = max(-max_y, min(max_y, self._pan.y())) if max_y > 0 else 0.0
        self._pan = QPointF(x, y)

    # ------------------------------------------------------------------ events

    def resizeEvent(self, event) -> None:  # noqa: N802
        super().resizeEvent(event)
        self._clamp_pan()
        if self.has_image():
            self.zoomChanged.emit()

    def _can_pan(self) -> bool:
        return self.has_image() and not self._fit

    def _update_cursor(self) -> None:
        if self._drag_active:
            self.setCursor(Qt.CursorShape.ClosedHandCursor)
        elif self._can_pan():
            self.setCursor(Qt.CursorShape.OpenHandCursor)
        else:
            self.setCursor(Qt.CursorShape.ArrowCursor)

    def mousePressEvent(self, event) -> None:  # noqa: N802
        if event.button() == Qt.MouseButton.LeftButton and self._can_pan():
            self._drag_active = True
            self._drag_start = event.position()
            self._drag_pan = QPointF(self._pan)
            self._update_cursor()
            event.accept()
            return
        super().mousePressEvent(event)

    def mouseMoveEvent(self, event) -> None:  # noqa: N802
        if self._drag_active:
            delta = event.position() - self._drag_start
            self._pan = QPointF(self._drag_pan.x() + delta.x(), self._drag_pan.y() + delta.y())
            self._clamp_pan()
            self.update()
            self.zoomChanged.emit()
            event.accept()
            return
        super().mouseMoveEvent(event)

    def mouseReleaseEvent(self, event) -> None:  # noqa: N802
        if event.button() == Qt.MouseButton.LeftButton and self._drag_active:
            self._drag_active = False
            self._update_cursor()
            event.accept()
            return
        super().mouseReleaseEvent(event)

    def mouseDoubleClickEvent(self, event) -> None:  # noqa: N802
        if event.button() == Qt.MouseButton.LeftButton and self.has_image():
            self.toggleZoomRequested.emit()
            event.accept()
            return
        super().mouseDoubleClickEvent(event)

    def wheelEvent(self, event) -> None:  # noqa: N802
        if not self.has_image():
            event.ignore()
            return
        dy = event.angleDelta().y()
        if dy == 0:
            dy = event.pixelDelta().y()
        if dy == 0:
            return
        steps = dy / 120.0
        factor = 1.25 ** steps
        self.zoom_at(event.position(), factor)
        event.accept()

    # ------------------------------------------------------------------ paint

    def paintEvent(self, event) -> None:  # noqa: N802
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        p.fillRect(self.rect(), theme.C["BG_DEEP"])
        w, h = self.width(), self.height()

        if self.has_image():
            img = self._image
            s = self.effective_scale()
            tw, th = img.width() * s, img.height() * s
            left = (w - tw) / 2.0 + self._pan.x()
            top = (h - th) / 2.0 + self._pan.y()
            target = QRectF(left, top, tw, th)
            p.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform, True)
            p.drawImage(target, img)
            if self._show_clipping:
                if self._clip_overlay_dirty or self._clip_overlay is None:
                    self._rebuild_clip_overlay()
                if self._clip_overlay is not None:
                    p.drawImage(target, self._clip_overlay)
            self._paint_hud(p, w, h)
        elif self._loading:
            if self._placeholder is not None and not self._placeholder.isNull():
                img = self._placeholder
                s = min(w / img.width(), h / img.height(), 1.0)
                tw, th = img.width() * s, img.height() * s
                p.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform, True)
                p.setOpacity(0.55)
                p.drawImage(QRectF((w - tw) / 2.0, (h - th) / 2.0, tw, th), img)
                p.setOpacity(1.0)
            self._paint_hud(p, w, h)
            self._paint_center_chip(p, "Rendering preview…")
        elif self._error:
            self._paint_message(p, "Could not open photo", self._error, is_error=True)
        else:
            self._paint_empty(p)
        p.end()

    def _paint_center_chip(self, p: QPainter, text: str) -> None:
        f = _font(9.5, QFont.Weight.Medium)
        fm = QFontMetricsF(f)
        tw = fm.horizontalAdvance(text) + 28
        rect = QRectF((self.width() - tw) / 2.0, self.height() - 96, tw, 30)
        p.setPen(QPen(QColor(255, 255, 255, 26), 1))
        p.setBrush(QColor(18, 20, 25, 215))
        p.drawRoundedRect(rect, 15, 15)
        p.setFont(f)
        p.setPen(theme.C["TEXT"])
        p.drawText(rect, Qt.AlignmentFlag.AlignCenter, text)

    def _paint_empty(self, p: QPainter) -> None:
        w, h = self.width(), self.height()
        cx, cy = w / 2.0, h / 2.0 - 30
        # faint aperture mark
        p.setPen(Qt.PenStyle.NoPen)
        for i in range(6):
            import math
            ang = math.radians(i * 60 - 90)
            p.setBrush(QColor(255, 154, 60, 26 if i % 2 == 0 else 18))
            p.drawEllipse(QPointF(cx + 46 * math.cos(ang), cy + 46 * math.sin(ang)), 27, 27)
        p.setBrush(theme.C["BG_DEEP"])
        p.drawEllipse(QPointF(cx, cy), 24, 24)
        p.setBrush(QColor(255, 154, 60, 70))
        p.drawEllipse(QPointF(cx, cy), 8, 8)

        p.setPen(theme.C["TEXT"])
        p.setFont(_font(15, QFont.Weight.DemiBold))
        p.drawText(QRectF(0, cy + 76, w, 30), Qt.AlignmentFlag.AlignCenter, "Drop a folder of RAW files here")
        p.setPen(theme.C["TEXT_DIM"])
        p.setFont(_font(10))
        p.drawText(QRectF(0, cy + 110, w, 24), Qt.AlignmentFlag.AlignCenter,
                   "or use Open Folder  ·  everything runs offline")

    def _paint_message(self, p: QPainter, title: str, detail: str, is_error: bool = False) -> None:
        w, h = self.width(), self.height()
        cx, cy = w / 2.0, h / 2.0
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QColor(255, 95, 95, 30) if is_error else QColor(255, 255, 255, 20))
        p.drawEllipse(QPointF(cx, cy - 54), 26, 26)
        p.setPen(theme.C["RED"] if is_error else theme.C["TEXT_DIM"])
        p.setFont(_font(18, QFont.Weight.Bold))
        p.drawText(QRectF(cx - 26, cy - 74, 52, 40), Qt.AlignmentFlag.AlignCenter, "!" if is_error else "i")
        p.setPen(theme.C["TEXT"])
        p.setFont(_font(13, QFont.Weight.DemiBold))
        p.drawText(QRectF(40, cy - 10, w - 80, 28), Qt.AlignmentFlag.AlignCenter, title)
        p.setPen(theme.C["TEXT_DIM"])
        p.setFont(_font(9.5))
        p.drawText(QRectF(60, cy + 22, w - 120, 60),
                   Qt.AlignmentFlag.AlignHCenter | Qt.AlignmentFlag.AlignTop | Qt.TextFlag.TextWordWrap,
                   detail)
        if self._name:
            p.setPen(theme.C["TEXT_FAINT"])
            p.setFont(_font(9))
            p.drawText(QRectF(40, cy + 88, w - 80, 22), Qt.AlignmentFlag.AlignCenter, self._name)

    # ---- HUD ---------------------------------------------------------------

    def _chip(
        self, p: QPainter, x: float, y: float, text: str, font: QFont,
        fg: QColor, bg: QColor = QColor(18, 20, 25, 190),
        border: QColor | None = QColor(255, 255, 255, 24), height: float = 26.0,
        pad_x: float = 11.0,
    ) -> float:
        fm = QFontMetricsF(font)
        w = fm.horizontalAdvance(text) + pad_x * 2
        rect = QRectF(x, y, w, height)
        p.setPen(QPen(border, 1.0) if border is not None else Qt.PenStyle.NoPen)
        p.setBrush(bg)
        p.drawRoundedRect(rect, height / 2.0, height / 2.0)
        p.setFont(font)
        p.setPen(fg)
        p.drawText(rect, Qt.AlignmentFlag.AlignCenter, text)
        return w

    @staticmethod
    def _chip_width(text: str, font: QFont, pad_x: float = 11.0) -> float:
        return QFontMetricsF(font).horizontalAdvance(text) + pad_x * 2

    def _paint_hud(self, p: QPainter, w: int, h: int) -> None:
        if not self._hud_visible:
            return
        # scrims
        top = QLinearGradient(0, 0, 0, 118)
        top.setColorAt(0.0, QColor(0, 0, 0, 185))
        top.setColorAt(1.0, QColor(0, 0, 0, 0))
        p.fillRect(QRectF(0, 0, w, 118), top)
        bottom = QLinearGradient(0, h - 104, 0, h)
        bottom.setColorAt(0.0, QColor(0, 0, 0, 0))
        bottom.setColorAt(1.0, QColor(0, 0, 0, 195))
        p.fillRect(QRectF(0, h - 104, w, 104), bottom)

        # top-left: name + meta + shot info
        left = 24.0
        right_reserve = 150.0
        name_font = _font(14.5, QFont.Weight.DemiBold)
        p.setFont(name_font)
        p.setPen(QColor("#ffffff"))
        fm = QFontMetricsF(name_font)
        max_w = max(100.0, w - left - right_reserve - 20.0)
        name = fm.elidedText(self._name, Qt.TextElideMode.ElideMiddle, max_w)
        p.drawText(QRectF(left, 16, max_w, 26), Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter, name)

        y = 45.0
        if self._meta_line:
            mf = _font(9.3)
            p.setFont(mf)
            p.setPen(QColor(232, 234, 239, 215))
            p.drawText(QRectF(left, y, max_w, 18), Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter,
                       QFontMetricsF(mf).elidedText(self._meta_line, Qt.TextElideMode.ElideRight, max_w))
            y += 17.0
        if self._shot_line:
            sf = _font(9.0)
            p.setFont(sf)
            p.setPen(QColor(190, 196, 206, 200))
            p.drawText(QRectF(left, y, max_w, 18), Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter,
                       QFontMetricsF(sf).elidedText(self._shot_line, Qt.TextElideMode.ElideRight, max_w))

        # top-right: index chip
        if self._index_text:
            f = _font(9.3, QFont.Weight.DemiBold)
            cw = self._chip_width(self._index_text, f, 13.0)
            self._chip(p, w - 22.0 - cw, 18.0, self._index_text, f, QColor("#ffffff"),
                       QColor(18, 20, 25, 200), QColor(255, 255, 255, 30), 28.0, 13.0)

        # bottom-left: stars + flag
        star_size = 19.0
        if self._rating or self._flag:
            painters.draw_stars(p, 24.0, h - 44.0, self._rating, size=star_size)
            if self._flag:
                chip_x = 24.0 + 5 * star_size + 4 * star_size * 0.28 + 14.0
                painters.draw_flag_chip(p, chip_x, h - 44.0 + 1.0, star_size - 2.0, self._flag, _font(9.0))

        # bottom-right: zoom + source chips
        zoom_font = _font(9.3, QFont.Weight.DemiBold)
        zoom_text = f"Fit · {self.zoom_percent()}%" if self._fit else f"{self.zoom_percent()}%"
        zw = self._chip_width(zoom_text, zoom_font, 12.0)
        x = w - 22.0 - zw
        self._chip(p, x, h - 44.0, zoom_text, zoom_font, QColor("#ffffff"),
                   QColor(18, 20, 25, 200), QColor(255, 255, 255, 30), 28.0, 12.0)
        last_x = x
        if self._status_chip:
            sf = _font(8.6)
            sw = self._chip_width(self._status_chip, sf, 10.0)
            sx = last_x - 8.0 - sw
            if sx > 200:
                self._chip(p, sx, h - 44.0, self._status_chip, sf, QColor(210, 215, 224, 230),
                           QColor(18, 20, 25, 165), None, 28.0, 10.0)
                last_x = sx
        if self._adjust is not None and self._adjust.active():
            af = _font(8.6, QFont.Weight.DemiBold)
            atext = "ADJ " + self._adjust.summary()
            aw = self._chip_width(atext, af, 10.0)
            ax = last_x - 8.0 - aw
            if ax > 200:
                self._chip(p, ax, h - 44.0, atext, af, theme.C["ACCENT"],
                           QColor(18, 20, 25, 190), QColor(255, 154, 60, 80), 28.0, 10.0)

        self._paint_histogram(p, w, h)

    def _paint_histogram(self, p: QPainter, w: int, h: int) -> None:
        if not self._show_hist or self._hist is None:
            return
        panel_w, panel_h = 224.0, 120.0
        right = w - 22.0
        bottom = h - 44.0 - 14.0
        rect = QRectF(right - panel_w, bottom - panel_h, panel_w, panel_h)
        p.setPen(QPen(QColor(255, 255, 255, 26), 1.0))
        p.setBrush(QColor(14, 16, 20, 210))
        p.drawRoundedRect(rect, 10, 10)
        inner = rect.adjusted(10, 20, -10, -22)

        p.setPen(QPen(QColor(255, 255, 255, 20), 1.0))
        for frac in (0.25, 0.5, 0.75):
            y = inner.bottom() - inner.height() * frac
            p.drawLine(QPointF(inner.left(), y), QPointF(inner.right(), y))

        styles = (
            (QColor(255, 90, 90, 100), QColor(255, 120, 120, 225)),
            (QColor(90, 230, 120, 100), QColor(110, 240, 140, 225)),
            (QColor(100, 160, 255, 100), QColor(120, 175, 255, 225)),
        )
        for hist, (fill, stroke) in zip(self._hist, styles):
            n = len(hist)
            if n == 0:
                continue
            path = QPainterPath()
            path.moveTo(inner.left(), inner.bottom())
            for i, v in enumerate(hist):
                x = inner.left() + inner.width() * i / max(1, n - 1)
                # sqrt scaling (like FastRawViewer) keeps small populations visible
                y = inner.bottom() - inner.height() * float(np.sqrt(max(0.0, float(v))))
                path.lineTo(x, y)
            path.lineTo(inner.right(), inner.bottom())
            path.closeSubpath()
            p.setPen(QPen(stroke, 1.1))
            p.setBrush(fill)
            p.drawPath(path)

        p.setFont(_font(7.8, QFont.Weight.DemiBold))
        p.setPen(theme.C["TEXT_DIM"])
        p.drawText(rect.adjusted(12, 4, -12, 0),
                   Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignTop,
                   f"{self._hist_mode} histogram")

        stats = f"clip hi {self._clip_hi * 100:.2f}%  lo {self._clip_lo * 100:.2f}%"
        if self._show_clipping and hasattr(self, "_clip_hi_px"):
            stats = (f"hi {self._clip_hi_px * 100:.2f}%  lo {self._clip_lo_px * 100:.2f}%"
                     f"   raw: {self._clip_hi * 100:.2f}/{self._clip_lo * 100:.2f}")
        p.setFont(_font(7.4))
        p.setPen(theme.C["TEXT_FAINT"])
        p.drawText(rect.adjusted(12, 0, -12, -4),
                   Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignBottom, stats)
