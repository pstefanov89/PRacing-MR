"""Раздел „Поле“ на Studio: колко от полето рисува играта, рамката около него и острата зона (foveated).

Всяка страна е половина от полето (50 = цялата). Показва колко пиксела ще рисува играта (от полето и резолюцията на
очилата, които слоят запомня) и картинка на очилата. Пише fov.ini (полето: след рестарт на играта; цветът: веднага).
10.12: каската е махната (до тогава беше в този раздел).
"""
from __future__ import annotations

import math
from dataclasses import asdict

import numpy as np
from PySide6.QtCore import Qt, QTimer
from PySide6.QtGui import QColor, QImage, QPixmap
from PySide6.QtWidgets import (QCheckBox, QColorDialog, QComboBox, QDoubleSpinBox, QFileDialog, QFormLayout,
                               QHBoxLayout, QInputDialog, QLabel, QPushButton, QSpinBox, QVBoxLayout, QWidget)

from . import fov, fov_check, fov_preview, gaze, settings, theme
from .fov_profiles import FovSettings, Profiles

MIN_HALF = round(fov.MIN_CROP * 50)  # 10 %: най-малко за половина


def crop_from_percent(out: float, inn: float, top: float, bottom: float) -> tuple[float, float, float, float]:
    """Проценти от Studio -> множители на тангентите за слоя (навън, навътре, горе, долу)."""
    return out / 50.0, inn / 50.0, top / 50.0, bottom / 50.0


def side_degrees(display, out: float, inn: float, top: float, bottom: float) -> dict:
    """Реалните градуси на всяка страна (лявото око): {"out": (сега, пълно), ...}. Пълното е от очилата
    (display_fov.ini), иначе Quest 3."""
    l, r, u, d = display.eyes[0] if display else fov_check.QUEST3_LEFT
    full = {"out": -l, "in": r, "top": u, "bottom": -d}
    k = {"out": out / 50.0, "in": inn / 50.0, "top": top / 50.0, "bottom": bottom / 50.0}
    return {s: (math.degrees(math.atan(math.tan(a) * k[s])), math.degrees(a)) for s, a in full.items()}


def read_image(path) -> np.ndarray | None:
    """RGB картинка (QImage чете и пътища с кирилица); None, ако не се чете."""
    img = QImage(str(path))
    return None if img.isNull() else fov_preview.from_qimage(img)


