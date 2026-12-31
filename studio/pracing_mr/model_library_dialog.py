"""22.12: прозорците на библиотеката с модели (model_library.py): списък със снимки, сваляне и зареждане; споделяне."""
from __future__ import annotations

import base64
import hashlib
import threading

from PySide6.QtCore import QBuffer, QByteArray, QIODevice, QPoint, QSize, Qt, QTimer, Signal
from PySide6.QtGui import QIcon, QImage, QImageReader, QPainter, QPixmap
from PySide6.QtWidgets import (QCheckBox, QComboBox, QDialog, QFileDialog, QHBoxLayout, QLabel, QLineEdit,
                               QListWidget, QListWidgetItem, QMenu, QMessageBox, QProgressBar, QTextEdit, QVBoxLayout, QWidget)

from . import model_library as ml
from . import report, theme, wheel_mesh
from .model_import import EXTENSIONS, load_libs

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
    view.yaw, view.pitch = -25.0, 15.0
    view.fit()      # 27.12 (потребителят): с твърдо приближение 1.3 кръглият волан излизаше отрязан горе и долу
    return photo_jpeg(view.grab().toImage())


class LibraryDialog(QDialog):
    load_requested = Signal(str)     # id: кой модел от компютъра да се зареди
    share_requested = Signal(str)    # 27.12: кой мой модел да се сподели
    file_requested = Signal(str)     # път до мой 3D файл
    removed = Signal(str)            # SHA-256 на изтрития файл

    def __init__(self, parent, library: ml.Library, current: str = "", sync: bool = True, shown: str = ""):
        """current: в играта; shown: зареден в Studio (преглед или този в играта), без други промени по него."""
        super().__init__(parent)
        self.lib, self.current, self.shown = library, current, shown
        self.setWindowTitle(library.kind.title)
        self.resize(920, 640)
        self.setStyleSheet(FIELDS)
        self.jobs = Jobs(self)
        self.online: dict[str, ml.Entry] = {}
        self.local: dict[str, ml.Entry] = {}
        self.entries: dict[str, ml.Entry] = {}
        self.twins: dict[str, str] = {}     # мой модел -> същият при споделените (показва се само моят)
        self._asked: set[str] = set()       # снимки, които вече са искани
        self._busy = ""                     # id, който се сваля
        self._syncing = 0                   # номерът на синхронизирането, което върви (0 = няма)
        self._syncs = 0
        self._icons: dict[str, QIcon] = {}

        lay = QVBoxLayout(self)
        lay.setSpacing(10)
        top = QHBoxLayout()
        self.file_button = theme.button("Open a file...")        # 27.12 (потребителят): и файлът се избира тук
        self.file_button.setToolTip("Your own 3D model: " + ", ".join(x[1:].upper() for x in EXTENSIONS))
        self.file_button.setAutoDefault(False)
        self.file_button.clicked.connect(lambda: self.on_file())
        self.search = QLineEdit(placeholderText="Search")
        self.search.textChanged.connect(self.fill)
        self.brand = QComboBox()
        self.brand.currentIndexChanged.connect(self.fill)
        self.only_local = QCheckBox("On this PC")
        self.only_local.toggled.connect(self.fill)
        # 27.12 (потребителят): Sync с отказ; тегли само списъка, снимките идват за редовете, които се виждат
        self.refresh_button = theme.button("Sync")
        self.refresh_button.setToolTip("Gets the list of the models shared by other people. Studio also does it each time "
                                       "this window opens. A model is downloaded only when you choose it.")
        self.refresh_button.setAutoDefault(False)
        self.refresh_button.clicked.connect(lambda: self.cancel_sync() if self._syncing else self.sync())
        top.addWidget(self.file_button)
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
        self.list.itemDoubleClicked.connect(self.on_double)
        self.list.verticalScrollBar().valueChanged.connect(lambda _v: self.load_visible())
        self.list.setContextMenuPolicy(Qt.CustomContextMenu)
        self.list.customContextMenuRequested.connect(self.on_menu)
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
        # 27.12 (потребителят): и Export е тук (беше на страницата), за избрания модел
        self.export_button = theme.button("Export...")
        self.export_button.setToolTip("Saves this model as a 3D file, in millimetres.")
        self.export_button.setAutoDefault(False)
        self.export_button.clicked.connect(lambda: self.on_export())
        # 27.12 (потребителят): марка, модел, бележка и изтриване, тук и с десен бутон в списъка
        self.edit_button = theme.button("Edit...")
        self.edit_button.clicked.connect(self.on_edit)
        self.remove_button = theme.button("Delete...")
        self.remove_button.clicked.connect(self.on_remove)
        for b in (self.edit_button, self.remove_button):
            b.setAutoDefault(False)
        self.share_button = theme.button("Share...")
        self.share_button.setAutoDefault(False)
        self.share_button.clicked.connect(self.on_share)
        for w in (self.photo, self.title, self.facts, self.description):
            s.addWidget(w)
        s.addStretch(1)
        s.addWidget(self.main_button)
        row = QHBoxLayout()
        for b in (self.share_button, self.export_button):
            row.addWidget(b, 1)
        s.addLayout(row)
        row = QHBoxLayout()
        for b in (self.edit_button, self.remove_button):
            row.addWidget(b, 1)
        s.addLayout(row)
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
        self._syncs += 1
        n = self._syncing = self._syncs
        self.refresh_button.setText("Cancel")
        self.status.setText("Getting the list of shared models...")
        self.jobs.run(self.lib.sync, lambda found, error: self._synced(found, error) if n == self._syncing else None)

    def cancel_sync(self) -> None:
        """Нишката си свършва сама (най-много TIMEOUT_S); резултатът ѝ вече не се чака."""
        self._syncing = 0
        self.refresh_button.setText("Sync")
        self.status.setText("Cancelled." + (" Showing the last list." if self.online else ""))

    def _synced(self, found, error) -> None:
        self._syncing = 0
        self.refresh_button.setText("Sync")
        if error:
            self.status.setText(f"The list is not refreshed: {error}." +
                                (" Showing the last one." if self.online else ""))
            return
        self._asked.clear()
        self.reload(found)
        updates = sum(map(self.outdated, self.local))
        self.status.setText(f"{len(found)} shared model{'' if len(found) == 1 else 's'}." +
                            (f" {updates} of yours {'has' if updates == 1 else 'have'} an update." if updates else "") if found
                            else "Nobody has shared a model yet. Yours can be the first: Share...")

    def reload(self, online=None) -> None:
        if online is not None:
            self.online = {e.id: e for e in online}
        self.local = self.lib.installed()
        self.twins = self.lib.twins(self.local, self.online)
        hidden = set(self.twins.values()) - set(self.local)
        self.entries = {**self.local, **{k: e for k, e in self.online.items() if k not in hidden}}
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
            return "Update available"
        return self._place(mid) + (", shared" if mid in self.twins else "")

    def _place(self, mid: str) -> str:
        if mid == self.current:
            return "In the game"
        if self.lib.is_preview(mid):
            return "Preview, not saved"
        if self.entries[mid].ready:
            return "Comes with Studio"
        if mid in self.lib.own:
            return "Before the one in the game"
        return "On this PC" if mid in self.local else "Not downloaded"

    def fill(self, *_a) -> None:
        keep = self.selected_id() or self.shown or self.current
        words = self.search.text().lower().split()
        brand = self.brand.currentText() if self.brand.currentIndex() > 0 else ""
        self.list.blockSignals(True)
        self.list.clear()
        # 27.12 (потребителят): „ще има повече от един за марка и модел“: най-новият първи; редът казва размер и автор
        newest = sorted(self.entries.values(), key=lambda e: e.date, reverse=True)
        for e in sorted(newest, key=lambda e: (e.id not in self.local, not e.ready, e.title.lower())):
            hay = f"{e.brand} {e.title} {e.description} {e.author} {self.note(e.id)}".lower()
            if (brand and e.brand != brand) or not all(w in hay for w in words) or \
                    (self.only_local.isChecked() and e.id not in self.local):
                continue
            note = self.note(e.id).split("\n")[0]
            which = "" if e.mine or e.ready else f"{e.size_mm:.0f} mm" + (f" \u00b7 by {e.author}" if e.author else "")
            it = QListWidgetItem("\n".join(x for x in (e.title, which, self.state(e.id), note[:39] + "\u2026" if len(note) > 40
                                                       else note) if x))
            it.setData(Qt.UserRole, e.id)
            it.setSizeHint(QSize(200, 84))
            self.list.addItem(it)
            if e.id == keep:
                self.list.setCurrentItem(it)
        if self.list.currentRow() < 0 and self.list.count():
            self.list.setCurrentRow(0)
        self.list.blockSignals(False)
        self.show_entry()
        self.load_visible()

    def note(self, mid: str) -> str:
        return self.local[mid].note if mid in self.local else ""

    def selected_id(self) -> str:
        it = self.list.currentItem()
        return it.data(Qt.UserRole) if it else ""

    # --- снимките: една по една (дълъг списък да не пуска стотици нишки) ---
    AHEAD = 6       # толкова реда и под видимите: при превъртане снимката вече е там

    def visible(self) -> list[QListWidgetItem]:
        first = max(0, self.list.indexAt(QPoint(8, 8)).row())
        out, extra = [], 0
        for i in range(first, self.list.count()):
            it = self.list.item(i)
            extra += self.list.visualItemRect(it).top() > self.list.viewport().height()
            if extra > self.AHEAD:
                break
            out.append(it)
        return out

    def load_visible(self) -> None:
        for it in self.visible():
            e = self.entries.get(it.data(Qt.UserRole))
            if e and it.icon().isNull():
                self._icon(it, e)
        self._next_photo()

    def resizeEvent(self, event) -> None:
        super().resizeEvent(event)
        self.load_visible()

    def _icon(self, it: QListWidgetItem, e: ml.Entry) -> None:
        path = self.lib.photo(e, online=False)
        if not path:
            return
        if str(path) not in self._icons:
            img = load_photo(path)
            self._icons[str(path)] = QIcon() if img.isNull() else QIcon(
                QPixmap.fromImage(img.scaled(96, 72, Qt.KeepAspectRatio, Qt.SmoothTransformation)))
        it.setIcon(self._icons[str(path)])

    _photo_running = False

    def _next_photo(self) -> None:
        if self._photo_running:
            return
        for e in [self.entries[x] for x in (self.selected_id(), *(i.data(Qt.UserRole) for i in self.visible()))
                  if x in self.entries]:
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
        for w in (self.main_button, self.share_button, self.export_button, self.edit_button, self.remove_button, self.title, self.facts, self.description):
            w.setVisible(e is not None)
        if e is None:
            self.photo.setText("Nothing found." if self.entries else "No models yet. Open your own 3D file.")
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
        note = self.note(e.id)
        self.description.setText("\n\n".join(x for x in (e.description, f"Your note: {note}" if note else "") if x))
        local = e.id in self.local and not self.outdated(e.id)
        self.main_button.setText("Downloading..." if self._busy == e.id else "Update" if self.outdated(e.id)
                                 else "Download" if not local
                                 else "Loaded" if e.id == self.shown else "Load")
        # 27.12 (потребителят): зареденият не се зарежда пак, освен ако по него има промяна
        self.main_button.setEnabled(not self._busy and not (local and e.id == self.shown))
        self.share_button.setVisible(e.mine and e.id not in self.twins)      # само моите, които още не са споделени
        self.export_button.setVisible(e.id in self.local)
        self.edit_button.setVisible(e.id in self.local and not e.ready)
        self.remove_button.setVisible(e.id in self.local and not e.ready)
        self.remove_button.setEnabled(not self._busy and e.id != self.current)
        self.remove_button.setToolTip("It is in the game. Load another model" + (" and save it" if self.lib.kind is ml.WHEEL else "") +
                                      " first." if e.id == self.current
                                      else "")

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

    def on_double(self, _item) -> None:
        """27.12 (потребителят): двойно щракване = големият бутон (Load; ако още не е свален, Download)."""
        if self.main_button.isEnabled():
            self.on_main()

    def on_file(self, path: str | None = None) -> None:
        if path is None:
            exts = " ".join("*" + e for e in EXTENSIONS)
            path, _ = QFileDialog.getOpenFileName(self, f"3D model of the {self.lib.kind.noun}", "", f"3D models ({exts})")
        if path:
            self.accept()
            self.file_requested.emit(path)

    def on_export(self, path: str | None = None) -> bool:
        """Файл в мм, защото така го отварят програмите за 3D."""
        e = self.local.get(self.selected_id())
        if e is None:
            return False
        if path is None:
            name = "".join(c if c.isalnum() or c in " -_.," else "_" for c in e.title).strip(" .") or self.lib.kind.name
            path, _ = QFileDialog.getSaveFileName(self, "Export the model", f"{name}.obj",
                                                  "OBJ (*.obj);;STL (*.stl);;PLY (*.ply);;GLB (*.glb)")
            if not path:
                return False
        try:
            load_libs()
            import trimesh
            mesh = wheel_mesh.read_obj(self.lib.obj(e.id))
            trimesh.Trimesh(mesh.vertices * 1000.0, mesh.faces, process=False).export(path)
        except Exception as err:  # noqa: BLE001 - грешката отива при потребителя
            self.status.setText(f"Export failed: {err}")
            return False
        self.status.setText(f"Exported: {path}")
        return True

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
                            else f"{e.title} is on this PC. Load " + ("shows it in the preview." if self.lib.kind is ml.WHEEL
                                                                                  else "puts it in the game."))

    def on_remove(self) -> None:
        e = self.local.get(self.selected_id())
        if e is None or e.id == self.current:
            return
        ask = f"Remove {e.title} from the list? Your 3D file stays where it is." if self.lib.is_preview(e.id) else \
            f"{e.title} is only on this PC. Delete it for good?"
        if e.mine and not self.confirm(ask):
            return
        sha = ml.sha_of(self.lib.obj(e.id))
        self.lib.remove(e.id)
        self.removed.emit(sha)
        self.reload()
        self.status.setText(f"{e.title} is deleted from this PC.")

    def menu(self) -> QMenu:
        """Същото като бутоните за избрания модел."""
        m = QMenu(self)
        for b in (self.main_button, self.share_button, self.export_button, self.edit_button, self.remove_button):
            if not b.isHidden():
                if b is self.remove_button:
                    m.addSeparator()
                m.addAction(b.text(), b.click).setEnabled(b.isEnabled())
        return m

    def on_menu(self, pos) -> None:
        it = self.list.itemAt(pos)
        if it:
            self.list.setCurrentItem(it)
            m = self.menu()
            m.setAttribute(Qt.WA_DeleteOnClose)
            m.popup(self.list.viewport().mapToGlobal(pos))

    def on_edit(self) -> None:
        e = self.local.get(self.selected_id())
        if e is None:
            return
        got = self.ask(e, self.lib.label(e))
        if got is None:
            return
        try:
            self.lib.set_label(e, **got)
        except (OSError, ml.LibraryError) as err:
            self.status.setText(f"Not saved: {err}.")
            return
        self.reload()

    def ask(self, e: ml.Entry, label: dict) -> dict | None:
        d = EditDialog(self, e, label, self.lib.kind.brands)
        return d.values() if d.exec() == QDialog.Accepted else None

    def confirm(self, text: str) -> bool:
        return QMessageBox.question(self, "Delete the model", text) == QMessageBox.Yes


