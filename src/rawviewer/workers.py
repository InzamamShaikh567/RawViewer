"""Background task infrastructure (QThreadPool based, native threads)."""

from __future__ import annotations

import os
import threading

from PySide6.QtCore import QObject, QRunnable, QThreadPool, Signal
from PySide6.QtGui import QImage

from . import cache, decoder, export as export_mod, metadata


class _ThumbTask(QRunnable):
    def __init__(self, w: "Workers", path: str, gen: int, mtime: float, size: int):
        super().__init__()
        self.setAutoDelete(True)
        self._w = w
        self._path = path
        self._gen = gen
        self._mtime = mtime
        self._size = size

    def run(self) -> None:
        w = self._w
        if w.generation != self._gen:
            return
        try:
            key = cache.cache_key(self._path, self._mtime, self._size)
            img: QImage | None = cache.load_thumb(key)
            if img is None:
                data, img = decoder.make_thumbnail(self._path)
                cache.store_thumb(key, data)
        except Exception as exc:
            if w.generation == self._gen:
                w.thumb_failed.emit(self._path, f"{type(exc).__name__}: {exc}")
            return
        if w.generation == self._gen:
            w.thumb_ready.emit(self._path, img)


class _PreviewTask(QRunnable):
    def __init__(self, w: "Workers", path: str, gen: int, source: str):
        super().__init__()
        self.setAutoDelete(True)
        self._w = w
        self._path = path
        self._gen = gen
        self._source = source

    def run(self) -> None:
        try:
            result = decoder.decode_preview(self._path, source=self._source)
        except Exception as exc:
            self._w.preview_failed.emit(self._path, self._gen, f"{type(exc).__name__}: {exc}")
            return
        self._w.preview_ready.emit(self._path, self._gen, result)


class _FullTask(QRunnable):
    def __init__(self, w: "Workers", path: str, gen: int):
        super().__init__()
        self.setAutoDelete(True)
        self._w = w
        self._path = path
        self._gen = gen

    def run(self) -> None:
        import time
        t0 = time.perf_counter()
        try:
            img = decoder.decode_full(self._path)
        except Exception as exc:
            self._w.full_failed.emit(self._path, self._gen, f"{type(exc).__name__}: {exc}")
            return
        self._w.full_ready.emit(self._path, self._gen, img, (time.perf_counter() - t0) * 1000.0)


class _MetaTask(QRunnable):
    def __init__(self, w: "Workers", path: str):
        super().__init__()
        self.setAutoDelete(True)
        self._w = w
        self._path = path

    def run(self) -> None:
        meta = metadata.read_metadata(self._path)
        self._w.meta_ready.emit(self._path, meta)


class _ExportTask(QRunnable):
    def __init__(self, w: "Workers", jobs: list[tuple[str, export_mod.ExportOptions]],
                 cancel: threading.Event):
        super().__init__()
        self.setAutoDelete(True)
        self._w = w
        self._jobs = jobs
        self._cancel = cancel

    def run(self) -> None:
        results = []
        total = len(self._jobs)
        for i, (src, opts) in enumerate(self._jobs):
            if self._cancel.is_set():
                self._w.export_finished.emit(results, True)
                return
            res = export_mod.export_one(src, opts, self._cancel)
            results.append(res)
            self._w.export_progress.emit(i + 1, total, res.dst or src, res.ok, res.error)
        self._w.export_finished.emit(results, False)


class Workers(QObject):
    """Owns the thread pools and re-emits worker results on the GUI thread."""

    thumb_ready = Signal(str, QImage)
    thumb_failed = Signal(str, str)
    preview_ready = Signal(str, int, object)
    preview_failed = Signal(str, int, str)
    full_ready = Signal(str, int, object, float)
    full_failed = Signal(str, int, str)
    meta_ready = Signal(str, object)
    export_progress = Signal(int, int, str, bool, str)
    export_finished = Signal(object, bool)

    def __init__(self, parent: QObject | None = None):
        super().__init__(parent)
        self.generation = 0
        self._thumb_pool = QThreadPool(self)
        self._thumb_pool.setMaxThreadCount(max(2, min(6, os.cpu_count() or 4)))
        self._preview_pool = QThreadPool(self)
        self._preview_pool.setMaxThreadCount(2)
        self._aux_pool = QThreadPool(self)
        self._aux_pool.setMaxThreadCount(2)
        self._export_pool = QThreadPool(self)
        self._export_pool.setMaxThreadCount(1)

    # ---- generation / cancellation ----------------------------------------

    def new_generation(self) -> int:
        """Invalidate all queued thumbnail work (used when the folder changes)."""
        self.generation += 1
        self._thumb_pool.clear()
        return self.generation

    # ---- requests ----------------------------------------------------------

    def request_thumb(self, item, gen: int) -> None:
        self._thumb_pool.start(_ThumbTask(self, item.path, gen, item.mtime, item.size))

    def request_preview(self, path: str, gen: int, source: str = "raw") -> None:
        self._preview_pool.start(_PreviewTask(self, path, gen, source))

    def request_full(self, path: str, gen: int) -> None:
        self._aux_pool.start(_FullTask(self, path, gen))

    def request_meta(self, path: str) -> None:
        self._aux_pool.start(_MetaTask(self, path))

    def start_export(self, jobs: list[tuple[str, export_mod.ExportOptions]]) -> threading.Event:
        cancel = threading.Event()
        self._export_pool.start(_ExportTask(self, jobs, cancel))
        return cancel

    def wait_for_idle(self, timeout_ms: int = 30000) -> bool:
        ok = True
        for pool in (self._thumb_pool, self._preview_pool, self._aux_pool):
            ok = pool.waitForDone(timeout_ms) and ok
        return ok
