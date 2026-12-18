"""Application entry point for RawViewer."""

from __future__ import annotations

import argparse
import os
import sys

from . import __version__, config


def _make_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(prog="rawviewer", description="RawViewer — offline RAW culling viewer")
    p.add_argument("path", nargs="?", help="folder (or photo) to open")
    p.add_argument("--version", action="store_true", help="show version and exit")
    # Hidden automated GUI smoke test used by the build:
    p.add_argument("--selftest", nargs=2, metavar=("FOLDER", "OUTDIR"), help=argparse.SUPPRESS)
    return p


def _ensure_fonts() -> None:
    """Load Segoe UI from the Windows Fonts folder if Qt found no fonts.

    On a normal Windows desktop Qt enumerates system fonts automatically.
    This covers offscreen/headless runs and unusually stripped installs.
    """
    try:
        from PySide6.QtGui import QFontDatabase

        families = [f.casefold() for f in QFontDatabase.families()]
        if "segoe ui" in families:
            return
        fonts_dir = os.path.join(os.environ.get("WINDIR", r"C:\Windows"), "Fonts")
        for name in ("segoeui.ttf", "segoeuib.ttf", "segoeuil.ttf", "seguisb.ttf", "consola.ttf", "consolab.ttf"):
            p = os.path.join(fonts_dir, name)
            if os.path.isfile(p):
                QFontDatabase.addApplicationFont(p)
    except Exception:
        pass


def main(argv: list[str] | None = None) -> int:
    args = _make_parser().parse_args(argv)
    if args.version:
        print(f"{config.APP_NAME} {__version__}")
        return 0

    # Imported lazily so --version / --help stay instant.
    from PySide6.QtCore import QCoreApplication, Qt, QTimer
    from PySide6.QtGui import QColor, QPalette
    from PySide6.QtWidgets import QApplication

    from . import theme
    from .ui.main_window import MainWindow

    QCoreApplication.setOrganizationName(config.ORG_NAME)
    QCoreApplication.setApplicationName(config.APP_NAME)
    QCoreApplication.setApplicationVersion(__version__)
    QApplication.setHighDpiScaleFactorRoundingPolicy(Qt.HighDpiScaleFactorRoundingPolicy.PassThrough)

    app = QApplication(sys.argv[:1] if argv is None else [sys.argv[0]])
    app.setApplicationDisplayName(config.APP_TITLE)
    app.setStyle("Fusion")
    pal = QPalette()
    pal.setColor(QPalette.ColorRole.Window, QColor(theme.PANEL))
    pal.setColor(QPalette.ColorRole.WindowText, QColor(theme.TEXT))
    pal.setColor(QPalette.ColorRole.Base, QColor(theme.BG))
    pal.setColor(QPalette.ColorRole.Text, QColor(theme.TEXT))
    pal.setColor(QPalette.ColorRole.Button, QColor(theme.ELEV))
    pal.setColor(QPalette.ColorRole.ButtonText, QColor(theme.TEXT))
    pal.setColor(QPalette.ColorRole.Highlight, QColor(theme.ACCENT))
    pal.setColor(QPalette.ColorRole.HighlightedText, QColor("#1a1208"))
    pal.setColor(QPalette.ColorRole.ToolTipBase, QColor(theme.ELEV))
    pal.setColor(QPalette.ColorRole.ToolTipText, QColor(theme.TEXT))
    app.setPalette(pal)
    app.setFont(theme.default_font())
    app.setStyleSheet(theme.QSS)
    app.setWindowIcon(theme.make_app_icon())
    _ensure_fonts()

    win = MainWindow()
    win.show()

    if args.path:
        QTimer.singleShot(0, lambda: win.open_path(args.path))

    if args.selftest:
        folder, outdir = args.selftest
        QTimer.singleShot(0, lambda: _run_selftest(win, folder, outdir))

    return app.exec()


def _run_selftest(win, folder: str, outdir: str) -> None:
    """Drive the real GUI end-to-end offscreen/screen and write screenshots + report."""
    import json
    import time
    from pathlib import Path

    from PySide6.QtCore import QTimer
    from PySide6.QtWidgets import QApplication

    from .export import ExportOptions, export_one

    out = Path(outdir)
    out.mkdir(parents=True, exist_ok=True)
    state = {"stage": 0, "t0": time.time()}
    report: dict = {"folder": os.path.abspath(folder), "stages": {}}
    win.open_folder(os.path.abspath(folder))

    def finish(stage: int) -> None:
        state["stage"] = stage
        state["t0"] = time.time()

    def tick() -> None:
        elapsed = time.time() - state["t0"]
        stage = state["stage"]

        if stage == 0:
            items = win.model.items()
            done = bool(items) and all(it.state in ("ready", "failed") for it in items)
            if done or elapsed > 25:
                win.grab().save(str(out / "01_grid.png"))
                report["stages"]["grid"] = {
                    "items": len(items),
                    "thumbs_ok": sum(1 for it in items if it.state == "ready"),
                    "failed": [it.name for it in items if it.state == "failed"],
                    "wait_s": round(elapsed, 2),
                }
                win._set_mode("loupe")
                finish(1)
        elif stage == 1:
            ready = win.viewer.has_image() or bool(win.viewer._error)
            if ready and elapsed > 0.7 or elapsed > 25:
                win.grab().save(str(out / "02_loupe.png"))
                res = win._current_preview
                report["stages"]["loupe"] = {
                    "has_image": win.viewer.has_image(),
                    "source": res.source if res else None,
                    "elapsed_ms": round(res.elapsed_ms, 1) if res else None,
                    "preview_size": [res.preview_width, res.preview_height] if res else None,
                    "native_size": [res.native_width, res.native_height] if res else None,
                    "hist_mode": res.hist_mode if res else None,
                    "clip_hi": round(res.clip_hi, 5) if res else None,
                    "clip_lo": round(res.clip_lo, 5) if res else None,
                    "error": win.viewer._error,
                }
                win._toggle_clipping()
                win.adjust_panel.row_ev.value.setValue(70)
                win.adjust_panel.row_shadows.value.setValue(30)
                win.adjust_panel.row_hl.value.setValue(60)
                finish(2)
        elif stage == 2:
            if elapsed > 0.5:
                win.grab().save(str(out / "03_analysis.png"))
                report["stages"]["analysis"] = {
                    "clipping_on": win.viewer._show_clipping,
                    "histogram_on": win.viewer._show_hist,
                    "adjustments": win.adjust.summary(),
                    "warn_hi": round(getattr(win.viewer, "_clip_hi_px", 0.0), 5),
                    "warn_lo": round(getattr(win.viewer, "_clip_lo_px", 0.0), 5),
                }
                exp = export_one(
                    win.current_path,
                    ExportOptions(quality=92, max_dim=0, source="preview",
                                  suffix="_selftest", out_dir=str(out),
                                  adjustments=win.adjust),
                )
                report["stages"]["export"] = {
                    "ok": exp.ok, "dst": exp.dst, "width": exp.width, "height": exp.height,
                    "bytes": exp.nbytes, "ms": round(exp.elapsed_ms, 1), "error": exp.error,
                }
                finish(3)
        elif stage == 3:
            if elapsed > 0.4:
                report["done"] = True
                (out / "report.json").write_text(json.dumps(report, indent=2), encoding="utf-8")
                finish(4)
                win.close()
                QApplication.instance().quit()
                return

        QTimer.singleShot(100, tick)

    QTimer.singleShot(200, tick)


if __name__ == "__main__":
    raise SystemExit(main())
