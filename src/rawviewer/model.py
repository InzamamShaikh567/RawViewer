"""Directory scanning and the shared photo list model."""

from __future__ import annotations

import os
import re
from dataclasses import dataclass
from pathlib import Path

from PySide6.QtCore import QAbstractListModel, QModelIndex, Qt, Signal
from PySide6.QtGui import QImage

from . import config, ratings
from .metadata import PhotoMeta


@dataclass
class PhotoItem:
    path: str
    name: str
    size: int
    mtime: float
    rating: int = 0
    flag: str = ""              # "", "pick", "reject"
    thumb: QImage | None = None
    state: str = "pending"      # pending | loading | ready | failed
    error: str = ""
    meta: PhotoMeta | None = None

    @property
    def key(self) -> str:
        return os.path.normcase(self.path)

    @property
    def stars_text(self) -> str:
        if self.rating <= 0:
            return ""
        return "★" * self.rating


def scan_folder(folder: str | os.PathLike[str]) -> list[PhotoItem]:
    """List supported photos in *folder* (non-recursive), applying sidecar ratings."""
    folder = str(folder)
    saved = ratings.load_ratings(folder)
    items: list[PhotoItem] = []
    try:
        entries = list(os.scandir(folder))
    except OSError:
        return []
    for e in entries:
        try:
            if not e.is_file():
                continue
            ext = os.path.splitext(e.name)[1].lower()
            if ext not in config.SUPPORTED_EXTS:
                continue
            st = e.stat()
        except OSError:
            continue
        it = PhotoItem(path=e.path, name=e.name, size=int(st.st_size), mtime=float(st.st_mtime))
        r = saved.get(e.name)
        if r:
            it.rating = int(r.get("rating", 0))
            it.flag = str(r.get("flag", ""))
        items.append(it)
    return items


_NUM_RE = re.compile(r"(\d+)")


def _natural_key(name: str) -> tuple:
    parts = _NUM_RE.split(name.casefold())
    out = []
    for part in parts:
        if part.isdigit():
            out.append((0, int(part), ""))
        elif part:
            out.append((1, 0, part))
    return tuple(out)


# Filter modes
FILTER_ALL = "all"
FILTER_RAW = "raw"
FILTER_PICK = "pick"
FILTER_REJECT = "reject"
FILTER_UNFLAGGED = "unflagged"
FILTER_RATED = "rated"
FILTER_STARS = {f"stars{n}": n for n in range(1, 6)}

FILTER_LABELS: list[tuple[str, str]] = [
    (FILTER_ALL, "All photos"),
    (FILTER_RAW, "All RAW"),
    ("stars1", "★ 1 and up"),
    ("stars2", "★ 2 and up"),
    ("stars3", "★ 3 and up"),
    ("stars4", "★ 4 and up"),
    ("stars5", "★ 5 only"),
    (FILTER_RATED, "Rated (any)"),
    (FILTER_PICK, "Picked"),
    (FILTER_REJECT, "Rejected"),
    (FILTER_UNFLAGGED, "Unflagged"),
]

SORT_LABELS: list[tuple[str, str]] = [
    ("name", "Name"),
    ("date", "Date (newest)"),
    ("size", "Size (largest)"),
    ("rating", "Rating (highest)"),
]


