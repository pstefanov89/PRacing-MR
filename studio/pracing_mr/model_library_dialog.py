"""22.12: прозорците на библиотеката с модели (model_library.py): списък със снимки, сваляне и зареждане; споделяне."""
from __future__ import annotations

import threading

from PySide6.QtCore import QBuffer, QByteArray, QIODevice, QSize, Qt, QTimer, Signal
from PySide6.QtGui import QIcon, QImage, QImageReader, QPainter, QPixmap
from PySide6.QtWidgets import (QCheckBox, QComboBox, QDialog, QFileDialog, QHBoxLayout, QLabel, QLineEdit, QListWidget,
                               QListWidgetItem, QMessageBox, QProgressBar, QTextEdit, QVBoxLayout, QWidget)

from . import model_library as ml
from . import report, theme, wheel_mesh

FIELDS = (f"QListWidget, QTextEdit {{ background: {theme.PANEL}; border: 1px solid {theme.LINE}; border-radius: 8px; "
          f"padding: 4px; }} QListWidget::item {{ border-radius: 6px; }} QListWidget::item:selected {{ background: "
          f"{theme.RAISED}; color: {theme.TEXT}; border: 1px solid {theme.ACCENT}; }}")
MAX_PIXELS = 120_000_000   # снимка от телефон до 108 MP; над това файлът се отказва


class Jobs(QTimer):
    """Работа във фонови нишки; резултатът се връща в нишката на прозореца (нишка + таймер, като при доклада)."""

    def __init__(self, parent):
        super().__init__(parent)
        self.setInterval(60)
        self._jobs: list = []
        self.timeout.connect(self.poll)

    def run(self, fn, done) -> None:
        box: dict = {}

        def work():
            try:
                box["value"] = fn()
            except Exception as e:  # noqa: BLE001 - показва се в прозореца, Studio не пада
                box["error"] = str(e) or type(e).__name__
        t = threading.Thread(target=work, name="pracing-models", daemon=True)
        self._jobs.append((t, box, done))
        t.start()
        self.start()

    def poll(self) -> None:
        ready = [j for j in self._jobs if not j[0].is_alive()]
        self._jobs = [j for j in self._jobs if j[0].is_alive() or j not in ready]
        for _t, box, done in ready:
            done(box.get("value"), box.get("error"))
        if not self._jobs:
            self.stop()

    def wait(self) -> None:
        """За тестовете: до края на всичко, и на пуснатото след него."""
        while self._jobs:
            for t, _b, _d in list(self._jobs):
                t.join(30)
            self.poll()


def plain(text: str = "") -> QLabel:
    """Чужд текст: никога като HTML."""
    lab = QLabel(text)
    lab.setTextFormat(Qt.PlainText)
    lab.setWordWrap(True)
    return lab


def load_photo(path) -> QImage:
    """Снимка от файл, завъртяна както е снимана, най-много PHOTO_PX; негодна или огромна = празна."""
    r = QImageReader(str(path))
    r.setAutoTransform(True)
    s = r.size()
    if s.isValid():
        if s.width() * s.height() > MAX_PIXELS:
            return QImage()
        if max(s.width(), s.height()) > ml.PHOTO_PX:
            r.setScaledSize(s.scaled(ml.PHOTO_PX, ml.PHOTO_PX, Qt.KeepAspectRatio))
    return r.read()


def photo_jpeg(img: QImage) -> bytes:
    """Нарисувана наново в чиста картинка: без данните от телефона (място, час, модел); до MAX_PHOTO."""
    if img.isNull():
        return b""
    out = QImage(img.size().scaled(ml.PHOTO_PX, ml.PHOTO_PX, Qt.KeepAspectRatio)
                 if max(img.width(), img.height()) > ml.PHOTO_PX else img.size(), QImage.Format_RGB32)
    out.fill(Qt.white)
    p = QPainter(out)
    p.setRenderHint(QPainter.SmoothPixmapTransform)
    p.drawImage(out.rect(), img)
    p.end()
    for q in (86, 70, 50, 30):
        data = QByteArray()
        buf = QBuffer(data)
        buf.open(QIODevice.WriteOnly)
        out.save(buf, "JPG", q)
        buf.close()
        if data.size() <= ml.MAX_PHOTO:
            break
    return bytes(data)