class FovTab(QWidget):
    def __init__(self, window):
        super().__init__()
        self.win = window  # MainWindow: cfg, changed(), note_restart()
        self._loading = True
        self.color = (0, 0, 0)
        self._last_crop = None  # за съобщението „рестартирай играта“

        lay = QHBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(24)
        left = QVBoxLayout()
        left.setSpacing(18)
        self.profiles = Profiles()
        prow = QHBoxLayout()
        self.profile_combo = QComboBox()
        self.profile_combo.activated.connect(self.on_profile)
        prow.addWidget(QLabel("Profile"))
        prow.addWidget(self.profile_combo, 1)
        save_p = theme.button("Save as...")
        save_p.clicked.connect(self.on_save_profile)
        del_p = theme.button("Delete", "ghost")
        del_p.clicked.connect(self.on_delete_profile)
        prow.addWidget(save_p)
        prow.addWidget(del_p)
        left.addLayout(prow)

        self.crop_box = theme.Card("Game field of view (saves GPU, after a game restart)")
        f = QFormLayout()
        f.setVerticalSpacing(10)
        self.crop_box.body.addLayout(f)
        # 27.11: полето вече е отрязано от друга програма (fov_check): тук не се реже още веднъж
        self.other_cut = QLabel()
        self.other_cut.setWordWrap(True)
        self.other_cut.setStyleSheet("background: #f5d76e; color: black; padding: 6px; font-weight: bold;")
        self.other_cut.hide()
        f.addRow(self.other_cut)
        self.spins, self.deg = {}, {}
        for key, text in (("out", "Outer (to the ear)"), ("in", "Inner (to the nose)"), ("top", "Top"), ("bottom", "Bottom")):
            sp = QDoubleSpinBox(minimum=MIN_HALF, maximum=50, decimals=1, singleStep=0.5, suffix=" %")
            sp.valueChanged.connect(self.changed)
            sp.valueChanged.connect(self.user_cut)
            self.spins[key] = sp
            self.deg[key] = QLabel()
            row = QHBoxLayout()
            row.setSpacing(12)
            row.addWidget(sp)
            row.addWidget(self.deg[key], 1)
            f.addRow(text, row)
        self.h_total = QLabel()
        f.addRow("Horizontal total", self.h_total)
        self.v_total = QLabel()
        f.addRow("Vertical total", self.v_total)
        self.color_button = theme.button("")
        self.color_button.clicked.connect(self.on_pick_color)
        f.addRow("Border colour", self.color_button)
        crop_hint = theme.hint("Each side is half of the view: 50 = all of it, 40 = 10 % cut. Degrees are for one "
                               "eye, from the headset. In VD: FOV Tangent 100 %, Fov Stencil off.")
        f.addRow(crop_hint)
        left.addWidget(self.crop_box)

        # 09.12 (потребителят): Quest 3 няма очи -> острата зона на foveated е в средата (таванът); наклонът я
        # сваля към волана. Наклонът важи веднага, включването - след рестарт на играта.
        # 11.12 (потребителят): „Sharp zone“ не казваше какво е: това е емулация на eye tracking
        self.gaze_box = theme.Card("Eye tracking emulation (dynamic foveated rendering)")
        self.gaze_box.body.addWidget(theme.hint(
            "For games with dynamic foveated rendering. Quest 3 has no eye tracking, so the sharp zone would sit in the "
            "centre of the lenses. This gives the game a fixed gaze a bit down, where your eyes rest and where you look "
            "while driving. The zone moves with your head, not with your eyes."))
        f = QFormLayout()
        self.gaze_box.body.addLayout(f)
        self.gaze_check = QCheckBox("Emulate eye tracking (after a game restart)")
        self.gaze_pitch = QSpinBox(minimum=round(gaze.MIN_PITCH), maximum=round(gaze.MAX_PITCH), suffix="°")
        self.gaze_pitch.setToolTip("Minus = down (to the wheel), plus = up. Changes at once, also in the game.")
        self.gaze_check.toggled.connect(self.on_gaze)
        self.gaze_pitch.valueChanged.connect(self.on_gaze)
        f.addRow(self.gaze_check)
        f.addRow("Gaze down (−) / up (+)", self.gaze_pitch)
        left.addWidget(self.gaze_box)
        self.left = left
        self._extra_at = left.count()      # add_card: карти от MainWindow (Antialiasing) след тази

        self.resolution = QLabel()
        self.resolution.setStyleSheet("font-weight: 600;")
        self.resolution.setWordWrap(True)
        left.addWidget(self.resolution)
        self.info = QLabel()
        self.info.setWordWrap(True)
        left.addWidget(self.info)
        left.addStretch(1)
        lay.addLayout(left, 1)
        self.preview = QLabel()
        self.preview.setMinimumSize(320, 320)
        self.preview.setAlignment(Qt.AlignCenter)
        self.preview.setStyleSheet(f"background: {theme.PANEL}; border-radius: 12px;")
        right = QVBoxLayout()
        right.addWidget(self.preview, 1)
        prow = QHBoxLayout()
        self.bg_button = theme.button("Game screenshot...")
        self.bg_button.setToolTip("Your own screenshot from the game as the background of this picture.")
        self.bg_button.clicked.connect(lambda: self.on_preview_bg())
        bg_clear = theme.button("Sample cockpit", "ghost")
        bg_clear.setToolTip("Back to the drawn sample cockpit as the background (no screenshot).")
        bg_clear.clicked.connect(lambda: (settings.fov_preview_bg_path().unlink(missing_ok=True), self.show_preview()))
        prow.addWidget(self.bg_button)
        prow.addWidget(bg_clear)
        right.addLayout(prow)
        lay.addLayout(right, 1)

        self.apply_timer = QTimer(self, singleShot=True, interval=300)  # не на всяко щракване
        self.apply_timer.timeout.connect(self.apply)
        self.load()

    def add_card(self, card: QWidget) -> None:
        """Карта в лявата колона, под емулацията на погледа."""
        self.left.insertWidget(self._extra_at, card)
        self._extra_at += 1

    # 27.11 (потребителят): само в Studio и само когато има драма: при отваряне на раздела или при опит за рязане,
    # ако полето вече е отрязано другаде (fov_state.ini от последното пускане на играта)
    def refresh_other_cut(self, show: bool = True) -> None:
        text = fov_check.message(fov_check.load_state())
        self.other_cut.setText(text)
        self.other_cut.setVisible(bool(text) and show)

    def user_cut(self, *_args) -> None:
        if not self._loading:
            self.refresh_other_cut()

    def showEvent(self, e):
        super().showEvent(e)
        self.refresh_other_cut()

    # --- настройки <-> контроли ---

    def load(self) -> None:
        s = self.win.cfg.fov_settings()
        crop = fov.load(settings.fov_path()) or fov.FovCrop()
        if not self.win.cfg.fov and (crop.outer < 1 or crop.inner < 1 or crop.up < 1 or crop.down < 1):
            # само fov.ini от по-стара версия: процентите оттам
            s.crop_out, s.crop_in = round(crop.outer * 50, 1), round(crop.inner * 50, 1)
            s.crop_top, s.crop_bottom = round(crop.up * 50, 1), round(crop.down * 50, 1)
        s.color = tuple(crop.border)       # цветът на рамката е този, който слоят ползва
        self._last_crop = self._restart_key(crop)
        self._fov_stamp = self.file_stamp()
        g = gaze.load(settings.gaze_path()) or gaze.Gaze()
        self._loading = True
        self.gaze_check.setChecked(g.on)
        self.gaze_pitch.setValue(round(g.pitch_deg))
        self.gaze_pitch.setEnabled(g.on)
        self._loading = False
        self.set_settings(s, apply=False)

    @staticmethod
    def file_stamp():
        """Съдържанието на fov.ini (малък файл; времето на файла не стига: два записа в един момент го пазят)."""
        try:
            return settings.fov_path().read_bytes()
        except OSError:
            return None

    def sync_from_file(self) -> bool:
        """17.12: fov.ini е сменен отвън (Save в overlay-а на играта): процентите оттам, без нов запис.
        Иначе следващата промяна в Studio връщаше старото поле."""
        self._fov_stamp = self.file_stamp()
        crop = fov.load(settings.fov_path())
        if crop is None:
            return False
        s = self.current()
        s.crop_out, s.crop_in = round(crop.outer * 50, 1), round(crop.inner * 50, 1)
        s.crop_top, s.crop_bottom = round(crop.up * 50, 1), round(crop.down * 50, 1)
        s.color = tuple(crop.border)
        self.win.cfg.fov = asdict(s)
        self.win.changed()
        key = self._restart_key(crop)
        if key != self._last_crop:
            self._last_crop = key
            self.win.note_restart("field of view")
        self.set_settings(s, apply=False)
        return True

    def set_settings(self, s: FovSettings, apply: bool = True) -> None:
        self._loading = True
        self.color = tuple(s.color)
        for key, v in (("out", s.crop_out), ("in", s.crop_in), ("top", s.crop_top), ("bottom", s.crop_bottom)):
            self.spins[key].setValue(v)
        self._loading = False
        if apply:
            self.changed()
        else:
            self.update_visible()
            self.refresh_profiles()

    def current(self) -> FovSettings:
        sp = self.spins
        return FovSettings(crop_out=sp["out"].value(), crop_in=sp["in"].value(), crop_top=sp["top"].value(),
                           crop_bottom=sp["bottom"].value(), color=tuple(self.color))

    def current_crop(self) -> fov.FovCrop:
        s = self.current()
        return fov.FovCrop(*crop_from_percent(s.crop_out, s.crop_in, s.crop_top, s.crop_bottom), tuple(self.color))

    # ---------- профили ----------
    def refresh_profiles(self) -> None:
        cur = self.profiles.match(self.current())
        self.profile_combo.blockSignals(True)
        self.profile_combo.clear()
        self.profile_combo.addItems(self.profiles.names())
        if cur is None:
            self.profile_combo.addItem("(custom)")
            self.profile_combo.setCurrentIndex(self.profile_combo.count() - 1)
        else:
            self.profile_combo.setCurrentText(cur)
        self.profile_combo.blockSignals(False)

    def on_profile(self, i: int) -> None:
        name = self.profile_combo.itemText(i)
        if name in self.profiles.names():
            self.set_settings(self.profiles.get(name))

    def on_save_profile(self) -> None:
        name, ok = QInputDialog.getText(self, "Profile", "Profile name:")
        if ok and name.strip():
            try:
                self.profiles.save(name, self.current())
            except ValueError as e:
                self.info.setText(str(e))
            self.refresh_profiles()

    def on_delete_profile(self) -> None:
        name = self.profile_combo.currentText()
        if name in self.profiles.custom:
            self.profiles.delete(name)
            self.refresh_profiles()

    def update_visible(self) -> None:
        s = self.current()
        self.v_total.setText(f"{s.crop_top + s.crop_bottom:.1f} %")
        self.h_total.setText(f"{s.crop_out + s.crop_in:.1f} %")
        display = fov.load_display(settings.display_fov_path())
        for key, (now, full) in side_degrees(display, s.crop_out, s.crop_in, s.crop_top, s.crop_bottom).items():
            self.deg[key].setText(f"{now:.1f}° of {full:.1f}°")
        r, g, b = self.color
        self.color_button.setText(f"{r}, {g}, {b}")
        text = "black" if (r * 299 + g * 587 + b * 114) / 1000 > 128 else "white"
        self.color_button.setStyleSheet(f"background-color: rgb({r},{g},{b}); color: {text};")
        self.show_preview()
        self.show_resolution(self.current_crop())

    def show_resolution(self, crop: fov.FovCrop) -> None:
        """Колко пиксела ще рисува играта (същата сметка като слоя, от запомненото поле и резолюция на очилата)."""
        display = fov.load_display(settings.display_fov_path())
        res = fov.game_resolution(display, crop) if display else None
        if res is None:
            self.resolution.setText("Resolution: start the game once with PRacing so Studio knows it (it depends on "
                                    "VR Graphics Quality in VD).")
            return
        w, h = res
        share = 100.0 * w * h / (display.width * display.height)
        self.resolution.setText(f"The game will render {w} × {h} per eye (of {display.width} × {display.height}; "
                                f"{share:.0f} % of the pixels)")

    def current_gaze(self) -> gaze.Gaze:
        return gaze.Gaze(self.gaze_check.isChecked(), float(self.gaze_pitch.value()))

    def on_gaze(self, *_args) -> None:
        self.gaze_pitch.setEnabled(self.gaze_check.isChecked())
        if not self._loading:
            gaze.save(self.current_gaze(), settings.gaze_path())

    def changed(self, *_args) -> None:
        if self._loading:
            return
        self.update_visible()
        self.apply_timer.start()
        self.refresh_profiles()

    def set_color(self, rgb) -> None:
        self.color = tuple(int(c) for c in rgb)
        self.changed()

    def on_pick_color(self) -> None:
        c = QColorDialog.getColor(QColor(*self.color), self, "Border colour")
        if c.isValid():
            self.set_color((c.red(), c.green(), c.blue()))

    def on_preview_bg(self, path: str | None = None) -> None:
        if path is None:
            path, _ = QFileDialog.getOpenFileName(self, "Game screenshot", "", "Images (*.png *.jpg *.jpeg)")
        if not path:
            return
        img = read_image(path)
        if img is None:
            self.info.setText("Can't read the image.")
            return
        out = settings.fov_preview_bg_path()
        out.parent.mkdir(parents=True, exist_ok=True)
        fov_preview.to_qimage(img).save(str(out), "PNG")
        self.show_preview()

    # --- запис за слоя ---

    @staticmethod
    def _restart_key(crop: fov.FovCrop):
        return (round(crop.outer, 2), round(crop.inner, 2), round(crop.up, 2), round(crop.down, 2),
                tuple(round(w, 3) for w in crop.window))

    def apply(self) -> bool:
        """Пише fov.ini (и маха останала каска от стара версия)."""
        s = self.current()
        self.win.cfg.fov = asdict(s)
        self.win.changed()
        settings.helmet_path().unlink(missing_ok=True)
        crop = self.current_crop()
        try:
            fov.save(crop, settings.fov_path())
            self._fov_stamp = self.file_stamp()
        except OSError as e:
            self.info.setText(f"Error: {e}")
            return False
        key = self._restart_key(crop)
        if key != self._last_crop:
            self._last_crop = key
            self.win.note_restart("field of view")
        self.info.setText(f"The game renders {s.crop_out + s.crop_in:.1f} % horizontally and "
                          f"{s.crop_top + s.crop_bottom:.1f} % vertically, with a border in the colour around it.")
        return True

    def show_preview(self) -> None:
        # 28.11 (потребителят): картинка на очилата: какво се вижда през лещите и какво се отрязва
        path = settings.fov_preview_bg_path()
        bg = read_image(path) if path.exists() else None
        rgb = np.ascontiguousarray(fov_preview.render(fov.load_display(settings.display_fov_path()), self.current_crop(),
                                                      tuple(self.color), bg, height=360))
        h, w = rgb.shape[:2]
        img = QImage(rgb.tobytes(), w, h, 3 * w, QImage.Format_RGB888).copy()
        self.preview.setPixmap(QPixmap.fromImage(img).scaled(max(320, self.preview.width()), 400,
                                                             Qt.KeepAspectRatio, Qt.SmoothTransformation))
