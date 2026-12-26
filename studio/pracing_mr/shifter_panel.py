"""The Shifter object of the Cockpit page (26.12): input, model, position, visibility.

The model is a simple box and lever from its sizes, or a 3D file: your own or one that people shared (as with the wheel).
"""
from __future__ import annotations

import math
from pathlib import Path

from PySide6.QtCore import Qt, QTimer
from PySide6.QtWidgets import (QCheckBox, QComboBox, QDoubleSpinBox, QFileDialog, QGridLayout, QHBoxLayout, QLabel, QSpinBox,
                               QWidget)

from . import __version__, bindings, joystick, model_import, model_library, settings, shifter, shifter_model, theme
from .cockpit import section
from .mesh_view import MeshView3D
from .model_library_dialog import Jobs, LibraryDialog, ShareDialog, render_photo
from .wheel_mesh import Mesh, read_obj

SIZES = (("width", "Box: left to right"), ("depth", "Box: front to back"), ("height", "Box height"),
         ("base", "Base plate: front to back"), ("lever", "Lever above the box, with the knob"),
         ("knob", "Knob thickness"))
FILE_SIZES = (("height_mm", "Whole shifter: bottom to the top of the knob", 80, 900), ("box_mm", "Box: bottom to where the lever comes out", 0, 800),
              ("turn_deg", "Turn", -180, 180))
UPS = (("z", "Z up"), ("y", "Y up"), ("x", "X up"), ("-z", "Z down"), ("-y", "Y down"), ("-x", "X down"))


class ShifterPanel:
    """Builds the sections and keeps them in step with StudioSettings.shifter and shifter.ini."""

    def __init__(self, window, field):
        self.win, self.field = window, field
        self._loading = False
        self._stamp = None
        self.jobs = Jobs(window)
        self._building = self._again = False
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
        self.model_label = theme.hint("")
        view.body.addWidget(self.model_label)
        row = QHBoxLayout()
        self.file_button = theme.button("3D file...")
        self.file_button.clicked.connect(lambda: self.on_file())
        self.library_button = theme.button("Shifter models...")
        self.library_button.setToolTip("Models shared by other people and the ones on this PC.")
        self.library_button.clicked.connect(lambda: self.on_library())
        self.share_button = theme.button("Share my model...")
        self.share_button.setToolTip("Offers your shifter model to everyone, with a photo and a description.")
        self.share_button.clicked.connect(lambda: self.on_share())
        for b in (self.file_button, self.library_button, self.share_button):
            row.addWidget(b)
        view.body.addLayout(row)
        self.margin_spin = QDoubleSpinBox(minimum=0, maximum=20, singleStep=0.5, decimals=1, suffix=" mm")
        self.margin_spin.valueChanged.connect(self.on_size)
        view.body.addWidget(self.field("Margin around it (only on this PC)", self.margin_spin))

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
        self.simple_button = theme.button("Use the simple box instead")
        self.simple_button.clicked.connect(lambda: self.on_simple())
        view.body.addWidget(self.simple_button)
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
        return section(view, card, self.file_card)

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
        self.size_card.setVisible(not c.path)
        self.file_card.setVisible(bool(c.path) and not c.ready)
        self.simple_button.setVisible(bool(c.path))
        self.model_label.setText(note or (Path(c.path).name if c.path and not c.ready else
                                          "From Shifter models" if c.path else "A simple box and lever, from your sizes"))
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

    def on_file(self, path: str | None = None) -> None:
        if path is None:
            path, _ = QFileDialog.getOpenFileName(self.win, "3D model of the shifter", "", "3D models (" +
                                                  " ".join(f"*{e}" for e in model_import.EXTENSIONS) + ")")
        if path:
            self.keep_mine()
            self.cfg.path, self.cfg.ready = str(path), False
            self.write_model()
            self.win.changed()

    def on_import(self, *_) -> None:
        if not self._loading:
            self.cfg.import_opts = {"up": self.up_combo.currentData(), **{k: s.value() for k, s in self.file_spins.items()}}
            self.write_timer.start()
            self.win.changed()

    def on_simple(self) -> None:
        self.keep_mine()
        self.cfg.path, self.cfg.ready = "", False
        self.write_model()
        self.win.changed()

    def library(self) -> model_library.Library:
        return model_library.Library(kind=model_library.SHIFTER)

    def keep_mine(self, lib=None) -> None:
        """Another model never loses your own file: it goes to the list as "My shifter"."""
        whole = settings.data_dir() / "shifter_model.obj"
        if self.cfg.path and not self.cfg.ready and whole.exists() and not self._building:
            try:
                (lib or self.library()).keep(whole, render_photo(whole))
            except (OSError, ValueError, IndexError, model_library.LibraryError):
                pass

    def on_library(self, library=None, sync: bool = True) -> LibraryDialog:
        lib = library or self.library()
        whole = settings.data_dir() / "shifter_model.obj"
        dlg = LibraryDialog(self.win, lib, lib.find(whole) if self.cfg.path else "", sync)
        dlg.setAttribute(Qt.WA_DeleteOnClose)
        dlg.load_requested.connect(lambda mid: self.load_shared(lib, mid))
        dlg.open()
        return dlg

    def load_shared(self, lib, mid: str) -> None:
        self.keep_mine(lib)
        self.cfg.path, self.cfg.ready = str(lib.obj(mid)), True
        self.write_model()
        self.win.changed()

    def on_share(self) -> ShareDialog | None:
        whole = settings.data_dir() / "shifter_model.obj"
        if self._building:
            self.show_model("Wait until the model is ready.", True)
            return None
        if not self.cfg.path:          # the simple box can be shared too: its sizes, without the margin
            size = self.size
            size.margin = 0.0
            shifter_model.wheel_mesh.write_obj(shifter.both_meshes(size), whole)
        if not whole.exists():
            self.show_model("No model to share yet: turn the shifter on first.", True)
            return None
        dlg = ShareDialog(self.win, whole, __version__, kind=model_library.SHIFTER)
        dlg.setAttribute(Qt.WA_DeleteOnClose)
        dlg.open()
        return dlg

    def write_model(self) -> None:
        """Only for people who use a shifter: without the files the layer has nothing to draw. A 3D file takes a second or
        two, in the background; a change meanwhile builds it again. If it fails, the game keeps the last good one."""
        c = self.cfg
        if not c.path:
            if c.visible:
                shifter.write_models(self.size, settings.data_dir())
            self.show_model()
            return
        if self._building:
            self._again = True
            return
        self._building = True
        self.show_model("Loading the model...")
        path, ready, opts, margin = c.path, c.ready, self.import_options(), self.size.margin
        self.jobs.run(lambda: shifter_model.from_ready(path, margin) if ready
                      else shifter_model.import_file(path, opts, margin), self._built)

    def _built(self, meshes, error) -> None:
        self._building = False
        if self._again:
            self._again = False
            self.write_model()
            return
        if not self.cfg.path:                  # back to the simple box meanwhile
            return
        if not error:
            try:
                shifter_model.write(meshes, settings.data_dir())
            except OSError as e:
                error = str(e)
        self.show_model(f"The model cannot be loaded: {error}" if error else "", bool(error))
