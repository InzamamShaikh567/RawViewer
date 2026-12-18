"""UI widget behavior tests (offscreen Qt)."""

from __future__ import annotations

from PySide6.QtCore import Qt
from PySide6.QtTest import QTest


def test_slider_double_click_resets_to_default(qapp):
    from rawviewer.ui.adjust_panel import AdjustPanel

    panel = AdjustPanel()
    panel.show()
    panel.row_ev.value.setValue(70)
    panel.row_shadows.value.setValue(40)
    assert panel.adjustments().ev == 0.7

    QTest.mouseDClick(panel.row_ev.value, Qt.MouseButton.LeftButton)
    assert panel.row_ev.value.value() == 0
    assert panel.adjustments().ev == 0.0

    QTest.mouseDClick(panel.row_shadows.value, Qt.MouseButton.LeftButton)
    assert panel.adjustments().shadows == 0.0
    panel.close()


def test_elided_label_elides_to_available_width(qapp):
    from rawviewer.ui.widgets import ElidedLabel

    full = "a-very-long-folder-name-that-cannot-fit-in-a-narrow-bar"
    lbl = ElidedLabel(full, mode=Qt.TextElideMode.ElideMiddle)
    lbl.show()
    lbl.resize(90, 24)
    qapp.processEvents()
    assert lbl.text() != full
    assert "…" in lbl.text()
    assert lbl.fullText() == full

    lbl.resize(2000, 24)
    qapp.processEvents()
    assert lbl.text() == full
    lbl.close()


def _isolate_settings(monkeypatch, tmp_path):
    """Keep QSettings inside tmp_path instead of the real Windows registry."""
    from PySide6.QtCore import QSettings

    import rawviewer.ui.main_window as mw

    ini = str(tmp_path / "settings.ini")
    monkeypatch.setattr(
        mw, "QSettings", lambda *a, **k: QSettings(ini, QSettings.Format.IniFormat)
    )


def test_open_path_file_opens_loupe_but_folder_opens_grid(qapp, tmp_path, monkeypatch):
    from rawviewer.ui.main_window import MainWindow

    _isolate_settings(monkeypatch, tmp_path)

    a = tmp_path / "a.dng"
    b = tmp_path / "b.dng"
    a.write_bytes(b"")
    b.write_bytes(b"")

    win = MainWindow()
    try:
        # No background decoding needed to exercise launch-mode routing.
        monkeypatch.setattr(win.workers, "request_thumb", lambda *args, **kwargs: None)
        monkeypatch.setattr(win.workers, "request_preview", lambda *args, **kwargs: None)
        monkeypatch.setattr(win.workers, "request_meta", lambda *args, **kwargs: None)
        monkeypatch.setattr(win.workers, "request_full", lambda *args, **kwargs: None)

        # "Open with RawViewer" on a single photo: loupe on that photo, its
        # folder loaded behind it (filmstrip / Esc back to grid).
        win.open_path(str(b))
        qapp.processEvents()
        assert win.mode == "loupe"
        assert win.stack.currentIndex() == 1
        assert win.current_path == str(b)
        assert win.folder == str(tmp_path)

        # Opening a folder stays in the gallery grid.
        win.open_path(str(tmp_path))
        qapp.processEvents()
        assert win.mode == "grid"
        assert win.stack.currentIndex() == 0

        # A file passed straight to open_folder behaves the same.
        win.open_folder(str(tmp_path), select_file=str(a))
        qapp.processEvents()
        assert win.mode == "loupe"
        assert win.current_path == str(a)

        # An unsupported file is not in the model: fall back to its folder grid.
        txt = tmp_path / "notes.txt"
        txt.write_text("hi", encoding="utf-8")
        win.open_path(str(txt))
        qapp.processEvents()
        assert win.mode == "grid"
    finally:
        win.close()


