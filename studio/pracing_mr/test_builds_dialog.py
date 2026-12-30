"""24.12 (потребителят): отворените PR-и като тестови версии: избор от списък, без номера и без GitHub.

About -> Test builds (само в бета програмата). Горе е официалната версия: с нея се връща обратно. Списъкът идва от
GitHub във фонова нишка; инсталирането е същото като при обновяване (updates.py).
"""
from __future__ import annotations

import threading

from PySide6.QtCore import Qt, QTimer, Signal
from PySide6.QtWidgets import QDialog, QHBoxLayout, QLabel, QScrollArea, QVBoxLayout, QWidget

from . import theme, updates


class TestBuildsDialog(QDialog):
    __test__ = False
    install_requested = Signal(object)   # updates.Release
    notes_requested = Signal(object)     # 27.12: по-нова официална версия: прозорчето „какво е ново“

    def __init__(self, parent, current: str, can_install: bool, fetch=None):
        super().__init__(parent)
        self.current, self.can_install = current, can_install
        self._fetch = fetch or updates.fetch_latest
        self._result = None
        self.buttons = {}                # номер на PR (0 = официалната) -> бутон
        self.setWindowTitle("Test builds")
        self.resize(640, 560)
        lay = QVBoxLayout(self)
        lay.setSpacing(10)
        title = QLabel("Test builds")
        title.setStyleSheet("font-size: 20px; font-weight: 700;")
        lay.addWidget(title)
        lay.addWidget(theme.hint("New features that are not released yet, one per build. They can have problems. "
                                 "Your settings stay. Close the game first; after installing, press Inject PRacingXR."))
        self.status = theme.hint("Looking for test builds...")
        lay.addWidget(self.status)
        area = QScrollArea()
        area.setWidgetResizable(True)
        area.setFrameShape(QScrollArea.NoFrame)
        body = QWidget()
        self.rows = QVBoxLayout(body)
        self.rows.setContentsMargins(0, 0, 0, 0)
        self.rows.setSpacing(10)
        self.rows.addStretch(1)
        area.setWidget(body)
        lay.addWidget(area, 1)
        row = QHBoxLayout()
        row.addStretch(1)
        close = theme.button("Close", "ghost")
        close.clicked.connect(self.reject)
        row.addWidget(close)
        lay.addLayout(row)
        self._timer = QTimer(self, interval=100)
        self._timer.timeout.connect(self._poll)
        self._timer.start()
        threading.Thread(target=self._load, name="pracing-test-builds", daemon=True).start()

    def _load(self) -> None:
        try:
            self._result = list(self._fetch())
        except Exception:  # noqa: BLE001 - без интернет, лимит на API
            self._result = False

    def _poll(self) -> None:
        if self._result is None:
            return
        self._timer.stop()
        if self._result is False:
            self.status.setText("Could not load the list (no internet?). Close this window and try again.")
            return
        self.show_releases(self._result)

    def show_releases(self, releases) -> None:
        builds, stable = updates.test_builds(releases), updates.official(releases)
        mine = updates.test_number(self.current)
        self.status.setText(f"You are on a test build ({self.current})." if mine else f"You have {self.current}.")
        if stable:
            # от тестова версия: винаги може обратно. 27.12 (потребителят): „пише, че има официална, но не мога да
            # натисна нищо“: по-новата отваря същото прозорче като „Check for updates“
            have, out = updates.version_key(self.current), updates.version_key(stable.version)
            newer = bool(not mine and have and out and out > have)
            self._add(0, f"Official version {stable.version}", "The released version, for everyday use.", stable,
                      "Go back" if mine else "What's new" if newer else None, notes=newer)
        for b in builds:
            text = "\n".join(f"\u2022 {x}" for _v, lines in b.release.notes for x in lines[:4])
            same = b.release.version == self.current
            action = None if same else "Update" if mine == b.number else "Install"
            self._add(b.number, b.title, text, b.release, action, f"#{b.number} \u00b7 built {b.built} UTC")
        if not builds:
            self.rows.insertWidget(self.rows.count() - 1, theme.hint("No test builds right now."))

    def _add(self, key: int, title: str, text: str, rel, action: str | None, meta: str = "",
             notes: bool = False) -> None:
        card = theme.Card()
        top = QHBoxLayout()
        name = QLabel(title)
        name.setTextFormat(Qt.PlainText)
        name.setWordWrap(True)
        name.setStyleSheet("font-weight: 700;")
        top.addWidget(name, 1)
        if action is None:
            b = theme.button("Installed" if rel.version == self.current else "Released", "ghost")
            b.setEnabled(False)
        else:
            b = theme.button(action if notes or self.can_install and rel.installer_url else "Download", "accent")
            b.clicked.connect(lambda: self._install(rel, self.notes_requested if notes else self.install_requested))
        self.buttons[key] = b
        top.addWidget(b, 0, Qt.AlignTop)
        card.body.addLayout(top)
        if meta:
            card.body.addWidget(theme.role(QLabel(meta), "muted"))
        about = theme.hint(text)
        about.setTextFormat(Qt.PlainText)
        card.body.addWidget(about)
        self.rows.insertWidget(self.rows.count() - 1, card)

    def _install(self, rel, signal) -> None:
        self.accept()
        signal.emit(rel)