class PhotoListModel(QAbstractListModel):
    """Holds all items in the folder plus the filtered/sorted visible view."""

    ItemRole = Qt.ItemDataRole.UserRole + 1
    ThumbRole = Qt.ItemDataRole.UserRole + 2

    viewReset = Signal()          # emitted after filter/sort rebuild
    countsChanged = Signal()

    def __init__(self, parent=None):
        super().__init__(parent)
        self._all: list[PhotoItem] = []
        self._visible: list[PhotoItem] = []
        self._by_key: dict[str, PhotoItem] = {}
        self._row_by_key: dict[str, int] = {}
        self._filter = FILTER_ALL
        self._sort = "name"

    # ---- Qt model interface ------------------------------------------------

    def rowCount(self, parent: QModelIndex = QModelIndex()) -> int:  # noqa: N802
        if parent.isValid():
            return 0
        return len(self._visible)

    def data(self, index: QModelIndex, role: int = Qt.ItemDataRole.DisplayRole):
        if not index.isValid() or not (0 <= index.row() < len(self._visible)):
            return None
        item = self._visible[index.row()]
        if role == self.ItemRole:
            return item
        if role == self.ThumbRole:
            return item.thumb
        if role == Qt.ItemDataRole.DisplayRole:
            return item.name
        if role == Qt.ItemDataRole.ToolTipRole:
            return item.path
        return None

    # ---- population --------------------------------------------------------

    def set_items(self, items: list[PhotoItem]) -> None:
        self._all = list(items)
        self._by_key = {it.key: it for it in self._all}
        for it in self._all:
            if it.thumb is not None:
                it.state = "ready"
        self.rebuild()

    def items(self) -> list[PhotoItem]:
        return list(self._all)

    def count(self) -> int:
        return len(self._all)

    def visible_count(self) -> int:
        return len(self._visible)

    # ---- filtering / sorting ----------------------------------------------

    @property
    def filter_mode(self) -> str:
        return self._filter

    @property
    def sort_mode(self) -> str:
        return self._sort

    def set_filter(self, mode: str) -> None:
        if mode == self._filter:
            return
        self._filter = mode
        self.rebuild()

    def set_sort(self, mode: str) -> None:
        if mode == self._sort:
            return
        self._sort = mode
        self.rebuild()

    def matches(self, item: PhotoItem) -> bool:
        f = self._filter
        if f == FILTER_ALL:
            return True
        if f == FILTER_RAW:
            # Sensor RAW formats plus TIFF (DNG is a TIFF variant; TIFF
            # scans/exports are the other files culled alongside RAW).
            ext = os.path.splitext(item.path)[1].lower()
            return config.is_raw(item.path) or ext in (".tif", ".tiff")
        if f in FILTER_STARS:
            return item.rating >= FILTER_STARS[f]
        if f == FILTER_RATED:
            return item.rating > 0
        if f == FILTER_PICK:
            return item.flag == "pick"
        if f == FILTER_REJECT:
            return item.flag == "reject"
        if f == FILTER_UNFLAGGED:
            return item.flag == ""
        return True

    def rebuild(self) -> None:
        visible = [it for it in self._all if self.matches(it)]
        if self._sort == "name":
            visible.sort(key=lambda it: _natural_key(it.name))
        elif self._sort == "date":
            visible.sort(key=lambda it: (-it.mtime, _natural_key(it.name)))
        elif self._sort == "size":
            visible.sort(key=lambda it: (-it.size, _natural_key(it.name)))
        elif self._sort == "rating":
            visible.sort(key=lambda it: (-it.rating, _natural_key(it.name)))
        self.beginResetModel()
        self._visible = visible
        self._row_by_key = {it.key: i for i, it in enumerate(visible)}
        self.endResetModel()
        self.viewReset.emit()
        self.countsChanged.emit()

    # ---- lookup ------------------------------------------------------------

    def item_at(self, row: int) -> PhotoItem | None:
        if 0 <= row < len(self._visible):
            return self._visible[row]
        return None

    def row_for_path(self, path: str) -> int:
        return self._row_by_key.get(os.path.normcase(path), -1)

    def item_for_path(self, path: str) -> PhotoItem | None:
        return self._by_key.get(os.path.normcase(path))

    # ---- updates -----------------------------------------------------------

    def _notify_item(self, item: PhotoItem, roles: list[int]) -> None:
        row = self._row_by_key.get(item.key, -1)
        if row >= 0:
            idx = self.index(row, 0)
            self.dataChanged.emit(idx, idx, roles)

    def update_thumb(self, path: str, image: QImage) -> None:
        item = self.item_for_path(path)
        if item is None:
            return
        item.thumb = image
        item.state = "ready"
        item.error = ""
        self._notify_item(item, [self.ItemRole, self.ThumbRole])

    def update_failed(self, path: str, message: str) -> None:
        item = self.item_for_path(path)
        if item is None:
            return
        item.state = "failed"
        item.error = message
        self._notify_item(item, [self.ItemRole, self.ThumbRole])

    def set_rating(self, path: str, rating: int) -> bool:
        """Set 0..5 stars. Returns False if the item was filtered out."""
        item = self.item_for_path(path)
        if item is None:
            return False
        rating = max(0, min(5, int(rating)))
        if rating == item.rating:
            return self.row_for_path(path) >= 0
        item.rating = rating
        if self._filter != FILTER_ALL and not self.matches(item):
            self.rebuild()
            return False
        self._notify_item(item, [self.ItemRole])
        return True

    def set_flag(self, path: str, flag: str) -> bool:
        """Set '', 'pick' or 'reject'. Returns False if the item was filtered out."""
        item = self.item_for_path(path)
        if item is None:
            return False
        if flag not in ("pick", "reject"):
            flag = ""
        if flag == item.flag:
            return self.row_for_path(path) >= 0
        item.flag = flag
        if self._filter != FILTER_ALL and not self.matches(item):
            self.rebuild()
            return False
        self._notify_item(item, [self.ItemRole])
        return True

    def set_meta(self, path: str, meta: PhotoMeta) -> None:
        item = self.item_for_path(path)
        if item is None:
            return
        item.meta = meta
        self._notify_item(item, [self.ItemRole])

    def set_thumb_loading(self, path: str) -> None:
        item = self.item_for_path(path)
        if item is not None and item.state == "pending":
            item.state = "loading"
            self._notify_item(item, [self.ItemRole])