def _stubbed_window(tmp_path, monkeypatch):
    """MainWindow over a.dng/b.dng in tmp_path, with decoding stubbed out.

    Returns (win, full_calls) where full_calls records workers.request_full
    paths. Tests drive _on_full_ready/_on_full_failed directly with a dummy
    QImage instead of running LibRaw.
    """
    from rawviewer.ui.main_window import MainWindow

    _isolate_settings(monkeypatch, tmp_path)

    for name in ("a.dng", "b.dng"):
        (tmp_path / name).write_bytes(b"")

    win = MainWindow()
    full_calls: list[str] = []
    monkeypatch.setattr(win.workers, "request_thumb", lambda *a, **k: None)
    monkeypatch.setattr(win.workers, "request_preview", lambda *a, **k: None)
    monkeypatch.setattr(win.workers, "request_meta", lambda *a, **k: None)
    monkeypatch.setattr(
        win.workers, "request_full", lambda path, gen, *a, **k: full_calls.append(path)
    )
    return win, full_calls


def _dummy_image():
    from PySide6.QtGui import QImage

    return QImage(4, 4, QImage.Format.Format_RGB888)


def _preview(w, h, source="render-half", requested_source=""):
    from PySide6.QtGui import QImage

    from rawviewer.decoder import PreviewResult

    img = QImage(w, h, QImage.Format.Format_RGB888)
    img.fill(0)
    return PreviewResult(
        image=img, source=source,
        requested_source=requested_source,
        preview_width=w, preview_height=h, native_width=w * 2,
        native_height=h * 2, elapsed_ms=1.0, hist=None, hist_mode="",
        clip_hi=0.0, clip_lo=0.0,
    )


def test_session_zoom_and_adjustments_remembered_per_photo(qapp, tmp_path, monkeypatch):
    """Zoom level/position and slider values are remembered PER PHOTO."""
    from PySide6.QtCore import QPointF

    win, _ = _stubbed_window(tmp_path, monkeypatch)
    a, b = str(tmp_path / "a.dng"), str(tmp_path / "b.dng")
    v = win.viewer

    try:
        win.resize(1000, 800)
        win.open_path(a)
        qapp.processEvents()
        win._on_preview_ready(a, win._gen, _preview(1600, 1200))
        qapp.processEvents()

        # --- photo A: wheel zoom at an off-centre anchor, panned ----------
        v.zoom_at(QPointF(300, 200), 1.5)
        v.zoom_at(QPointF(300, 200), 1.5)
        v._pan = QPointF(v._pan.x() + 77, v._pan.y() - 45)
        v._clamp_pan()
        v.zoomChanged.emit()  # pans emit this in the real mouse handler
        a_scale, a_pan = v._scale, QPointF(v._pan)
        a_state = v.view_state()
        win.adjust_panel.row_ev.value.setValue(70)
        win.adjust_panel.row_shadows.value.setValue(40)
        win.adjust_panel.row_hl.value.setValue(-30)

        # --- photo B: untouched -> opens at Fit, no adjustments -----------
        win._step(1)
        qapp.processEvents()
        assert win.adjust_panel.row_ev.value.value() == 0
        assert not win.adjust.active()
        win._on_preview_ready(b, win._gen, _preview(3200, 2400))
        qapp.processEvents()
        assert v.is_fit()
        win.adjust_panel.row_ev.value.setValue(-30)
        win.adjust_panel.row_temp.value.setValue(25)

        # --- back to photo A: its own zoom, pan and sliders return --------
        win._step(-1)
        qapp.processEvents()
        assert win.adjust_panel.row_ev.value.value() == 70
        assert win.adjust_panel.row_shadows.value.value() == 40
        assert win.adjust_panel.row_hl.value.value() == -30
        assert win.adjust.active() and win.adjust.ev == 0.7
        assert not v.is_fit()
        assert abs(v._scale - a_scale) < 1e-6
        assert abs(v._pan.x() - a_pan.x()) < 1e-6
        assert abs(v._pan.y() - a_pan.y()) < 1e-6
        st = v.view_state()
        assert abs(st[1] - a_state[1]) < 1e-6
        assert abs(st[2] - a_state[2]) < 1e-6 and abs(st[3] - a_state[3]) < 1e-6

        # --- photo B keeps its own values and Fit view --------------------
        win._step(1)
        qapp.processEvents()
        assert win.adjust_panel.row_ev.value.value() == -30
        assert win.adjust_panel.row_temp.value.value() == 25
        assert v.is_fit()

        # Reset on B must not touch A.
        win.adjust_panel.btn_reset.click()
        qapp.processEvents()
        assert win.adjust_panel.row_ev.value.value() == 0
        win._step(-1)
        qapp.processEvents()
        assert win.adjust_panel.row_ev.value.value() == 70

        # Fresh session forgets everything.
        win2, _ = _stubbed_window(tmp_path, monkeypatch)
        try:
            assert win2._zoom_state == {} and win2._adjust_state == {}
            win2.open_path(a)
            qapp.processEvents()
            assert not win2.adjust.active()
        finally:
            win2.close()
    finally:
        win.close()


