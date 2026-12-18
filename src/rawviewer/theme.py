"""Dark professional photo-tool theme: palette + Qt stylesheet."""

from __future__ import annotations

from PySide6.QtGui import QColor, QFont, QIcon, QPainter, QPainterPath, QPixmap
from PySide6.QtCore import Qt, QRectF, QPointF

BG = "#0d0e11"
BG_DEEP = "#08090b"
PANEL = "#15171c"
PANEL_ALT = "#1a1d23"
ELEV = "#20242c"
ELEV_HOVER = "#282d37"
BORDER = "#252a33"
BORDER_STRONG = "#363d4a"
TEXT = "#e8eaef"
TEXT_DIM = "#98a0ad"
TEXT_FAINT = "#697180"
ACCENT = "#ff9a3c"
ACCENT_HOVER = "#ffb066"
ACCENT_PRESSED = "#e5842a"
ACCENT_DIM = "#7a4a1e"
GREEN = "#3ddc84"
RED = "#ff5f5f"
GOLD = "#ffc94a"
BLUE = "#5aa9ff"

C = {k: QColor(v) for k, v in {
    "BG": BG, "BG_DEEP": BG_DEEP, "PANEL": PANEL, "PANEL_ALT": PANEL_ALT,
    "ELEV": ELEV, "ELEV_HOVER": ELEV_HOVER, "BORDER": BORDER, "BORDER_STRONG": BORDER_STRONG,
    "TEXT": TEXT, "TEXT_DIM": TEXT_DIM, "TEXT_FAINT": TEXT_FAINT, "ACCENT": ACCENT,
    "ACCENT_HOVER": ACCENT_HOVER, "ACCENT_DIM": ACCENT_DIM, "GREEN": GREEN, "RED": RED,
    "GOLD": GOLD, "BLUE": BLUE,
}.items()}


