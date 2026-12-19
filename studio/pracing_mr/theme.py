"""Studio look (10.12, direction A "Pit Wall": dark, side menu, orange accent, like the PRacingLab site).

One Qt style sheet for the whole app plus small helpers: cards, field captions, accent/ghost buttons, menu icons.
Colours are here only; the widgets get roles through objectName or a dynamic property ("role").
"""
from __future__ import annotations

from pathlib import Path

from PySide6.QtCore import QByteArray, Qt
from PySide6.QtGui import QColor, QFont, QFontDatabase, QIcon, QPainter, QPixmap
from PySide6.QtWidgets import QFrame, QLabel, QPushButton, QVBoxLayout, QWidget

BG = "#0F1114"        # window
PANEL = "#16191E"     # side menu, cards
RAISED = "#1D2127"    # pills, inputs on cards
LINE = "#262A31"      # borders
LINE_STRONG = "#3A404A"
TEXT = "#E8EAED"
TEXT_2 = "#C9CDD3"
MUTED = "#9AA1AC"     # 4.5:1 on BG and PANEL
ACCENT = "#FF7A2E"
ACCENT_HOVER = "#FF9A5C"
BLUE = "#1FA2F0"       # вторият цвят от логото
ASSETS = Path(__file__).resolve().parent / "assets"   # logo.png, emblem.png, pracing.ico (packaging/make_icons.py)
OK = "#3DDC84"
WARN = "#F5C518"
BAD = "#FF5C5C"

