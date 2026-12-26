"""The Shifter object of the Cockpit page (26.12): input, size of the model, position, visibility."""
from __future__ import annotations

from PySide6.QtCore import QTimer
from PySide6.QtWidgets import QCheckBox, QComboBox, QDoubleSpinBox, QGridLayout, QHBoxLayout, QLabel, QSpinBox, QWidget

from . import bindings, joystick, settings, shifter, theme
from .cockpit import section
from .mesh_view import MeshView3D

SIZES = (("width", "Box: left to right"), ("depth", "Box: front to back"), ("height", "Box height"),
         ("base", "Base plate: front to back"), ("lever", "Lever above the box, with the knob"),
         ("knob", "Knob thickness"), ("margin", "Margin around it"))


class ShifterPanel:
    """Builds the sections and keeps them in step with StudioSettings.shifter and shifter.ini."""

    def __init__(self, window, field):
        self.win, self.field = window, field
        self._loading = False
        self._stamp = None
        self.write_timer = QTimer(window, singleShot=True, interval=300)
        self.write_timer.timeout.connect(self.write_model)
        self.sections: list[tuple[str, QWidget]] = [
            ("Input", self._input()), ("Model", self._model()), ("Position", self._position()),
            ("Visibility", self._visibility())]
        self.load()

    @property
    def cfg(self):
        return self.win.cfg.shifter

    def _input(self) -> QWidget:
        card = theme.Card("Input device")
        self.device_combo = QComboBox()
        self.device_combo.currentIndexChanged.connect(self.on_device)
        refresh = theme.button("Refresh")
        refresh.clicked.connect(self.win.refresh_devices)
        row = QHBoxLayout()
        row.addWidget(self.device_combo, 1)
        row.addWidget(refresh)
        card.body.addWidget(self.field("Device", row))
        self.first_spin = QSpinBox(minimum=1, maximum=27)
        self.reverse_spin = QSpinBox(minimum=1, maximum=32)
        for s in (self.first_spin, self.reverse_spin):
            s.valueChanged.connect(self.on_input)
        grid = QGridLayout()
        grid.setHorizontalSpacing(14)
        grid.addWidget(self.field("Button of 1st gear", self.first_spin), 0, 0)
        grid.addWidget(self.field("Button of reverse", self.reverse_spin), 0, 1)
        card.body.addLayout(grid)
        self.gear_label = QLabel()
        card.body.addWidget(self.gear_label)
        card.body.addWidget(theme.hint("The model's lever leans with your gear, so it stays on the real one. Put it in "
                                       "each gear: the name here must match. Without a device the lever stays straight."))
        return section(card)

    def _model(self) -> QWidget:
        view = theme.Card("Model")
        self.view = MeshView3D()
        self.view.setMinimumHeight(260)
        self.view.yaw, self.view.pitch = 35.0, 25.0       # the lever and two sides of the box
        view.body.addWidget(self.view)
        card = theme.Card("Size of your shifter")
        grid = QGridLayout()
        grid.setHorizontalSpacing(14)
        self.size_spins: dict[str, QDoubleSpinBox] = {}
        for i, (key, caption) in enumerate(SIZES):
            lo, hi = shifter.SIZE_LIMITS[key]
            spin = QDoubleSpinBox(minimum=lo, maximum=hi, singleStep=1.0, decimals=1, suffix=" mm")
            spin.valueChanged.connect(self.on_size)
            self.size_spins[key] = spin
            grid.addWidget(self.field(caption, spin), i // 2, i % 2)
        card.body.addLayout(grid)
        reset = theme.button("Default size")
        reset.clicked.connect(self.on_default_size)
        card.body.addWidget(reset)
        card.body.addWidget(theme.hint("Measure it with a ruler. It is for a box with a straight lever (H-pattern, 6 "
                                       "gears and reverse)."))
        return section(view, card)

    def _position(self) -> QWidget:
        card = theme.Card("Place")
        self.place_label = QLabel()
        self.place_label.setWordWrap(True)
        card.body.addWidget(self.place_label)
        self.hint_label = theme.hint("")
        card.body.addWidget(self.hint_label)
        lay = theme.Card("Gears")
        self.reverse_combo = QComboBox()
        self.reverse_combo.addItem("Down on the right, next to 6th", "right")
        self.reverse_combo.addItem("Up on the left, next to 1st", "left")
        self.reverse_combo.currentIndexChanged.connect(self.on_place)
        self.travel_spin = QDoubleSpinBox(minimum=0, maximum=50, singleStep=1.0, decimals=1, suffix=" mm")
        self.travel_spin.valueChanged.connect(self.on_place)
        lay.body.addWidget(self.field("Where is reverse", self.reverse_combo))
        lay.body.addWidget(self.field("Lever travel at the box, from the middle to a gear", self.travel_spin))
        return section(card, lay)

    def _visibility(self) -> QWidget:
        card = theme.Card("In the game")
        self.visible_check = QCheckBox("Show the shifter in the game")
        self.visible_check.toggled.connect(self.on_visible)
        card.body.addWidget(self.visible_check)
        self.key_label = theme.hint("")
        card.body.addWidget(self.key_label)
        return section(card)

    # ---------- between the widgets and the files ----------

    def load(self) -> None:
        self._loading = True
        c = self.cfg
        self.first_spin.setValue(c.first_button)
        self.reverse_spin.setValue(c.reverse_button)
        size = shifter.size_from_dict(c.size)
        for key, spin in self.size_spins.items():
            spin.setValue(getattr(size, key))
        self.visible_check.setChecked(c.visible)
        self._loading = False
        self.view.set_mesh(shifter.both_meshes(size))
        self.load_place()
        self.refresh_keys()

    def load_place(self) -> None:
        self._stamp = self.stamp()
        p = shifter.load(settings.shifter_path()) or shifter.ShifterPlace()
        self._loading = True
        self.reverse_combo.setCurrentIndex(self.reverse_combo.findData(p.reverse))
        self.travel_spin.setValue(p.travel_mm)
        self._loading = False
        self.place_label.setText(f"From the wheel: {abs(p.x) * 1000:.0f} mm {'right' if p.x >= 0 else 'left'}, "
                                 f"{abs(p.y) * 1000:.0f} mm {'above' if p.y > 0 else 'below'}, "
                                 f"{abs(p.z) * 1000:.0f} mm {'closer' if p.z > 0 else 'farther'}. "
                                 f"Turn {-p.yaw_deg + 0.0:.1f}°, tilt {p.pitch_deg:.1f}°, size {p.scale * 100:.1f} %")

    @staticmethod
    def stamp():
        try:
            return settings.shifter_path().stat().st_mtime_ns
        except OSError:
            return None

    def refresh_keys(self) -> None:
        keys = bindings.load(settings.bindings_path())
        self.hint_label.setText(f"In the game: put the wheel in place first. Then open the overlay ({keys['overlay']}), "
                                "tab Shifter, and move it onto the real one. It is linked to the wheel: recenter and "
                                "everything else that moves the wheel moves the shifter with it.")
        self.key_label.setText("Same as the switch on the shifter tile. For a car with paddles, hide it from the game "
                               f"({keys['shifter_toggle']}, or a wheel button in Controls).")

    def fill_devices(self, devices) -> None:
        c, self._loading = self.cfg, True
        self.device_combo.clear()
        self.device_combo.addItem("None: the lever stays straight", (-1, ""))
        for d in devices:
            self.device_combo.addItem(f"{d.name}  [#{d.id + 1}]", (d.id, d.name))
        dev = joystick.find_device(devices, c.device_name, c.device_id) if c.device_name else None
        if dev:
            self.device_combo.setCurrentIndex(1 + devices.index(dev))
        elif c.device_name:
            self.device_combo.addItem(f"{c.device_name} (not connected)", (c.device_id, c.device_name))
            self.device_combo.setCurrentIndex(self.device_combo.count() - 1)
        self._loading = False

    def tick(self) -> None:
        text = f"Gear now: {shifter.gear_text(self.win.engine.state.gear)}" if self.cfg.device_name else "Gear now: –"
        if text != self.gear_label.text():
            self.gear_label.setText(text)

    def slow_tick(self) -> None:
        if self.stamp() != self._stamp:
            self.load_place()          # moved in the overlay

    def status(self) -> str:
        if not self.cfg.visible:
            return "Hidden in the game"
        return "Shown" + ("" if self.cfg.device_name else " · no input")

    def on_device(self, _i) -> None:
        if not self._loading and self.device_combo.currentData() is not None:
            self.cfg.device_id, self.cfg.device_name = self.device_combo.currentData()
            self.win.changed()

    def on_input(self, *_) -> None:
        if not self._loading:
            self.cfg.first_button, self.cfg.reverse_button = self.first_spin.value(), self.reverse_spin.value()
            self.win.changed()

    def on_size(self, *_) -> None:
        if self._loading:
            return
        self.cfg.size = {k: s.value() for k, s in self.size_spins.items()}
        self.view.set_mesh(shifter.both_meshes(shifter.size_from_dict(self.cfg.size)))
        self.write_timer.start()
        self.win.changed()

    def on_default_size(self) -> None:
        self._loading = True
        for k, s in self.size_spins.items():
            s.setValue(getattr(shifter.ShifterSize(), k))
        self._loading = False
        self.on_size()

    def on_place(self, *_) -> None:
        if self._loading:
            return
        p = shifter.load(settings.shifter_path()) or shifter.ShifterPlace()    # the place is the overlay's
        p.reverse, p.travel_mm = self.reverse_combo.currentData(), self.travel_spin.value()
        shifter.save(p, settings.shifter_path())
        self.load_place()

    def on_visible(self, on: bool) -> None:
        if self._loading:
            return
        self.cfg.visible = on
        if on:
            self.write_model()
        self.win.changed()

    def write_model(self) -> None:
        """Only for people who use a shifter: without the files the layer has nothing to draw."""
        if self.cfg.visible:
            shifter.write_models(shifter.size_from_dict(self.cfg.size), settings.data_dir())