QSS = f"""
* {{
    outline: none;
}}
QWidget {{
    background-color: {BG};
    color: {TEXT};
    font-family: "Segoe UI", "Segoe UI Variable Text", sans-serif;
    font-size: 10pt;
}}
QMainWindow, QDialog {{
    background-color: {BG};
}}
QToolTip {{
    background-color: {ELEV};
    color: {TEXT};
    border: 1px solid {BORDER_STRONG};
    padding: 6px 8px;
    border-radius: 6px;
}}

/* ---------- top bar ---------- */
QFrame#topBar {{
    background-color: {PANEL};
    border-bottom: 1px solid {BORDER};
}}
QLabel#appMark {{
    background-color: {ACCENT};
    color: #17120b;
    font-weight: 800;
    font-size: 9.5pt;
    border-radius: 8px;
    padding: 4px 2px;
}}
QLabel#appName {{
    color: {TEXT};
    font-weight: 600;
    font-size: 11pt;
    padding-right: 2px;
}}
QLabel#folderLabel {{
    color: {TEXT_FAINT};
    font-size: 10pt;
    padding: 5px 10px;
}}
QLabel#folderLabelActive {{
    color: {TEXT};
    font-size: 10pt;
    background-color: {PANEL_ALT};
    border: 1px solid {BORDER};
    border-radius: 7px;
    padding: 4px 10px;
}}
QLabel#countLabel {{
    color: {TEXT_FAINT};
    font-size: 9pt;
}}
QFrame#vsep {{
    background-color: {BORDER};
    max-width: 1px;
    min-width: 1px;
    margin: 10px 4px;
}}

/* ---------- buttons ---------- */
QPushButton {{
    background-color: {ELEV};
    color: {TEXT};
    border: 1px solid {BORDER_STRONG};
    border-radius: 7px;
    padding: 6px 12px;
    font-size: 10pt;
}}
QPushButton:hover {{
    background-color: {ELEV_HOVER};
    border-color: #47505f;
}}
QPushButton:pressed {{
    background-color: #16191f;
}}
QPushButton:checked {{
    background-color: {ACCENT};
    color: #1a1208;
    border-color: {ACCENT};
    font-weight: 600;
}}
QPushButton:disabled {{
    color: {TEXT_FAINT};
    background-color: {PANEL_ALT};
    border-color: {BORDER};
}}
QPushButton#primaryButton {{
    background-color: {ACCENT};
    color: #1a1208;
    border: 1px solid {ACCENT};
    font-weight: 600;
}}
QPushButton#primaryButton:hover {{
    background-color: {ACCENT_HOVER};
    border-color: {ACCENT_HOVER};
}}
QPushButton#primaryButton:pressed {{
    background-color: {ACCENT_PRESSED};
}}
QPushButton#ghostButton {{
    background-color: transparent;
    border: 1px solid transparent;
    color: {TEXT_DIM};
    padding: 6px 10px;
}}
QPushButton#ghostButton:hover {{
    background-color: {ELEV};
    color: {TEXT};
    border-color: {BORDER};
}}
QPushButton#segButton {{
    background-color: transparent;
    border: none;
    color: {TEXT_DIM};
    padding: 5px 10px;
    border-radius: 6px;
}}
QPushButton#segButton:hover {{
    color: {TEXT};
    background-color: {ELEV};
}}
QPushButton#segButton:checked {{
    background-color: {ELEV_HOVER};
    color: {ACCENT};
    font-weight: 600;
}}
QFrame#segGroup {{
    background-color: {PANEL_ALT};
    border: 1px solid {BORDER};
    border-radius: 8px;
}}

/* ---------- combos / inputs ---------- */
QComboBox {{
    background-color: {ELEV};
    color: {TEXT};
    border: 1px solid {BORDER_STRONG};
    border-radius: 7px;
    padding: 4px 8px;
    min-height: 20px;
}}
QComboBox:hover {{
    border-color: #47505f;
}}
QComboBox::drop-down {{
    border: none;
    width: 22px;
}}
QComboBox::down-arrow {{
    image: none;
    border-left: 4px solid transparent;
    border-right: 4px solid transparent;
    border-top: 5px solid {TEXT_DIM};
    margin-right: 8px;
}}
QComboBox QAbstractItemView {{
    background-color: {ELEV};
    color: {TEXT};
    border: 1px solid {BORDER_STRONG};
    selection-background-color: {ACCENT};
    selection-color: #1a1208;
    padding: 4px;
    outline: none;
}}
QLineEdit, QSpinBox, QDoubleSpinBox {{
    background-color: {PANEL_ALT};
    color: {TEXT};
    border: 1px solid {BORDER_STRONG};
    border-radius: 7px;
    padding: 5px 8px;
    selection-background-color: {ACCENT};
    selection-color: #1a1208;
}}
QLineEdit:focus, QSpinBox:focus {{
    border-color: {ACCENT};
}}
QSpinBox::up-button, QSpinBox::down-button {{
    width: 16px;
    border: none;
    background: transparent;
}}
QRadioButton, QCheckBox {{
    spacing: 7px;
    color: {TEXT};
}}
QRadioButton::indicator, QCheckBox::indicator {{
    width: 14px;
    height: 14px;
}}
QRadioButton::indicator {{
    border-radius: 8px;
    border: 1px solid {BORDER_STRONG};
    background: {PANEL_ALT};
}}
QRadioButton::indicator:checked {{
    background: {ACCENT};
    border: 3px solid {PANEL_ALT};
}}
QCheckBox::indicator {{
    border-radius: 4px;
    border: 1px solid {BORDER_STRONG};
    background: {PANEL_ALT};
}}
QCheckBox::indicator:checked {{
    background: {ACCENT};
    border-color: {ACCENT};
}}
QSlider::groove:horizontal {{
    height: 4px;
    background: {BORDER_STRONG};
    border-radius: 2px;
}}
QSlider::sub-page:horizontal {{
    background: {ACCENT};
    border-radius: 2px;
}}
QSlider::handle:horizontal {{
    background: {TEXT};
    width: 14px;
    height: 14px;
    margin: -5px 0;
    border-radius: 7px;
}}
QGroupBox {{
    border: 1px solid {BORDER};
    border-radius: 9px;
    margin-top: 12px;
    padding: 12px 10px 8px 10px;
    font-weight: 600;
    color: {TEXT_DIM};
}}
QGroupBox::title {{
    subcontrol-origin: margin;
    left: 12px;
    padding: 0 5px;
    color: {TEXT_DIM};
    font-size: 9pt;
    letter-spacing: 0.4px;
}}

/* ---------- views ---------- */
QListView#gridView, QListView#filmstrip {{
    background-color: {BG};
    border: none;
    outline: none;
}}
QListView#filmstrip {{
    background-color: {PANEL};
    border-top: 1px solid {BORDER};
}}
QScrollBar:vertical {{
    background: transparent;
    width: 10px;
    margin: 2px;
}}
QScrollBar::handle:vertical {{
    background: #353b47;
    min-height: 36px;
    border-radius: 4px;
}}
QScrollBar::handle:vertical:hover {{
    background: #4a5262;
}}
QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical {{
    height: 0px;
}}
QScrollBar::add-page:vertical, QScrollBar::sub-page:vertical {{
    background: transparent;
}}
QScrollBar:horizontal {{
    background: transparent;
    height: 9px;
    margin: 1px 2px;
}}
QScrollBar::handle:horizontal {{
    background: #353b47;
    min-width: 36px;
    border-radius: 4px;
}}
QScrollBar::handle:horizontal:hover {{
    background: #4a5262;
}}
QScrollBar::add-line:horizontal, QScrollBar::sub-line:horizontal {{
    width: 0px;
}}
QScrollBar::add-page:horizontal, QScrollBar::sub-page:horizontal {{
    background: transparent;
}}

/* ---------- status bar ---------- */
QFrame#statusBar {{
    background-color: {PANEL};
    border-top: 1px solid {BORDER};
}}
QLabel#statusPath {{
    color: {TEXT_DIM};
    font-size: 9pt;
}}
QLabel#statusHint {{
    color: {TEXT_FAINT};
    font-size: 9pt;
}}
QLabel#statusInfo {{
    color: {TEXT_DIM};
    font-size: 9pt;
}}

/* ---------- toast ---------- */
QLabel#toast {{
    background-color: {ELEV};
    color: {TEXT};
    border: 1px solid {BORDER_STRONG};
    border-radius: 9px;
    padding: 9px 16px;
    font-size: 10pt;
}}
QLabel#toastOk {{
    background-color: #14261c;
    color: #c9f5dc;
    border: 1px solid #245c3b;
    border-radius: 9px;
    padding: 9px 16px;
    font-size: 10pt;
}}
QLabel#toastErr {{
    background-color: #2a1616;
    color: #ffd2d2;
    border: 1px solid #6b2a2a;
    border-radius: 9px;
    padding: 9px 16px;
    font-size: 10pt;
}}

/* ---------- dialogs ---------- */
QDialog#exportDialog QLabel#dialogTitle {{
    font-size: 14pt;
    font-weight: 700;
    color: {TEXT};
}}
QLabel#dialogSubtitle {{
    color: {TEXT_DIM};
    font-size: 9.5pt;
}}
QLabel#muted {{
    color: {TEXT_DIM};
    font-size: 9.5pt;
}}
QLabel#valueLabel {{
    color: {ACCENT};
    font-weight: 700;
    font-size: 10pt;
}}
QLabel#estimateLabel {{
    color: {TEXT_DIM};
    background-color: {PANEL_ALT};
    border: 1px solid {BORDER};
    border-radius: 7px;
    padding: 8px 10px;
    font-size: 9.5pt;
}}
QProgressDialog {{
    background-color: {PANEL};
}}
QProgressBar {{
    background-color: {PANEL_ALT};
    border: 1px solid {BORDER_STRONG};
    border-radius: 6px;
    text-align: center;
    color: {TEXT};
    height: 16px;
}}
QProgressBar::chunk {{
    background-color: {ACCENT};
    border-radius: 5px;
}}

/* ---------- shortcuts dialog ---------- */
QDialog#shortcutsDialog QLabel#kbd {{
    color: {ACCENT};
    font-weight: 600;
    font-family: "Consolas", "Cascadia Mono", monospace;
    background-color: {PANEL_ALT};
    border: 1px solid {BORDER};
    border-radius: 5px;
    padding: 2px 8px;
}}
QDialog#shortcutsDialog QLabel#desc {{
    color: {TEXT};
}}
QDialog#shortcutsDialog QLabel#section {{
    color: {TEXT_DIM};
    font-weight: 700;
    font-size: 9pt;
    letter-spacing: 1px;
}}

/* ---------- adjustments panel ---------- */
QFrame#adjustPanel {{
    background-color: {ELEV};
    border: 1px solid {BORDER_STRONG};
    border-radius: 10px;
}}
QFrame#adjustPanel QLabel {{
    background: transparent;
    color: {TEXT_DIM};
    font-size: 9pt;
}}
QFrame#adjustPanel QLabel#panelTitle {{
    color: {TEXT};
    font-weight: 700;
    font-size: 10.5pt;
}}
QFrame#adjustPanel QLabel#valueLabel {{
    color: {ACCENT};
    font-weight: 600;
}}
QFrame#adjustPanel QLabel#muted {{
    color: {TEXT_FAINT};
    font-size: 8.5pt;
}}
QFrame#adjustPanel QPushButton#ghostButton {{
    padding: 2px 8px;
    font-size: 9pt;
}}

/* ---------- menus ---------- */
QMenu {{
    background-color: {ELEV};
    color: {TEXT};
    border: 1px solid {BORDER_STRONG};
    border-radius: 8px;
    padding: 5px;
}}
QMenu::item {{
    padding: 6px 22px 6px 12px;
    border-radius: 5px;
}}
QMenu::item:selected {{
    background-color: {ACCENT};
    color: #1a1208;
}}
QMenu::separator {{
    height: 1px;
    background: {BORDER};
    margin: 4px 8px;
}}
"""


