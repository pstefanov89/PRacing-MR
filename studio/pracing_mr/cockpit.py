"""The Cockpit page (11.12): the rig as objects on a map, and the panel of the chosen object.

Each object (wheel, hands, and later shifter, button box, pedals, keyboard and mouse) is a tile on the map with an
on/off switch and a short status. A click opens its panel on the right with sections (Input, Model, Position,
Visibility...). Objects that are not built yet are shown dimmed as "Coming soon", without a switch.
"""
from __future__ import annotations

from dataclasses import dataclass

from PySide6.QtCore import QRectF, QSize, Qt, Signal
from PySide6.QtGui import QColor, QPainter
from PySide6.QtWidgets import (QAbstractButton, QButtonGroup, QFrame, QGridLayout, QHBoxLayout, QLabel, QPushButton,
                               QScrollArea, QSizePolicy, QStackedWidget, QVBoxLayout, QWidget)

from . import theme


@dataclass(frozen=True)
class RigObject:
    key: str
    name: str
    ready: bool          # False = coming soon (tile dimmed, no switch, no sections)
    blurb: str = ""      # for the coming-soon panel


OBJECTS = (
    RigObject("wheel", "Wheel", True),
    RigObject("hands", "Hands", True),
    RigObject("shifter", "Shifter", False,
              "Always visible while you drive a manual car; turned on and off here or with a wheel button."),
    RigObject("buttonbox", "Button box", False, "Linked to the wheel, so it moves with it when you recenter."),
    RigObject("pedals", "Pedals", False, "Seen when you look down; linked to the seat."),
    RigObject("keyboard", "Keyboard & mouse", False,
              "Shown only when your hand comes near, so they are out of the way in a race."),
)

# where the tiles sit on the map (row, column, row span, column span): roughly as seen from the seat
MAP = {"buttonbox": (0, 0, 1, 1), "wheel": (0, 1, 2, 1), "keyboard": (0, 2, 1, 1),
       "hands": (1, 0, 1, 1), "shifter": (1, 2, 1, 1), "pedals": (2, 1, 1, 1)}


class Switch(QAbstractButton):
    """A small on/off switch (checkable)."""

    def __init__(self, parent: QWidget | None = None):
        super().__init__(parent)
        self.setCheckable(True)
        self.setCursor(Qt.PointingHandCursor)
        self.setFixedSize(self.sizeHint())

    def sizeHint(self) -> QSize:
        return QSize(38, 22)

    def paintEvent(self, _event):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        p.setPen(Qt.NoPen)
        on = self.isChecked()
        track = QColor(theme.ACCENT if on else theme.LINE_STRONG)
        if not self.isEnabled():
            track.setAlpha(90)
        p.setBrush(track)
        p.drawRoundedRect(QRectF(0, 2, 38, 18), 9, 9)
        p.setBrush(QColor("#FFFFFF" if self.isEnabled() else theme.MUTED))
        p.drawEllipse(QRectF(21 if on else 3, 4, 14, 14))


class ObjectTile(QFrame):
    """A tile on the map: icon, name, status, switch. Click = select."""

    clicked = Signal(str)

    def __init__(self, obj: RigObject, extra: QWidget | None = None):
        super().__init__()
        self.obj = obj
        theme.role(self, "tile")
        self.setProperty("selected", False)
        self.setProperty("soon", not obj.ready)
        self.setCursor(Qt.PointingHandCursor)
        # ширината идва от колоната на картата (2:3:2), не от дължината на името
        self.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Preferred)
        self.setMinimumWidth(210 if extra is not None else 128)
        lay = QVBoxLayout(self)
        lay.setContentsMargins(14, 12, 14, 12)
        lay.setSpacing(6)
        top = QHBoxLayout()
        top.setSpacing(8)
        ic = QLabel()
        ic.setPixmap(theme.icon(obj.key, theme.TEXT_2 if obj.ready else theme.MUTED).pixmap(18, 18))
        self.name = QLabel(obj.name)
        self.name.setObjectName("tileName")
        self.name.setWordWrap(True)   # картата се свива: „Keyboard & mouse“ на два реда
        self.name.setMinimumWidth(40)
        top.addWidget(ic)
        top.addWidget(self.name, 1)
        self.switch = Switch()
        self.switch.setVisible(obj.ready)
        top.addWidget(self.switch)
        lay.addLayout(top)
        if extra is not None:
            lay.addWidget(extra, 1)
        self.status = QLabel("Coming soon" if not obj.ready else "")
        self.status.setObjectName("tileStatus")
        self.status.setWordWrap(True)
        lay.addWidget(self.status)

    def set_status(self, text: str, color: str = theme.MUTED) -> None:
        self.status.setText(text)
        self.status.setStyleSheet(f"color: {color};")

    def set_selected(self, on: bool) -> None:
        self.setProperty("selected", on)
        self.style().unpolish(self)
        self.style().polish(self)

    def mousePressEvent(self, event):
        if event.button() == Qt.LeftButton:
            self.clicked.emit(self.obj.key)
        super().mousePressEvent(event)