def test_zoom_survives_grid_toggle_and_grid_selection_bounce(qapp, tmp_path, monkeypatch):
    """Toggling grid<->loupe or clicking around in the grid must not lose
    or cross-contaminate the per-photo zoom/pan state."""
    from PySide6.QtCore import QPointF

    win, _ = _stubbed_window(tmp_path, monkeypatch)
    a, b = str(tmp_path / "a.dng"), str(tmp_path / "b.dng")
    v = win.viewer

    try:
        win.resize(1000, 800)
        win.open_path(a)
        qapp.processEvents()
        win._on_preview_ready(a, win._gen, _preview(1600, 1200))
        qapp.processEvents()

        v.zoom_at(QPointF(250, 180), 1.5)
        v._pan = QPointF(v._pan.x() + 40, v._pan.y() - 30)
        v._clamp_pan()
        v.zoomChanged.emit()
        a_scale, a_pan = v._scale, QPointF(v._pan)
        win.adjust_panel.row_ev.value.setValue(50)

        # Same photo, grid then back to loupe: zoom/pan must be unchanged.
        win._set_mode("grid")
        qapp.processEvents()
        win._set_mode("loupe")
        qapp.processEvents()
        assert not v.is_fit()
        assert abs(v._scale - a_scale) < 1e-6
        assert abs(v._pan.x() - a_pan.x()) < 1e-6
        assert abs(v._pan.y() - a_pan.y()) < 1e-6
        assert win.adjust_panel.row_ev.value.value() == 50

        # Bounce selection A -> B -> A -> B inside the grid. The viewer never
        # displayed B there, so B must stay untouched (Fit).
        win._set_mode("grid")
        qapp.processEvents()
        win._step(1)   # select B in grid
        qapp.processEvents()
        assert win._zoom_state.get(b) is None
        win._step(-1)  # select A in grid
        win._step(1)   # select B in grid again
        qapp.processEvents()
        assert win._zoom_state.get(b) is None
        assert win.adjust_panel.row_ev.value.value() == 0

        # Enter loupe on B: Fit, no adjustments.
        win._set_mode("loupe")
        qapp.processEvents()
        win._on_preview_ready(b, win._gen, _preview(3200, 2400))
        qapp.processEvents()
        assert v.is_fit()
        assert not win.adjust.active()

        # Back to A: its zoom and adjustments are still intact.
        win._step(-1)
        qapp.processEvents()
        assert not v.is_fit()
        assert abs(v._scale - a_scale) < 1e-6
        assert abs(v._pan.x() - a_pan.x()) < 1e-6
        assert win.adjust_panel.row_ev.value.value() == 50
    finally:
        win.close()


