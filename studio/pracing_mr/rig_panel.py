"""27.12: what the panels of the shifter and the button box share: the 3D model (from sizes, your own file, or one that
people shared) and when it is built again. The panels say what the object is (KIND, WHOLE, READY...).
29.12 (the user: "they must be the same"): the menu is the one of the wheel: the name of the model and one button; files,
ready ones, sharing, export, names and deleting are in the same window."""
from __future__ import annotations

from pathlib import Path

from PySide6.QtCore import Qt, QTimer
from PySide6.QtWidgets import QHBoxLayout, QLabel, QWidget

from . import __version__, model_library, settings, theme
from .model_library import IN_GAME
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
        self._whole_of = (self.cfg.path, self.cfg.ready)       # what WHOLE was made from
        self.write_timer = QTimer(window, singleShot=True, interval=300)
        self.write_timer.timeout.connect(self.write_model)

    # the panel's own: cfg, READY (id in the list -> name, about), ready_id(), ready_mesh(id) without the margin,
    # choose_ready(id), place_path(), load_place(), import_values(), write_simple(), builder() -> what makes the meshes in the background, write_meshes(meshes), show_model(note, bad)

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

    def model_row(self) -> QWidget:
        """The same row as on the page of the wheel."""
        self.model_name = QLabel()
        self.model_name.setTextFormat(Qt.PlainText)
        self.model_name.setStyleSheet("font-size: 16px; font-weight: 600;")
        self.library_button = theme.button(f"{self.KIND.title}...")
        self.library_button.setToolTip("Open your own 3D file, choose a ready one or one that other people shared, or "
                                       "share yours.")
        self.library_button.clicked.connect(lambda: self.on_library())
        row = QHBoxLayout()
        row.addWidget(self.model_name, 1)
        row.addWidget(self.library_button)
        return self.field("Model", row)

    def title(self) -> str:
        """The name that the list shows."""
        c = self.cfg
        if not c.path:
            return self.READY[self.ready_id()][0]
        lib = self.library()
        if c.ready:
            e = lib.installed().get(Path(c.path).parent.name)
            return e.title if e else self.KIND.mine
        d = lib.labels().get(model_library.sha_of(settings.data_dir() / self.WHOLE), {})
        return f"{d.get('brand', '')} {d.get('model', '')}".strip() or f"{self.KIND.mine} {Path(c.path).stem}"

    def on_file(self, path: str) -> None:
        self.keep_mine()
        self.cfg.path, self.cfg.ready = str(path), False
        self.write_model()
        self.win.changed()

    def on_import(self, *_) -> None:
        if not self._loading:
            self.cfg.import_opts = self.import_values()
            self.write_timer.start()
            self.win.changed()

    def load_ready(self, mid: str) -> None:
        self.keep_mine()
        self.cfg.path, self.cfg.ready = "", False
        self.choose_ready(mid)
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
        lib, c = library or self.library(), self.cfg
        whole = settings.data_dir() / self.WHOLE
        for mid, (name, about) in self.READY.items():
            lib.add_ready(mid, self.ready_mesh(mid), name, about, render_photo)
        current = self.ready_id() if not c.path else Path(c.path).parent.name if c.ready else lib.find(whole)
        if c.path and not c.ready and not current and not self._building and \
                lib.add_own(IN_GAME, whole, Path(c.path).stem, render_photo):
            current = IN_GAME
        # there is no Save here: what is loaded is in the game
        dlg = LibraryDialog(self.win, lib, current, sync, current)
        dlg.setAttribute(Qt.WA_DeleteOnClose)
        dlg.load_requested.connect(lambda mid: self.load_from_list(lib, mid))
        dlg.share_requested.connect(lambda mid: self.on_share(mid, lib))
        dlg.file_requested.connect(self.on_file)
        dlg.finished.connect(lambda _r: self.model_name.setText(self.title()))      # it may have a new name
        dlg.open()
        return dlg

    def load_from_list(self, lib, mid: str) -> None:
        if mid in self.READY:
            self.load_ready(mid)
            return
        self.keep_mine(lib)
        self.cfg.path, self.cfg.ready = str(lib.obj(mid)), True
        self.write_model()
        self.win.changed()

    def on_share(self, mid: str, lib) -> ShareDialog:
        e = lib.installed()[mid]
        dlg = ShareDialog(self.win, lib.obj(mid), __version__, name=e.title, known=lib.label(e), kind=self.KIND)
        sha = model_library.sha_of(lib.obj(mid))
        dlg.sent.connect(lambda gz: lib.mark_sent(sha, gz))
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
                whole = settings.data_dir() / self.WHOLE
                was, same = model_library.sha_of(whole), self._whole_of == (self.cfg.path, self.cfg.ready)
                self.write_meshes(meshes)
                if same and not self.cfg.ready:     # the same file with other settings: its name and note stay
                    self.library().carry_label(was, model_library.sha_of(whole))
                self._whole_of = (self.cfg.path, self.cfg.ready)
            except OSError as e:
                error = str(e)
        self.show_model(f"The model cannot be loaded: {error}" if error else "", bool(error))
