"""20.12 (потребителят): въпросът за анонимните данни е прозорец, не лента (лентата горе не се забелязваше).

Пита при пускане, докато човекът не отговори (cfg.telemetry is None). Без избран отговор (GDPR): Enter не избира
нищо; затворен с X или Esc - без отговор, пита пак при следващото пускане. Отговорът се сменя по всяко време в About.
"""
from __future__ import annotations

from PySide6.QtCore import Signal
from PySide6.QtWidgets import QDialog, QHBoxLayout, QLabel, QVBoxLayout

from . import theme

TITLE = "Help make PRacing MR better?"
TEXT = ("Share anonymous data about your PC, your wheel base, your games and your Studio settings, once a day. "
        "It shows which hardware and games to test first.")
# 24.12: който вече споделя, се пита веднъж за новите данни; „не“ оставя старите, както са били
NEW_TITLE = "Share two more things?"
NEW_TEXT = ("You already share anonymous data, thank you! Two things are new: the name of your wheel base, and how much "
            "video memory is used in the car. They show which bases to test and what fits on which card.")
NEW_NO = "No, as before"
NOT_SENT = "No name, no e-mail, no files. You can change this any time in About."


class ConsentDialog(QDialog):
    answered = Signal(bool)
    preview_requested = Signal()

    def __init__(self, parent, more: bool = False):
        super().__init__(parent)
        self.setWindowTitle("PRacing MR Studio")
        self.setMinimumWidth(480)
        lay = QVBoxLayout(self)
        lay.setSpacing(10)
        lay.setContentsMargins(24, 20, 24, 20)
        self.title = QLabel(NEW_TITLE if more else TITLE)
        self.title.setStyleSheet("font-size: 20px; font-weight: 700;")
        lay.addWidget(self.title)
        text = QLabel(NEW_TEXT if more else TEXT)
        text.setWordWrap(True)
        lay.addWidget(text)
        lay.addWidget(theme.hint(NOT_SENT))
        self.what = QLabel(f'<a style="color: {theme.ACCENT}" href="#what">See exactly what is sent</a>')
        self.what.linkActivated.connect(lambda _link: self.preview_requested.emit())
        lay.addWidget(self.what)
        lay.addSpacing(6)
        row = QHBoxLayout()
        row.addStretch(1)
        self.no_button = theme.button(NEW_NO if more else "No", "ghost")
        self.yes_button = theme.button("Yes", "accent")
        for b, on in ((self.no_button, False), (self.yes_button, True)):
            b.setAutoDefault(False)          # без избран отговор: Enter не казва „да“
            b.clicked.connect(lambda _c=False, on=on: self._answer(on))
            row.addWidget(b)
        lay.addLayout(row)

    def _answer(self, on: bool) -> None:
        self.accept()
        self.answered.emit(on)
