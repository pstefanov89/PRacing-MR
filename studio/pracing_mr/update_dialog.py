"""20.12 (потребителят): нова версия - първо какво е ново, после въпрос „да обновя ли?“.

Бутонът горе („New version X“) и Check for updates в About отварят този прозорец. Update now обновява (инсталираното
Studio се обновява само); портабъл и от кода: Download отваря страницата за сваляне.
"""
from __future__ import annotations

from html import escape

from PySide6.QtCore import Signal
from PySide6.QtWidgets import QDialog, QHBoxLayout, QLabel, QTextBrowser, QVBoxLayout

from . import theme

NO_NOTES = "There is no list of changes for this version yet. See the full release notes."


def notes_html(notes) -> str:
    """((версия, (ред, ...)), ...) -> HTML; версията като заглавие само когато са пропуснати няколко."""
    if not notes:
        return f"<p>{escape(NO_NOTES)}</p>"
    parts = []
    for version, lines in notes:
        if len(notes) > 1:
            parts.append(f"<p><b>{escape(version)}</b></p>")
        parts.append("<ul>" + "".join(f"<li>{escape(x)}</li>" for x in lines) + "</ul>")
    return "".join(parts)


class UpdateDialog(QDialog):
    update_requested = Signal()

    def __init__(self, parent, rel, current: str, can_update: bool):
        super().__init__(parent)
        self.rel = rel
        self.setWindowTitle("Update PRacing MR Studio")
        self.resize(560, 440)
        lay = QVBoxLayout(self)
        lay.setSpacing(10)
        self.title = QLabel(f"Version {rel.version} is out")
        self.title.setStyleSheet("font-size: 20px; font-weight: 700;")
        lay.addWidget(self.title)
        lay.addWidget(theme.role(QLabel(f"You have {current}. What's new:"), "muted"))
        self.notes = QTextBrowser()
        self.notes.setOpenExternalLinks(True)
        self.notes.setHtml(notes_html(rel.notes))
        lay.addWidget(self.notes, 1)
        more = QLabel(f'<a style="color: {theme.ACCENT}" href="{escape(rel.url)}">Full release notes</a>')
        more.setOpenExternalLinks(True)
        lay.addWidget(more)
        if not can_update:
            lay.addWidget(theme.hint("This copy of Studio cannot update itself (portable or from the source): "
                                     "Download opens the download page."))
        row = QHBoxLayout()
        row.addStretch(1)
        self.later_button = theme.button("Later", "ghost")
        self.later_button.clicked.connect(self.reject)
        self.update_button = theme.button("Update now" if can_update else "Download", "accent")
        self.update_button.setDefault(True)
        self.update_button.clicked.connect(self._update)
        row.addWidget(self.later_button)
        row.addWidget(self.update_button)
        lay.addLayout(row)

    def _update(self) -> None:
        self.accept()
        self.update_requested.emit()
