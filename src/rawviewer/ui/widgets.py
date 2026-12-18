"""Small reusable UI widgets."""

from __future__ import annotations

from PySide6.QtCore import QEvent, Qt
from PySide6.QtGui import QFontMetricsF
from PySide6.QtWidgets import QLabel, QSizePolicy


class ElidedLabel(QLabel):
    """A QLabel that elides its text to the width it is actually given.

    The full text is kept (``fullText()``) for tooltips; the layout treats the
    label as horizontally flexible (Ignored), so a row containing it shrinks
    seamlessly instead of overflowing or clipping mid-character.
    """

    def __init__(
        self,
        text: str = "",
        mode: Qt.TextElideMode = Qt.TextElideMode.ElideMiddle,
        parent=None,
    ) -> None:
        super().__init__(parent)
        self._full_text = ""
        self._elide_mode = mode
        self.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
        self.setText(text)

    # ---- QLabel API -------------------------------------------------------

    def setText(self, text: str) -> None:  # noqa: N802 - Qt naming
        self._full_text = text
        self._apply_elide()

    def fullText(self) -> str:
        return self._full_text

    # ---- events ----------------------------------------------------------

    def resizeEvent(self, event) -> None:  # noqa: N802 - Qt naming
        super().resizeEvent(event)
        self._apply_elide()

    def changeEvent(self, event) -> None:  # noqa: N802 - Qt naming
        super().changeEvent(event)
        if event.type() == QEvent.Type.FontChange:
            self._apply_elide()

    # ---- internals -------------------------------------------------------

    def _apply_elide(self) -> None:
        fm = QFontMetricsF(self.font())
        width = max(0, self.contentsRect().width())
        super().setText(fm.elidedText(self._full_text, self._elide_mode, width))