def brand_box(text: str = "", brands: tuple = ml.BRANDS) -> QComboBox:
    b = QComboBox(editable=True)
    b.addItems(brands)
    b.setCurrentIndex(-1)
    b.lineEdit().setPlaceholderText("Brand")
    b.lineEdit().setMaxLength(ml.LIMITS["brand"])
    b.setEditText(text)
    return b


class EditDialog(QDialog):
    """27.12 (потребителят): марка, модел и бележка на моя модел; на чуждия само бележката (другото е от автора)."""

    def __init__(self, parent, e: ml.Entry, label: dict, brands: tuple = ml.BRANDS):
        super().__init__(parent)
        self.setWindowTitle("Edit the model")
        self.setMinimumWidth(440)
        self.setStyleSheet(FIELDS)
        lay = QVBoxLayout(self)
        lay.setSpacing(10)
        name = plain(e.title)
        name.setStyleSheet("font-weight: 600;")
        lay.addWidget(name)
        self.brand = brand_box(label["brand"], brands)
        self.model = QLineEdit(label["model"], placeholderText="Model", maxLength=ml.LIMITS["model"])
        self.note = QTextEdit()
        self.note.setAcceptRichText(False)
        self.note.setPlainText(label["note"])
        self.note.setPlaceholderText("Your note")
        self.note.setMaximumHeight(110)
        for w in (self.brand, self.model):
            w.setVisible(e.mine)
            lay.addWidget(w)
        lay.addWidget(self.note)
        lay.addWidget(theme.hint("The note stays on this PC, also when you share the model."))
        row = QHBoxLayout()
        row.addStretch(1)
        cancel, save = theme.button("Cancel", "ghost"), theme.button("Save", "accent")
        cancel.setAutoDefault(False)
        cancel.clicked.connect(self.reject)
        save.clicked.connect(self.accept)
        row.addWidget(cancel)
        row.addWidget(save)
        lay.addLayout(row)

    def values(self) -> dict[str, str]:
        return {"brand": self.brand.currentText(), "model": self.model.text(), "note": self.note.toPlainText()}