def make_app_icon(size: int = 128) -> QIcon:
    """Draw the RawViewer aperture mark at runtime (no external assets)."""
    pm = QPixmap(size, size)
    pm.fill(Qt.GlobalColor.transparent)
    p = QPainter(pm)
    p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
    r = QRectF(2, 2, size - 4, size - 4)
    path = QPainterPath()
    path.addRoundedRect(r, size * 0.22, size * 0.22)
    p.fillPath(path, QColor("#15171c"))
    p.setPen(QColor("#2a2f39"))
    p.setBrush(Qt.BrushStyle.NoBrush)
    p.drawPath(path)

    # aperture blades
    cx, cy = size / 2.0, size / 2.0
    radius = size * 0.32
    import math
    p.setPen(Qt.PenStyle.NoPen)
    for i in range(6):
        ang = math.radians(i * 60 - 90)
        px = cx + radius * 0.78 * math.cos(ang)
        py = cy + radius * 0.78 * math.sin(ang)
        col = QColor(ACCENT)
        col.setAlpha(235 if i % 2 == 0 else 180)
        p.setBrush(col)
        p.drawEllipse(QPointF(px, py), radius * 0.46, radius * 0.46)
    # dark center
    p.setBrush(QColor("#15171c"))
    p.drawEllipse(QPointF(cx, cy), radius * 0.42, radius * 0.42)
    p.setBrush(QColor(ACCENT))
    p.drawEllipse(QPointF(cx, cy), radius * 0.16, radius * 0.16)
    p.end()
    return QIcon(pm)


def default_font() -> QFont:
    f = QFont("Segoe UI", 10)
    f.setHintingPreference(QFont.HintingPreference.PreferNoHinting)
    return f
