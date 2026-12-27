"""The Legs & pedals object of the Cockpit page (27.12): an opening to the real room, shaped like the footwell of a car.
The layer makes it (layer/include/pracing/legs.h) and the overlay sets it; here it is turned on and explained.
"""
from __future__ import annotations

from PySide6.QtWidgets import QCheckBox, QLabel, QWidget

from . import bindings, settings, theme
from .cockpit import section
from .ini import ini_lines


def describe(text: str) -> str:
    """legs.ini in words; the layer reads it itself, so what cannot be read is only not described."""
    try:
        v = {k: [float(x) for x in rest] for k, *rest in (line.split() for line in ini_lines(text, "legs").splitlines() if line)
             if k in ("position", "width", "sides", "back")}
        _x, y, z = v["position"]
        return (f"Dashboard edge: {abs(y) * 1000:.0f} mm {'above' if y > 0 else 'below'} the wheel, "
                f"{abs(z) * 1000:.0f} mm {'closer' if z > 0 else 'farther'}. Opening: {v['width'][0] * 1000:.0f} mm wide")
    except (ValueError, KeyError, IndexError):
        return "The start shape"


class LegsPanel:
    def __init__(self, window):
        self.win = window
        self._stamp = None
        self.sections: list[tuple[str, QWidget]] = [("Position", self._position()), ("Visibility", self._visibility())]
        self.visible_check.setChecked(window.cfg.legs_visible)
        self.visible_check.toggled.connect(self.on_visible)
        self.load_place()
        self.refresh_keys()

    def _position(self) -> QWidget:
        card = theme.Card("Shape")
        self.place_label = QLabel()
        self.place_label.setWordWrap(True)
        card.body.addWidget(self.place_label)
        self.hint_label = theme.hint("")
        card.body.addWidget(self.hint_label)
        self.reset_button = theme.button("Back to the start shape")
        self.reset_button.clicked.connect(self.on_reset)
        card.body.addWidget(self.reset_button)
        seat = theme.Card("Line up the seats")
        self.compare_label = theme.hint("")
        seat.body.addWidget(self.compare_label)
        return section(card, seat)

    def _visibility(self) -> QWidget:
        card = theme.Card("In the game")
        self.visible_check = QCheckBox("Show my legs and pedals in the game")
        card.body.addWidget(self.visible_check)
        self.key_label = theme.hint("")
        card.body.addWidget(self.key_label)
        return section(card)

    def refresh_keys(self) -> None:
        keys = bindings.load(settings.bindings_path())
        self.hint_label.setText(
            "Look down and you see yourself instead of an empty seat. The dashboard of the car hides the pedals as in a "
            "real one: lower your head and more of them comes into view.\n"
            f"In the game: put the wheel in place first. Then open the overlay ({keys['overlay']}), tab Legs, and move the "
            "dashboard edge until it meets the bottom of the car's dashboard.")
        self.compare_label.setText(
            f"Compare ({keys['legs_compare']}, or tab Legs) shows stripes of your room and of the game side by side. Change "
            "the seat height in the game until the edge of its seat runs straight through the stripes into yours. It is "
            "off again after a game restart.")
        self.key_label.setText("Same as the switch on the tile. From the game: "
                               f"{keys['legs_toggle']}, or a button in Controls.")

    def _read(self):
        try:
            return settings.legs_path().stat().st_mtime_ns
        except OSError:
            return None

    def load_place(self) -> None:
        self._stamp = self._read()
        try:
            text = settings.legs_path().read_text(encoding="ascii")
        except (OSError, ValueError):
            text = ""
        self.place_label.setText(describe(text))
        self.reset_button.setEnabled(self._stamp is not None)

    def slow_tick(self) -> None:
        if self._read() != self._stamp:
            self.load_place()

    def on_reset(self) -> None:
        settings.legs_path().unlink(missing_ok=True)       # no file = the start shape; the layer sees it by itself
        self.load_place()

    def on_visible(self, on: bool) -> None:
        self.win.cfg.legs_visible = on
        self.win.changed()

    def status(self) -> str:
        return "Shown" if self.win.cfg.legs_visible else "Hidden in the game"
