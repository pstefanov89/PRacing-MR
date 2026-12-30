"""Страницата „Performance panel“ (24.12; 27.12 отделна, беше карта в Image & performance): кои редове показва панелът и къде стои (perf.py).

Всичко важи веднага, и в пуснатата игра. Overlay-ът в играта пише същия файл: sync_from_file го взима обратно.
"""
from __future__ import annotations

from PySide6.QtCore import QTimer
from PySide6.QtWidgets import (QCheckBox, QComboBox, QDoubleSpinBox, QFormLayout, QGridLayout, QLabel, QVBoxLayout,
                               QWidget)

from . import perf, settings, theme
from .perf_preview import PerfPreview


class PerfCard(theme.Card):
    def __init__(self):
        super().__init__("Fps, CPU and GPU in the game")
        self._loading = True
        self._stamp = None
        self.p = perf.Perf()
        self.on_check = QCheckBox("Show it in the game")
        self.on_check.toggled.connect(self.changed)
        self.body.addWidget(self.on_check)
        self.hint = theme.hint("")
        self.body.addWidget(self.hint)

        f = QFormLayout()
        f.setVerticalSpacing(10)
        self.body.addLayout(f)
        self.view_combo = QComboBox()
        self.view_combo.addItems([name for name, _items in perf.VIEWS] + ["Custom"])
        self.view_combo.activated.connect(self.on_view)
        f.addRow("Shows", self.view_combo)
        self.where_combo = QComboBox()
        self.where_combo.addItem("the cockpit (turn away and it is gone)", False)
        self.where_combo.addItem("my view (turns with my head)", True)
        self.where_combo.currentIndexChanged.connect(self.on_where)
        f.addRow("Stays in", self.where_combo)

        def spin(limits, step, suffix, decimals=1):
            s = QDoubleSpinBox(minimum=limits[0], maximum=limits[1], singleStep=step, decimals=decimals, suffix=suffix)
            s.valueChanged.connect(self.changed)
            return s

        cm = lambda limits: tuple(v * 100 for v in limits)  # noqa: E731
        self.side_spin = spin(cm(perf.ASIDE), 1, " cm")
        self.up_spin = spin(cm(perf.ASIDE), 1, " cm")
        self.ahead_spin = spin(cm(perf.AHEAD), 1, " cm")
        self.tilt_spin = spin(perf.ANGLE, 1, "°")
        self.turn_spin = spin(perf.ANGLE, 1, "°")
        self.roll_spin = spin(perf.ROLL, 1, "°")
        self.size_spin = spin(cm(perf.SIZE), 1, " cm")
        self.opacity_spin = spin((0, 100), 5, " %", 0)
        f.addRow("Left (−) / right (+)", self.side_spin)
        f.addRow("Down (−) / up (+)", self.up_spin)
        f.addRow("Distance", self.ahead_spin)
        f.addRow("Tilt (0 = faces me)", self.tilt_spin)
        f.addRow("Turn (0 = faces me)", self.turn_spin)
        f.addRow("Rotate (0 = level)", self.roll_spin)
        f.addRow("Size", self.size_spin)
        f.addRow("Background", self.opacity_spin)
        self.over_combo = QComboBox()
        for key, text in perf.OVER:
            self.over_combo.addItem(text, key)
        self.over_combo.currentIndexChanged.connect(self.changed)
        f.addRow("1% low, dropped for", self.over_combo)

        rows = QWidget()
        g = QGridLayout(rows)
        g.setContentsMargins(0, 6, 0, 0)
        g.setHorizontalSpacing(18)
        self.checks: dict[str, QCheckBox] = {}
        for col, group in enumerate(("Frames", "CPU", "GPU")):
            v = QVBoxLayout()
            v.setSpacing(2)
            v.addWidget(theme.caption(group))
            for name, label, where in perf.ITEMS:
                if where != group:
                    continue
                short = label.removeprefix(group + " ") if group != "Frames" else label
                c = QCheckBox(short[:1].upper() + short[1:])
                c.toggled.connect(self.changed)
                self.checks[name] = c
                v.addWidget(c)
            v.addStretch(1)
            g.addLayout(v, 0, col)
        self.body.addWidget(rows)
        note = QLabel("GPU temperature, power and clock: NVIDIA cards only for now.")
        self.body.addWidget(theme.role(note, "hint"))

        self.preview = PerfPreview()                # вдясно на страницата (gui._build_perf_page)
        self.save_timer = QTimer(self, singleShot=True, interval=150)   # не на всяко щракване
        self.save_timer.timeout.connect(self.save)
        self.sync_from_file()

    def set_key(self, key: str) -> None:
        self.hint.setText(f"In the game: {key} shows and hides it; the overlay's Stats tab moves it, also to where you "
                          "look, and resets 1% low and dropped frames (off and on does it too).")

    # --- настройки <-> контроли ---

    @staticmethod
    def file_stamp():
        try:
            return settings.perf_path().read_bytes()
        except OSError:
            return None

    def sync_from_file(self) -> None:
        self._stamp = self.file_stamp()
        self.p = perf.load(settings.perf_path()) or perf.Perf()
        self._show()

    def poll_file(self) -> None:
        """Overlay-ът в играта е сменил нещо. Докато чака наш запис, не се чете (би върнало старото)."""
        if not self.save_timer.isActive() and self.file_stamp() != self._stamp:
            self.sync_from_file()

    def _show(self) -> None:
        p, self._loading = self.p, True
        self.on_check.setChecked(p.on)
        self.view_combo.setCurrentText(perf.view_name(p.show))
        self.where_combo.setCurrentIndex(1 if p.head else 0)
        at = p.front if p.head else p.cockpit
        self.side_spin.setValue(at.x * 100)
        self.up_spin.setValue(at.y * 100)
        self.ahead_spin.setValue(at.z * 100)
        self.tilt_spin.setValue(-at.tilt)     # 29.12: + = горният край назад, като в overlay-а
        self.turn_spin.setValue(at.turn)
        self.roll_spin.setValue(at.roll)
        self.size_spin.setValue(p.size_m * 100)
        self.opacity_spin.setValue(round(p.opacity * 100))
        self.over_combo.setCurrentIndex(self.over_combo.findData(p.over))
        for name, c in self.checks.items():
            c.setChecked(name in p.show)
        self._loading = False
        self.preview.set_perf(p)

    def on_view(self, i: int) -> None:
        if i < len(perf.VIEWS):
            self.p.show = perf.VIEWS[i][1]
            self._show()
            self.save_timer.start()
        else:
            self._show()   # „Custom“ не е избор: става сам от отметките

    def on_where(self, *_args) -> None:
        if not self._loading:
            self.p.head = self.where_combo.currentData()   # двете места са отделни
            self._show()
            self.save_timer.start()

    def changed(self, *_args) -> None:
        if self._loading:
            return
        p = self.p
        p.on = self.on_check.isChecked()
        at = perf.Place(self.side_spin.value() / 100, self.up_spin.value() / 100, self.ahead_spin.value() / 100,
                        self.turn_spin.value(), -self.tilt_spin.value(), self.roll_spin.value())
        if p.head:
            p.front = at
        else:
            p.cockpit = at
        p.size_m = self.size_spin.value() / 100
        p.opacity = self.opacity_spin.value() / 100
        p.over = self.over_combo.currentData()
        p.show = frozenset(n for n, c in self.checks.items() if c.isChecked())
        self.view_combo.setCurrentText(perf.view_name(p.show))
        self.preview.set_perf(p)
        self.save_timer.start()

    def save(self) -> None:
        self.save_timer.stop()
        perf.save(self.p, settings.perf_path())
        self._stamp = self.file_stamp()
