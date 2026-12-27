"""The Legs & pedals object of the Cockpit page (27.12): an opening to the real room, shaped like the footwell of a car.
The layer makes it (layer/include/pracing/legs.h). It is set here or in the overlay (tab Legs): the same legs.ini.
"""
from __future__ import annotations

from PySide6.QtWidgets import QCheckBox, QDoubleSpinBox, QGridLayout, QWidget

from . import bindings, legs, settings, theme
from .cockpit import section


# field of legs.LegsOpening, caption, sign (+1: more = bigger), mm from / to: the same rows as the overlay's tab Legs
ROWS = (("y", "Dashboard edge: above the wheel (minus = below)", 1, -600, 300),
        ("z", "Dashboard edge: farther than the wheel (minus = closer)", -1, -500, 600),
        ("width", "Opening: width", 1, 200, 1200),
        ("x", "Opening: right of the wheel (minus = left)", 1, -500, 500),
        ("sides", "Sides: below the dashboard edge", 1, 50, 600),
        ("back", "Reaches towards you, from the edge", 1, 250, 1200))


class LegsPanel:
    def __init__(self, window, field):
        self.win, self.field = window, field
        self._loading = False
        self._stamp = None
        self.sections: list[tuple[str, QWidget]] = [("Position", self._position()), ("Visibility", self._visibility())]
        self.visible_check.setChecked(window.cfg.legs_visible)
        self.visible_check.toggled.connect(self.on_visible)
        self.load_place()
        self.refresh_keys()

    def _position(self) -> QWidget:
        card = theme.Card("Shape")
        grid = QGridLayout()
        grid.setHorizontalSpacing(14)
        self.spins: dict[str, QDoubleSpinBox] = {}
        for i, (key, caption, _sign, lo, hi) in enumerate(ROWS):
            spin = QDoubleSpinBox(minimum=lo, maximum=hi, singleStep=5.0, decimals=1, suffix=" mm")
            spin.valueChanged.connect(lambda _v, k=key: self.on_place(k))
            self.spins[key] = spin
            grid.addWidget(self.field(caption, spin), i // 2, i % 2)
        card.body.addLayout(grid)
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
            "Put the wheel in place first: the opening is linked to it. Then move the dashboard edge until it meets the bottom "
            f"of the car's dashboard. A change is seen in the game at once; there it is in the overlay ({keys['overlay']}), tab "
            "Legs.")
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
        place = legs.load(settings.legs_path()) or legs.LegsOpening()
        self._loading = True
        for key, _caption, sign, _lo, _hi in ROWS:
            self.spins[key].setValue(sign * getattr(place, key) * 1000.0)
        self._loading = False
        self.reset_button.setEnabled(self._stamp is not None)

    def on_place(self, key: str) -> None:
        if self._loading:
            return
        # only what was changed here: the rest stays exactly as in the file (the overlay may have just moved it)
        place = legs.load(settings.legs_path()) or legs.LegsOpening()
        sign = next(r[2] for r in ROWS if r[0] == key)
        setattr(place, key, sign * self.spins[key].value() / 1000.0)
        try:
            legs.save(place, settings.legs_path())
        except OSError:         # the layer is reading it right now: the next change writes it
            return
        self._stamp = self._read()
        self.reset_button.setEnabled(True)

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
