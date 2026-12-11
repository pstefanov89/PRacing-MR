"""The Cockpit page (11.12): the rig as objects on a map, and the panel of the chosen object.

Each object (wheel, hands, and later shifter, button box, pedals, keyboard and mouse) is a tile on the map with an
on/off switch and a short status. A click opens its panel on the right with sections (Input, Model, Position,
Visibility...). Objects that are not built yet are shown dimmed as "Coming soon", without a switch.
"""
from __future__ import annotations

from dataclasses import dataclass

from PySide6.QtCore import QRectF, QSize, Qt, Signal
from PySide6.QtGui import QColor, QPainter
from PySide6.QtWidgets import (QAbstractButton, QButtonGroup, QFrame, QHBoxLayout, QLabel, QPushButton,
                               QScrollArea, QSizePolicy, QStackedWidget, QVBoxLayout, QWidget)

from . import theme


@dataclass(frozen=True)
class RigObject:
    key: str
    name: str
    ready: bool          # False = coming soon (tile dimmed, no switch, no sections)
    blurb: str = ""      # for the coming-soon panel
    compact: bool = False  # 11.12: малка плочка (всички освен волана и краката)


OBJECTS = (
    RigObject("wheel", "Wheel", True),
    RigObject("hands", "Hands", True, compact=True),
    RigObject("buttonbox", "Button box", False,
              "Its own 3D model, linked to the wheel, so it moves with it when you recenter. Usually on the other "
              "side of the wheel from the shifter.", compact=True),
    RigObject("shifter", "Shifter", False,
              "Always visible while you drive a manual car; turned on and off here or with a wheel button.",
              compact=True),
    # 11.12 (потребителят): не само педалите, а и ти със седалката: играта маха тялото, когато ръцете и воланът са
    # скрити, и надолу няма крака
    RigObject("legs", "Legs & pedals", False,
              "A window to the real room where your legs, the seat and the pedals are, drawn with the controllers "
              "(like Desk Portal in Virtual Desktop). Look down and you see yourself, not an empty seat."),
    RigObject("keyboard", "Keyboard", False,
              "Your own 3D model, or a box drawn with the controllers. Shown only when your hand comes near, so it "
              "is out of the way in a race.", compact=True),
    RigObject("mouse", "Mouse", False,
              "A box drawn with the controllers, a bit bigger than the mouse (the mouse itself is not tracked). "
              "Shown only when your hand comes near.", compact=True),
)

# where the tiles sit on the map (row, column, ...): column = left / middle / right, row = order from the top
# 11.12 (потребителят): ръцете горе вляво, button box горе вдясно, клавиатурата под ръцете
MAP = {"hands": (0, 0, 1, 1), "wheel": (0, 1, 2, 1), "buttonbox": (0, 2, 1, 1),
       "keyboard": (1, 0, 1, 1), "mouse": (1, 2, 1, 1), "legs": (2, 1, 1, 1), "shifter": (2, 2, 1, 1)}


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
        if obj.compact:
            self.setFixedHeight(128)       # 11.12: малко по-големи от първите (92)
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


class Reflow(QWidget):
    """Cards in as many columns as fit (each at least min_col wide): on a big screen everything is seen at once,
    on a small one they go one under the other. Order is kept: column by column, the next card to the shortest."""

    def __init__(self, cards, min_col: int = 400):
        super().__init__()
        self.setObjectName("page")
        self.cards = list(cards)
        self.min_col = min_col
        self.row = QHBoxLayout(self)
        self.row.setContentsMargins(0, 0, 6, 0)
        self.row.setSpacing(16)
        self.columns = 0
        self._place(1)

    def wanted(self, width: int) -> int:
        return max(1, min(len(self.cards), (width + 16) // (self.min_col + 16)))

    def _place(self, n: int) -> None:
        while self.row.count():
            col = self.row.takeAt(0).layout()
            while col is not None and col.count():
                col.takeAt(0)
        cols = []
        heights = [0] * n
        for _ in range(n):
            c = QVBoxLayout()
            c.setSpacing(16)
            self.row.addLayout(c, 1)
            cols.append(c)
        for card in self.cards:
            i = heights.index(min(heights))
            cols[i].addWidget(card)
            heights[i] += card.sizeHint().height() + 16
        for c in cols:
            c.addStretch(1)
        self.columns = n

    def resizeEvent(self, event):
        n = self.wanted(event.size().width())
        if n != self.columns:
            self._place(n)
        super().resizeEvent(event)


def section(*cards, min_col: int = 400) -> QScrollArea:
    """One section of an object's panel: cards side by side when there is room, else one under the other."""
    inner = Reflow(cards, min_col)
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
    card.body.addWidget(theme.hint("Like the wheel, it will be set up here: where it is and when it is shown."))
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
        # 11.12: три колони; малките плочки една под друга отгоре (по реда от MAP), големите (волан, крака) делят
        # височината на средата
        cols = QHBoxLayout()
        cols.setSpacing(10)
        stacks = [QVBoxLayout() for _ in range(3)]
        self.tiles: dict[str, ObjectTile] = {}
        for obj in sorted(OBJECTS, key=lambda o: MAP[o.key][0]):
            t = ObjectTile(obj, extras.get(obj.key))
            t.clicked.connect(self.select)
            if obj.key == "legs":
                t.setMinimumHeight(170)
            stacks[MAP[obj.key][1]].addWidget(t)
            self.tiles[obj.key] = t
        for i, s in enumerate(stacks):
            s.setSpacing(10)
            s.addStretch(1)       # 11.12: воланът не се разпъва (беше много празно в него)
            cols.addLayout(s, 3 if i == 1 else 2)
        map_card.body.addLayout(cols, 1)
        map_card.body.addWidget(theme.hint("Click an object to set it up. The switch shows or hides it in the game. "
                                           "The map is only a sketch: put things where they are on your rig in "
                                           "their own Position."))
        row.addWidget(map_card, 4)
        self.panels = panels
        self.panel_stack = QStackedWidget()
        for p in panels.values():
            self.panel_stack.addWidget(p)
        row.addWidget(self.panel_stack, 7)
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
