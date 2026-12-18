"""Floating adjustments panel for the loupe (exposure / WB / shadows)."""

from __future__ import annotations

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import (
    QFrame, QGridLayout, QHBoxLayout, QLabel, QPushButton, QSlider, QVBoxLayout,
)

from ..adjustments import Adjustments


class _ResetSlider(QSlider):
    """Slider whose double-click resets the value to 0 (the default)."""

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.setToolTip("Double-click to reset")

    def mouseDoubleClickEvent(self, event) -> None:  # noqa: N802
        self.setValue(0)
        event.accept()


class _Row:
    def __init__(self, label: str, lo: int, hi: int, suffix: str, signed: bool, fmt: str):
        self.label = QLabel(label)
        self.value = _ResetSlider(Qt.Orientation.Horizontal)
        self.value.setRange(lo, hi)
        self.value.setSingleStep(1)
        self.value.setPageStep(5)
        self.readout = QLabel("")
        self.readout.setObjectName("valueLabel")
        self.readout.setFixedWidth(64)
        self.readout.setAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
        self.suffix = suffix
        self.signed = signed
        self.fmt = fmt

    def set(self, v: int, block: bool = True) -> None:
        if block:
            self.value.blockSignals(True)
        self.value.setValue(v)
        if block:
            self.value.blockSignals(False)
        self.refresh()

    def refresh(self) -> None:
        v = self.value.value()
        num = self.fmt.format(v / 100.0 if self.fmt.endswith("f}") else v)
        if self.signed and not self.fmt.endswith("f}"):
            num = f"{v:+d}"
        self.readout.setText(f"{num}{self.suffix}")


class AdjustPanel(QFrame):
    changed = Signal()

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setObjectName("adjustPanel")
        self.setFixedWidth(290)
        lay = QVBoxLayout(self)
        lay.setContentsMargins(14, 12, 14, 12)
        lay.setSpacing(8)

        title_row = QHBoxLayout()
        title = QLabel("Adjustments")
        title.setObjectName("panelTitle")
        self.btn_reset = QPushButton("Reset")
        self.btn_reset.setObjectName("ghostButton")
        self.btn_reset.setFixedHeight(24)
        title_row.addWidget(title)
        title_row.addStretch(1)
        title_row.addWidget(self.btn_reset)
        lay.addLayout(title_row)

        grid = QGridLayout()
        grid.setHorizontalSpacing(10)
        grid.setVerticalSpacing(6)
        self.row_ev = _Row("Exposure", -200, 200, " EV", True, "{:.2f}")
        self.row_hl = _Row("Highlights", -100, 100, "", True, "{}")
        self.row_temp = _Row("Temperature", -100, 100, "", True, "{}")
        self.row_tint = _Row("Tint", -100, 100, "", True, "{}")
        self.row_shadows = _Row("Shadows", 0, 100, "%", False, "{}")
        self._rows = [self.row_ev, self.row_hl, self.row_temp, self.row_tint, self.row_shadows]
        for i, row in enumerate(self._rows):
            grid.addWidget(row.label, i * 2, 0, 1, 1)
            grid.addWidget(row.readout, i * 2, 1, 1, 1)
            grid.addWidget(row.value, i * 2 + 1, 0, 1, 2)
        grid.setColumnStretch(0, 1)
        lay.addLayout(grid)

        hint = QLabel("Applied to the preview and single-file export.")
        hint.setObjectName("muted")
        hint.setWordWrap(True)
        lay.addWidget(hint)

        for row in self._rows:
            row.value.valueChanged.connect(self._on_change)
            row.refresh()
        self.btn_reset.clicked.connect(self.reset_to_defaults)

    def _on_change(self, *_args) -> None:
        for row in self._rows:
            row.refresh()
        self.changed.emit()

    def adjustments(self) -> Adjustments:
        return Adjustments(
            ev=self.row_ev.value.value() / 100.0,
            temp=float(self.row_temp.value.value()),
            tint=float(self.row_tint.value.value()),
            shadows=float(self.row_shadows.value.value()),
            highlights=float(self.row_hl.value.value()),
        )

    def set_adjustments(self, adj: Adjustments) -> None:
        """Show *adj* on the sliders without emitting ``changed``."""
        values = (
            (self.row_ev, round(adj.ev * 100)),
            (self.row_hl, int(round(adj.highlights))),
            (self.row_temp, int(round(adj.temp))),
            (self.row_tint, int(round(adj.tint))),
            (self.row_shadows, int(round(adj.shadows))),
        )
        for row, v in values:
            row.value.blockSignals(True)
            row.value.setValue(v)
            row.value.blockSignals(False)
            row.refresh()

    def reset_to_defaults(self) -> None:
        for row in self._rows:
            row.set(0)
        self.changed.emit()
