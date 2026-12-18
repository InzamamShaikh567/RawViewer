"""Main window: top bar, grid/loupe stack, status bar and all shortcuts."""

from __future__ import annotations

import os
import sys
from collections import OrderedDict

from PySide6.QtCore import QItemSelectionModel, QPoint, QSettings, Qt, QTimer, QUrl
from PySide6.QtGui import QDesktopServices, QFont, QKeySequence, QShortcut
from PySide6.QtWidgets import (
    QAbstractItemView, QComboBox, QDialog, QFileDialog, QFrame, QGridLayout,
    QHBoxLayout, QLabel, QMainWindow, QMenu, QProgressDialog, QPushButton,
    QStackedWidget, QVBoxLayout, QWidget,
)

from .. import config, export as export_mod, ratings, theme
from ..adjustments import Adjustments
from ..decoder import PreviewResult
from ..metadata import format_taken
from ..model import (
    FILTER_LABELS, SORT_LABELS, PhotoItem, PhotoListModel, scan_folder,
)
from ..workers import Workers
from .adjust_panel import AdjustPanel
from .export_dialog import ExportDialog
from .filmstrip import Filmstrip
from .grid_view import GridView
from .viewer import ImageView
from .widgets import ElidedLabel

_EMPTY_META = ""


class MainWindow(QMainWindow):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.settings = QSettings("RawViewer", "RawViewer")
        self.setWindowTitle(config.APP_TITLE)
        self.setWindowIcon(theme.make_app_icon())
        self.setMinimumSize(920, 600)
        self.setAcceptDrops(True)

        # ---- state ---------------------------------------------------------
        self.folder = ""
        self.current_path = ""
        self.mode = "grid"
        self._syncing = False
        self._desired_path = ""
        self._last_row = 0
        self._gen = 0
        self._fullscreen = False
        self._was_maximized = False
        self._hud_visible = True
        # Photos the user toggled to full render (R) this session, by path.
        # In-memory only: never persisted, so a restart starts at half preview.
        self._full_paths: set[str] = set()
        self._current_preview: PreviewResult | None = None
        self._preview_cache: OrderedDict[str, PreviewResult] = OrderedDict()
        self._full_cache: OrderedDict[str, tuple] = OrderedDict()
        self._pending_preview: set[str] = set()
        self._pending_full: set[str] = set()
        self._meta_pending: set[str] = set()
        self._export_cancel = None
        self._export_progress: QProgressDialog | None = None
        self._export_total = 0
        self._shortcuts: list[QShortcut] = []
        self._preview_source = str(self.settings.value("preview/source", config.PREVIEW_SOURCE_DEFAULT))
        self.adjust = Adjustments()
        # Per-photo memory (session only): each photo keeps its own zoom/pan
        # and slider values; visiting a photo restores what you set for it.
        self._zoom_state: dict[str, tuple[bool, float, float, float]] = {}
        self._adjust_state: dict[str, Adjustments] = {}
        self._adjust_path = ""
        self._viewer_path = ""      # path whose image the viewer currently shows
        self.adjust_panel: AdjustPanel | None = None

        # ---- core objects --------------------------------------------------
        self.model = PhotoListModel(self)
        self.workers = Workers(self)

        self._build_ui()
        self._wire()
        self._install_shortcuts()
        self._restore_settings()

        self.model.viewReset.connect(self._on_model_view_reset)
        self.model.countsChanged.connect(self._update_counts)

        self._update_folder_ui()
        self._update_counts()
        self._update_status()
        self._set_mode("grid", focus=False)
        self._update_topbar_layout()
        self._update_statusbar_layout()
        self._toast_timer = QTimer(self)
        self._toast_timer.setSingleShot(True)
        self._toast_timer.timeout.connect(self._toast_label.hide)

    # ======================================================================
    # UI construction
    # ======================================================================

    def _build_ui(self) -> None:
        central = QWidget(self)
        root = QVBoxLayout(central)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(0)

        self._topbar = self._build_topbar()
        root.addWidget(self._topbar)

        self.stack = QStackedWidget()
        # page 0: grid
        self.gridView = GridView()
        self.gridView.setModel(self.model)
        # page 1: loupe
        loupe_page = QWidget()
        lv = QVBoxLayout(loupe_page)
        lv.setContentsMargins(0, 0, 0, 0)
        lv.setSpacing(0)
        self.viewer = ImageView()
        self.filmstrip = Filmstrip()
        self.filmstrip.setModel(self.model)
        lv.addWidget(self.viewer, 1)
        lv.addWidget(self.filmstrip)
        self.adjust_panel = AdjustPanel(self.viewer)
        self.adjust_panel.hide()
        self.stack.addWidget(self.gridView)
        self.stack.addWidget(loupe_page)
        root.addWidget(self.stack, 1)

        self._statusbar = self._build_statusbar()
        root.addWidget(self._statusbar)

        self.setCentralWidget(central)

        self._toast_label = QLabel(central)
        self._toast_label.setObjectName("toast")
        self._toast_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self._toast_label.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
        self._toast_label.hide()

    def _seg_button(self, text: str, tooltip: str = "") -> QPushButton:
        b = QPushButton(text)
        b.setObjectName("segButton")
        b.setCheckable(True)
        b.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        b.setMinimumWidth(58)
        b.setFixedHeight(28)
        if tooltip:
            b.setToolTip(tooltip)
        return b

    def _build_topbar(self) -> QFrame:
        bar = QFrame()
        bar.setObjectName("topBar")
        bar.setFixedHeight(56)
        h = QHBoxLayout(bar)
        h.setContentsMargins(12, 0, 12, 0)
        h.setSpacing(8)

        mark = QLabel("RV")
        mark.setObjectName("appMark")
        mark.setFixedSize(34, 34)
        mark.setAlignment(Qt.AlignmentFlag.AlignCenter)
        h.addWidget(mark)

        self._appName = QLabel("RawViewer")
        self._appName.setObjectName("appName")
        h.addWidget(self._appName)

        # Wider gap after the brand cluster, then a uniform 34px control
        # row (Open Folder / folder chip / segmented groups). Without the
        # fixed heights these stretch to the full 56px bar height.
        h.addSpacing(8)

        self.btnOpen = QPushButton("Open Folder")
        self.btnOpen.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.btnOpen.setToolTip("Open a folder of photos  (Ctrl+O)")
        self.btnOpen.setFixedHeight(34)
        h.addWidget(self.btnOpen)

        # Flexible, always-elided folder chip: takes the leftover space and
        # shrinks gracefully instead of forcing the row to overflow.
        self.folderLabel = ElidedLabel("No folder open")
        self.folderLabel.setObjectName("folderLabel")
        self.folderLabel.setMinimumWidth(48)
        self.folderLabel.setFixedHeight(34)
        h.addWidget(self.folderLabel, 1)

        self.countLabel = QLabel("")
        self.countLabel.setObjectName("countLabel")
        h.addWidget(self.countLabel)

        h.addSpacing(8)

        # view toggle
        seg = QFrame()
        seg.setObjectName("segGroup")
        seg.setFixedHeight(34)
        sh = QHBoxLayout(seg)
        sh.setContentsMargins(3, 3, 3, 3)
        sh.setSpacing(2)
        self.btnGrid = self._seg_button("Grid", "Thumbnail grid  (G / Enter)")
        self.btnLoupe = self._seg_button("Loupe", "Single image view  (Enter / double-click)")
        sh.addWidget(self.btnGrid)
        sh.addWidget(self.btnLoupe)
        h.addWidget(seg)

        # zoom toggle (loupe only)
        self.zoomGroup = QFrame()
        self.zoomGroup.setObjectName("segGroup")
        self.zoomGroup.setFixedHeight(34)
        zh = QHBoxLayout(self.zoomGroup)
        zh.setContentsMargins(3, 3, 3, 3)
        zh.setSpacing(2)
        self.btnFit = self._seg_button("Fit", "Fit image to window  (Z)")
        self.btnActual = self._seg_button("1:1", "Actual pixels  (Z)")
        zh.addWidget(self.btnFit)
        zh.addWidget(self.btnActual)
        h.addWidget(self.zoomGroup)

        h.addSpacing(4)

        self.filterCombo = QComboBox()
        self.filterCombo.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        for key, label in FILTER_LABELS:
            self.filterCombo.addItem(label, key)
        raw_idx = self.filterCombo.findData("raw")
        if raw_idx >= 0:
            self.filterCombo.setItemData(
                raw_idx,
                "Sensor RAW files (DNG, NEF, CR2, …) plus TIFF",
                Qt.ItemDataRole.ToolTipRole,
            )
        self.filterCombo.setMinimumWidth(110)
        self.filterCombo.setToolTip("Filter the visible photos")
        h.addWidget(self.filterCombo)

        self.sortCombo = QComboBox()
        self.sortCombo.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        for key, label in SORT_LABELS:
            self.sortCombo.addItem(label, key)
        self.sortCombo.setMinimumWidth(110)
        self.sortCombo.setToolTip("Sort order")
        h.addWidget(self.sortCombo)

        h.addSpacing(4)

        self.btnExport = QPushButton("Export JPG")
        self.btnExport.setObjectName("primaryButton")
        self.btnExport.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.btnExport.setToolTip("Save the preview as JPEG  (Ctrl+S)")
        h.addWidget(self.btnExport)

        self.btnHelp = QPushButton("?")
        self.btnHelp.setObjectName("ghostButton")
        self.btnHelp.setFixedSize(30, 30)
        self.btnHelp.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.btnHelp.setToolTip("Keyboard shortcuts  (F1)")
        h.addWidget(self.btnHelp)

        return bar

    def _update_topbar_layout(self) -> None:
        """Progressively collapse top-bar widgets until the row fits.

        The folder chip elides continuously, so between collapse steps the
        bar still shrinks seamlessly. Levels are ordered by how little they
        cost the user: counter, brand text, button labels, zoom segment.
        """
        if not hasattr(self, "btnOpen"):
            return
        avail = self.width()
        if avail <= 0:
            return
        levels = (
            dict(brand=True, count=True, compact=False, zoom=True),
            dict(brand=True, count=False, compact=False, zoom=True),
            dict(brand=False, count=False, compact=False, zoom=True),
            dict(brand=False, count=False, compact=True, zoom=True),
            dict(brand=False, count=False, compact=True, zoom=False),
        )
        level = min(getattr(self, "_tb_level", 0), len(levels) - 1)
        # Collapse further while the row does not fit.
        while level < len(levels) - 1:
            self._apply_topbar_level(levels[level])
            if self._topbar_need() <= avail - 8:
                break
            level += 1
        # Expand again only when there is comfortable room (avoids flicker).
        while level > 0:
            self._apply_topbar_level(levels[level - 1])
            if self._topbar_need() <= avail - 48:
                level -= 1
            else:
                break
        self._apply_topbar_level(levels[level])
        self._tb_level = level

    def _apply_topbar_level(self, lv: dict) -> None:
        self._appName.setVisible(lv["brand"])
        self.countLabel.setVisible(lv["count"])
        self.btnOpen.setText("Open" if lv["compact"] else "Open Folder")
        self.btnExport.setText("Export" if lv["compact"] else "Export JPG")
        self._tb_hide_zoom = not lv["zoom"]
        self.zoomGroup.setVisible(self.mode == "loupe" and lv["zoom"])

    def _topbar_need(self) -> int:
        lay = self._topbar.layout()
        lay.invalidate()
        lay.activate()
        # The folder chip elides to whatever it gets; judge it at a usable
        # minimum instead of its (circular) current elided size.
        folder = self.folderLabel.sizeHint().width()
        return lay.sizeHint().width() - folder + 80

    def _build_statusbar(self) -> QFrame:
        bar = QFrame()
        bar.setObjectName("statusBar")
        bar.setFixedHeight(28)
        h = QHBoxLayout(bar)
        h.setContentsMargins(14, 0, 14, 0)
        h.setSpacing(12)
        self.statusPath = ElidedLabel("No folder")
        self.statusPath.setObjectName("statusPath")
        self.statusHint = QLabel("← →  navigate  ·  1–5 rate  ·  P/X flag  ·  Z 1:1  ·  F fullscreen  ·  F1 shortcuts")
        self.statusHint.setObjectName("statusHint")
        self.statusInfo = QLabel("")
        self.statusInfo.setObjectName("statusInfo")
        h.addWidget(self.statusPath, 1)
        h.addWidget(self.statusHint, 0)
        h.addWidget(self.statusInfo, 1, Qt.AlignmentFlag.AlignRight)
        return bar

    def _update_statusbar_layout(self) -> None:
        if not hasattr(self, "statusHint"):
            return
        self.statusHint.setVisible(self.width() >= 1120)

    # ======================================================================
    # Wiring
    # ======================================================================

    def _wire(self) -> None:
        self.btnOpen.clicked.connect(self._choose_folder)
        self.btnGrid.clicked.connect(lambda: self._set_mode("grid"))
        self.btnLoupe.clicked.connect(lambda: self._set_mode("loupe"))
        self.btnFit.clicked.connect(self.viewer.zoom_to_fit)
        self.btnActual.clicked.connect(self.viewer.zoom_to_actual)
        self.viewer.zoomChanged.connect(self._on_zoom_changed)
        self.viewer.toggleZoomRequested.connect(self._toggle_zoom)
        self.adjust_panel.changed.connect(self._on_adjust_changed)

        self.gridView.doubleClicked.connect(self._on_grid_double_click)
        self.gridView.customContextMenuRequested.connect(self._on_grid_context_menu)
        self.gridView.selectionModel().currentChanged.connect(self._on_grid_current_changed)
        self.gridView.selectionModel().selectionChanged.connect(self._on_grid_selection_changed)

        self.filmstrip.clicked.connect(self._on_filmstrip_clicked)
        self.filterCombo.currentIndexChanged.connect(self._on_filter_combo)
        self.sortCombo.currentIndexChanged.connect(self._on_sort_combo)
        self.btnExport.clicked.connect(self._export_current_or_selected)
        self.btnHelp.clicked.connect(self._show_shortcuts)

        w = self.workers
        w.thumb_ready.connect(self._on_thumb_ready)
        w.thumb_failed.connect(self._on_thumb_failed)
        w.preview_ready.connect(self._on_preview_ready)
        w.preview_failed.connect(self._on_preview_failed)
        w.full_ready.connect(self._on_full_ready)
        w.full_failed.connect(self._on_full_failed)
        w.meta_ready.connect(self._on_meta_ready)
        w.export_progress.connect(self._on_export_progress)
        w.export_finished.connect(self._on_export_finished)

    def _install_shortcuts(self) -> None:
        def add(seq: str, slot) -> None:
            sc = QShortcut(QKeySequence(seq), self)
            sc.setContext(Qt.ShortcutContext.WindowShortcut)
            sc.activated.connect(slot)
            self._shortcuts.append(sc)

        add("Ctrl+O", self._choose_folder)
        add("Ctrl+S", self._export_current_or_selected)
        add("Ctrl+Shift+S", self._export_all)
        add("F1", self._show_shortcuts)
        add("Ctrl+Q", self.close)

    def _restore_settings(self) -> None:
        s = self.settings
        geo = s.value("ui/geometry")
        if geo is not None:
            try:
                self.restoreGeometry(geo)
            except Exception:
                pass
        if not s.value("ui/geometry"):
            self.resize(1460, 920)
        self._filter = str(s.value("ui/filter", "all"))
        self._sort = str(s.value("ui/sort", "name"))
        idx = self.filterCombo.findData(self._filter)
        if idx >= 0:
            self.filterCombo.blockSignals(True)
            self.filterCombo.setCurrentIndex(idx)
            self.filterCombo.blockSignals(False)
        idx = self.sortCombo.findData(self._sort)
        if idx >= 0:
            self.sortCombo.blockSignals(True)
            self.sortCombo.setCurrentIndex(idx)
            self.sortCombo.blockSignals(False)
        self.model.set_filter(self.model.filter_mode)  # no-op
        self._apply_initial_model_settings()
        hud = str(s.value("ui/hud", "true")).lower() != "false"
        self._hud_visible = hud
        self.viewer.set_hud_visible(hud)

    def _apply_initial_model_settings(self) -> None:
        # set filter/sort on the (still empty) model without emitting user settings
        self.model._filter = self._filter  # noqa: SLF001 - same package
        self.model._sort = self._sort      # noqa: SLF001

    # ======================================================================
    # Folder opening / scanning
    # ======================================================================

    def _choose_folder(self) -> None:
        start = self.folder or str(self.settings.value("lastFolder", "") or "")
        if start and not os.path.isdir(start):
            start = ""
        folder = QFileDialog.getExistingDirectory(self, "Open photo folder", start)
        if folder:
            self.open_folder(folder)

    def open_path(self, path: str) -> None:
        """Open a folder in the grid, or a single photo in the loupe.

        A single file (e.g. Explorer "Open with" / drag-drop) loads its folder
        behind the scenes and opens that photo directly; Esc/G returns to grid.
        """
        path = os.path.abspath(path)
        if os.path.isdir(path):
            self.open_folder(path)
        elif os.path.isfile(path):
            self.open_folder(os.path.dirname(path), select_file=path)
        elif os.path.isdir(os.path.dirname(path)):
            self.open_folder(os.path.dirname(path))

    def open_folder(self, folder: str, select_file: str | None = None) -> None:
        folder = os.path.abspath(folder)
        if os.path.isfile(folder):
            select_file = folder
            folder = os.path.dirname(folder)
        if select_file:
            select_file = os.path.abspath(select_file)
        if not os.path.isdir(folder):
            self._toast(f"Folder not found: {folder}", "err")
            return

        self.folder = folder
        self.current_path = ""
        self._current_preview = None
        self._desired_path = select_file or ""
        self._last_row = 0
        self._preview_cache.clear()
        self._pending_preview.clear()
        self._meta_pending.clear()
        # Per-photo zoom/adjustment memory also survives folder switches: it is
        # keyed by absolute path and cleared only when the app closes.
        # _full_paths/_full_cache/_pending_full likewise.

        self._gen = self.workers.new_generation()
        items = scan_folder(folder)
        self.model._filter = self._filter  # noqa: SLF001
        self.model._sort = self._sort      # noqa: SLF001
        self.model.set_items(items)        # -> viewReset -> _on_model_view_reset

        for it in items:
            if it.thumb is None:
                it.state = "pending"
                self.workers.request_thumb(it, self._gen)

        self.settings.setValue("lastFolder", folder)
        self._update_folder_ui()
        self._update_counts()
        self._update_status()
        if not items:
            self.viewer.clear()
            self._viewer_path = ""
            self._toast("No supported photos in this folder", "info")
            if self.mode != "grid":
                self._set_mode("grid")
        elif select_file and self.model.row_for_path(select_file) >= 0:
            # Opened a specific photo (CLI arg / "Open with" / drop): show it
            # in the loupe, not merely selected in the folder grid. The
            # _on_model_view_reset above already made it current_path.
            self._set_mode("loupe")
        elif self.mode != "grid":
            # Opening a folder (dialog / CLI folder arg / drop): browse its grid.
            self._set_mode("grid")

    def _update_folder_ui(self) -> None:
        if self.folder:
            base = os.path.basename(self.folder.rstrip("\\/")) or self.folder
            self.folderLabel.setText(base)
            self.folderLabel.setObjectName("folderLabelActive")
            self.folderLabel.setToolTip(self.folder)
            self.statusPath.setText(self.folder)
            self.statusPath.setToolTip(self.folder)
            self.setWindowTitle(f"{base} — {config.APP_TITLE}")
        else:
            self.folderLabel.setText("No folder open")
            self.folderLabel.setObjectName("folderLabel")
            self.folderLabel.setToolTip("")
            self.statusPath.setText("No folder")
            self.statusPath.setToolTip("")
            self.setWindowTitle(config.APP_TITLE)
        for w in (self.folderLabel,):
            w.style().unpolish(w)
            w.style().polish(w)

    def _update_counts(self) -> None:
        total = self.model.count()
        vis = self.model.visible_count()
        if total == 0:
            self.countLabel.setText("")
        elif vis != total:
            self.countLabel.setText(f"{vis} of {total} photos")
        else:
            self.countLabel.setText(f"{total} photo{'s' if total != 1 else ''}")

    def _update_status(self) -> None:
        item = self.model.item_for_path(self.current_path) if self.current_path else None
        if item is None:
            self.statusInfo.setText("")
            return
        row = self.model.row_for_path(self.current_path)
        vis = self.model.visible_count()
        extra = ""
        if self.mode == "grid":
            sel = self._selected_paths()
            if len(sel) > 1:
                extra = f"  ·  {len(sel)} selected"
        self.statusInfo.setText(f"{row + 1} of {vis}  ·  {item.name}  ·  {config.format_bytes(item.size)}{extra}")

    # ======================================================================
    # View mode / zoom
    # ======================================================================

    def _set_mode(self, mode: str, focus: bool = True) -> None:
        if mode not in ("grid", "loupe"):
            return
        self.mode = mode
        self.stack.setCurrentIndex(0 if mode == "grid" else 1)
        self.btnGrid.setChecked(mode == "grid")
        self.btnLoupe.setChecked(mode == "loupe")
        self._update_topbar_layout()
        self.filmstrip.setVisible(mode == "loupe" and not self._fullscreen)
        if mode == "grid" and self.adjust_panel is not None:
            self.adjust_panel.hide()
        if mode == "loupe":
            self._apply_current()
        else:
            self._refresh_hud()
        if focus:
            if mode == "grid":
                self.gridView.setFocus()
            else:
                self.setFocus()
        self.settings.setValue("ui/mode", mode)
        self._update_status()

    def _on_zoom_changed(self) -> None:
        # Keep the per-photo zoom/pan memory in sync with every zoom, pan,
        # resize or state restore while a real image is displayed.
        self._save_viewer_state()
        fit = self.viewer.is_fit()
        self.btnFit.setChecked(fit)
        self.btnActual.setChecked(not fit and self.viewer.zoom_percent() == 100)
        enabled = self.viewer.has_image()
        self.btnFit.setEnabled(enabled)
        self.btnActual.setEnabled(enabled)

    def _toggle_zoom(self) -> None:
        if not self.viewer.has_image():
            return
        if self.viewer.is_fit():
            self.viewer.zoom_to_actual()
        else:
            self.viewer.zoom_to_fit()

    # ======================================================================
    # Model reset / selection sync
    # ======================================================================

    def _on_model_view_reset(self) -> None:
        self._syncing = True
        try:
            n = self.model.visible_count()
            if n == 0:
                self.gridView.clearSelection()
                self.filmstrip.clearSelection()
                if self.current_path:
                    self.current_path = ""
                self._current_preview = None
            else:
                row = -1
                if self._desired_path:
                    row = self.model.row_for_path(self._desired_path)
                    if row >= 0:
                        self._desired_path = ""
                if row < 0 and self.current_path:
                    row = self.model.row_for_path(self.current_path)
                if row < 0:
                    row = max(0, min(self._last_row, n - 1))
                idx = self.model.index(row, 0)
                self.gridView.setCurrentIndex(idx)
                self.gridView.selectionModel().select(idx, QItemSelectionModel.SelectionFlag.ClearAndSelect)
                self.gridView.scrollTo(idx, QAbstractItemView.ScrollHint.EnsureVisible)
                self.filmstrip.setCurrentIndex(idx)
                self.filmstrip.scrollTo(idx, QAbstractItemView.ScrollHint.EnsureVisible)
                item = self.model.item_at(row)
                self.current_path = item.path if item else ""
                self._last_row = row
        finally:
            self._syncing = False
        self._apply_current()

    def _select_row(self, row: int) -> None:
        n = self.model.visible_count()
        if n == 0:
            return
        row = max(0, min(n - 1, row))
        self._syncing = True
        try:
            idx = self.model.index(row, 0)
            self.gridView.setCurrentIndex(idx)
            self.gridView.selectionModel().select(idx, QItemSelectionModel.SelectionFlag.ClearAndSelect)
            self.gridView.scrollTo(idx, QAbstractItemView.ScrollHint.EnsureVisible)
            self.filmstrip.setCurrentIndex(idx)
            self.filmstrip.scrollTo(idx, QAbstractItemView.ScrollHint.EnsureVisible)
            item = self.model.item_at(row)
            changed = item is not None and item.path != self.current_path
            self.current_path = item.path if item else ""
            self._last_row = row
        finally:
            self._syncing = False
        if changed or self.mode == "loupe":
            self._apply_current()

    def _on_grid_current_changed(self, current, previous) -> None:
        if self._syncing or not current.isValid():
            return
        item = self.model.item_at(current.row())
        if item is None:
            return
        if item.path != self.current_path:
            self.current_path = item.path
            self._last_row = current.row()
            self._refresh_filmstrip_selection()
            self._apply_current()
        else:
            self._refresh_filmstrip_selection()
            self._update_status()

    def _on_grid_selection_changed(self, selected, deselected) -> None:
        if self._syncing:
            return
        self._update_status()

    def _refresh_filmstrip_selection(self) -> None:
        row = self.model.row_for_path(self.current_path) if self.current_path else -1
        if row < 0:
            return
        self._syncing = True
        try:
            idx = self.model.index(row, 0)
            if self.filmstrip.currentIndex() != idx:
                self.filmstrip.setCurrentIndex(idx)
                self.filmstrip.scrollTo(idx, QAbstractItemView.ScrollHint.EnsureVisible)
        finally:
            self._syncing = False

    def _on_filmstrip_clicked(self, index) -> None:
        if index.isValid():
            self._select_row(index.row())

    def _on_grid_double_click(self, index) -> None:
        if index.isValid():
            self._select_row(index.row())
            self._set_mode("loupe")

    def _apply_current(self) -> None:
        item = self.model.item_for_path(self.current_path) if self.current_path else None
        if item is None:
            self._current_preview = None
            if self.mode == "loupe":
                self.viewer.clear()
                self._viewer_path = ""
            self._update_status()
            return
        row = self.model.row_for_path(self.current_path)
        if row >= 0:
            self._last_row = row
        # Full-render intent is per photo (_full_paths): navigating away and
        # back re-shows full render in _ensure_preview_for_current below.
        # Snapshot the outgoing photo's zoom/pan under the path the viewer is
        # actually displaying (not under a grid selection that the viewer
        # never showed).
        self._save_viewer_state()
        # Zoom/pan and adjustments are also per photo: stash the outgoing
        # photo's state, then restore this photo's (or defaults if unseen).
        if self._adjust_path and self._adjust_path != item.path:
            self._store_photo_state(self._adjust_path)
        self._adjust_path = item.path
        adj = self._adjust_state.get(item.path)
        self.adjust = self._copy_adjust(adj) if adj is not None else Adjustments()
        if self.adjust_panel is not None:
            self.adjust_panel.set_adjustments(self.adjust)
        # Do not re-run the numpy adjustment on the outgoing image: the
        # incoming preview/full render applies this adjustment once (and hits
        # the viewer's adjusted-image cache when revisiting a photo).
        self.viewer.set_adjustments(self.adjust, reapply=False)
        if self.mode == "loupe":
            self._ensure_preview_for_current()
        self._request_meta(item)
        self._refresh_filmstrip_selection()
        self._refresh_hud()
        self._update_status()

    # ======================================================================
    # Thumbnails / previews / metadata
    # ======================================================================

    def _on_thumb_ready(self, path: str, image) -> None:
        self.model.update_thumb(path, image)

    def _on_thumb_failed(self, path: str, message: str) -> None:
        self.model.update_failed(path, message)

    def _request_meta(self, item: PhotoItem) -> None:
        if item.meta is not None or item.path in self._meta_pending:
            return
        self._meta_pending.add(item.path)
        self.workers.request_meta(item.path)

    def _on_meta_ready(self, path: str, meta) -> None:
        self._meta_pending.discard(path)
        if self.model.item_for_path(path) is None:
            return
        self.model.set_meta(path, meta)
        if path == self.current_path:
            self._refresh_hud()

    def _preview_key(self, path: str) -> tuple[str, str]:
        mode = self._preview_source if config.is_raw(path) else "file"
        return (path, mode)

    def _store_preview(self, key: tuple[str, str], result: PreviewResult) -> None:
        self._preview_cache[key] = result
        self._preview_cache.move_to_end(key)
        while len(self._preview_cache) > config.PREVIEW_CACHE_SIZE:
            self._preview_cache.popitem(last=False)

    def _store_full(self, path: str, image, elapsed_ms: float) -> None:
        self._full_cache[path] = (image, elapsed_ms)
        self._full_cache.move_to_end(path)
        while len(self._full_cache) > config.FULL_CACHE_SIZE:
            self._full_cache.popitem(last=False)

    def _cached_full(self, path: str) -> tuple | None:
        """Cached full render for *path*, marked recently used, or None."""
        cached = self._full_cache.get(path)
        if cached is not None:
            self._full_cache.move_to_end(path)
        return cached

    def _request_preview(self, path: str) -> None:
        key = self._preview_key(path)
        if not path or key in self._preview_cache or key in self._pending_preview:
            return
        self._pending_preview.add(key)
        self.workers.request_preview(path, self._gen, key[1])

    def _prefetch_neighbors(self, row: int) -> None:
        n = self.model.visible_count()
        for r in (row + 1, row - 1):
            if 0 <= r < n:
                other = self.model.item_at(r)
                if other is not None:
                    self._request_preview(other.path)

    def _ensure_preview_for_current(self) -> None:
        if self.mode != "loupe":
            return
        item = self.model.item_for_path(self.current_path) if self.current_path else None
        if item is None:
            self.viewer.clear()
            self._viewer_path = ""
            return
        row = self.model.row_for_path(self.current_path)
        n = self.model.visible_count()
        index_text = f"{row + 1} / {n}" if row >= 0 else ""
        meta_line = self._compose_meta_line(item)

        res = self._preview_cache.get(self._preview_key(self.current_path))
        state = self._zoom_state.get(self.current_path)
        if res is not None:
            self._preview_cache.move_to_end(self._preview_key(self.current_path))
            self._current_preview = res
            self._viewer_path = self.current_path
            self.viewer.set_preview(res, keep_zoom=False)
            self.viewer.apply_view_state(state)
        else:
            self._current_preview = None
            self._viewer_path = self.current_path
            self.viewer.set_loading(item.name, placeholder=item.thumb,
                                    meta_line=meta_line, index_text=index_text)
            self.viewer.set_selection_hud(item.name, meta_line, self._compose_shot_line(item),
                                          index_text, item.rating, item.flag)
            self._request_preview(self.current_path)

        if self.current_path in self._full_paths:
            cached_full = self._cached_full(self.current_path)
            if cached_full is not None:
                self.viewer.set_full_render(cached_full[0], cached_full[1])
                # The viewer may have been loading (no image) when the full
                # render was applied; re-apply the remembered framing.
                if state is not None:
                    self.viewer.apply_view_state(state)
            else:
                # Image evicted from the bounded cache (or never finished):
                # re-render automatically, the choice is still remembered.
                self._request_full(self.current_path)
        self._refresh_hud()
        self._prefetch_neighbors(row)

    @staticmethod
    def _copy_adjust(adj: Adjustments) -> Adjustments:
        return Adjustments(
            ev=adj.ev, temp=adj.temp, tint=adj.tint,
            shadows=adj.shadows, highlights=adj.highlights,
        )

    def _save_viewer_state(self) -> None:
        """Snapshot the displayed photo's live zoom/pan into the session map."""
        path = self._viewer_path
        if path and self.viewer.has_image():
            self._zoom_state[path] = self.viewer.view_state()

    def _store_photo_state(self, path: str) -> None:
        """Snapshot *path*'s zoom/pan (if displayed) and slider values."""
        if not path:
            return
        if path == self._viewer_path and self.viewer.has_image():
            self._zoom_state[path] = self.viewer.view_state()
        if self._adjust_path == path:
            self._adjust_state[path] = self._copy_adjust(self.adjust)

    def _restore_photo_zoom(self, path: str) -> None:
        """Apply the remembered zoom/pan for *path* to the freshly loaded image."""
        self._viewer_path = path
        self.viewer.apply_view_state(self._zoom_state.get(path))

    def _request_full(self, path: str) -> None:
        if path in self._pending_full:
            return
        self._pending_full.add(path)
        self.workers.request_full(path, self._gen)

    def _on_preview_ready(self, path: str, gen: int, result: PreviewResult) -> None:
        # Cache under the source that was requested, not the one actually
        # decoded: a DNG without an embedded JPEG falls back to a half-size
        # render when "embedded" was requested. Keying by the fallback source
        # would leave the embedded request pending and the viewer loading
        # forever.
        mode = getattr(result, "requested_source", "") or {
            "embedded-jpeg": "embedded", "embedded-bitmap": "embedded",
            "render-half": "raw", "file": "file",
        }.get(result.source, "raw")
        key = (path, mode)
        self._pending_preview.discard(key)
        if gen != self._gen:
            return
        self._store_preview(key, result)
        if self.mode == "loupe" and path == self.current_path and key == self._preview_key(path):
            self._current_preview = result
            self._viewer_path = path
            state = self._zoom_state.get(path)
            self.viewer.set_preview(result, keep_zoom=False)
            self.viewer.apply_view_state(state)
            if path in self._full_paths:
                cached_full = self._cached_full(path)
                if cached_full is not None:
                    self.viewer.set_full_render(cached_full[0], cached_full[1])
            self._refresh_hud()

    def _on_preview_failed(self, path: str, gen: int, message: str) -> None:
        for mode in ("raw", "embedded", "file"):
            self._pending_preview.discard((path, mode))
        if gen != self._gen:
            return
        if self.mode == "loupe" and path == self.current_path:
            self._viewer_path = path
            item = self.model.item_for_path(path)
            row = self.model.row_for_path(path)
            index_text = f"{row + 1} / {self.model.visible_count()}" if row >= 0 else ""
            self.viewer.set_failed(item.name if item else os.path.basename(path), message, index_text)

    def _on_full_ready(self, path: str, gen: int, image, elapsed_ms: float) -> None:
        self._pending_full.discard(path)
        if gen != self._gen:
            return
        self._store_full(path, image, elapsed_ms)
        if self.mode == "loupe" and path == self.current_path and path in self._full_paths:
            state = self._zoom_state.get(path)
            self._viewer_path = path
            self.viewer.set_full_render(image, elapsed_ms)
            # If the full render finished while the preview was still loading,
            # set_full_render had no image to capture framing from; restore it.
            if state is not None:
                self.viewer.apply_view_state(state)
            self._refresh_hud()
            self._toast(f"Full-resolution render ready · {elapsed_ms:.0f} ms", "ok")

    def _on_full_failed(self, path: str, gen: int, message: str) -> None:
        self._pending_full.discard(path)
        if gen != self._gen:
            return
        # A failed render is not remembered: next visit shows the preview.
        self._full_paths.discard(path)
        if path == self.current_path:
            self._toast(f"Full render failed: {message}", "err")

    def _toggle_full_render(self) -> None:
        if self.mode != "loupe" or not self.current_path:
            return
        path = self.current_path
        item = self.model.item_for_path(path)
        if item is None:
            return
        if path in self._full_paths:
            # Back to preview, and forget the choice for this photo.
            self._full_paths.discard(path)
            res = self._preview_cache.get(self._preview_key(path))
            if res is not None:
                self._current_preview = res
                self.viewer.set_preview(res, keep_zoom=True)
            else:
                self._ensure_preview_for_current()
            self._refresh_hud()
            self._toast("Showing preview", "info")
            return
        self._full_paths.add(path)
        cached = self._cached_full(path)
        if cached is not None:
            self.viewer.set_full_render(cached[0], cached[1])
            self._toast("Showing full-resolution render", "ok")
        elif path in self._pending_full:
            self._toast("Rendering full resolution…", "info")
        else:
            self._request_full(path)
            self._toast("Rendering full resolution with LibRaw…", "info")
        self._refresh_hud()

    # ---- HUD text helpers ---------------------------------------------------

    def _compose_meta_line(self, item: PhotoItem) -> str:
        parts: list[str] = []
        res = self._current_preview if item.path == self.current_path else None
        camera = item.meta.camera_line() if item.meta else ""
        if not camera:
            ext = os.path.splitext(item.name)[1].lstrip(".").upper()
            camera = f"{ext} image" if ext else "image"
        parts.append(camera)
        if res is not None:
            parts.append(f"{res.native_width} × {res.native_height}")
        elif item.meta is not None and item.meta.raw_width and item.meta.raw_height:
            parts.append(f"{item.meta.raw_width} × {item.meta.raw_height}")
        parts.append(config.format_bytes(item.size))
        return " · ".join(parts)

    def _compose_shot_line(self, item: PhotoItem) -> str:
        if item.meta is None:
            return ""
        shot = item.meta.shot_line()
        taken = format_taken(item.meta.taken)
        return " · ".join(x for x in (shot, taken) if x)

    def _refresh_hud(self) -> None:
        item = self.model.item_for_path(self.current_path) if self.current_path else None
        if item is None:
            return
        row = self.model.row_for_path(self.current_path)
        n = self.model.visible_count()
        index_text = f"{row + 1} / {n}" if row >= 0 else ""
        self.viewer.set_selection_hud(
            item.name,
            self._compose_meta_line(item),
            self._compose_shot_line(item),
            index_text,
            item.rating,
            item.flag,
        )

    # ======================================================================
    # Navigation
    # ======================================================================

    def _step(self, delta: int) -> None:
        n = self.model.visible_count()
        if n == 0:
            return
        row = self.model.row_for_path(self.current_path) if self.current_path else -1
        if row < 0:
            row = 0 if delta > 0 else n - 1
            new_row = row
        else:
            new_row = max(0, min(n - 1, row + delta))
        if new_row == row and self.mode == "grid":
            return
        if new_row != row or self.mode == "loupe":
            self._select_row(new_row)

    def _first_last(self, end: bool) -> None:
        n = self.model.visible_count()
        if n:
            self._select_row(n - 1 if end else 0)

    # ======================================================================
    # Ratings and flags
    # ======================================================================

    def _rate(self, n: int) -> None:
        if not self.current_path:
            return
        n = max(0, min(5, int(n)))
        ok = self.model.set_rating(self.current_path, n)
        ratings.save_ratings(self.folder, self.model.items())
        self._refresh_hud()
        self._update_counts()
        self._update_status()
        if ok:
            self._toast(f"Rated {n}★" if n else "Rating cleared", "ok")

    def _toggle_flag(self, flag: str) -> None:
        if not self.current_path:
            return
        item = self.model.item_for_path(self.current_path)
        if item is None:
            return
        new_flag = "" if item.flag == flag else flag
        ok = self.model.set_flag(self.current_path, new_flag)
        ratings.save_ratings(self.folder, self.model.items())
        self._refresh_hud()
        self._update_counts()
        self._update_status()
        if ok:
            self._toast({"pick": "Picked", "reject": "Rejected", "": "Flag cleared"}[new_flag], "ok")

    # ======================================================================
    # Export
    # ======================================================================

    def _selected_paths(self) -> list[str]:
        sel = self.gridView.selectionModel()
        if sel is None:
            return []
        rows = sorted(idx.row() for idx in sel.selectedIndexes())
        out = []
        for r in rows:
            it = self.model.item_at(r)
            if it is not None:
                out.append(it.path)
        return out

    def _export_current_or_selected(self) -> None:
        if self.mode == "grid":
            paths = self._selected_paths()
            if not paths and self.current_path:
                paths = [self.current_path]
        else:
            paths = [self.current_path] if self.current_path else []
        if not paths:
            self._toast("Nothing to export", "err")
            return
        self._run_export(paths)

    def _export_all(self) -> None:
        paths = []
        for r in range(self.model.visible_count()):
            it = self.model.item_at(r)
            if it is not None:
                paths.append(it.path)
        if not paths:
            self._toast("Nothing to export", "err")
            return
        self._run_export(paths)

    def _run_export(self, paths: list[str]) -> None:
        preview = None
        if len(paths) == 1 and paths[0] == self.current_path and self.mode == "loupe":
            preview = self._current_preview
        dlg = ExportDialog(self, paths, preview)
        if dlg.exec() != QDialog.DialogCode.Accepted:
            return
        opts = dlg.options()
        if len(paths) == 1 and paths[0] == self.current_path and self.adjust.active():
            opts.adjustments = self.adjust
        jobs = [(p, opts) for p in paths]
        self._export_total = len(jobs)
        self._export_progress = None
        if len(jobs) > 1:
            pd = QProgressDialog(f"Exporting {len(jobs)} previews…", "Cancel", 0, len(jobs), self)
            pd.setWindowTitle("Exporting JPEG")
            pd.setWindowModality(Qt.WindowModality.WindowModal)
            pd.setMinimumDuration(0)
            pd.setValue(0)
            pd.setAutoClose(False)
            pd.setAutoReset(False)
            pd.canceled.connect(self._cancel_export)
            pd.show()
            self._export_progress = pd
        self._export_cancel = self.workers.start_export(jobs)
        if len(jobs) == 1:
            self._toast(f"Exporting {os.path.basename(paths[0])}…")
        else:
            self._toast(f"Exporting {len(jobs)} photos…")

    def _cancel_export(self) -> None:
        if self._export_cancel is not None:
            self._export_cancel.set()

    def _on_export_progress(self, done: int, total: int, dst: str, ok: bool, error: str) -> None:
        if self._export_progress is not None:
            self._export_progress.setValue(done)
            self._export_progress.setLabelText(f"Exporting {done} of {total}…\n{os.path.basename(dst)}")

    def _on_export_finished(self, results, cancelled: bool) -> None:
        if self._export_progress is not None:
            try:
                self._export_progress.close()
            except RuntimeError:
                pass
            self._export_progress = None
        results = list(results or [])
        ok_count = sum(1 for r in results if r.ok)
        fail_count = sum(1 for r in results if not r.ok and r.error != "cancelled")
        if len(results) == 1 and not cancelled:
            r = results[0]
            if r.ok:
                self._toast(
                    f"Saved {os.path.basename(r.dst)}  ·  {r.width} × {r.height}  ·  "
                    f"{config.format_bytes(r.nbytes)}  ·  {r.elapsed_ms:.0f} ms",
                    "ok",
                )
            else:
                self._toast(f"Export failed: {r.error}", "err")
        elif cancelled:
            self._toast(f"Export cancelled · {ok_count} of {self._export_total} saved", "info")
        else:
            if fail_count == 0 and results:
                folder = os.path.dirname(results[-1].dst)
                self._toast(f"Exported {ok_count} JPEGs to {folder}", "ok")
            else:
                first_err = next((r for r in results if not r.ok), None)
                detail = f" — {first_err.error}" if first_err is not None else ""
                self._toast(f"Exported {ok_count}, failed {fail_count}{detail}", "err")
        self._export_cancel = None

    # ======================================================================
    # Misc actions
    # ======================================================================

    def _toggle_hud(self) -> None:
        self._hud_visible = not self._hud_visible
        self.viewer.set_hud_visible(self._hud_visible)
        self.settings.setValue("ui/hud", "true" if self._hud_visible else "false")
        self._toast(f"HUD {'on' if self._hud_visible else 'off'}")

    def _toggle_histogram(self) -> None:
        if self.mode != "loupe":
            return
        on = self.viewer.toggle_histogram()
        self._toast(f"Histogram {'on' if on else 'off'}", "info")

    def _toggle_clipping(self) -> None:
        if self.mode != "loupe":
            return
        on = self.viewer.toggle_clipping()
        self._toast(f"Clipping warnings {'on' if on else 'off'}", "info")

    def _toggle_adjust_panel(self) -> None:
        panel = self.adjust_panel
        if panel is None or self.mode != "loupe":
            return
        if panel.isVisible():
            panel.hide()
            self.setFocus()
        else:
            panel.show()
            panel.raise_()
            self._position_adjust_panel()
            panel.setFocus()

    def _position_adjust_panel(self) -> None:
        panel = self.adjust_panel
        if panel is None or not panel.isVisible():
            return
        parent = panel.parentWidget()
        if parent is None:
            return
        panel.move(max(8, parent.width() - panel.width() - 18), 18)

    def _on_adjust_changed(self) -> None:
        if self.adjust_panel is None:
            return
        self.adjust = self.adjust_panel.adjustments()
        # Remember for THIS photo only (session memory). Other photos keep
        # their own values; nothing is written to settings or the sidecar.
        if self._adjust_path:
            self._adjust_state[self._adjust_path] = self._copy_adjust(self.adjust)
        self.viewer.set_adjustments(self.adjust)

    def _toggle_preview_source(self) -> None:
        if not self.current_path or not config.is_raw(self.current_path):
            self._toast("Preview source applies to RAW files", "info")
            return
        self._preview_source = "embedded" if self._preview_source == "raw" else "raw"
        self.settings.setValue("preview/source", self._preview_source)
        label = "RAW render" if self._preview_source == "raw" else "embedded preview"
        self._toast(f"Preview source: {label}", "info")
        # A full-resolution render is always sensor-derived RAW and would
        # otherwise immediately re-cover the newly selected preview source.
        # Leave it (and forget the R choice for this photo) so the switch from
        # RAW to embedded is actually visible.
        self._full_paths.discard(self.current_path)
        self._ensure_preview_for_current()

    def _toggle_fullscreen(self) -> None:
        if self.isFullScreen():
            self._apply_fullscreen(False)
            # showNormal() would drop a previously maximized window back to
            # its small "normal" geometry, so restore the prior state.
            if self._was_maximized:
                self.showMaximized()
            else:
                self.showNormal()
        else:
            self._was_maximized = self.isMaximized()
            if self.mode == "grid" and self.current_path:
                self._set_mode("loupe")
            self.showFullScreen()
            self._apply_fullscreen(True)

    def _apply_fullscreen(self, active: bool) -> None:
        self._fullscreen = active
        self._topbar.setVisible(not active)
        self._statusbar.setVisible(not active)
        self.filmstrip.setVisible((not active) and self.mode == "loupe")
        if active:
            self.setFocus()
        self._position_toast()

    def _show_shortcuts(self) -> None:
        dlg = QDialog(self)
        dlg.setObjectName("shortcutsDialog")
        dlg.setWindowTitle("Keyboard shortcuts")
        dlg.setModal(True)
        outer = QVBoxLayout(dlg)
        outer.setContentsMargins(24, 22, 24, 20)
        outer.setSpacing(12)

        title = QLabel("Keyboard shortcuts")
        title.setObjectName("dialogTitle")
        outer.addWidget(title)

        grid = QGridLayout()
        grid.setHorizontalSpacing(18)
        grid.setVerticalSpacing(7)
        rows = [
            ("NAVIGATE", None),
            ("← / A", "Previous photo"),
            ("→ / D / Space", "Next photo"),
            ("Home / End", "First / last photo"),
            ("Enter", "Toggle Grid ⇄ Loupe"),
            ("G / Tab / Esc", "Back to grid"),
            ("F / F11", "Fullscreen"),
            ("Z", "Toggle Fit / 100%"),
            ("+ / −", "Zoom in / out"),
            ("Mouse wheel", "Zoom at cursor"),
            ("Drag", "Pan when zoomed"),
            ("Double-click", "Toggle Fit / 100%"),
            ("CULL", None),
            ("1 … 5", "Star rating"),
            ("0", "Clear rating"),
            ("P", "Toggle pick"),
            ("X", "Toggle reject"),
            ("U", "Clear flag"),
            ("ANALYSIS / ADJUST", None),
            ("B", "Toggle histogram"),
            ("C", "Toggle clipping warnings"),
            ("E", "Exposure / WB / shadow panel"),
            ("Y", "Preview source: RAW ⇄ embedded"),
            ("EXPORT", None),
            ("Ctrl + S", "Export JPG (current / selected)"),
            ("Ctrl + Shift + S", "Export all visible photos"),
            ("APP", None),
            ("Ctrl + O", "Open folder"),
            ("H", "Toggle info HUD"),
            ("R", "Toggle full LibRaw render (remembered per photo, this session)"),
            ("F1 / ?", "This help"),
            ("Ctrl + Q", "Quit"),
        ]
        r = 0
        for key, desc in rows:
            if desc is None:
                lbl = QLabel(key)
                lbl.setObjectName("section")
                grid.addWidget(lbl, r, 0, 1, 2)
                r += 1
                continue
            k = QLabel(key)
            k.setObjectName("kbd")
            k.setAlignment(Qt.AlignmentFlag.AlignCenter)
            d = QLabel(desc)
            d.setObjectName("desc")
            grid.addWidget(k, r, 0)
            grid.addWidget(d, r, 1)
            r += 1
        grid.setColumnStretch(1, 1)
        outer.addLayout(grid)

        buttons = QHBoxLayout()
        buttons.addStretch(1)
        close = QPushButton("Close")
        close.setObjectName("primaryButton")
        close.setDefault(True)
        close.clicked.connect(dlg.accept)
        buttons.addWidget(close)
        outer.addLayout(buttons)
        # F1 toggles the dialog closed again (Esc already closes a QDialog).
        toggle = QShortcut(QKeySequence("F1"), dlg)
        toggle.setContext(Qt.ShortcutContext.WidgetWithChildrenShortcut)
        toggle.activated.connect(dlg.reject)
        dlg.exec()

    def _on_grid_context_menu(self, pos: QPoint) -> None:
        index = self.gridView.indexAt(pos)
        if not index.isValid():
            return
        if index.row() != self.model.row_for_path(self.current_path):
            self._select_row(index.row())
        item = self.model.item_for_path(self.current_path)
        if item is None:
            return
        menu = QMenu(self)
        act_open = menu.addAction("Open in Loupe\tEnter")
        act_open.triggered.connect(lambda: self._set_mode("loupe"))
        menu.addSeparator()
        for n in range(1, 6):
            a = menu.addAction(("★ " * n) + f"  Rate {n}")
            a.triggered.connect(lambda checked=False, value=n: self._rate(value))
        act_clear = menu.addAction("Clear rating")
        act_clear.triggered.connect(lambda: self._rate(0))
        menu.addSeparator()
        act_pick = menu.addAction("Pick\tP")
        act_pick.triggered.connect(lambda: self._toggle_flag("pick"))
        act_reject = menu.addAction("Reject\tX")
        act_reject.triggered.connect(lambda: self._toggle_flag("reject"))
        act_unflag = menu.addAction("Clear flag\tU")
        act_unflag.triggered.connect(lambda: self._toggle_flag(""))
        menu.addSeparator()
        act_export = menu.addAction("Export JPG…\tCtrl+S")
        act_export.triggered.connect(self._export_current_or_selected)
        act_reveal = menu.addAction("Show in Explorer")
        act_reveal.triggered.connect(lambda: QDesktopServices.openUrl(QUrl.fromLocalFile(self.folder)))
        menu.exec(self.gridView.viewport().mapToGlobal(pos))

    # ======================================================================
    # Filters / sorting / toast
    # ======================================================================

    def _on_filter_combo(self, idx: int) -> None:
        mode = self.filterCombo.itemData(idx) or "all"
        self._filter = mode
        self.settings.setValue("ui/filter", mode)
        self.model.set_filter(mode)

    def _on_sort_combo(self, idx: int) -> None:
        mode = self.sortCombo.itemData(idx) or "name"
        self._sort = mode
        self.settings.setValue("ui/sort", mode)
        self.model.set_sort(mode)

    def _toast(self, text: str, kind: str = "info") -> None:
        name = {"info": "toast", "ok": "toastOk", "err": "toastErr"}.get(kind, "toast")
        self._toast_label.setObjectName(name)
        self._toast_label.style().unpolish(self._toast_label)
        self._toast_label.style().polish(self._toast_label)
        self._toast_label.setText(text)
        self._toast_label.adjustSize()
        self._position_toast()
        self._toast_label.show()
        self._toast_label.raise_()
        self._toast_timer.start(2800 if len(text) < 70 else 4500)

    def _position_toast(self) -> None:
        if not hasattr(self, "_toast_label"):
            return
        central = self.centralWidget()
        if central is None:
            return
        x = (central.width() - self._toast_label.width()) // 2
        y = central.height() - self._toast_label.height() - (34 if self._fullscreen else 62)
        self._toast_label.move(max(10, x), max(10, y))

    def resizeEvent(self, event) -> None:  # noqa: N802
        super().resizeEvent(event)
        self._position_toast()
        self._position_adjust_panel()
        self._update_topbar_layout()
        self._update_statusbar_layout()

    # ======================================================================
    # Events
    # ======================================================================

    def dragEnterEvent(self, event) -> None:  # noqa: N802
        md = event.mimeData()
        if md.hasUrls() and any(u.isLocalFile() for u in md.urls()):
            event.acceptProposedAction()
        else:
            event.ignore()

    def dropEvent(self, event) -> None:  # noqa: N802
        for u in event.mimeData().urls():
            if u.isLocalFile():
                self.open_path(u.toLocalFile())
                event.acceptProposedAction()
                return
        event.ignore()

    def keyPressEvent(self, event) -> None:  # noqa: N802
        key = event.key()
        mods = event.modifiers()
        if mods & (Qt.KeyboardModifier.ControlModifier | Qt.KeyboardModifier.AltModifier | Qt.KeyboardModifier.MetaModifier):
            super().keyPressEvent(event)
            return

        if key in (Qt.Key.Key_Left, Qt.Key.Key_A):
            self._step(-1)
        elif key in (Qt.Key.Key_Right, Qt.Key.Key_D):
            self._step(1)
        elif key == Qt.Key.Key_Space:
            if self.mode == "grid":
                if self.current_path:
                    self._set_mode("loupe")
            else:
                self._step(1)
        elif key in (Qt.Key.Key_Up,):
            if self.mode == "loupe":
                self._step(-1)
            else:
                super().keyPressEvent(event)
        elif key in (Qt.Key.Key_Down,):
            if self.mode == "loupe":
                self._step(1)
            else:
                super().keyPressEvent(event)
        elif key in (Qt.Key.Key_PageUp,):
            self._step(-1)
        elif key in (Qt.Key.Key_PageDown,):
            self._step(1)
        elif key == Qt.Key.Key_Home:
            self._first_last(False)
        elif key == Qt.Key.Key_End:
            self._first_last(True)
        elif key in (Qt.Key.Key_Return, Qt.Key.Key_Enter):
            self._set_mode("grid" if self.mode == "loupe" else "loupe")
        elif key in (Qt.Key.Key_G, Qt.Key.Key_Tab):
            if self.mode != "grid":
                self._set_mode("grid")
        elif key == Qt.Key.Key_Escape:
            if self.isFullScreen():
                self._toggle_fullscreen()
            elif self.mode == "loupe":
                self._set_mode("grid")
            else:
                # collapse multi-selection onto the current photo
                if self.current_path and len(self._selected_paths()) > 1:
                    self._select_row(self.model.row_for_path(self.current_path))
        elif key in (Qt.Key.Key_F, Qt.Key.Key_F11):
            self._toggle_fullscreen()
        elif key == Qt.Key.Key_Z:
            self._toggle_zoom()
        elif key in (Qt.Key.Key_Plus, Qt.Key.Key_Equal):
            self.viewer.zoom_at(None, 1.25)
        elif key in (Qt.Key.Key_Minus, Qt.Key.Key_Underscore):
            self.viewer.zoom_at(None, 0.8)
        elif key == Qt.Key.Key_0:
            self._rate(0)
        elif key in (Qt.Key.Key_1, Qt.Key.Key_2, Qt.Key.Key_3, Qt.Key.Key_4, Qt.Key.Key_5):
            n = {Qt.Key.Key_1: 1, Qt.Key.Key_2: 2, Qt.Key.Key_3: 3,
                 Qt.Key.Key_4: 4, Qt.Key.Key_5: 5}[key]
            self._rate(n)
        elif key == Qt.Key.Key_P:
            self._toggle_flag("pick")
        elif key == Qt.Key.Key_X:
            self._toggle_flag("reject")
        elif key == Qt.Key.Key_U:
            self._toggle_flag("")
        elif key == Qt.Key.Key_R:
            self._toggle_full_render()
        elif key == Qt.Key.Key_H:
            self._toggle_hud()
        elif key == Qt.Key.Key_B:
            self._toggle_histogram()
        elif key == Qt.Key.Key_C:
            self._toggle_clipping()
        elif key == Qt.Key.Key_E:
            self._toggle_adjust_panel()
        elif key == Qt.Key.Key_Y:
            self._toggle_preview_source()
        elif key == Qt.Key.Key_Question:
            self._show_shortcuts()
        else:
            super().keyPressEvent(event)

    def closeEvent(self, event) -> None:  # noqa: N802
        if self._export_cancel is not None:
            self._export_cancel.set()
        self.settings.setValue("ui/geometry", self.saveGeometry())
        self.settings.sync()
        self.workers.wait_for_idle(1500)
        super().closeEvent(event)