def test_zoom_framing_survives_resize_and_full_render_swap(qapp, tmp_path, monkeypatch):
    """The stored (fit, rel, cx, cy) framing is independent of widget size
    and of preview vs full-render resolution."""
    from PySide6.QtCore import QPointF

    win, _ = _stubbed_window(tmp_path, monkeypatch)
    a = str(tmp_path / "a.dng")
    v = win.viewer

    try:
        win.resize(1000, 800)
        win.open_path(a)
        qapp.processEvents()
        win._on_preview_ready(a, win._gen, _preview(1600, 1200))
        qapp.processEvents()

        v.zoom_at(QPointF(260, 190), 1.5)
        v._pan = QPointF(v._pan.x() + 60, v._pan.y() - 35)
        v._clamp_pan()
        v.zoomChanged.emit()
        before = v.view_state()
        assert before[0] is False

        # Simulate a viewport resize and restore: framing fractions stay put.
        old_size = v.size()
        v.resize(int(old_size.width() * 0.8), int(old_size.height() * 0.8))
        qapp.processEvents()
        v.apply_view_state(before)
        after = v.view_state()
        assert abs(after[1] - before[1]) < 1e-6
        assert abs(after[2] - before[2]) < 1e-6
        assert abs(after[3] - before[3]) < 1e-6

        # Toggling full render preserves the same framing on the 2x image.
        full = _preview(3200, 2400).image
        win._toggle_full_render()
        win._on_full_ready(a, win._gen, full, 10.0)
        qapp.processEvents()
        during = v.view_state()
        assert abs(during[1] - before[1]) < 1e-3
        assert abs(during[2] - before[2]) < 1e-3
        assert abs(during[3] - before[3]) < 1e-3
        # The full image is wider in pixels, so its absolute scale is smaller.
        assert v._scale < 1.0

        # Toggling full render off restores the preview with the same framing.
        win._toggle_full_render()
        qapp.processEvents()
        off = v.view_state()
        assert abs(off[1] - before[1]) < 1e-3
        assert abs(off[2] - before[2]) < 1e-3
        assert abs(off[3] - before[3]) < 1e-3
    finally:
        win.close()


def test_adjusted_preview_is_cached_across_photo_switches(qapp, tmp_path, monkeypatch):
    """Revisiting a photo with slider settings must not recompute the
    adjustment (and leaving it must not adjust the outgoing image)."""
    from rawviewer import adjustments as adj_mod

    win, _ = _stubbed_window(tmp_path, monkeypatch)
    a, b = str(tmp_path / "a.dng"), str(tmp_path / "b.dng")
    original_apply = adj_mod.apply_to_qimage
    calls: list[tuple[int, int]] = []

    def counting_apply(img, adj):
        calls.append((img.width(), img.height()))
        return original_apply(img, adj)

    monkeypatch.setattr(adj_mod, "apply_to_qimage", counting_apply)

    try:
        win.resize(1000, 800)
        win.open_path(a)
        qapp.processEvents()
        win._on_preview_ready(a, win._gen, _preview(1600, 1200))
        qapp.processEvents()

        # Adjusting A applies per changed slider value (shadow + exposure).
        win.adjust_panel.row_shadows.value.setValue(100)
        win.adjust_panel.row_ev.value.setValue(50)
        qapp.processEvents()
        initial_calls = len(calls)
        assert initial_calls == 2
        assert win.viewer._image is not None

        # Switch to B (no adjustments): no numpy work on B or on A's old image.
        win._step(1)
        qapp.processEvents()
        win._on_preview_ready(b, win._gen, _preview(3200, 2400))
        qapp.processEvents()
        assert len(calls) == initial_calls

        # Back to A: adjusted image comes from the cache -> no new work.
        win._step(-1)
        qapp.processEvents()
        assert len(calls) == initial_calls
        assert win.adjust.ev == 0.5 and win.adjust.shadows == 100.0
        assert win.viewer._image is not None

        # Changing a slider again computes once; coming back reuses it.
        win.adjust_panel.row_shadows.value.setValue(80)
        qapp.processEvents()
        assert len(calls) == initial_calls + 1
        win._step(1)
        qapp.processEvents()
        win._step(-1)
        qapp.processEvents()
        assert len(calls) == initial_calls + 1
    finally:
        win.close()


def test_full_render_remembered_per_photo_until_toggled_off(qapp, tmp_path, monkeypatch):
    win, full_calls = _stubbed_window(tmp_path, monkeypatch)
    a, b = str(tmp_path / "a.dng"), str(tmp_path / "b.dng")
    try:
        win.open_path(a)
        qapp.processEvents()
        assert win.mode == "loupe" and win.current_path == a

        # R on a: remembered, render requested, then shown once ready.
        win._toggle_full_render()
        assert a in win._full_paths
        assert full_calls == [a]
        win._on_full_ready(a, win._gen, _dummy_image(), 42.0)
        assert win.viewer._status_chip.startswith("full LibRaw render")

        # Switch to b (never toggled): half preview, not full.
        win._step(1)
        qapp.processEvents()
        assert win.current_path == b
        assert b not in win._full_paths
        assert not win.viewer._status_chip.startswith("full LibRaw render")

        # Back to a: full again, from cache, without re-rendering.
        win._step(-1)
        qapp.processEvents()
        assert win.current_path == a
        assert a in win._full_paths
        assert win.viewer._status_chip.startswith("full LibRaw render")
        assert full_calls == [a]

        # R again on a forgets it: leaving and returning shows the preview.
        win._toggle_full_render()
        assert a not in win._full_paths
        win._step(1)
        win._step(-1)
        qapp.processEvents()
        assert win.current_path == a
        assert not win.viewer._status_chip.startswith("full LibRaw render")

        # A failed full render is not remembered either.
        win._step(1)
        win._toggle_full_render()
        assert b in win._full_paths
        win._on_full_failed(b, win._gen, "boom")
        assert b not in win._full_paths
    finally:
        win.close()


