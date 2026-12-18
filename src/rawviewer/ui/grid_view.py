"""Thumbnail grid view and its item delegate."""

from __future__ import annotations

from PySide6.QtCore import QRectF, QSize, Qt, Signal
from PySide6.QtGui import QColor, QFont, QFontMetricsF, QPainter, QPen
from PySide6.QtWidgets import QListView, QStyle, QStyledItemDelegate

from .. import config, theme
from ..model import PhotoListModel
from . import painters


class PhotoDelegate(QStyledItemDelegate):
    """Paints one photo card: thumbnail, stars, flag chip, filename."""

    def sizeHint(self, option, index) -> QSize:  # noqa: N802
        return QSize(config.TILE_W, config.TILE_H)

    def paint(self, painter: QPainter, option, index) -> None:  # noqa: N802
        item = index.data(PhotoListModel.ItemRole)
        if item is None:
            return
        painter.save()
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        painter.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform, True)

        selected = bool(option.state & QStyle.StateFlag.State_Selected)
        hovered = bool(option.state & QStyle.StateFlag.State_MouseOver)

        card = QRectF(option.rect).adjusted(6, 6, -6, -6)
        radius = 11.0

        if selected:
            bg = QColor("#1d222b")
            border = QPen(theme.C["ACCENT"], 1.6)
        elif hovered:
            bg = QColor("#191d24")
            border = QPen(QColor("#343b47"), 1.0)
        else:
            bg = QColor("#15181d")
            border = QPen(QColor("#20242c"), 1.0)
        painter.setPen(border)
        painter.setBrush(bg)
        painter.drawRoundedRect(card, radius, radius)

        # ---- thumbnail area ------------------------------------------------
        pad = 9.0
        thumb_rect = QRectF(card.left() + pad, card.top() + pad, card.width() - 2 * pad, 150.0)
        clip = painters.rounded_clip(thumb_rect, 7.0)
        painter.save()
        painter.setClipPath(clip)
        painter.fillRect(thumb_rect, QColor("#0b0c0f"))

        if item.thumb is not None and not item.thumb.isNull():
            img = item.thumb
            iw, ih = img.width(), img.height()
            if iw > 0 and ih > 0:
                s = min(thumb_rect.width() / iw, thumb_rect.height() / ih)
                tw, th = iw * s, ih * s
                tx = thumb_rect.left() + (thumb_rect.width() - tw) / 2.0
                ty = thumb_rect.top() + (thumb_rect.height() - th) / 2.0
                painter.drawImage(QRectF(tx, ty, tw, th), img)
        else:
            # placeholder / error state
            ext = item.name.rsplit(".", 1)[-1].upper() if "." in item.name else "IMG"
            f = QFont(option.font)
            f.setPointSizeF(15.0)
            f.setWeight(QFont.Weight.Bold)
            f.setLetterSpacing(QFont.SpacingType.AbsoluteSpacing, 2.0)
            painter.setFont(f)
            if item.state == "failed":
                painter.setPen(QColor(255, 110, 110, 200))
                painter.drawText(thumb_rect, Qt.AlignmentFlag.AlignCenter, "!")
                f.setPointSizeF(7.5)
                f.setLetterSpacing(QFont.SpacingType.AbsoluteSpacing, 0.5)
                f.setWeight(QFont.Weight.Medium)
                painter.setFont(f)
                painter.setPen(QColor(150, 100, 100, 190))
                r2 = QRectF(thumb_rect.left(), thumb_rect.center().y() + 18, thumb_rect.width(), 20)
                painter.drawText(r2, Qt.AlignmentFlag.AlignHCenter | Qt.AlignmentFlag.AlignTop, "cannot decode")
            else:
                painter.setPen(QColor(255, 255, 255, 34))
                painter.drawText(thumb_rect, Qt.AlignmentFlag.AlignCenter, ext)
                f.setPointSizeF(7.0)
                f.setLetterSpacing(QFont.SpacingType.AbsoluteSpacing, 0.5)
                f.setWeight(QFont.Weight.Medium)
                painter.setFont(f)
                painter.setPen(QColor(255, 255, 255, 52))
                r2 = QRectF(thumb_rect.left(), thumb_rect.bottom() - 20, thumb_rect.width(), 14)
                painter.drawText(r2, Qt.AlignmentFlag.AlignCenter, "loading")
        painter.restore()

        # hairline around the thumbnail
        painter.setPen(QPen(QColor(255, 255, 255, 16), 1.0))
        painter.setBrush(Qt.BrushStyle.NoBrush)
        painter.drawPath(clip)

        # ---- lower info area ----------------------------------------------
        info_top = thumb_rect.bottom() + 9.0
        font_small = QFont(option.font)
        font_small.setPointSizeF(8.0)

        # stars (left)
        painters.draw_stars(painter, card.left() + 11.0, info_top, item.rating, size=11.5)

        # flag chip (right)
        chip_h = 17.0
        if item.flag:
            fw = painters.flag_chip_width(item.flag, font_small)
            painters.draw_flag_chip(painter, card.right() - 10.0 - fw, info_top - 1.5, chip_h, item.flag, font_small)

        # filename
        name_font = QFont(option.font)
        name_font.setPointSizeF(9.0)
        name_font.setWeight(QFont.Weight.Medium)
        painter.setFont(name_font)
        painter.setPen(theme.C["TEXT"] if selected else QColor("#d3d7df"))
        fm = QFontMetricsF(name_font)
        max_w = card.width() - 22.0
        elided = fm.elidedText(item.name, Qt.TextElideMode.ElideMiddle, max_w)
        name_rect = QRectF(card.left() + 11.0, info_top + 20.0, max_w, 18.0)
        painter.drawText(name_rect, Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter, elided)

        # secondary line: dimensions when known, else file size
        meta_font = QFont(option.font)
        meta_font.setPointSizeF(7.8)
        painter.setFont(meta_font)
        painter.setPen(theme.C["TEXT_FAINT"] if not selected else theme.C["TEXT_DIM"])
        if item.meta is not None and (item.meta.raw_width or item.meta.camera_line()):
            parts = []
            if item.meta.raw_width and item.meta.raw_height:
                parts.append(f"{item.meta.raw_width} × {item.meta.raw_height}")
            if item.meta.camera_line():
                parts.append(item.meta.camera_line())
            sub = " · ".join(parts)
        else:
            sub = config.format_bytes(item.size)
        sub_rect = QRectF(card.left() + 11.0, info_top + 36.0, max_w, 14.0)
        painter.drawText(sub_rect, Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter,
                         QFontMetricsF(meta_font).elidedText(sub, Qt.TextElideMode.ElideRight, max_w))

        painter.restore()


