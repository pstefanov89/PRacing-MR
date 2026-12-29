"""The Shifter object of the Cockpit page (26.12): input, model, position, visibility.

The model is a simple box and lever from its sizes, or a 3D file: your own or one that people shared (as with the wheel).
"""
from __future__ import annotations

import math
import time
from pathlib import Path

from PySide6.QtWidgets import (QCheckBox, QComboBox, QDoubleSpinBox, QGridLayout, QHBoxLayout, QLabel, QSpinBox, QWidget)

from . import bindings, joystick, model_library, settings, shifter, shifter_model, theme
from .cockpit import section
from .mesh_view import MeshView3D
from .rig_panel import RigPanel
from .wheel_mesh import Mesh, read_obj

SIZES = (("width", "Box: left to right"), ("depth", "Box: front to back"), ("height", "Box height"),
         ("base", "Base plate: front to back"), ("lever", "Lever above the box, with the knob"),
         ("knob", "Knob thickness"))
FILE_SIZES = (("height_mm", "Whole shifter: bottom to the top of the knob", 80, 900), ("box_mm", "Box: bottom to where the lever comes out", 0, 800),
              ("turn_deg", "Turn", -180, 180))
UPS = (("z", "Z up"), ("y", "Y up"), ("x", "X up"), ("-z", "Z down"), ("-y", "Y down"), ("-x", "X down"))


