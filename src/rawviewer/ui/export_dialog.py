"""Export options dialog (single photo or batch)."""

from __future__ import annotations

import os
import re
from pathlib import Path

from PySide6.QtCore import Qt, QSettings
from PySide6.QtWidgets import (
    QButtonGroup, QCheckBox, QComboBox, QDialog, QFileDialog, QFrame, QGridLayout,
    QGroupBox, QHBoxLayout, QLabel, QLineEdit, QPushButton, QRadioButton, QSlider,
    QSpinBox, QVBoxLayout,
)

from .. import config, export as export_mod
from ..decoder import PreviewResult

_SIZE_PRESETS = [
    ("Original (as rendered)", 0),
    ("2560 px long edge", 2560),
    ("1920 px long edge", 1920),
    ("1280 px long edge", 1280),
    ("1024 px long edge", 1024),
    ("Custom…", -1),
]

_BAD_NAME_CHARS = re.compile(r'[<>:"/\\|?*\x00-\x1f]')


class ExportDialog(QDialog):
    def __init__(self, parent, paths: list[str], preview: PreviewResult | None = None):
        super().__init__(parent)
        self._paths = list(paths)
        self._preview = preview
        self._settings = QSettings("RawViewer", "RawViewer")
        self._count = len(self._paths)
        self._single = self._count == 1

        self.setObjectName("exportDialog")
        self.setWindowTitle("Export JPEG")
        self.setModal(True)
        self.setMinimumWidth(560)

        root = QVBoxLayout(self)
        root.setContentsMargins(24, 22, 24, 20)
        root.setSpacing(14)

        title = QLabel("Export preview as JPEG" if self._single else f"Export {self._count} previews as JPEG")
        title.setObjectName("dialogTitle")
        root.addWidget(title)

        if self._single:
            sub_text = os.path.basename(self._paths[0])
        else:
            folders = {os.path.dirname(p) for p in self._paths}
            where = os.path.basename(next(iter(folders))) if len(folders) == 1 else f"{len(folders)} folders"
            sub_text = f"{self._count} selected photos · {where}"
        subtitle = QLabel(sub_text)
        subtitle.setObjectName("dialogSubtitle")
        root.addWidget(subtitle)

        # ---------------------------------------------------------- image group
        image_box = QGroupBox("IMAGE")
        grid = QGridLayout(image_box)
        grid.setContentsMargins(14, 16, 14, 12)
        grid.setHorizontalSpacing(14)
        grid.setVerticalSpacing(10)

        src_row = QHBoxLayout()
        src_row.setSpacing(18)
        self.rb_preview = QRadioButton("Preview (fast)")
        self.rb_full = QRadioButton("Full LibRaw render (sharpest, slower)")
        self._src_group = QButtonGroup(self)
        self._src_group.addButton(self.rb_preview, 0)
        self._src_group.addButton(self.rb_full, 1)
        src_row.addWidget(self.rb_preview)
        src_row.addWidget(self.rb_full)
        src_row.addStretch(1)
        grid.addWidget(QLabel("Source"), 0, 0, Qt.AlignmentFlag.AlignVCenter)
        grid.addLayout(src_row, 0, 1)

        self.lbl_source_note = QLabel(
            "Preview exports the embedded JPEG preview, or a half-size render when the RAW has no preview. "
            "Full render re-develops the RAW at full resolution (slower)."
        )
        self.lbl_source_note.setObjectName("muted")
        self.lbl_source_note.setWordWrap(True)
        grid.addWidget(self.lbl_source_note, 1, 0, 1, 2)

        self.size_combo = QComboBox()
        for label, val in _SIZE_PRESETS:
            self.size_combo.addItem(label, val)
        self.custom_spin = QSpinBox()
        self.custom_spin.setRange(256, 12000)
        self.custom_spin.setSingleStep(100)
        self.custom_spin.setValue(2048)
        self.custom_spin.setSuffix(" px")
        size_row = QHBoxLayout()
        size_row.setSpacing(8)
        size_row.addWidget(self.size_combo, 1)
        size_row.addWidget(self.custom_spin)
        grid.addWidget(QLabel("Max long edge"), 2, 0, Qt.AlignmentFlag.AlignVCenter)
        grid.addLayout(size_row, 2, 1)

        q_row = QHBoxLayout()
        q_row.setSpacing(10)
        self.quality_slider = QSlider(Qt.Orientation.Horizontal)
        self.quality_slider.setRange(60, 100)
        self.quality_slider.setSingleStep(1)
        self.quality_slider.setPageStep(2)
        self.quality_slider.setFixedWidth(230)
        self.lbl_quality = QLabel("92")
        self.lbl_quality.setObjectName("valueLabel")
        self.lbl_quality.setFixedWidth(36)
        q_row.addWidget(self.quality_slider)
        q_row.addWidget(self.lbl_quality)
        q_row.addWidget(QLabel("higher = better quality, larger file"))
        q_row.addStretch(1)
        grid.addWidget(QLabel("JPEG quality"), 3, 0, Qt.AlignmentFlag.AlignVCenter)
        grid.addLayout(q_row, 3, 1)

        root.addWidget(image_box)

        # ---------------------------------------------------- destination group
        dest_box = QGroupBox("DESTINATION")
        dgrid = QGridLayout(dest_box)
        dgrid.setContentsMargins(14, 16, 14, 12)
        dgrid.setHorizontalSpacing(14)
        dgrid.setVerticalSpacing(10)

        self.dir_edit = QLineEdit(os.path.dirname(self._paths[0]) if self._paths else "")
        self.dir_edit.setPlaceholderText("Same folder as each photo")
        self.btn_browse = QPushButton("Browse…")
        self.btn_browse.setAutoDefault(False)
        dir_row = QHBoxLayout()
        dir_row.setSpacing(8)
        dir_row.addWidget(self.dir_edit, 1)
        dir_row.addWidget(self.btn_browse)
        dgrid.addWidget(QLabel("Folder"), 0, 0, Qt.AlignmentFlag.AlignVCenter)
        dgrid.addLayout(dir_row, 0, 1)

        self.suffix_edit = QLineEdit()
        suffix_row = QHBoxLayout()
        suffix_row.setSpacing(8)
        suffix_row.addWidget(self.suffix_edit)
        self.lbl_suffix_tail = QLabel(".jpg")
        self.lbl_suffix_tail.setObjectName("muted")
        suffix_row.addWidget(self.lbl_suffix_tail)
        suffix_row.addStretch(1)
        dgrid.addWidget(QLabel("Filename suffix"), 1, 0, Qt.AlignmentFlag.AlignVCenter)
        dgrid.addLayout(suffix_row, 1, 1)

        self.overwrite_check = QCheckBox("Overwrite existing files (otherwise auto-rename to “name (2).jpg”)")
        dgrid.addWidget(self.overwrite_check, 2, 1)
        root.addWidget(dest_box)

        # ------------------------------------------------------------- estimate
        self.estimate_label = QLabel()
        self.estimate_label.setObjectName("estimateLabel")
        self.estimate_label.setWordWrap(True)
        root.addWidget(self.estimate_label)

        self.dest_label = QLabel()
        self.dest_label.setObjectName("muted")
        self.dest_label.setWordWrap(True)
        self.dest_label.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        if self._single:
            root.addWidget(self.dest_label)

        # -------------------------------------------------------------- buttons
        buttons = QHBoxLayout()
        buttons.setSpacing(10)
        buttons.addStretch(1)
        self.btn_cancel = QPushButton("Cancel")
        self.btn_cancel.setObjectName("ghostButton")
        self.btn_cancel.setAutoDefault(False)
        self.btn_export = QPushButton("Export")
        self.btn_export.setObjectName("primaryButton")
        self.btn_export.setDefault(True)
        self.btn_export.setMinimumWidth(110)
        buttons.addWidget(self.btn_cancel)
        buttons.addWidget(self.btn_export)
        root.addLayout(buttons)

        self._load_settings()
        self._wire()
        self._recalc()

    # ------------------------------------------------------------------ setup

    def _load_settings(self) -> None:
        s = self._settings
        source = str(s.value("export/source", "preview"))
        if source == "full":
            self.rb_full.setChecked(True)
        else:
            self.rb_preview.setChecked(True)
        quality = 92
        try:
            quality = max(60, min(100, int(s.value("export/quality", 92))))
        except (TypeError, ValueError):
            quality = 92
        self.quality_slider.setValue(quality)
        self.lbl_quality.setText(str(quality))

        max_dim = 0
        try:
            max_dim = int(s.value("export/maxDim", 0))
        except (TypeError, ValueError):
            max_dim = 0
        idx = self.size_combo.findData(max_dim)
        if idx < 0:
            idx = self.size_combo.findData(-1)
            self.custom_spin.setValue(max_dim if max_dim > 0 else 2048)
        self.size_combo.setCurrentIndex(idx)

        self.suffix_edit.setText(str(s.value("export/suffix", "_preview")))
        self.overwrite_check.setChecked(str(s.value("export/overwrite", "false")).lower() == "true")

    def _wire(self) -> None:
        self.quality_slider.valueChanged.connect(self._recalc)
        self.size_combo.currentIndexChanged.connect(self._recalc)
        self.custom_spin.valueChanged.connect(self._recalc)
        self.suffix_edit.textChanged.connect(self._recalc)
        self.dir_edit.textChanged.connect(self._recalc)
        self.overwrite_check.toggled.connect(self._recalc)
        self.rb_preview.toggled.connect(self._recalc)
        self.btn_browse.clicked.connect(self._browse)
        self.btn_cancel.clicked.connect(self.reject)
        self.btn_export.clicked.connect(self._accept)

    def _browse(self) -> None:
        start = self.dir_edit.text().strip() or (os.path.dirname(self._paths[0]) if self._paths else "")
        folder = QFileDialog.getExistingDirectory(self, "Choose output folder", start)
        if folder:
            self.dir_edit.setText(folder)

    # -------------------------------------------------------------- helpers

    def _source(self) -> str:
        return "full" if self.rb_full.isChecked() else "preview"

    def _max_dim(self) -> int:
        val = self.size_combo.currentData()
        if val == -1:
            return int(self.custom_spin.value())
        return int(val)

    def _suffix(self) -> str:
        raw = self.suffix_edit.text().strip()
        return _BAD_NAME_CHARS.sub("_", raw)

    def _recalc(self, *_args) -> None:
        q = int(self.quality_slider.value())
        self.lbl_quality.setText(str(q))
        self.custom_spin.setEnabled(self.size_combo.currentData() == -1)
        source = self._source()
        max_dim = self._max_dim()

        if self._single:
            label = "Full render" if source == "full" else "Preview"
            if self._preview is not None:
                if source == "full":
                    bw, bh = self._preview.native_width, self._preview.native_height
                else:
                    bw, bh = self._preview.preview_width, self._preview.preview_height
                if max_dim > 0 and max(bw, bh) > max_dim:
                    s = max_dim / max(bw, bh)
                    bw, bh = max(1, round(bw * s)), max(1, round(bh * s))
                self.estimate_label.setText(
                    f"Estimated output: {bw} × {bh} px  ·  {label}  ·  JPEG quality {q}  ·  1 photo"
                )
            else:
                dims = "unknown size" if max_dim == 0 else f"up to {max_dim} px long edge"
                self.estimate_label.setText(
                    f"Estimated output: {dims}  ·  {label}  ·  JPEG quality {q}  ·  1 photo"
                )
            opts = self.options()
            dst = export_mod.dest_path_for(self._paths[0], opts)
            note = ""
            if os.path.exists(dst) and not opts.overwrite:
                note = "  (exists — will auto-rename)"
            self.dest_label.setText(f"Save to:  {dst}{note}")
        else:
            label = "Full render" if source == "full" else "Preview"
            size_txt = "original long edge" if max_dim == 0 else f"max {max_dim} px long edge"
            self.estimate_label.setText(
                f"{self._count} photos  ·  {label}  ·  {size_txt}  ·  JPEG quality {q}"
            )

    def options(self) -> export_mod.ExportOptions:
        return export_mod.ExportOptions(
            quality=int(self.quality_slider.value()),
            max_dim=self._max_dim(),
            source=self._source(),
            overwrite=bool(self.overwrite_check.isChecked()),
            suffix=self._suffix(),
            out_dir=self.dir_edit.text().strip(),
        )

    def _accept(self) -> None:
        out = self.dir_edit.text().strip()
        if out:
            try:
                Path(out).mkdir(parents=True, exist_ok=True)
            except OSError as exc:
                self.estimate_label.setText(f"Cannot create output folder: {exc}")
                return
        options = self.options()
        s = self._settings
        s.setValue("export/quality", options.quality)
        s.setValue("export/maxDim", options.max_dim)
        s.setValue("export/source", options.source)
        s.setValue("export/suffix", options.suffix)
        s.setValue("export/overwrite", "true" if options.overwrite else "false")
        self.accept()