QSS = f"""
* {{ color: {TEXT}; }}
QMainWindow, QWidget#page, QScrollArea, QScrollArea > QWidget > QWidget {{ background: {BG}; }}
QFrame#sidebar {{ background: {PANEL}; border-right: 1px solid {LINE}; }}
QFrame#header {{ background: {BG}; border-bottom: 1px solid {LINE}; }}
QLabel#brand {{ font-weight: 700; font-size: 15px; }}
QLabel#brandSub, QLabel[role="muted"] {{ color: {MUTED}; }}
QLabel#pageTitle {{ font-size: 20px; font-weight: 600; }}
QLabel[role="caption"] {{ color: {MUTED}; font-size: 11px; font-weight: 600; letter-spacing: 1px; }}
QLabel[role="hint"] {{ color: {MUTED}; }}
QLabel[role="pill"] {{ background: {RAISED}; border-radius: 13px; padding: 5px 12px; color: {TEXT_2}; }}
QLabel[role="mono"] {{ font-family: "JetBrains Mono", Consolas, monospace; }}
QLabel#banner {{ background: {WARN}; color: #111; padding: 8px 28px; font-weight: 600; }}
QLabel#cardTitle {{ font-size: 14px; font-weight: 600; }}

QFrame[role="card"] {{ background: {PANEL}; border: 1px solid {LINE}; border-radius: 12px; }}
QFrame[role="card"] QLabel {{ background: transparent; }}
QFrame#layerCard {{ background: {RAISED}; border: 1px solid #2A2F37; border-radius: 10px; }}
QFrame#consentBar {{ background: {PANEL}; border-bottom: 1px solid {LINE}; }}
QFrame#consentBar QLabel {{ background: transparent; color: {TEXT_2}; }}
QFrame#layerCard QLabel {{ background: transparent; }}

QPushButton {{ background: {RAISED}; border: 1px solid {LINE_STRONG}; border-radius: 8px; padding: 8px 14px;
               min-height: 20px; }}
QPushButton:hover {{ border-color: #566070; }}
QPushButton:pressed {{ background: #262B33; }}
QPushButton:disabled {{ color: #5E6570; border-color: {LINE}; }}
QPushButton[role="accent"] {{ background: {ACCENT}; color: #111; border: 0; font-weight: 600; }}
QPushButton[role="accent"]:hover {{ background: {ACCENT_HOVER}; }}
QPushButton[role="accent"]:disabled {{ background: #4A3A30; color: #8C8079; }}
QPushButton[role="warn"] {{ background: {WARN}; color: #111; border: 0; font-weight: 600; }}
QPushButton[role="ghost"] {{ background: transparent; border: 0; color: {MUTED}; }}
QPushButton[role="ghost"]:hover {{ color: {TEXT}; }}
QPushButton#nav {{ background: transparent; border: 0; border-radius: 8px; padding: 10px 12px; text-align: left;
                   color: {TEXT_2}; font-size: 14px; }}
QPushButton#nav:hover {{ background: #1F232A; }}
QPushButton#nav:checked {{ background: #23272E; color: #FFFFFF; font-weight: 600; }}

QLineEdit, QSpinBox, QDoubleSpinBox, QComboBox {{ background: {PANEL}; border: 1px solid #2A2F37; border-radius: 8px;
    padding: 7px 10px; min-height: 20px; selection-background-color: {ACCENT}; selection-color: #111; }}
QFrame[role="card"] QLineEdit, QFrame[role="card"] QSpinBox, QFrame[role="card"] QDoubleSpinBox,
QFrame[role="card"] QComboBox {{ background: {BG}; }}
QLineEdit:focus, QSpinBox:focus, QDoubleSpinBox:focus, QComboBox:focus {{ border-color: {ACCENT}; }}
QSpinBox, QDoubleSpinBox {{ font-family: "JetBrains Mono", Consolas, monospace; }}
QSpinBox:disabled, QDoubleSpinBox:disabled, QComboBox:disabled, QLineEdit:disabled {{ color: #5E6570; }}
QSpinBox::up-button, QDoubleSpinBox::up-button, QSpinBox::down-button, QDoubleSpinBox::down-button {{ width: 18px;
    border: 0; background: transparent; }}
QComboBox::drop-down {{ border: 0; width: 24px; }}
QComboBox QAbstractItemView {{ background: {RAISED}; border: 1px solid {LINE_STRONG}; selection-background-color: #2B3038;
    outline: 0; }}
QCheckBox {{ spacing: 10px; padding: 4px 0; background: transparent; }}
QCheckBox::indicator {{ width: 18px; height: 18px; border-radius: 4px; border: 1px solid {LINE_STRONG};
    background: {BG}; }}
QCheckBox::indicator:checked {{ background: {ACCENT}; border-color: {ACCENT}; }}
QCheckBox:disabled {{ color: #5E6570; }}
QProgressBar {{ background: {BG}; border: 0; border-radius: 4px; }}
QProgressBar::chunk {{ background: {ACCENT}; border-radius: 4px; }}
QScrollArea {{ border: 0; }}
QScrollBar:vertical {{ background: transparent; width: 10px; margin: 2px; }}
QScrollBar::handle:vertical {{ background: #2E333B; border-radius: 4px; min-height: 30px; }}
QScrollBar::add-line, QScrollBar::sub-line {{ height: 0; }}
QToolTip {{ background: {RAISED}; color: {TEXT}; border: 1px solid {LINE_STRONG}; padding: 6px; }}
QStatusBar {{ background: {PANEL}; color: {MUTED}; border-top: 1px solid {LINE}; }}
QStatusBar QLabel {{ color: {MUTED}; }}
QDialog, QMessageBox, QInputDialog {{ background: {PANEL}; }}

QFrame[role="tile"] {{ background: {RAISED}; border: 1px solid #2A2F37; border-radius: 10px; }}
QFrame[role="tile"]:hover {{ border-color: #566070; }}
QFrame[role="tile"][selected="true"] {{ border: 2px solid {ACCENT}; }}
QFrame[role="tile"][soon="true"] {{ background: transparent; border-style: dashed; }}
QFrame[role="tile"][soon="true"][selected="true"] {{ border: 2px dashed {ACCENT}; }}
QFrame[role="tile"] QLabel {{ background: transparent; }}
QLabel#tileName {{ font-weight: 600; }}
QFrame[role="tile"][soon="true"] QLabel#tileName {{ color: {MUTED}; }}
QLabel#tileStatus {{ color: {MUTED}; font-size: 12px; }}
QLabel#panelTitle {{ font-size: 17px; font-weight: 600; }}
QLabel#aboutTitle {{ font-size: 24px; font-weight: 700; }}
QPushButton#seg {{ background: transparent; border: 0; border-bottom: 2px solid transparent; border-radius: 0;
                   padding: 6px 12px; color: {MUTED}; font-weight: 600; }}
QPushButton#seg:hover {{ color: {TEXT}; }}
QPushButton#seg:checked {{ color: {TEXT}; border-bottom-color: {ACCENT}; }}
"""

