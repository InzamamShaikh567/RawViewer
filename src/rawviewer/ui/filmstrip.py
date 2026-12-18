"""Bottom filmstrip shown in loupe mode."""

from __future__ import annotations

from PySide6.QtCore import QRectF, QSize, Qt
from PySide6.QtGui import QColor, QFont, QFontMetricsF, QPainter, QPen
from PySide6.QtWidgets import QListView, QStyle, QStyledItemDelegate

from .. import theme
from ..model import PhotoListModel
from . import painters

ITEM_W = 96
ITEM_H = 96


class FilmstripDelegate(QStyledItemDelegate):
    def sizeHint(self, option, index) -> QSize:  # noqa: N802
        return QSize(ITEM_W, ITEM_H)

    def paint(self, painter: QPainter, option, index) -> None:  # noqa: N802
        item = index.data(PhotoListModel.ItemRole)
        if item is None:
            return
        painter.save()
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        painter.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform, True)

        selected = bool(option.state & QStyle.StateFlag.State_Selected)
        hovered = bool(option.state & QStyle.StateFlag.State_MouseOver)

        card = QRectF(option.rect).adjusted(4, 5, -4, -5)
        if selected:
            painter.setBrush(QColor("#20252e"))
            painter.setPen(QPen(theme.C["ACCENT"], 1.6))
        elif hovered:
            painter.setBrush(QColor("#1a1e25"))
            painter.setPen(QPen(QColor("#343b47"), 1.0))
        else:
            painter.setBrush(QColor("#14171b"))
            painter.setPen(QPen(QColor("#1f232a"), 1.0))
        painter.drawRoundedRect(card, 8, 8)

        img_rect = QRectF(card.left() + 5, card.top() + 5, card.width() - 10, 62)
        clip = painters.rounded_clip(img_rect, 5)
        painter.save()
        painter.setClipPath(clip)
        painter.fillRect(img_rect, QColor("#0b0c0f"))
        if item.thumb is not None and not item.thumb.isNull():
            img = item.thumb
            s = min(img_rect.width() / img.width(), img_rect.height() / img.height())
            tw, th = img.width() * s, img.height() * s
            painter.drawImage(
                QRectF(img_rect.center().x() - tw / 2.0, img_rect.center().y() - th / 2.0, tw, th), img
            )
        else:
            f = QFont(option.font)
            f.setPointSizeF(7.5)
            f.setWeight(QFont.Weight.DemiBold)
            painter.setFont(f)
            painter.setPen(QColor(255, 110, 110, 190) if item.state == "failed" else QColor(255, 255, 255, 40))
            ext = item.name.rsplit(".", 1)[-1].upper() if "." in item.name else "IMG"
            painter.drawText(img_rect, Qt.AlignmentFlag.AlignCenter, "!" if item.state == "failed" else ext)
        painter.restore()

        # bottom row: tiny stars + flag dot
        row_y = card.top() + 72.0
        painters.draw_stars(painter, card.left() + 6.0, row_y, item.rating, size=7.5)
        if item.flag:
            col = theme.C["GREEN"] if item.flag == "pick" else theme.C["RED"]
            painter.setPen(Qt.PenStyle.NoPen)
            painter.setBrush(col)
            painter.drawEllipse(QRectF(card.right() - 15.0, row_y + 1.0, 8.0, 8.0))
        if selected:
            painter.setPen(QColor(255, 255, 255, 40))
            painter.setFont(QFont(option.font))
        painter.restore()


class Filmstrip(QListView):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.setObjectName("filmstrip")
        self.setViewMode(QListView.ViewMode.ListMode)
        self.setFlow(QListView.Flow.LeftToRight)
        self.setWrapping(False)
        self.setMovement(QListView.Movement.Static)
        self.setSelectionMode(QListView.SelectionMode.SingleSelection)
        self.setUniformItemSizes(True)
        self.setHorizontalScrollMode(QListView.ScrollMode.ScrollPerPixel)
        self.setVerticalScrollMode(QListView.ScrollMode.ScrollPerPixel)
        self.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAsNeeded)
        self.setMouseTracking(True)
        self.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.setItemDelegate(FilmstripDelegate(self))
        self.verticalScrollBar().hide()
        self.setFixedHeight(ITEM_H + 12)
        self.horizontalScrollBar().setSingleStep(ITEM_W // 2)