def render_photo(obj_path) -> bytes:
    """Картинка на модела, когато няма снимка."""
    from .mesh_view import MeshView3D
    try:
        mesh = wheel_mesh.read_obj(obj_path)
    except (OSError, ValueError, IndexError):
        return b""
    view = MeshView3D(max_faces=15000)
    view.hud = False
    view.resize(720, 540)
    view.set_mesh(mesh)
    view.yaw, view.pitch, view.zoom = -25.0, 15.0, 1.3
    return photo_jpeg(view.grab().toImage())


class LibraryDialog(QDialog):
    load_requested = Signal(str)     # id: кой модел от компютъра да се зареди
    share_requested = Signal(str)    # 27.12: кой мой модел да се сподели

    def __init__(self, parent, library: ml.Library, current: str = "", sync: bool = True):
        super().__init__(parent)
        self.lib, self.current = library, current
        self.setWindowTitle("Wheel models")
        self.resize(920, 640)
        self.setStyleSheet(FIELDS)
        self.jobs = Jobs(self)
        self.online: dict[str, ml.Entry] = {}
        self.local: dict[str, ml.Entry] = {}
        self.entries: dict[str, ml.Entry] = {}
        self._asked: set[str] = set()       # снимки, които вече са искани
        self._busy = ""                     # id, който се сваля

        lay = QVBoxLayout(self)
        lay.setSpacing(10)
        top = QHBoxLayout()
        self.search = QLineEdit(placeholderText="Search")
        self.search.textChanged.connect(self.fill)
        self.brand = QComboBox()
        self.brand.currentIndexChanged.connect(self.fill)
        self.only_local = QCheckBox("On this PC")
        self.only_local.toggled.connect(self.fill)
        self.refresh_button = theme.button("Refresh")
        self.refresh_button.setAutoDefault(False)
        self.refresh_button.clicked.connect(self.sync)
        top.addWidget(self.search, 1)
        top.addWidget(self.brand)
        top.addWidget(self.only_local)
        top.addWidget(self.refresh_button)
        lay.addLayout(top)

        mid = QHBoxLayout()
        mid.setSpacing(16)
        self.list = QListWidget()
        self.list.setIconSize(QSize(96, 72))
        self.list.currentItemChanged.connect(lambda *_: self.show_entry())
        mid.addWidget(self.list, 5)
        side = QWidget()
        s = QVBoxLayout(side)
        s.setContentsMargins(0, 0, 0, 0)
        self.photo = QLabel(alignment=Qt.AlignCenter)
        self.photo.setMinimumSize(340, 260)
        self.title = plain()
        self.title.setStyleSheet("font-size: 20px; font-weight: 700;")
        self.facts = theme.role(plain(), "muted")
        self.description = plain()
        self.main_button = theme.button("Download", "accent")
        self.main_button.setAutoDefault(False)
        self.main_button.clicked.connect(self.on_main)
        self.remove_button = theme.button("Remove from this PC", "ghost")
        self.remove_button.setAutoDefault(False)
        self.remove_button.clicked.connect(self.on_remove)
        self.share_button = theme.button("Share...")
        self.share_button.setAutoDefault(False)
        self.share_button.clicked.connect(self.on_share)
        for w in (self.photo, self.title, self.facts, self.description):
            s.addWidget(w)
        s.addStretch(1)
        s.addWidget(self.main_button)
        s.addWidget(self.share_button)
        s.addWidget(self.remove_button)
        mid.addWidget(side, 4)
        lay.addLayout(mid, 1)
        self.status = theme.hint("")
        self.status.setTextFormat(Qt.PlainText)
        lay.addWidget(self.status)

        self.reload(self.lib.cached())
        if sync:
            self.sync()

    # --- списъкът ---
    def sync(self) -> None:
        self.refresh_button.setEnabled(False)
        self.status.setText("Getting the list...")
        self.jobs.run(self.lib.sync, self._synced)

    def _synced(self, found, error) -> None:
        self.refresh_button.setEnabled(True)
        if error:
            self.status.setText(f"The list is not refreshed: {error}." +
                                (" Showing the last one." if self.online else ""))
            return
        self._asked.clear()
        self.reload(found)
        self.status.setText(f"{len(found)} shared model{'' if len(found) == 1 else 's'}.")

    def reload(self, online=None) -> None:
        if online is not None:
            self.online = {e.id: e for e in online}
        self.local = self.lib.installed()
        self.entries = {**self.local, **self.online}
        was = self.brand.currentText()
        self.brand.blockSignals(True)
        self.brand.clear()
        self.brand.addItem("All brands")
        self.brand.addItems(sorted({e.brand for e in self.entries.values() if e.brand}, key=str.lower))
        self.brand.setCurrentIndex(max(0, self.brand.findText(was)))
        self.brand.blockSignals(False)
        self.fill()

    def outdated(self, mid: str) -> bool:
        a, b = self.local.get(mid), self.online.get(mid)
        return bool(a and b and a.obj_sha256 != b.obj_sha256)

    def state(self, mid: str) -> str:
        if self.outdated(mid):
            return "New version: download again"
        if mid == self.current:
            return "In the game"
        if mid in self.lib.own:
            return "Before the one in the game"
        return "On this PC" if mid in self.local else "Not downloaded"

    def fill(self, *_a) -> None:
        keep = self.selected_id() or self.current
        words = self.search.text().lower().split()
        brand = self.brand.currentText() if self.brand.currentIndex() > 0 else ""
        self.list.blockSignals(True)
        self.list.clear()
        for e in sorted(self.entries.values(), key=lambda e: (e.id not in self.local, e.title.lower())):
            hay = f"{e.title} {e.description} {e.author}".lower()
            if (brand and e.brand != brand) or not all(w in hay for w in words) or \
                    (self.only_local.isChecked() and e.id not in self.local):
                continue
            it = QListWidgetItem(f"{e.title}\n{self.state(e.id)}")
            it.setData(Qt.UserRole, e.id)
            it.setSizeHint(QSize(200, 84))
            self.list.addItem(it)
            self._icon(it, e)
            if e.id == keep:
                self.list.setCurrentItem(it)
        if self.list.currentRow() < 0 and self.list.count():
            self.list.setCurrentRow(0)
        self.list.blockSignals(False)
        self.show_entry()
        self._next_photo()

    def selected_id(self) -> str:
        it = self.list.currentItem()
        return it.data(Qt.UserRole) if it else ""

    # --- снимките: една по една (дълъг списък да не пуска стотици нишки) ---
    def _icon(self, it: QListWidgetItem, e: ml.Entry) -> None:
        path = self.lib.photo(e, online=False)
        img = load_photo(path) if path else QImage()
        if not img.isNull():
            it.setIcon(QIcon(QPixmap.fromImage(img.scaled(96, 72, Qt.KeepAspectRatio, Qt.SmoothTransformation))))

    _photo_running = False

    def _next_photo(self) -> None:
        if self._photo_running:
            return
        for e in self.entries.values():
            if e.photo_sha256 and e.id not in self._asked and not self.lib.photo(e, online=False):
                self._asked.add(e.id)
                self._photo_running = True
                self.jobs.run(lambda e=e: self.lib.photo(e), lambda p, _err, mid=e.id: self._got_photo(mid, p))
                return

    def _got_photo(self, mid: str, path) -> None:
        self._photo_running = False
        if path and mid in self.entries:
            for i in range(self.list.count()):
                if self.list.item(i).data(Qt.UserRole) == mid:
                    self._icon(self.list.item(i), self.entries[mid])
            if mid == self.selected_id():
                self.show_entry()
        self._next_photo()

    # --- избраният ---
    def show_entry(self) -> None:
        e = self.entries.get(self.selected_id())
        for w in (self.main_button, self.share_button, self.remove_button, self.title, self.facts, self.description):
            w.setVisible(e is not None)
        if e is None:
            self.photo.setText("Nothing found." if self.entries else "No models yet.")
            return
        path = self.lib.photo(e, online=False)
        img = load_photo(path) if path else QImage()
        if img.isNull():
            self.photo.setText("No photo")
        else:
            self.photo.setPixmap(QPixmap.fromImage(img.scaled(360, 270, Qt.KeepAspectRatio, Qt.SmoothTransformation)))
        self.title.setText(e.title)
        self.facts.setText("  ·  ".join(x for x in (f"{e.size_mm:.0f} mm", f"{e.triangles:,} triangles",
                                                    f"by {e.author}" if e.author else "", e.date) if x))
        self.description.setText(e.description)
        local = e.id in self.local and not self.outdated(e.id)
        self.main_button.setText("Downloading..." if self._busy == e.id else "Load" if local else "Download")
        self.main_button.setEnabled(not self._busy and not (local and e.id == self.current))
        self.share_button.setVisible(e.mine)           # само моите: чуждите вече са споделени
        self.remove_button.setVisible(e.id in self.local and e.id not in self.lib.own)
        self.remove_button.setEnabled(not self._busy)

    def on_main(self) -> None:
        mid = self.selected_id()
        if not mid or self._busy:
            return
        if mid in self.local and not self.outdated(mid):
            self.load_requested.emit(mid)
            self.accept()
            return
        e = self.entries[mid]
        self._busy = mid
        self.status.setText(f"Downloading {e.title}...")
        self.show_entry()
        self.jobs.run(lambda: self.lib.download(e), lambda _v, err: self._downloaded(e, err))

    def on_share(self) -> None:
        mid = self.selected_id()
        if mid:
            self.accept()
            self.share_requested.emit(mid)

    def _downloaded(self, e: ml.Entry, error) -> None:
        self._busy = ""
        self.current = self.current if self.current != e.id or error else ""   # сменен е: в играта е старият
        self.reload()
        self.status.setText(f"Not downloaded: {error}." if error
                            else f"{e.title} is on this PC. Load shows it in the preview.")

    def on_remove(self) -> None:
        e = self.local.get(self.selected_id())
        if e is None or (e.mine and not self.confirm(f"{e.title} is only on this PC. Remove it for good?")):
            return
        self.lib.remove(e.id)
        self.reload()
        self.status.setText(f"{e.title} is removed from this PC.")

    def confirm(self, text: str) -> bool:
        return QMessageBox.question(self, "Remove the model", text) == QMessageBox.Yes