# menu icons: 24x24 stroke paths (drawn in TEXT_2, like the design)
_ICONS = {
    "wheel": '<circle cx="12" cy="12" r="9"/><circle cx="12" cy="12" r="2"/><path d="M3 12h7M14 12h7M12 14v7"/>',
    "hands": '<path d="M8 13V5.5a1.5 1.5 0 0 1 3 0V12M11 11V4.5a1.5 1.5 0 0 1 3 0V12M14 11.5V6a1.5 1.5 0 0 1 3 0v8'
             'a6 6 0 0 1-6 6h-1a5 5 0 0 1-4-2l-3-4a1.5 1.5 0 0 1 2.3-2L8 14"/>',
    "model": '<path d="M12 3l8 4.5v9L12 21l-8-4.5v-9z"/><path d="M12 12l8-4.5M12 12v9M12 12L4 7.5"/>',
    "position": '<path d="M12 3v18M3 12h18M8 7l4-4 4 4M8 17l4 4 4-4"/>',
    "controls": '<rect x="3" y="6" width="18" height="12" rx="2"/><path d="M7 10h2M11 10h2M15 10h2M8 14h8"/>',
    "cockpit": '<circle cx="12" cy="10" r="6"/><circle cx="12" cy="10" r="1.5"/><path d="M6 10h4.5M13.5 10H18'
               'M5 21l2-4h10l2 4"/>',
    "view": '<path d="M2 12s4-7 10-7 10 7 10 7-4 7-10 7S2 12 2 12z"/><circle cx="12" cy="12" r="3"/>',
    "about": '<circle cx="12" cy="12" r="9"/><path d="M12 11v6M12 7.5v.5"/>',
    "test": '<path d="M5 21V4M5 4h12l-2 4 2 4H5"/>',
    "shifter": '<circle cx="12" cy="5" r="2.5"/><path d="M12 7.5V17M7 21h10M9 17h6"/>',
    "buttonbox": '<rect x="3" y="5" width="18" height="14" rx="2"/><circle cx="8" cy="10" r="1.5"/>'
                 '<circle cx="12" cy="10" r="1.5"/><circle cx="16" cy="10" r="1.5"/><path d="M7 15h10"/>',
    "legs": '<rect x="4" y="5" width="5" height="14" rx="1.5"/><rect x="15" y="9" width="5" height="10" rx="1.5"/>',
    "keyboard": '<rect x="2" y="6" width="20" height="12" rx="2"/><path d="M6 10h1M10 10h1M14 10h1M18 10h0M7 14h10"/>',
    "mouse": '<rect x="6" y="3" width="12" height="18" rx="6"/><path d="M12 7v4"/>',
    "fov": '<path d="M2 12s4-7 10-7 10 7 10 7-4 7-10 7S2 12 2 12z"/><circle cx="12" cy="12" r="3"/>',
}


def icon(name: str, color: str = TEXT_2, size: int = 20) -> QIcon:
    svg = (f'<svg xmlns="http://www.w3.org/2000/svg" width="24" height="24" viewBox="0 0 24 24" fill="none" '
           f'stroke="{color}" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round">{_ICONS[name]}</svg>')
    pm = QPixmap()
    if not pm.loadFromData(QByteArray(svg.encode()), "SVG"):   # no svg plugin: no icon, the menu still works
        return QIcon()
    return QIcon(pm.scaled(size, size, Qt.KeepAspectRatio, Qt.SmoothTransformation))


def dot(color: str) -> QPixmap:
    pm = QPixmap(10, 10)
    pm.fill(Qt.transparent)
    p = QPainter(pm)
    p.setRenderHint(QPainter.Antialiasing)
    p.setPen(Qt.NoPen)
    p.setBrush(QColor(color))
    p.drawEllipse(1, 1, 8, 8)
    p.end()
    return pm


def app_icon() -> QIcon:
    ico = ASSETS / "pracing.ico"
    return QIcon(str(ico)) if ico.exists() else QIcon()


def emblem(size: int) -> QPixmap:
    """The wheel from the logo, for the side menu (empty pixmap if the file is missing)."""
    pm = QPixmap(str(ASSETS / "emblem.png"))
    return pm.scaled(size, size, Qt.KeepAspectRatio, Qt.SmoothTransformation) if not pm.isNull() else pm


def apply(app) -> None:
    """Fonts, the style sheet and the logo icon for the whole app (Inter if installed, else Segoe UI)."""
    app.setWindowIcon(app_icon())
    families = set(QFontDatabase.families())
    font = QFont("Inter" if "Inter" in families else "Segoe UI", 10)
    app.setFont(font)
    app.setStyleSheet(QSS)


def role(widget, name: str):
    widget.setProperty("role", name)
    return widget


def caption(text: str) -> QLabel:
    """Small uppercase caption above a field or a group."""
    return role(QLabel(text.upper()), "caption")


def hint(text: str) -> QLabel:
    lab = role(QLabel(text), "hint")
    lab.setWordWrap(True)
    return lab


def button(text: str, kind: str = "") -> QPushButton:
    b = QPushButton(text)
    if kind:
        role(b, kind)
    b.setCursor(Qt.PointingHandCursor)
    return b


class Card(QFrame):
    """A panel with an optional title; add widgets/layouts to .body."""

    def __init__(self, title: str = "", parent: QWidget | None = None):
        super().__init__(parent)
        role(self, "card")
        self.body = QVBoxLayout(self)
        self.body.setContentsMargins(20, 18, 20, 20)
        self.body.setSpacing(12)
        self.title_label = QLabel(title)
        self.title_label.setObjectName("cardTitle")
        if title:
            self.body.addWidget(self.title_label)