def test_full_render_intent_survives_cache_eviction_and_folder_switch(qapp, tmp_path, monkeypatch):
    win, full_calls = _stubbed_window(tmp_path, monkeypatch)
    a, b = str(tmp_path / "a.dng"), str(tmp_path / "b.dng")
    try:
        win.open_path(a)
        qapp.processEvents()
        win._toggle_full_render()
        win._on_full_ready(a, win._gen, _dummy_image(), 42.0)
        assert a in win._full_cache

        # Evict a's image from the bounded (3-entry) full cache by storing
        # three others. The *choice* must still be remembered.
        for name in ("x.dng", "y.dng", "z.dng"):
            win._store_full(str(tmp_path / name), _dummy_image(), 1.0)
        assert a not in win._full_cache
        assert a in win._full_paths

        # Returning to a re-requests the full render automatically.
        before = full_calls.count(a)
        win._step(1)
        win._step(-1)
        qapp.processEvents()
        assert a in win._full_paths
        assert full_calls.count(a) == before + 1
        win._on_full_ready(a, win._gen, _dummy_image(), 42.0)
        assert win.viewer._status_chip.startswith("full LibRaw render")

        # Remembered across folder switches within the same app session...
        win.open_folder(str(tmp_path))
        assert win.mode == "grid"
        win.open_path(a)
        qapp.processEvents()
        assert win.mode == "loupe" and win.current_path == a
        assert a in win._full_paths
        assert win.viewer._status_chip.startswith("full LibRaw render")
    finally:
        win.close()

    # ...but not across app restarts: a fresh window starts at half render.
    win2, _ = _stubbed_window(tmp_path, monkeypatch)
    try:
        assert win2._full_paths == set()
        win2.open_path(a)
        qapp.processEvents()
        assert a not in win2._full_paths
        assert not win2.viewer._status_chip.startswith("full LibRaw render")
        assert b not in win2._full_paths
    finally:
        win2.close()


def test_embedded_preview_fallback_does_not_stick_loading(qapp, tmp_path, monkeypatch):
    """A DNG with no embedded JPEG falls back to a half render while the
    embedded source was requested; it must still display and leave loading."""
    win, _ = _stubbed_window(tmp_path, monkeypatch)
    a = str(tmp_path / "a.dng")
    try:
        win.open_path(a)
        qapp.processEvents()
        win._on_preview_ready(a, win._gen, _preview(1600, 1200))
        qapp.processEvents()

        win._toggle_preview_source()  # raw -> embedded
        assert win._preview_source == "embedded"
        assert (a, "embedded") in win._pending_preview

        # Decoder falls back to the half render for this embedded request.
        win._on_preview_ready(
            a, win._gen,
            _preview(800, 600, source="render-half", requested_source="embedded"),
        )
        qapp.processEvents()
        assert (a, "embedded") not in win._pending_preview
        assert (a, "embedded") in win._preview_cache
        assert win.viewer._loading is False
        assert win.viewer.has_image()
        assert win._current_preview is not None
        assert win._current_preview.source == "render-half"
        assert "half-size render" in win.viewer._status_chip

        # Revisiting the photo uses the cached fallback (no new pending load).
        win._step(1)
        win._step(-1)
        qapp.processEvents()
        assert (a, "embedded") not in win._pending_preview
        assert win.viewer._loading is False
        assert win.viewer.has_image()
    finally:
        win.close()


