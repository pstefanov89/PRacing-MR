"""The Button box object of the Cockpit page (27.12): model, position, visibility. Its buttons need nothing here: they are
chosen on the Controls page, as before.

The model is ready made (PXN CB1), a simple box from its sizes, or a 3D file: your own or one that people shared.
"""
from __future__ import annotations

import math
from pathlib import Path

from PySide6.QtWidgets import QCheckBox, QComboBox, QDoubleSpinBox, QGridLayout, QHBoxLayout, QLabel, QWidget

from . import bindings, buttonbox, model_library, settings, shifter_model, theme
from .cockpit import section
from .mesh_view import MeshView3D
from .rig_panel import RigPanel
from .shifter_panel import UPS
from .wheel_mesh import Mesh, read_obj

MODELS = ((buttonbox.CB1, "PXN CB1"), (buttonbox.BOX, "Another one: a simple box from its sizes"))
ROLLS = ((0, "Upright"), (90, "On its side, top to the left"), (-90, "On its side, top to the right"), (180, "Upside down"))
SIZES = (("width", "Left to right"), ("height", "Bottom to top"), ("depth", "Thickness, without the buttons"),
         ("controls", "How far the buttons stick out"))
FILE_SIZES = (("height_mm", "Height of the front", 30, 600), ("turn_deg", "Turn", -180, 180))


