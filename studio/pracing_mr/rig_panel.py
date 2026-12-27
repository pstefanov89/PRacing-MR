"""27.12: what the panels of the shifter and the button box share: the 3D model (from sizes, your own file, or one that
people shared) and when it is built again. The panels say what the object is (KIND, WHOLE, simple_mesh...)."""
from __future__ import annotations

from pathlib import Path

from PySide6.QtCore import Qt, QTimer
from PySide6.QtWidgets import QFileDialog

from . import __version__, model_import, model_library, settings, wheel_mesh
from .model_library_dialog import Jobs, LibraryDialog, ShareDialog, render_photo


class RigPanel:
    KIND: model_library.Kind
    WHOLE = ""          # the file for sharing in data_dir(): in metres, without the margin

    def __init__(self, window, field):
        self.win, self.field = window, field
        self._loading = False
        self._stamp = None
        self.jobs = Jobs(window)
        self._building = self._again = False
        self.write_timer = QTimer(window, singleShot=True, interval=300)
        self.write_timer.timeout.connect(self.write_model)

    # the panel's own: cfg, place_path(), load_place(), import_values(), simple_mesh() without the margin, write_simple(),
    # builder() -> what makes the meshes in the background, write_meshes(meshes), show_model(note, bad)

    def stamp(self):
        try:
            return self.place_path().stat().st_mtime_ns
        except OSError:
            return None

    def slow_tick(self) -> None:
        if self.stamp() != self._stamp:
            self.load_place()          # moved in the overlay

    def on_visible(self, on: bool) -> None:
        if self._loading:
            return
        self.cfg.visible = on
        if on:
            self.write_model()
        self.win.changed()

    def on_file(self, path: str | None = None) -> None:
        if path is None:
            path, _ = QFileDialog.getOpenFileName(self.win, f"3D model of the {self.KIND.noun}", "", "3D models (" +
                                                  " ".join(f"*{e}" for e in model_import.EXTENSIONS) + ")")
        if path:
            self.keep_mine()
            self.cfg.path, self.cfg.ready = str(path), False
            self.write_model()
            self.win.changed()

    def on_import(self, *_) -> None:
        if not self._loading:
            self.cfg.import_opts = self.import_values()
            self.write_timer.start()
            self.win.changed()

    def on_simple(self) -> None:
        self.keep_mine()
        self.cfg.path, self.cfg.ready = "", False
        self.write_model()
        self.win.changed()

    def library(self) -> model_library.Library:
        return model_library.Library(kind=self.KIND)

    def keep_mine(self, lib=None) -> None:
        """Another model never loses your own file: it goes to the list as "My ..."."""
        whole = settings.data_dir() / self.WHOLE
        if self.cfg.path and not self.cfg.ready and whole.exists() and not self._building:
            try:
                (lib or self.library()).keep(whole, render_photo(whole))
            except (OSError, ValueError, IndexError, model_library.LibraryError):
                pass

    def on_library(self, library=None, sync: bool = True) -> LibraryDialog:
        lib = library or self.library()
        whole = settings.data_dir() / self.WHOLE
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
        whole = settings.data_dir() / self.WHOLE
        if self._building:
            self.show_model("Wait until the model is ready.", True)
            return None
        if not self.cfg.path:          # the simple one can be shared too
            wheel_mesh.write_obj(self.simple_mesh(), whole)
        if not whole.exists():
            self.show_model("No model to share yet: turn it on first.", True)
            return None
        dlg = ShareDialog(self.win, whole, __version__, kind=self.KIND)
        dlg.setAttribute(Qt.WA_DeleteOnClose)
        dlg.open()
        return dlg

    def write_model(self) -> None:
        """Only for people who use it: without the files the layer has nothing to draw. A 3D file takes a second or
        two, in the background; a change meanwhile builds it again. If it fails, the game keeps the last good one."""
        c = self.cfg
        if not c.path:
            if c.visible:
                self.write_simple()
            self.show_model()
            return
        if self._building:
            self._again = True
            return
        self._building = True
        self.show_model("Loading the model...")
        self.jobs.run(self.builder(), self._built)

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
                self.write_meshes(meshes)
            except OSError as e:
                error = str(e)
        self.show_model(f"The model cannot be loaded: {error}" if error else "", bool(error))