class GridView(QListView):
    """Grid of photo cards; arrow keys navigate, everything else bubbles up."""

    _NAV_KEYS = {
        Qt.Key.Key_Left, Qt.Key.Key_Right, Qt.Key.Key_Up, Qt.Key.Key_Down,
        Qt.Key.Key_Home, Qt.Key.Key_End, Qt.Key.Key_PageUp, Qt.Key.Key_PageDown,
    }

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setObjectName("gridView")
        self.setViewMode(QListView.ViewMode.IconMode)
        self.setFlow(QListView.Flow.LeftToRight)
        self.setWrapping(True)
        self.setResizeMode(QListView.ResizeMode.Adjust)
        self.setMovement(QListView.Movement.Static)
        self.setSelectionMode(QListView.SelectionMode.ExtendedSelection)
        self.setUniformItemSizes(True)
        self.setGridSize(QSize(config.TILE_W, config.TILE_H))
        self.setSpacing(0)
        self.setVerticalScrollMode(QListView.ScrollMode.ScrollPerPixel)
        self.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.setMouseTracking(True)
        self.setDragEnabled(False)
        self.setAcceptDrops(False)
        self.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        self.setItemDelegate(PhotoDelegate(self))
        self.setVerticalScrollMode(QListView.ScrollMode.ScrollPerPixel)
        self.verticalScrollBar().setSingleStep(48)

    def keyPressEvent(self, event) -> None:  # noqa: N802
        if event.key() in self._NAV_KEYS or (
            event.key() == Qt.Key.Key_A and event.modifiers() & Qt.KeyboardModifier.ControlModifier
        ):
            super().keyPressEvent(event)
        else:
            event.ignore()
