"""19.12: прозорците за доклада за бъг и за прегледа „какво се праща“ (report.py, telemetry.py)."""
from __future__ import annotations

import json
import threading

from PySide6.QtCore import QTimer
from PySide6.QtWidgets import (QCheckBox, QDialog, QHBoxLayout, QLabel, QLineEdit, QPlainTextEdit, QProgressBar,
                               QTextEdit, QVBoxLayout)

from . import report, theme

PREVIEW_FILE_CHARS = 4000   # в прегледа: началото на всеки файл (пращат се целите)


def preview_text(body: dict) -> str:
    shown = dict(body)
    if isinstance(body.get("files"), dict):
        shown["files"] = {n: (t if len(t) <= PREVIEW_FILE_CHARS else
                              t[:PREVIEW_FILE_CHARS] + f"\n[... {len(t):,} characters in all ...]")
                          for n, t in body["files"].items()}
    return json.dumps(shown, indent=2, ensure_ascii=False)


class PreviewDialog(QDialog):
    def __init__(self, parent, title: str, body: dict):
        super().__init__(parent)
        self.setWindowTitle(title)
        self.resize(760, 620)
        lay = QVBoxLayout(self)
        self.text = QPlainTextEdit(preview_text(body))
        self.text.setReadOnly(True)
        self.text.setStyleSheet('font-family: "JetBrains Mono", Consolas, monospace; font-size: 12px;')
        lay.addWidget(self.text)
        close = theme.button("Close")
        close.clicked.connect(self.accept)
        row = QHBoxLayout()
        row.addStretch(1)
        row.addWidget(close)
        lay.addLayout(row)


class ReportDialog(QDialog):
    """Какво стана + по желание логове, настройки, компютър. Праща се във фонова нишка."""

    def __init__(self, parent, version: str, data_dir=None, send=report.send, install_id: str = ""):
        super().__init__(parent)
        self.version, self.data_dir, self._send, self.install_id = version, data_dir, send, install_id
        self.setWindowTitle("Report a problem")
        self.resize(620, 560)
        lay = QVBoxLayout(self)
        lay.setSpacing(10)
        lay.addWidget(QLabel("What happened?"))
        self.description = QTextEdit()
        self.description.setAcceptRichText(False)
        self.description.setPlaceholderText("What did you do, what did you expect, what happened instead. "
                                            "If you can, how to make it happen again.")
        lay.addWidget(self.description, 1)
        self.game = QLineEdit()
        self.game.setPlaceholderText("Game (for example iRacing, Assetto Corsa EVO)")
        lay.addWidget(self.game)
        self.contact = QLineEdit()
        self.contact.setPlaceholderText("Your e-mail, if I may ask you more (optional)")
        lay.addWidget(self.contact)
        self.logs = QCheckBox("Attach the layer logs")
        self.settings = QCheckBox("Attach my PRacing MR settings")
        self.system = QCheckBox("Attach my PC details (Windows, CPU, GPU, RAM, headset)")
        for c in (self.logs, self.settings, self.system):
            c.setChecked(True)
            lay.addWidget(c)
        lay.addWidget(theme.hint("Only the developer sees reports. Your Windows user name is removed from the logs."))
        self.status = theme.hint("")
        self.status.setWordWrap(True)
        lay.addWidget(self.status)
        # 20.12 (потребителят): докато праща - лента: качването с MB, после „сайтът записва“ (без проценти)
        self.progress = QProgressBar()
        self.progress.setTextVisible(False)
        self.progress.setFixedHeight(6)
        self.progress.hide()
        lay.addWidget(self.progress)
        row = QHBoxLayout()
        self.preview_button = theme.button("Show what will be sent")
        self.preview_button.clicked.connect(self.on_preview)
        self.cancel_button = theme.button("Cancel")
        self.cancel_button.clicked.connect(self.reject)
        self.send_button = theme.button("Send", "accent")
        self.send_button.clicked.connect(self.on_send)
        row.addWidget(self.preview_button)
        row.addStretch(1)
        row.addWidget(self.cancel_button)
        row.addWidget(self.send_button)
        lay.addLayout(row)
        self._job = None   # (състояние, нишка) докато праща
        self._timer = QTimer(self, interval=100)
        self._timer.timeout.connect(self._poll)

    def body(self) -> dict:
        r = report.Report(self.description.toPlainText(), self.game.text(), self.contact.text(),
                          self.logs.isChecked(), self.settings.isChecked(), self.system.isChecked(),
                          self.install_id)
        return report.payload(r, self.version, self.data_dir)

    def on_preview(self) -> PreviewDialog:
        dlg = PreviewDialog(self, "What will be sent", self.body())
        dlg.show()
        return dlg

    def on_send(self) -> None:
        if not self.description.toPlainText().strip():
            self.status.setText("Please describe the problem first.")
            return
        body = self.body()
        state = {"result": None, "error": None, "done": False, "sent": 0, "total": 0,
                 "files": len(body.get("files") or {})}

        def run():
            try:
                state["result"] = self._send(body, on_progress=lambda d, t: state.update(sent=d, total=t))
            except report.ReportError as e:
                state["error"] = str(e)
            except Exception as e:  # noqa: BLE001
                state["error"] = str(e) or type(e).__name__
            state["done"] = True
        self.send_button.setEnabled(False)
        self.status.setText("Sending...")
        self.progress.setRange(0, 1000)
        self.progress.setValue(0)
        self.progress.show()
        t = threading.Thread(target=run, name="pracing-report", daemon=True)
        self._job = (state, t)
        t.start()
        self._timer.start()

    def _poll(self) -> None:
        state, _t = self._job
        if not state["done"]:
            self.show_progress(state)
            return
        self._timer.stop()
        self._job = None
        self.progress.hide()
        if state["error"]:
            self.status.setText(f"Not sent: {state['error']}. Please try again.")
            self.send_button.setEnabled(True)
            return
        rid = (state["result"] or {}).get("id", "")
        self.status.setText(f"Sent, thank you! Report {rid}." if rid else "Sent, thank you!")
        self.send_button.hide()
        self.cancel_button.setText("Close")

    def show_progress(self, state: dict) -> None:
        sent, total = state["sent"], state["total"]
        if total and sent < total:
            self.progress.setRange(0, 1000)
            self.progress.setValue(sent * 1000 // total)
            self.status.setText(f"Sending: {sent / 1e6:.1f} of {total / 1e6:.1f} MB")
        elif total:   # качено: сайтът записва файловете и отваря issue (не казва докъде е)
            self.progress.setRange(0, 0)
            n = state["files"]
            self.status.setText(f"Saving the report ({n} file{'s' if n != 1 else ''})..." if n
                                else "Saving the report...")