def test_preview_source_toggle_exits_full_render(qapp, tmp_path, monkeypatch):
    """Y must switch RAW <-> embedded even while a full render is displayed."""
    win, full_calls = _stubbed_window(tmp_path, monkeypatch)
    a = str(tmp_path / "a.dng")
    try:
        win.open_path(a)
        qapp.processEvents()
        win._on_preview_ready(a, win._gen, _preview(1600, 1200))
        qapp.processEvents()

        # Show a full-resolution render.
        win._toggle_full_render()
        win._on_full_ready(a, win._gen, _dummy_image(), 20.0)
        qapp.processEvents()
        assert a in win._full_paths
        assert win.viewer._status_chip.startswith("full LibRaw render")

        # Y while on full render: leaves full render and opens the embedded
        # preview path (the full render must not cover it when it arrives).
        win._toggle_preview_source()
        assert win._preview_source == "embedded"
        assert a not in win._full_paths
        qapp.processEvents()
        win._on_preview_ready(a, win._gen, _preview(800, 600, source="embedded-jpeg"))
        qapp.processEvents()
        assert win._current_preview is not None
        assert win._current_preview.source == "embedded-jpeg"
        assert not win.viewer._status_chip.startswith("full LibRaw render")
        assert "embedded preview" in win.viewer._status_chip
        # The full render was left, not re-requested.
        assert full_calls == [a]

        # Y again from the embedded preview returns to the half RAW render.
        win._toggle_preview_source()
        assert win._preview_source == "raw"
        assert a not in win._full_paths
        assert not win.viewer._status_chip.startswith("full LibRaw render")
    finally:
        win.close()


def test_topbar_left_controls_uniform_height_and_raw_filter(qapp, tmp_path, monkeypatch):
    from rawviewer.ui.main_window import MainWindow

    _isolate_settings(monkeypatch, tmp_path)

    win = MainWindow()
    try:
        win.show()
        qapp.processEvents()

        # The offscreen platform reports a tiny virtual screen, so the window
        # is clamped far below 1460px and the responsive bar legitimately
        # collapses (hiding the zoom segment). Test the real contract instead:
        # the collapse level is driven by available width vs. layout demand.
        assert win.zoomGroup.isHidden()

        win._set_mode("loupe")
        qapp.processEvents()

        # Give the bar plenty of room and it must expand to the full level,
        # showing the zoom segment with its uniform 34px / 28px heights.
        win._tb_level = 0
        win._topbar_need = lambda: 200  # simulate a very wide window
        win._update_topbar_layout()
        qapp.processEvents()
        assert win.zoomGroup.isVisible()
        assert win.zoomGroup.height() == 34
        assert win.btnFit.height() == 28

        # Left/center controls form one uniform 34px row instead of
        # stretching to the full top-bar height.
        assert win.btnOpen.height() == 34
        assert win.folderLabel.height() == 34
        assert win.btnGrid.parent().height() == 34
        assert win.btnGrid.height() == 28

        # Squeeze it and the zoom segment must collapse away.
        win._tb_level = 0
        win._topbar_need = lambda: 10_000  # simulate a very narrow window
        win._update_topbar_layout()
        qapp.processEvents()
        assert not win.zoomGroup.isVisible()

        # The RAW-only filter is offered in the (unchanged) filter combo.
        idx = win.filterCombo.findData("raw")
        assert idx >= 0
        assert win.filterCombo.itemText(idx) == "All RAW"
    finally:
        win.close()


def test_fullscreen_exit_restores_maximized(qapp, tmp_path):
    from PySide6.QtCore import QSettings

    from rawviewer.ui.main_window import MainWindow

    # Keep the real user settings untouched.
    QSettings.setDefaultFormat(QSettings.Format.IniFormat)
    QSettings.setPath(QSettings.Format.IniFormat, QSettings.Scope.UserScope, str(tmp_path))

    win = MainWindow()
    win.showMaximized()
    qapp.processEvents()
    assert win.isMaximized()

    win._toggle_fullscreen()
    qapp.processEvents()
    assert win.isFullScreen()

    win._toggle_fullscreen()
    qapp.processEvents()
    assert win.isMaximized()
    assert not win.isFullScreen()
    win.close()