class ShareDialog(QDialog):
    """Марка, модел, описание, снимка -> сайтът -> преглед -> всички го виждат."""
    sent = Signal(str)       # SHA-256 на пратения wheel.obj.gz: по него моят модел се познава в списъка (Library.twins)

    def __init__(self, parent, obj_path, version: str, send=ml.share, name: str = "",
                 known: dict | None = None, kind: ml.Kind = ml.WHEEL):
        """name: кой мой модел е; known: марката и моделът от Edit. 27.12 (потребителят): избира се преди това (Share... в списъка), не и тук."""
        super().__init__(parent)
        self.obj_path, self.version, self._send = obj_path, version, send
        self.kind = kind
        self.jpeg = b""
        self.setWindowTitle(f"Share your {kind.noun} model")
        self.resize(580, 770)
        self.setStyleSheet(FIELDS)
        self.jobs = Jobs(self)
        lay = QVBoxLayout(self)
        lay.setSpacing(10)
        self.which = plain(name)
        self.which.setStyleSheet("font-weight: 600;")
        self.which.setVisible(bool(name))
        lay.addWidget(self.which)
        self.picture = QLabel(alignment=Qt.AlignCenter)
        self.picture.setMinimumHeight(240)
        lay.addWidget(self.picture, 1)
        row = QHBoxLayout()
        self.photo_hint = theme.hint(f"This is a picture of the model. A photo of the real {kind.noun} helps people more.")
        self.photo_button = theme.button("Choose photo...")
        self.photo_button.setAutoDefault(False)
        self.photo_button.clicked.connect(lambda: self.on_photo())
        row.addWidget(self.photo_hint, 1)
        row.addWidget(self.photo_button)
        lay.addLayout(row)
        known = known or {}
        self.brand = brand_box(known.get("brand", ""), kind.brands)
        self.model = QLineEdit(known.get("model", ""), placeholderText="Model", maxLength=ml.LIMITS["model"])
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

    def on_photo(self, path: str | None = None) -> None:
        if path is None:
            path, _ = QFileDialog.getOpenFileName(self, f"Photo of the {self.kind.noun}", "", "Photos (*.jpg *.jpeg *.png *.webp)")
        if not path:
            return
        if self.set_photo(photo_jpeg(load_photo(path))):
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
                                    self.email.text(), self.kind)
        except ml.LibraryError as e:
            self.status.setText(str(e)[:1].upper() + str(e)[1:] + ".")
            return
        self._sending = True
        self._sha = hashlib.sha256(base64.b64decode(body["obj_gz"])).hexdigest()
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
        self.sent.emit(self._sha)
        self.status.setText(f"Sent, thank you! After a check it appears in {self.kind.title} for everyone.")
        self.send_button.hide()
        self.cancel_button.setText("Close")