class ShareDialog(QDialog):
    """Марка, модел, описание, снимка -> сайтът -> преглед -> всички го виждат."""

    def __init__(self, parent, obj_path, version: str, send=ml.share, models=(), chosen: str = "", prepare=None):
        """models: (id, име) на моите модели; prepare(id) -> файлът за споделяне (без ореола) на избрания."""
        super().__init__(parent)
        self._prepare = prepare
        self._own_photo = False
        self.obj_path, self.version, self._send = obj_path, version, send
        self.jpeg = b""
        self.setWindowTitle("Share your wheel model")
        self.resize(580, 770)
        self.setStyleSheet(FIELDS)
        self.jobs = Jobs(self)
        lay = QVBoxLayout(self)
        lay.setSpacing(10)
        self.which = QComboBox()
        for mid, name in models:
            self.which.addItem(name, mid)
        self.which.setCurrentIndex(max(0, self.which.findData(chosen)))
        self.which.currentIndexChanged.connect(self.on_which)
        self.which.setVisible(len(models) > 1)
        lay.addWidget(self.which)
        self.picture = QLabel(alignment=Qt.AlignCenter)
        self.picture.setMinimumHeight(240)
        lay.addWidget(self.picture, 1)
        row = QHBoxLayout()
        self.photo_hint = theme.hint("This is a picture of the model. A photo of the real wheel helps people more.")
        self.photo_button = theme.button("Choose photo...")
        self.photo_button.setAutoDefault(False)
        self.photo_button.clicked.connect(lambda: self.on_photo())
        row.addWidget(self.photo_hint, 1)
        row.addWidget(self.photo_button)
        lay.addLayout(row)
        self.brand = QComboBox(editable=True)
        self.brand.addItems(ml.BRANDS)
        self.brand.setCurrentIndex(-1)
        self.brand.lineEdit().setPlaceholderText("Brand (for example Simagic)")
        self.brand.lineEdit().setMaxLength(ml.LIMITS["brand"])
        self.model = QLineEdit(placeholderText="Model (for example GT Neo)", maxLength=ml.LIMITS["model"])
        self.description = QTextEdit()
        self.description.setAcceptRichText(False)
        self.description.setPlaceholderText("Description: how it was made, what it includes (paddles, quick release)")
        self.description.setMaximumHeight(90)
        # 22.12 (потребителят): от кого е моделът и мейл, и двете по желание; мейлът не става публичен
        self.author = QLineEdit(placeholderText="Who made the model: name or nickname, shown to everyone (optional)",
                                maxLength=ml.LIMITS["author"])
        self.email = QLineEdit(placeholderText="Your e-mail, only for the developer, never public (optional)",
                               maxLength=200)
        for w in (self.brand, self.model, self.description, self.author, self.email):
            lay.addWidget(w)
        self.rights = QCheckBox("I made this model or may share it, and anyone may use it freely (CC0)")
        self.rights.toggled.connect(self.refresh)
        lay.addWidget(self.rights)
        lay.addWidget(theme.hint("Everything here except the e-mail becomes public after the developer checks it. Please "
                                 "do not share files you bought or downloaded from someone else."))
        self.status = theme.hint("")
        self.status.setTextFormat(Qt.PlainText)
        lay.addWidget(self.status)
        self.progress = QProgressBar()
        self.progress.setTextVisible(False)
        self.progress.setFixedHeight(6)
        self.progress.hide()
        lay.addWidget(self.progress)
        row = QHBoxLayout()
        row.addStretch(1)
        self.cancel_button = theme.button("Cancel", "ghost")
        self.cancel_button.setAutoDefault(False)
        self.cancel_button.clicked.connect(self.reject)
        self.send_button = theme.button("Share", "accent")
        self.send_button.setAutoDefault(False)
        self.send_button.clicked.connect(self.on_send)
        row.addWidget(self.cancel_button)
        row.addWidget(self.send_button)
        lay.addLayout(row)
        self._up = {"done": 0, "total": 0}
        self._sending = False
        self._ticker = QTimer(self)
        self._ticker.setInterval(100)
        self._ticker.timeout.connect(self._show_progress)
        self.set_photo(render_photo(obj_path))
        self.refresh()

    def set_photo(self, jpeg: bytes) -> bool:
        pm = QPixmap()
        if not jpeg or not pm.loadFromData(jpeg):
            return False
        self.jpeg = jpeg
        self.picture.setPixmap(pm.scaled(520, 240, Qt.KeepAspectRatio, Qt.SmoothTransformation))
        return True

    def on_which(self, *_a) -> None:
        """Друг мой модел: и картинката е неговата (снимката на предишния волан не е за него)."""
        self.obj_path = self._prepare(self.which.currentData())
        if self._own_photo:
            self._own_photo = False
            self.photo_hint.setText("This is a picture of the model. Choose a photo of this wheel.")
        self.status.setText("")
        self.set_photo(render_photo(self.obj_path))

    def on_photo(self, path: str | None = None) -> None:
        if path is None:
            path, _ = QFileDialog.getOpenFileName(self, "Photo of the wheel", "", "Photos (*.jpg *.jpeg *.png *.webp)")
        if not path:
            return
        if self.set_photo(photo_jpeg(load_photo(path))):
            self._own_photo = True
            self.photo_hint.setText("Your photo. The place and time saved in it by the phone are removed.")
            self.status.setText("")
        else:
            self.status.setText("This photo cannot be opened. Try a JPG or PNG.")

    def refresh(self, *_a) -> None:
        self.send_button.setEnabled(self.rights.isChecked() and not self._sending)

    def on_send(self) -> None:
        try:
            body = ml.share_payload(self.obj_path, self.jpeg, self.version, self.brand.currentText(),
                                    self.model.text(), self.description.toPlainText(), self.author.text(),
                                    self.email.text())
        except ml.LibraryError as e:
            self.status.setText(str(e)[:1].upper() + str(e)[1:] + ".")
            return
        self._sending = True
        self.which.setEnabled(False)
        self.refresh()
        self.status.setText("Sending...")
        self.progress.setRange(0, 0)
        self.progress.show()
        self._ticker.start()
        self.jobs.run(lambda: self._send(body, on_progress=lambda d, t: self._up.update(done=d, total=t)), self._done)

    def _show_progress(self) -> None:
        d, t = self._up["done"], self._up["total"]
        self.progress.setRange(0, t if d < t else 0)      # качено: сайтът записва (не казва докъде е)
        self.progress.setValue(d)

    def _done(self, _res, error) -> None:
        self._ticker.stop()
        self.progress.hide()
        self._sending = False
        if error:
            self.status.setText(f"Not sent: {error}. Please try again.")
            self.which.setEnabled(True)
            self.refresh()
            return
        self.status.setText("Sent, thank you! After a check it appears in Wheel models for everyone.")
        self.send_button.hide()
        self.cancel_button.setText("Close")