def section(*cards, stretch_end: bool = True) -> QScrollArea:
    """One section of an object's panel: cards one under the other, scrolls if the window is low."""
    inner = QWidget()
    inner.setObjectName("page")
    col = QVBoxLayout(inner)
    col.setContentsMargins(0, 0, 6, 0)
    col.setSpacing(16)
    for c in cards:
        col.addWidget(c)
    if stretch_end:
        col.addStretch(1)
    scroll = QScrollArea()
    scroll.setWidgetResizable(True)
    scroll.setWidget(inner)
    scroll.setFrameShape(QFrame.NoFrame)
    scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
    return scroll


class ObjectPanel(QWidget):
    """The right side: the object's name and a row of section buttons above the section."""

    def __init__(self, obj: RigObject, sections: list[tuple[str, QWidget]]):
        super().__init__()
        self.obj = obj
        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(14)
        title = QLabel(obj.name)
        title.setObjectName("panelTitle")
        lay.addWidget(title)
        self.stack = QStackedWidget()
        self.buttons: dict[str, QPushButton] = {}
        self.group = QButtonGroup(self)
        row = QHBoxLayout()
        row.setSpacing(4)
        for name, widget in sections:
            b = QPushButton(name)
            b.setObjectName("seg")
            b.setCheckable(True)
            b.setCursor(Qt.PointingHandCursor)
            b.clicked.connect(lambda _=False, n=name: self.show_section(n))
            self.group.addButton(b)
            self.buttons[name] = b
            row.addWidget(b)
            self.stack.addWidget(widget)
        row.addStretch(1)
        if len(sections) > 1:
            lay.addLayout(row)
        lay.addWidget(self.stack, 1)
        self._widgets = dict(sections)
        if sections:
            self.show_section(sections[0][0])

    def show_section(self, name: str) -> None:
        self.stack.setCurrentWidget(self._widgets[name])
        self.buttons[name].setChecked(True)

    def current_section(self) -> str:
        return next(n for n, w in self._widgets.items() if w is self.stack.currentWidget())


def soon_panel(obj: RigObject) -> ObjectPanel:
    card = theme.Card("Coming soon")
    card.body.addWidget(theme.hint(obj.blurb))
    card.body.addWidget(theme.hint("Like the wheel, it will have its own model, position and visibility: Always, "
                                   "Near hand or Off."))
    return ObjectPanel(obj, [("About", section(card))])


class CockpitPage(QWidget):
    """Map on the left, the chosen object's panel on the right."""

    def __init__(self, panels: dict[str, ObjectPanel], extras: dict[str, QWidget] | None = None):
        super().__init__()
        self.setObjectName("page")
        extras = extras or {}
        row = QHBoxLayout(self)
        row.setContentsMargins(28, 24, 28, 24)
        row.setSpacing(24)
        map_card = theme.Card("Your cockpit")
        grid = QGridLayout()
        grid.setSpacing(10)
        self.tiles: dict[str, ObjectTile] = {}
        for obj in OBJECTS:
            t = ObjectTile(obj, extras.get(obj.key))
            t.clicked.connect(self.select)
            r, c, rs, cs = MAP[obj.key]
            grid.addWidget(t, r, c, rs, cs)
            self.tiles[obj.key] = t
        for c in range(3):
            grid.setColumnStretch(c, 3 if c == 1 else 2)
        map_card.body.addLayout(grid, 1)
        map_card.body.addWidget(theme.hint("Click an object to set it up. The switch shows or hides it in the game."))
        row.addWidget(map_card, 5)
        self.panels = panels
        self.panel_stack = QStackedWidget()
        for p in panels.values():
            self.panel_stack.addWidget(p)
        row.addWidget(self.panel_stack, 6)
        self.selected = ""
        self.select(OBJECTS[0].key)

    def select(self, key: str) -> None:
        self.selected = key
        self.panel_stack.setCurrentWidget(self.panels[key])
        for k, t in self.tiles.items():
            t.set_selected(k == key)

    def open(self, key: str, section_name: str) -> None:
        self.select(key)
        self.panels[key].show_section(section_name)