class ButtonBoxPanel(RigPanel):
    """Builds the sections and keeps them in step with StudioSettings.buttonbox and button_box.ini."""

    KIND, WHOLE = model_library.BUTTONBOX, buttonbox.WHOLE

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
        view = theme.Card("Model")
        self.view = MeshView3D()
        self.view.setMinimumHeight(260)
        self.view.yaw, self.view.pitch = 30.0, 20.0
        view.body.addWidget(self.view)
        self.model_label = theme.hint("")
        view.body.addWidget(self.model_label)
        self.model_combo = QComboBox()
        for key, text in MODELS:
            self.model_combo.addItem(text, key)
        self.model_combo.currentIndexChanged.connect(self.on_model)
        self.model_field = self.field("Your button box", self.model_combo)
        view.body.addWidget(self.model_field)
        row = QHBoxLayout()
        self.file_button = theme.button("3D file...")
        self.file_button.clicked.connect(lambda: self.on_file())
        self.library_button = theme.button("Button box models...")
        self.library_button.setToolTip("Models shared by other people and the ones on this PC.")
        self.library_button.clicked.connect(lambda: self.on_library())
        self.share_button = theme.button("Share my model...")
        self.share_button.setToolTip("Offers your button box model to everyone, with a photo and a description.")
        self.share_button.clicked.connect(lambda: self.on_share())
        for b in (self.file_button, self.library_button, self.share_button):
            row.addWidget(b)
        view.body.addLayout(row)
        self.simple_button = theme.button("Use a ready one or a simple box instead")
        self.simple_button.clicked.connect(lambda: self.on_simple())
        view.body.addWidget(self.simple_button)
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
        view.body.addLayout(grid)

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
        return section(view, self.size_card, self.file_card)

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
        return section(card)

    # ---------- between the widgets and the files ----------

    def load(self) -> None:
        self._loading = True
        c, size = self.cfg, self.size
        self.model_combo.setCurrentIndex(self.model_combo.findData(self.model))
        self.roll_combo.setCurrentIndex(max(0, self.roll_combo.findData(c.roll_deg)))
        for key, spin in self.size_spins.items():
            spin.setValue(getattr(size, key))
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
        p = buttonbox.load(self.place_path()) or buttonbox.BoxPlace()
        self.place_label.setText(f"From the wheel: {abs(p.x) * 1000:.0f} mm {'right' if p.x >= 0 else 'left'}, "
                                 f"{abs(p.y) * 1000:.0f} mm {'above' if p.y > 0 else 'below'}, "
                                 f"{abs(p.z) * 1000:.0f} mm {'closer' if p.z > 0 else 'farther'}. "
                                 f"Turn {-p.yaw_deg + 0.0:.1f}°, tilt {p.pitch_deg:.1f}°, size {p.scale * 100:.1f} %")

    def refresh_keys(self) -> None:
        keys = bindings.load(settings.bindings_path())
        self.hint_label.setText(f"In the game: put the wheel in place first. Then open the overlay ({keys['overlay']}), "
                                "tab Button box, and move it onto the real one. It is linked to the wheel: recenter and "
                                "everything else that moves the wheel moves it too.")
        self.key_label.setText("Same as the switch on the button box tile. From the game: "
                               f"{keys['buttonbox_toggle']}, or a button in Controls.")

    def fill_devices(self, devices) -> None:
        """A CB1 plugged in: its model is chosen by itself, until you choose one."""
        self._cb1_here = any("PXN-CB1" in d.name.upper() for d in devices)
        if not self.cfg.model and self.model_combo.currentData() != self.model:
            self.load()

    def status(self) -> str:
        return "Shown" if self.cfg.visible else "Hidden in the game"

    def on_visible(self, on: bool) -> None:
        if on and not self._loading:
            self.cfg.model = self.model         # from now on it does not change when the box is unplugged
        super().on_visible(on)

    def on_model(self, *_) -> None:
        if not self._loading:
            self.cfg.model = self.model_combo.currentData()
            self.write_model()
            self.win.changed()

    def on_size(self, *_) -> None:
        if self._loading:
            return
        self.cfg.size = {**{k: s.value() for k, s in self.size_spins.items()}, "margin": self.margin_spin.value()}
        self.cfg.roll_deg = self.roll_combo.currentData()
        if not self.cfg.path:
            self.show_model()
        self.write_timer.start()
        self.win.changed()

    # ---------- the model ----------

    @property
    def model(self) -> str:
        known = self.cfg.model in (buttonbox.CB1, buttonbox.BOX)
        return self.cfg.model if known else buttonbox.CB1 if self._cb1_here else buttonbox.BOX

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
        self.model_field.setVisible(not c.path)
        self.size_card.setVisible(not c.path and self.model == buttonbox.BOX)
        self.file_card.setVisible(bool(c.path) and not c.ready)
        self.simple_button.setVisible(bool(c.path))
        self.model_label.setText(note or (Path(c.path).name if c.path and not c.ready else "From Button box models" if c.path
                                          else "184 x 144 x 78.5 mm" if self.model == buttonbox.CB1
                                          else "Measure it with a ruler"))
        self.model_label.setStyleSheet(f"color: {theme.WARN};" if bad else "")
        if not c.path:
            self.view.set_mesh(self._simple(self.size.margin))
            return
        try:
            self.view.set_mesh(read_obj(settings.data_dir() / buttonbox.PART))
        except (OSError, ValueError, IndexError):
            pass

    def _simple(self, margin: float) -> Mesh:
        return buttonbox.rolled(buttonbox.ready_mesh(self.model, self.size, margin), self.roll)

    @staticmethod
    def place_path() -> Path:
        return settings.button_box_path()

    def import_values(self) -> dict:
        return {"up": self.up_combo.currentData(), **{k: s.value() for k, s in self.file_spins.items()}}

    def simple_mesh(self) -> Mesh:
        return buttonbox.ready_mesh(self.model, self.size, 0.0)     # upright: how it is mounted is yours

    def write_simple(self) -> None:
        buttonbox.write_obj(self._simple(self.size.margin), settings.data_dir() / buttonbox.PART)

    def builder(self):
        path, opts, margin, roll = self.cfg.path, self.import_options(), self.size.margin, self.roll
        if self.cfg.ready:
            return lambda: buttonbox.from_ready(path, margin, roll)
        return lambda: buttonbox.import_file(path, opts, margin, roll)

    @staticmethod
    def write_meshes(meshes) -> None:
        buttonbox.write(meshes, settings.data_dir())