class ShifterPanel(RigPanel):
    """Builds the sections and keeps them in step with StudioSettings.shifter and shifter.ini."""

    KIND, WHOLE = model_library.SHIFTER, "shifter_model.obj"
    READY = {"ready-shifter": ("Simple box and lever", "For any H-pattern shifter: you set the sizes.")}

    def __init__(self, window, field):
        super().__init__(window, field)
        self.finder: shifter.Finder | None = None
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
        self.find_button = theme.button("Set up the gears")
        self.find_button.clicked.connect(self.on_find)
        self.skip_button = theme.button("My shifter does not have it")
        self.skip_button.clicked.connect(self.on_skip)
        row = QHBoxLayout()
        row.addWidget(self.find_button)
        row.addWidget(self.skip_button)
        row.addStretch(1)
        self.find_label = QLabel()
        self.find_label.setWordWrap(True)
        card.body.addLayout(row)
        card.body.addWidget(self.find_label)
        # 29.12: всяка предавка със своя бутон (на лоста на потребителя са в обратен ред)
        grid = QGridLayout()
        grid.setHorizontalSpacing(14)
        self.gear_spins: list[QSpinBox] = []
        self.set_buttons = []
        for i, name in enumerate(shifter.GEAR_NAMES):
            spin = QSpinBox(minimum=0, maximum=32)
            spin.setSpecialValueText("None")
            spin.valueChanged.connect(self.on_input)
            one = theme.button("Set")
            one.setToolTip(f"Put the lever in {name.lower() if i == 6 else name} and hold it there")
            one.clicked.connect(lambda _=False, g=i + 1: self.start_find([g]))
            line = QHBoxLayout()
            line.addWidget(spin, 1)
            line.addWidget(one)
            self.gear_spins.append(spin)
            self.set_buttons.append(one)
            grid.addWidget(self.field(f"{name}: button", line), i // 2, i % 2)
        card.body.addLayout(grid)
        self.gear_label = QLabel()
        card.body.addWidget(self.gear_label)
        card.body.addWidget(theme.hint("The model's lever leans with your gear, so it stays on the real one. Put it in "
                                       "each gear: the name here must match."))
        return section(card)

    def _model(self) -> QWidget:
        form = theme.Card("Your shifter as a 3D model")
        form.body.addWidget(self.model_row())
        self.model_label = theme.hint("")
        form.body.addWidget(self.model_label)
        view = theme.Card()
        self.view = MeshView3D()
        self.view.setMinimumHeight(260)
        self.view.yaw, self.view.pitch = 35.0, 25.0       # the lever and two sides of the box
        view.body.addWidget(self.view)
        self.margin_spin = QDoubleSpinBox(minimum=0, maximum=20, singleStep=0.5, decimals=1, suffix=" mm")
        self.margin_spin.valueChanged.connect(self.on_size)
        form.body.addWidget(self.field("Margin around it (only on this PC)", self.margin_spin))

        self.file_card = theme.Card("Your 3D file")
        self.up_combo = QComboBox()
        for key, text in UPS:
            self.up_combo.addItem(text, key)
        self.up_combo.currentIndexChanged.connect(self.on_import)
        grid = QGridLayout()
        grid.setHorizontalSpacing(14)
        grid.addWidget(self.field("Which way is up in the file", self.up_combo), 0, 0)
        self.file_spins: dict[str, QDoubleSpinBox] = {}
        for i, (key, caption, lo, hi) in enumerate(FILE_SIZES, 1):
            spin = QDoubleSpinBox(minimum=lo, maximum=hi, singleStep=90.0 if key == "turn_deg" else 1.0, decimals=1,
                                  suffix="°" if key == "turn_deg" else " mm")
            spin.valueChanged.connect(self.on_import)
            self.file_spins[key] = spin
            grid.addWidget(self.field(caption, spin), i // 2, i % 2)
        self.file_card.body.addLayout(grid)
        self.file_card.body.addWidget(theme.hint("Everything above the box that belongs to the lever leans with the gear. "
                                                 "The knob is toward the top; the front of the shifter is away from you."))
        card = self.size_card = theme.Card("Size of your shifter")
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
        return section(form, card, self.file_card, view)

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
        self.gate_spin = QDoubleSpinBox(minimum=0, maximum=40, singleStep=1.0, decimals=1, suffix=" mm")
        self.gate_spin.valueChanged.connect(self.on_place)
        lay.body.addWidget(self.field("Lever forward / back: from the middle to a gear, at the box", self.travel_spin))
        lay.body.addWidget(self.field("Lever left / right: from one gate to the next, at the box", self.gate_spin))
        reset = theme.button("Default movement")
        reset.clicked.connect(self.on_default_movement)
        lay.body.addWidget(reset)
        lay.body.addWidget(theme.hint("If the lever of the model leans less than yours, raise these. Also in the game: "
                                      "overlay, tab Shifter."))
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
        self.show_gears()
        size = shifter.size_from_dict(c.size)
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
        p = shifter.load(settings.shifter_path()) or shifter.ShifterPlace()
        self._loading = True
        self.reverse_combo.setCurrentIndex(self.reverse_combo.findData(p.reverse))
        self.travel_spin.setValue(p.travel_mm)
        self.gate_spin.setValue(p.gate_mm)
        self._loading = False
        self.place_label.setText(f"From the wheel: {abs(p.x) * 1000:.0f} mm {'right' if p.x >= 0 else 'left'}, "
                                 f"{abs(p.y) * 1000:.0f} mm {'above' if p.y > 0 else 'below'}, "
                                 f"{abs(p.z) * 1000:.0f} mm {'closer' if p.z > 0 else 'farther'}. "
                                 f"Turn {-p.yaw_deg + 0.0:.1f}°, tilt {-p.pitch_deg + 0.0:.1f}°, size {p.scale * 100:.1f} %")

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
        self.show_find()

    def show_gears(self) -> None:
        was, self._loading = self._loading, True
        for spin, b in zip(self.gear_spins, shifter.gears_from(self.cfg.gears)):
            spin.setValue(b)
        self._loading = was

    def on_find(self) -> None:
        """All gears, one after another; the second press cancels and nothing changes."""
        if self.finder:
            self.finder = None
            self.show_find()
        else:
            self.start_find(range(1, 8), whole=True)

    def start_find(self, gears, whole: bool = False) -> None:
        self.win.refresh_devices()
        c = self.cfg
        dev = next((d for d in self.win.devices if d.name == c.device_name), None) if c.device_name else None
        self.finder = shifter.Finder(self.win.engine.read_buttons(), gears,
                                     self._device_id(dev) if dev and not whole else -1)
        self.show_find()

    def _device_id(self, dev) -> int:
        found = joystick.find_device(self.win.devices, dev.name, self.cfg.device_id)
        return found.id if found else -1

    def on_skip(self) -> None:
        if self.finder:
            self.finder.skip()
            self.after_step()

    def show_find(self, note: str = "") -> None:
        f, c = self.finder, self.cfg
        self.find_button.setText("Cancel" if f else "Set up the gears")
        self.skip_button.setVisible(bool(f) and f.device >= 0)
        if f:
            name = shifter.GEAR_NAMES[f.gear - 1]
            text = f"Put the lever in {'reverse' if f.gear == 7 else name + ' gear'} and hold it there..."
            if not f.found and f.device < 0:
                text += " If it is there already, take it out and put it back."
        else:
            text = note or ("" if c.device_name else "No shifter chosen: the lever of the model does not move.")
        self.find_label.setText(text)
        self.find_label.setVisible(bool(text))
        self.find_label.setStyleSheet(f"color: {theme.WARN};" if f or not c.device_name else "")

    def look_for_shifter(self) -> None:
        if self.finder and self.finder.feed(time.monotonic(), self.win.engine.read_buttons()):
            self.after_step()

    def after_step(self) -> None:
        f, c = self.finder, self.cfg
        if f.gear:
            self.show_find()
            return
        self.finder = None
        dev = next((d for d in self.win.devices if d.id == f.device), None)
        if dev is None:
            self.show_find("The shifter is not connected any more. Try again.")
            return
        c.device_id, c.device_name = dev.id, dev.name
        c.gears = shifter.with_found(shifter.gears_from(c.gears), f.found)
        self.show_gears()
        self.fill_devices(self.win.devices)
        self.show_find("Done. The lever of the model follows yours.")
        self.win.changed()

    def tick(self) -> None:
        self.look_for_shifter()
        text = f"Gear now: {shifter.gear_text(self.win.engine.state.gear)}" if self.cfg.device_name else "Gear now: –"
        if text != self.gear_label.text():
            self.gear_label.setText(text)

    def status(self) -> str:
        if not self.cfg.visible:
            return "Hidden in the game"
        return "Shown" + ("" if self.cfg.device_name else " · no input")

    def on_device(self, _i) -> None:
        if not self._loading and self.device_combo.currentData() is not None:
            self.cfg.device_id, self.cfg.device_name = self.device_combo.currentData()
            self.finder = None
            self.show_find()
            self.win.changed()

    def on_input(self, *_) -> None:
        if not self._loading:
            self.cfg.gears = [s.value() for s in self.gear_spins]
            self.win.changed()

    def on_size(self, *_) -> None:
        if self._loading:
            return
        self.cfg.size = {**{k: s.value() for k, s in self.size_spins.items()}, "margin": self.margin_spin.value()}
        if not self.cfg.path:
            self.view.set_mesh(shifter.both_meshes(self.size))
        self.write_timer.start()
        self.win.changed()

    def on_default_size(self) -> None:
        self._loading = True
        for k, s in self.size_spins.items():
            s.setValue(getattr(shifter.ShifterSize(), k))
        self.margin_spin.setValue(shifter.ShifterSize().margin)
        self._loading = False
        self.on_size()

    def on_place(self, *_) -> None:
        if self._loading:
            return
        p = shifter.load(settings.shifter_path()) or shifter.ShifterPlace()    # the place is the overlay's
        p.reverse, p.travel_mm, p.gate_mm = self.reverse_combo.currentData(), self.travel_spin.value(), self.gate_spin.value()
        shifter.save(p, settings.shifter_path())
        self.load_place()

    def on_default_movement(self) -> None:
        d = shifter.ShifterPlace()
        self._loading = True
        self.travel_spin.setValue(d.travel_mm)
        self.gate_spin.setValue(d.gate_mm)
        self._loading = False
        self.on_place()

    # ---------- the model ----------

    @property
    def size(self) -> shifter.ShifterSize:
        return shifter.size_from_dict(self.cfg.size)

    def import_options(self) -> shifter_model.ImportOptions:
        """From studio.json: what is broken there is the default."""
        o, d = shifter_model.ImportOptions(), self.cfg.import_opts if isinstance(self.cfg.import_opts, dict) else {}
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
        self.size_card.setVisible(not c.path)
        self.file_card.setVisible(bool(c.path) and not c.ready)
        self.model_label.setText(note)
        self.model_label.setVisible(bool(note))
        self.model_label.setStyleSheet(f"color: {theme.WARN};" if bad else "")
        if not c.path:
            self.view.set_mesh(shifter.both_meshes(self.size))
            return
        try:
            a, b = (read_obj(settings.data_dir() / n) for n in ("shifter.obj", "shifter_lever.obj"))
            from numpy import vstack
            self.view.set_mesh(Mesh(vstack([a.vertices.reshape(-1, 3), b.vertices]),
                                    vstack([a.faces.reshape(-1, 3), b.faces + len(a.vertices)])))
        except (OSError, ValueError, IndexError):
            pass

    @staticmethod
    def place_path() -> Path:
        return settings.shifter_path()

    def import_values(self) -> dict:
        return {"up": self.up_combo.currentData(), **{k: s.value() for k, s in self.file_spins.items()}}

    def ready_id(self) -> str:
        return "ready-shifter"

    def choose_ready(self, _mid: str) -> None:
        pass            # there is only one

    def ready_mesh(self, _mid: str) -> Mesh:
        size = self.size
        size.margin = 0.0
        return shifter.both_meshes(size)

    def write_simple(self) -> None:
        shifter.write_models(self.size, settings.data_dir())

    def builder(self):
        path, opts, margin = self.cfg.path, self.import_options(), self.size.margin
        if self.cfg.ready:
            return lambda: shifter_model.from_ready(path, margin)
        return lambda: shifter_model.import_file(path, opts, margin)

    @staticmethod
    def write_meshes(meshes) -> None:
        shifter_model.write(meshes, settings.data_dir())
