"""The Button box object of the Cockpit page (27.12): model, position, visibility. Its buttons need nothing here: they are
chosen on the Controls page, as before.

The model is ready made (PXN CB1), a simple box from its sizes, or a 3D file: your own or one that people shared.
"""
from __future__ import annotations

import math
from pathlib import Path

from PySide6.QtWidgets import QCheckBox, QComboBox, QDoubleSpinBox, QGridLayout, QLabel, QWidget

from . import bindings, buttonbox, model_library, settings, shifter_model, theme
from .cockpit import section
from .mesh_view import MeshView3D
from .rig_panel import RigPanel
from .shifter_panel import UPS
from .wheel_mesh import Mesh, read_obj

ROLLS = ((0, "Upright"), (90, "On its side, top to the left"), (-90, "On its side, top to the right"), (180, "Upside down"))
SIZES = (("width", "Left to right"), ("height", "Bottom to top"), ("depth", "Thickness, without the buttons"),
         ("controls", "How far the buttons stick out"))
FILE_SIZES = (("height_mm", "Height of the front", 30, 600), ("turn_deg", "Turn", -180, 180))


class ButtonBoxPanel(RigPanel):
    """Builds the sections and keeps them in step with StudioSettings.buttonbox and button_box.ini."""

    KIND, WHOLE = model_library.BUTTONBOX, buttonbox.WHOLE
    READY = {"ready-cb1": ("PXN CB1", "184 x 144 x 78.5 mm. Its sizes are known: nothing to set."),
             "ready-box": ("Simple box", "For any other button box: you set the sizes, here or in the game (overlay, tab "
                                         "Button box).")}
    MODELS = {"ready-cb1": buttonbox.CB1, "ready-box": buttonbox.BOX}
    CB1_USB = (0x36E6, 0x8001)

    def __init__(self, window, field):
        super().__init__(window, field)
        self._cb1_here = False
        self.sections: list[tuple[str, QWidget]] = [
            ("Model", self._model()), ("Position", self._position()), ("Visibility", self._visibility())]
        self.load()

    @property
    def cfg(self):
        return self.win.cfg.buttonbox

    def _model(self) -> QWidget:
        form = theme.Card("Your button box as a 3D model")
        form.body.addWidget(self.model_row())
        self.model_label = theme.hint("")
        form.body.addWidget(self.model_label)
        view = theme.Card()
        self.view = MeshView3D()
        self.view.setMinimumHeight(260)
        self.view.yaw, self.view.pitch = 30.0, 20.0
        view.body.addWidget(self.view)
        grid = QGridLayout()
        grid.setHorizontalSpacing(14)
        self.roll_combo = QComboBox()
        for deg, text in ROLLS:
            self.roll_combo.addItem(text, deg)
        self.roll_combo.currentIndexChanged.connect(self.on_size)
        self.margin_spin = QDoubleSpinBox(minimum=0, maximum=20, singleStep=0.5, decimals=1, suffix=" mm")
        self.margin_spin.valueChanged.connect(self.on_size)
        grid.addWidget(self.field("How it is mounted", self.roll_combo), 0, 0)
        grid.addWidget(self.field("Margin around it (only on this PC)", self.margin_spin), 0, 1)
        form.body.addLayout(grid)

        self.file_card = theme.Card("Your 3D file")
        self.up_combo = QComboBox()
        for key, text in UPS:
            self.up_combo.addItem(text, key)
        self.up_combo.currentIndexChanged.connect(self.on_import)
        grid = QGridLayout()
        grid.setHorizontalSpacing(14)
        grid.addWidget(self.field("Which way is its top edge in the file", self.up_combo), 0, 0)
        self.file_spins: dict[str, QDoubleSpinBox] = {}
        for i, (key, caption, lo, hi) in enumerate(FILE_SIZES, 1):
            spin = QDoubleSpinBox(minimum=lo, maximum=hi, singleStep=90.0 if key == "turn_deg" else 1.0, decimals=1,
                                  suffix="°" if key == "turn_deg" else " mm")
            spin.valueChanged.connect(self.on_import)
            self.file_spins[key] = spin
            grid.addWidget(self.field(caption, spin), i // 2, i % 2)
        self.file_card.body.addLayout(grid)
        self.file_card.body.addWidget(theme.hint("In the picture above the buttons must face you, the right way up."))

        self.size_card = theme.Card("Size of your button box")
        grid = QGridLayout()
        grid.setHorizontalSpacing(14)
        self.size_spins: dict[str, QDoubleSpinBox] = {}
        for i, (key, caption) in enumerate(SIZES):
            lo, hi = buttonbox.SIZE_LIMITS[key]
            spin = QDoubleSpinBox(minimum=lo, maximum=hi, singleStep=1.0, decimals=1, suffix=" mm")
            spin.valueChanged.connect(self.on_size)
            self.size_spins[key] = spin
            grid.addWidget(self.field(caption, spin), i // 2, i % 2)
        self.size_card.body.addLayout(grid)
        self.size_card.body.addWidget(theme.hint("Measure it with a ruler, or set it in the game until it covers the "
                                                 "real one: overlay, tab Button box."))
        return section(form, self.size_card, self.file_card, view)

    def _position(self) -> QWidget:
        card = theme.Card("Place")
        self.place_label = QLabel()
        self.place_label.setWordWrap(True)
        card.body.addWidget(self.place_label)
        self.hint_label = theme.hint("")
        card.body.addWidget(self.hint_label)
        return section(card)

    def _visibility(self) -> QWidget:
        card = theme.Card("In the game")
        self.visible_check = QCheckBox("Show the button box in the game")
        self.visible_check.toggled.connect(self.on_visible)
        card.body.addWidget(self.visible_check)
        self.key_label = theme.hint("")
        card.body.addWidget(self.key_label)
        self.behind_check = QCheckBox("Things in the game can cover it")
        self.behind_check.toggled.connect(self.on_behind)
        card.body.addWidget(self.behind_check)
        card.body.addWidget(theme.hint("What is closer to you in the game, like the shifter or the dashboard of the car, "
                                       "is drawn in front of your button box. If parts of the car hide too much of it, "
                                       "turn this off. Not every game gives the distances this needs."))
        return section(card)

    # ---------- between the widgets and the files ----------

    def load(self) -> None:
        self._loading = True
        c, size = self.cfg, self.size
        self.roll_combo.setCurrentIndex(max(0, self.roll_combo.findData(c.roll_deg)))
        self.margin_spin.setValue(size.margin)
        o = self.import_options()
        self.up_combo.setCurrentIndex(self.up_combo.findData(o.up))
        for key, spin in self.file_spins.items():
            spin.setValue(getattr(o, key))
        self.visible_check.setChecked(c.visible)
        self._loading = False
        self.show_model()
        self.load_place()
        self.refresh_keys()

    def load_place(self) -> None:
        self._stamp = self.stamp()
        p = self.place()
        real = buttonbox.in_the_game(self.size, p, self.roll) if self.is_simple() else self.size
        self._loading = True
        for key, spin in self.size_spins.items():
            spin.setValue(getattr(real, key))
        self.behind_check.setChecked(p.behind)
        self._loading = False
        self._show_simple()
        self.place_label.setText(f"From the wheel: {abs(p.x) * 1000:.0f} mm {'right' if p.x >= 0 else 'left'}, "
                                 f"{abs(p.y) * 1000:.0f} mm {'above' if p.y > 0 else 'below'}, "
                                 f"{abs(p.z) * 1000:.0f} mm {'closer' if p.z > 0 else 'farther'}. "
                                 f"Turn {-p.yaw_deg + 0.0:.1f}°, tilt {-p.pitch_deg + 0.0:.1f}°" +
                                 ("" if self.is_simple() else f", size {p.scale * 100:.1f} %"))

    def refresh_keys(self) -> None:
        keys = bindings.load(settings.bindings_path())
        self.hint_label.setText(f"In the game: put the wheel in place first. Then open the overlay ({keys['overlay']}), "
                                "tab Button box, and move it onto the real one. It is linked to the wheel: recenter and "
                                "everything else that moves the wheel moves it too.")
        self.key_label.setText("Same as the switch on the button box tile. From the game: "
                               f"{keys['buttonbox_toggle']}, or a button in Controls.")

    def fill_devices(self, devices) -> None:
        """A CB1 that this PC has ever seen: its model is chosen by itself, until you choose one."""
        was, api = self.model, self.win.engine.api
        self._cb1_here = any("PXN-CB1" in d.name.upper() for d in devices) or \
            bool(api and api.oem_name(*self.CB1_USB))
        if self.model != was:
            if self.cfg.visible and not self.cfg.path:
                self._take_cb1()
                self.write_model()
            self.load()

    def _take_cb1(self) -> None:
        """Its size is known: what was set in the overlay for another box is not for it."""
        if self.cfg.model != buttonbox.CB1:
            self.cfg.model = buttonbox.CB1      # from now on it does not change when the box is unplugged
            p = self.place()
            if p.scale != 1.0:
                p.scale = 1.0
                buttonbox.save(p, self.place_path())

    def status(self) -> str:
        return "Shown" if self.cfg.visible else "Hidden in the game"

    def on_visible(self, on: bool) -> None:
        if on and not self._loading and self.model == buttonbox.CB1:
            self._take_cb1()
        super().on_visible(on)

    def on_behind(self, on: bool) -> None:
        if not self._loading:
            p = self.place()
            p.behind = on
            buttonbox.save(p, self.place_path())
            self._stamp = self.stamp()

    def on_size(self, *_) -> None:
        if self._loading:
            return
        self.cfg.size = {**{k: s.value() for k, s in self.size_spins.items()}, "margin": self.margin_spin.value()}
        self.cfg.roll_deg = self.roll_combo.currentData()
        if self.is_simple():
            self.fit_place()
        self._show_simple()
        self.write_timer.start()
        self.win.changed()

    # ---------- the model ----------

    @property
    def model(self) -> str:
        c = self.cfg
        # 29.12: test builds saved "box" by themselves, without sizes: that is not a choice
        known = c.model == buttonbox.CB1 or c.model == buttonbox.BOX and bool(c.size)
        return c.model if known else buttonbox.CB1 if self._cb1_here else buttonbox.BOX

    def is_simple(self) -> bool:
        return not self.cfg.path and self.model == buttonbox.BOX

    def ready_id(self) -> str:
        return next(mid for mid, m in self.MODELS.items() if m == self.model)

    def choose_ready(self, mid: str) -> None:
        if self.MODELS[mid] == buttonbox.CB1:
            self._take_cb1()
        self.cfg.model = self.MODELS[mid]
        if not self.cfg.size:
            self.cfg.size = vars(self.size)

    def ready_mesh(self, mid: str) -> Mesh:
        return buttonbox.ready_mesh(self.MODELS[mid], self.size, 0.0)       # upright: how it is mounted is yours

    def place(self) -> buttonbox.BoxPlace:
        return buttonbox.load(self.place_path()) or buttonbox.BoxPlace()

    def fit_place(self) -> None:
        """The overlay stretches only the simple box. What it has set is already in the sizes here."""
        p, simple = self.place(), self.is_simple()
        want = (1.0, 1.0, 1.0)
        if p.resizable == simple and p.stretch == want and not (simple and p.scale != 1.0):
            return
        p.stretch, p.resizable = want, simple
        if simple:
            p.scale = 1.0
        buttonbox.save(p, self.place_path())
        self._stamp = self.stamp()

    @property
    def size(self) -> buttonbox.BoxSize:
        return buttonbox.size_from_dict(self.cfg.size)

    @property
    def roll(self) -> int:
        return self.cfg.roll_deg if self.cfg.roll_deg in dict(ROLLS) else 0

    def import_options(self) -> buttonbox.ImportOptions:
        """From studio.json: what is broken there is the default."""
        o, d = buttonbox.ImportOptions(), self.cfg.import_opts if isinstance(self.cfg.import_opts, dict) else {}
        for key, _c, lo, hi in FILE_SIZES:
            v = d.get(key)
            if isinstance(v, (int, float)) and not isinstance(v, bool) and math.isfinite(v):
                setattr(o, key, float(min(max(v, lo), hi)))
        o.up = d.get("up") if d.get("up") in shifter_model.UP else o.up
        return o

    def show_model(self, note: str = "", bad: bool = False) -> None:
        """What is chosen, and the picture of what is in the game."""
        c = self.cfg
        self.model_name.setText(self.title())
        self.size_card.setVisible(self.is_simple())
        self.file_card.setVisible(bool(c.path) and not c.ready)
        self.model_label.setText(note)
        self.model_label.setVisible(bool(note))
        self.model_label.setStyleSheet(f"color: {theme.WARN};" if bad else "")
        if not c.path:
            self._show_simple()
            return
        try:
            self.view.set_mesh(read_obj(settings.data_dir() / buttonbox.PART))
        except (OSError, ValueError, IndexError):
            pass

    def _show_simple(self) -> None:
        if not self.cfg.path:       # with the sizes from the overlay
            size = buttonbox.in_the_game(self.size, self.place(), self.roll) if self.is_simple() else self.size
            self.view.set_mesh(buttonbox.rolled(buttonbox.ready_mesh(self.model, size, size.margin), self.roll))

    @staticmethod
    def place_path() -> Path:
        return settings.button_box_path()

    def import_values(self) -> dict:
        return {"up": self.up_combo.currentData(), **{k: s.value() for k, s in self.file_spins.items()}}

    def write_simple(self) -> None:
        if self.is_simple() and self.size != (real := buttonbox.in_the_game(self.size, self.place(), self.roll)):
            self.cfg.size = vars(real)          # what the overlay has set goes into the file
        buttonbox.write_obj(buttonbox.rolled(buttonbox.ready_mesh(self.model, self.size, self.size.margin), self.roll),
                            settings.data_dir() / buttonbox.PART)
        self.fit_place()

    def builder(self):
        path, opts, margin, roll = self.cfg.path, self.import_options(), self.size.margin, self.roll
        if self.cfg.ready:
            return lambda: buttonbox.from_ready(path, margin, roll)
        return lambda: buttonbox.import_file(path, opts, margin, roll)

    def write_meshes(self, meshes) -> None:
        buttonbox.write(meshes, settings.data_dir())
        self.fit_place()
