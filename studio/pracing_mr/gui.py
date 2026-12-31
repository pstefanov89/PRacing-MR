"""PRacingLab MR Studio: cockpit (wheel, hands...), view, controls (PySide6).

Стартиране: pracing-studio (или run_studio.bat). Докато студиото работи, ъгълът на волана отива към слоя в играта.
10.12: нов вид (посока A „Pit Wall“: меню отляво, тъмно, theme.py) и текстовете на английски.
11.12: четири страници вместо шест таба: Cockpit (обектите на рига; клик = панелът на обекта с Input, Model,
Position, Visibility; cockpit.py), View (полето и качеството), Controls.
"""
from __future__ import annotations

import sys
import tempfile
import threading
from dataclasses import asdict
from pathlib import Path

import numpy as np
from PySide6.QtCore import QEvent, QObject, QPointF, QSize, Qt, QTimer, QUrl
from PySide6.QtGui import QColor, QDesktopServices, QPainter, QPen, QPixmap, QPolygonF
from PySide6.QtWidgets import (QAbstractSpinBox, QApplication, QButtonGroup, QCheckBox, QColorDialog, QComboBox,
                               QDoubleSpinBox, QFileDialog, QFrame, QGridLayout, QHBoxLayout, QLabel, QLineEdit,
                               QMainWindow, QProgressBar, QProgressDialog, QPushButton, QScrollArea, QSlider, QSpinBox, QStackedWidget,
                               QVBoxLayout, QWidget)

from . import (__version__, bindings, game_state, hands, install_choices, joystick, layer_install, layer_order,
               layer_quality, migrate, model_history, model_import, model_library, placement, settings, shm,
               telemetry, theme, updates, wheel_color, wheel_mesh)
from .report_dialog import PreviewDialog, ReportDialog
from .test_builds_dialog import TestBuildsDialog
from .update_dialog import UpdateDialog
from .consent_dialog import ConsentDialog
from .model_library_dialog import LibraryDialog, ShareDialog, render_photo
from .bindings_tab import BindingsTab
from .buttonbox_panel import ButtonBoxPanel
from .cockpit import CockpitPage, ObjectPanel, OBJECTS, section, soon_panel
from .engine import Engine
from .fov_tab import FovTab
from .mesh_view import MeshViewPanel, decimate
from .perf_card import PerfCard
from .settings import StudioSettings
from .legs_panel import LegsPanel
from .shifter_panel import ShifterPanel

KOFI = "https://ko-fi.com/pracinglab"   # 20.12: подкрепа (About, README, .github/FUNDING.yml)

KEY_COLOR = QColor(128, 0, 128)
# 14.12: местенето е само от overlay-а в играта (бутоните и клавишите за местене са махнати)
# 17.12: клавишите в текста са от bindings.ini (бъг: сменен на Ctrl+F8, а тук пишеше Ctrl+F12)
def combo_text(combo: str) -> str:
    return "(no key)" if combo == "none" else combo.replace("ctrl+", "Ctrl+").replace("alt+", "Alt+")


def key_text(keys: dict, action: str) -> str:
    return combo_text(keys.get(action) or bindings.DEFAULTS[action])


def arrows_text(keys: dict) -> str:
    """„Ctrl+arrows“, ако стрелките на overlay-а са с един и същ модификатор; иначе всяка поотделно."""
    names = ("menu_up", "menu_down", "menu_left", "menu_right")
    combos = [keys.get(n, bindings.DEFAULTS[n]) for n in names]
    prefixes = {c.rsplit("+", 1)[0] if "+" in c else "" for c in combos}
    if [c.rsplit("+", 1)[-1] for c in combos] == ["Up", "Down", "Left", "Right"] and len(prefixes) == 1:
        p = prefixes.pop()
        return combo_text(p + "+arrows") if p else "the arrows"
    return " / ".join(key_text(keys, n) for n in names)


def overlay_hint(keys: dict) -> str:
    return (f"Adjust the wheel in the game: {key_text(keys, 'overlay')} opens the overlay, {arrows_text(keys)} "
            "choose and change (Shift for finer steps). The keys, and buttons on the wheel or a button box, are set "
            "on the Controls page.")


def recenter_hint(keys: dict) -> str:
    return (f"Put the model on your wheel with the overlay in the game ({key_text(keys, 'overlay')}) and Save. "
            "If the wheel is ever off, sit as you drive, look straight ahead and press Recenter "
            f"({key_text(keys, 'recenter')}): it comes back to where you saved it. Tip: use the same key or wheel button "
            "that resets VR in your game, so the cockpit and the wheel move together.")
SMOOTH_MAX_MM = 4.0   # 11.12: 100 % изглаждане; над ~3-4 мм крайният модел не се променя (опростяването на 3 мм)
NO_POSE = "No position yet: start the game and the model is put in front of you; then adjust it in the overlay."

# (key, menu text, page title)
# моделът в играта и предишният в списъка с модели (Library.add_own); не са id-та на папки
IN_GAME, BEFORE, PREVIEW = model_library.IN_GAME, "before-it", model_library.PREVIEW
PAGES = (("cockpit", "Cockpit view", "Cockpit view"), ("view", "Image & performance", "Image & performance"),
         ("perf", "Performance panel", "Performance panel"),
         ("controls", "Controls", "Controls"), ("about", "About", "About"))


def front_polygons(mesh: wheel_mesh.Mesh) -> list[np.ndarray]:
    """Силуетът отпред в мм, за рисуване: всички триъгълници (опростени), по x и y."""
    v, f = decimate(np.asarray(mesh.vertices, float), np.asarray(mesh.faces), 8000)
    return [t[:, :2] * 1000.0 for t in v[f]]


class WheelView(QWidget):
    """Силуетът на модела, завъртян с ъгъла на волана (както го рисува слоят)."""

    def __init__(self):
        super().__init__()
        self.setMinimumSize(320, 260)
        self.polys: list[np.ndarray] = []
        self.angle = 0.0
        self.extent = 160.0  # мм от центъра до най-далечната точка
        self.background = theme.PANEL
        # 22.12: силуетът се рисува веднъж в картинка и после само се върти. Преди: всички триъгълници (37 000 при
        # Neo GT, 53 ms) на всеки tick, и заради заетия GIL новият модел се строеше 22-31 s вместо 3-5 s
        self._image: QPixmap | None = None
        self._image_key = None

    def set_mesh(self, mesh: wheel_mesh.Mesh | None) -> None:
        self.polys = front_polygons(mesh) if mesh is not None else []
        if self.polys:
            # радиусът (не най-голямата координата): завъртяният модел трябва да се събира при всеки ъгъл
            self.extent = float(max(np.linalg.norm(np.vstack(self.polys), axis=1).max(), 1.0))
        self._image = None
        self.update()

    def set_angle(self, deg: float) -> None:
        if deg != self.angle:
            self.angle = deg
            self.update()

    def silhouette(self, scale: float) -> QPixmap:
        """Моделът при ъгъл 0 на прозрачен фон (центърът му = оста); нов само при друг модел, размер или екран."""
        ratio = self.devicePixelRatioF()
        key = (scale, ratio)
        if self._image is None or self._image_key != key:
            half = int(self.extent * scale) + 2
            img = QPixmap(round(2 * half * ratio), round(2 * half * ratio))
            img.setDevicePixelRatio(ratio)
            img.fill(Qt.transparent)
            p = QPainter(img)
            # без сглаждане: иначе между съседните триъгълници личат тънки линии
            p.translate(half, half)
            p.setPen(Qt.NoPen)
            p.setBrush(KEY_COLOR)
            for tri in self.polys:
                p.drawPolygon(QPolygonF([QPointF(x * scale, -y * scale) for x, y in tri]))
            p.end()
            self._image, self._image_key = img, key
        return self._image

    def paintEvent(self, _event):
        p = QPainter(self)
        p.fillRect(self.rect(), QColor(self.background))
        top = 30                    # 11.12: място за надписа с ъгъла (иначе го застъпва, когато е нисък)
        scale = 0.45 * min(self.width(), self.height() - top) / self.extent
        p.translate(self.width() / 2, top + (self.height() - top) / 2)
        p.rotate(self.angle)  # + = по часовниковата стрелка, както вижда пилотът
        if self.polys:
            img = self.silhouette(scale)
            half = img.deviceIndependentSize().width() / 2
            p.setRenderHint(QPainter.SmoothPixmapTransform)
            p.drawPixmap(QPointF(-half, -half), img)
        else:
            p.setPen(QPen(KEY_COLOR, 12))
            p.setBrush(Qt.NoBrush)
            r = 0.4 * min(self.width(), self.height())
            p.drawEllipse(QPointF(0, 0), r, r)
        p.setRenderHint(QPainter.Antialiasing)
        p.setPen(QPen(QColor(theme.ACCENT), 2))
        p.drawLine(QPointF(0, -8), QPointF(0, -self.extent * scale * 0.8))  # посока "горе" на волана
        p.setPen(QPen(QColor(255, 255, 255), 2))
        p.drawLine(QPointF(-8, 0), QPointF(8, 0))  # оста на въртене
        p.drawLine(QPointF(0, -8), QPointF(0, 8))
        p.resetTransform()
        p.setPen(QColor(theme.TEXT_2))
        p.drawText(14, 24, f"{self.angle:+.1f}°   (+ = clockwise)")


class NoStrayWheel(QObject):
    """10.12: колелцето на мишката не сменя число/падащо меню/плъзгач, над които само минава при скролване на
    страницата (така запасът на ръцете се сменяше, докато се пипат настройките на волана). След клик - работи."""

    TYPES = (QAbstractSpinBox, QComboBox, QSlider)

    def eventFilter(self, obj, event):
        if event.type() == QEvent.Type.Wheel and isinstance(obj, self.TYPES) and not obj.hasFocus():
            event.ignore()
            return True
        if event.type() == QEvent.Type.Polish and isinstance(obj, self.TYPES):
            obj.setFocusPolicy(Qt.FocusPolicy.StrongFocus)  # без фокус от колелцето
        return False


def field(caption: str, widget, tip: str = "") -> QWidget:
    """Надпис отгоре и полето под него (както в дизайна)."""
    w = QWidget()
    lay = QVBoxLayout(w)
    lay.setContentsMargins(0, 0, 0, 0)
    lay.setSpacing(6)
    lab = QLabel(caption)
    lab.setProperty("role", "hint")
    lay.addWidget(lab)
    if isinstance(widget, QWidget):
        lay.addWidget(widget)
    else:
        lay.addLayout(widget)
    if tip:
        w.setToolTip(tip)
    return w


def page(*columns, stretch=None) -> QWidget:
    """Страница: колони една до друга, с превъртане, ако прозорецът е нисък."""
    inner = QWidget()
    inner.setObjectName("page")
    row = QHBoxLayout(inner)
    row.setContentsMargins(28, 24, 28, 28)
    row.setSpacing(24)
    for i, col in enumerate(columns):
        s = stretch[i] if stretch else 1
        if isinstance(col, QWidget):
            row.addWidget(col, s)
        else:
            row.addLayout(col, s)
    scroll = QScrollArea()
    scroll.setWidgetResizable(True)
    scroll.setWidget(inner)
    scroll.setFrameShape(QFrame.NoFrame)
    return scroll


def column(*widgets, stretch_end=True) -> QVBoxLayout:
    col = QVBoxLayout()
    col.setSpacing(18)
    for w in widgets:
        col.addWidget(w)
    if stretch_end:
        col.addStretch(1)
    return col


class MainWindow(QMainWindow):
    def __init__(self, cfg: StudioSettings | None = None, engine: Engine | None = None,
                 settings_path: Path | None = None, check_updates: bool = settings.FROZEN, update_fetch=None,
                 install_choices_path: Path | None = None):
        super().__init__()
        self._no_stray_wheel = NoStrayWheel(self)
        QApplication.instance().installEventFilter(self._no_stray_wheel)
        self.setWindowTitle(f"PRacing MR Studio {__version__}")
        self.cfg = cfg or StudioSettings.load(settings_path)
        self.settings_path = settings_path
        # 20.12: изборът от страницата Privacy на инсталатора (веднъж); при exe - файлът до него
        if install_choices_path is None and settings.FROZEN:
            install_choices_path = settings.app_dir() / install_choices.FILE
        if install_choices_path is not None and install_choices.apply(self.cfg, install_choices_path):
            self.cfg.save(self.settings_path)
        # api: без него Engine не търси устройства (воланът оставаше „none“, а падащото меню го виждаше)
        self.engine = engine or Engine(self.cfg, block=shm.SharedBlock(tagname=shm.SHM_NAME),
                                       api=joystick.default_api())
        self.engine.settings = self.cfg
        self.devices: list[joystick.Device] = []
        self._pose_mtime = None
        self._hands_mtime = None
        self._loading = False
        self._restart_items: list[str] = []

        self.stack = QStackedWidget()
        self.bindings_tab = BindingsTab(self)
        self.fov_tab = FovTab(self)
        built = {"cockpit": self._build_cockpit_page(), "view": self._build_view_page(),
                 "perf": self._build_perf_page(),
                 "controls": page(self.bindings_tab),
                 "about": self._build_about_page()}
        self.pages: dict[str, QWidget] = {}
        for key, _menu, _title in PAGES:
            self.pages[key] = built[key]
            self.stack.addWidget(built[key])

        self.restart_banner = QLabel()
        self.restart_banner.setObjectName("banner")
        self.restart_banner.setWordWrap(True)
        self.restart_banner.hide()

        main = QWidget()
        ml = QVBoxLayout(main)
        ml.setContentsMargins(0, 0, 0, 0)
        ml.setSpacing(0)
        ml.addWidget(self._build_header())
        ml.addWidget(self.restart_banner)
        ml.addWidget(self.stack, 1)
        central = QWidget()
        cl = QHBoxLayout(central)
        cl.setContentsMargins(0, 0, 0, 0)
        cl.setSpacing(0)
        cl.addWidget(self._build_sidebar())
        cl.addWidget(main, 1)
        self.setCentralWidget(central)
        self.status = QLabel()
        self.status.setMinimumWidth(100)
        self.statusBar().addWidget(self.status, 1)
        self.show_page("cockpit")

        self.refresh_devices()
        self._load_into_widgets()
        self.load_mesh_preview()
        self.reload_pose()
        if not self.cfg.model.path and model_history.default_files().obj.exists():
            self.adopt_game_model()
        if self.cfg.model_live is None and model_history.default_files().obj.exists():
            self.cfg.model_live = self.model_settings_from_widgets()   # 11.12: до тогава не се пазеше: последните
        self.refresh_model_buttons()
        self.refresh_tiles()

        self.timer = QTimer(self)
        self.timer.timeout.connect(self.tick)
        self.timer.start(33)
        self.slow_timer = QTimer(self)
        self.slow_timer.timeout.connect(self.slow_tick)
        self.slow_timer.start(1000)
        self.save_timer = QTimer(self, singleShot=True, interval=500)
        self.save_timer.timeout.connect(self.save_settings)
        self._update = None          # updates.Release от фоновата проверка (показва го slow_tick)
        self.whats_new_dialog = None  # 20.12: прозорецът „какво е ново“ (UpdateDialog), ако е отварян
        self.consent_dialog = None    # 20.12: въпросът за анонимните данни (ConsentDialog), ако е отварян
        # 19.12: самообновяването (тестовете ги подменят)
        self._can_self_update = updates.can_self_update
        self._download = updates.download
        self._run_installer = updates.run_installer
        self._self_update = None     # (прозорецът, състоянието, нишката) докато сваля
        if check_updates:
            if self.cfg.update_check:
                kw = {"fetch": update_fetch} if update_fetch else {}
                self.update_thread = updates.check_async(__version__, self._on_update, beta=self.cfg.beta, **kw)
            # 19.12: анонимните данни, ако е разрешено (веднъж на ден); датата се записва с настройките
            self.telemetry_thread = telemetry.send_if_due(self.cfg, __version__, save=lambda: None,
                                                           devices=self.devices)

    # ---------- рамката: меню, горна лента ----------

    def _build_sidebar(self) -> QWidget:
        bar = QFrame()
        bar.setObjectName("sidebar")
        bar.setFixedWidth(232)
        lay = QVBoxLayout(bar)
        lay.setContentsMargins(12, 20, 12, 16)
        lay.setSpacing(4)
        brand = QHBoxLayout()
        brand.setContentsMargins(8, 0, 0, 18)
        brand.setSpacing(10)
        mark = QLabel()
        mark.setFixedSize(40, 40)
        logo = theme.emblem(40)
        if logo.isNull():   # без файла с логото: оранжево квадратче
            mark.setFixedSize(28, 28)
            mark.setStyleSheet(f"background: {theme.ACCENT}; border-radius: 6px;")
        else:
            mark.setPixmap(logo)
        names = QVBoxLayout()
        names.setSpacing(0)
        title = QLabel(f'PRacing <span style="color: {theme.ACCENT}">MR</span>')
        title.setObjectName("brand")
        sub = QLabel(f"Studio {__version__}")
        sub.setObjectName("brandSub")
        names.addWidget(title)
        names.addWidget(sub)
        brand.addWidget(mark)
        brand.addLayout(names, 1)
        lay.addLayout(brand)

        self.nav_group = QButtonGroup(self)
        self.nav_group.setExclusive(True)
        self.nav_buttons: dict[str, QPushButton] = {}
        for key, menu, _title in PAGES:
            b = QPushButton(menu.replace("&", "&&"))   # & в бутон е клавиш за бърз достъп
            b.setObjectName("nav")
            b.setCheckable(True)
            b.setCursor(Qt.PointingHandCursor)
            b.setIcon(theme.icon(key))
            b.setIconSize(QSize(18, 18))
            b.clicked.connect(lambda _=False, k=key: self.show_page(k))
            self.nav_group.addButton(b)
            self.nav_buttons[key] = b
            lay.addWidget(b)
        lay.addStretch(1)
        self.test_build_card = self._build_test_build_card()
        lay.addWidget(self.test_build_card)
        lay.addSpacing(8)
        lay.addWidget(self._build_layer_card())
        return bar

    def _build_test_build_card(self) -> QWidget:
        """26.12 (потребителят): от тестова версия връщането е на видно място, на всяка страница, не в списъка."""
        n = updates.test_number(__version__)
        card = QFrame()
        card.setObjectName("layerCard")
        lay = QVBoxLayout(card)
        lay.setContentsMargins(14, 14, 14, 14)
        lay.setSpacing(10)
        title = QLabel(f"Test build #{n}")
        title.setStyleSheet("font-weight: 600;")
        lay.addWidget(title)
        self.back_button = theme.button("Back to official", "accent")
        self.back_button.setToolTip("Install the official version again. Your settings stay.")
        self.back_button.clicked.connect(lambda: self.on_back_to_official())
        lay.addWidget(self.back_button)
        self.back_note = theme.hint("")
        self.back_note.hide()
        lay.addWidget(self.back_note)
        card.setVisible(n is not None)
        return card

    def _build_header(self) -> QWidget:
        head = QFrame()
        head.setObjectName("header")
        row = QHBoxLayout(head)
        row.setContentsMargins(28, 14, 28, 14)
        row.setSpacing(12)
        self.page_title = QLabel()
        self.page_title.setObjectName("pageTitle")
        row.addWidget(self.page_title, 1)
        self.game_pill = theme.role(QLabel("No game running"), "pill")
        self.angle_pill = theme.role(QLabel(), "pill")
        self.angle_pill.setStyleSheet('font-family: "JetBrains Mono", Consolas, monospace;')
        self.angle_pill.setToolTip("Wheel angle sent to the game and the update rate")
        # 10.12: нова версия в GitHub: само бутон (нищо не се сваля само); 20.12: отваря „какво е ново“ (UpdateDialog)
        self.update_button = theme.button("", "accent")
        self.update_button.clicked.connect(self.on_update_clicked)
        self.update_button.hide()
        row.addWidget(self.game_pill)
        row.addWidget(self.angle_pill)
        row.addWidget(self.update_button)
        return head

    def show_page(self, key: str) -> None:
        self.stack.setCurrentWidget(self.pages[key])
        self.nav_buttons[key].setChecked(True)
        self.page_title.setText(next(t for k, _m, t in PAGES if k == key))

    # ---------- PRacingXR (OpenXR слоят) ----------

    def _build_layer_card(self) -> QWidget:
        card = QFrame()
        card.setObjectName("layerCard")
        lay = QVBoxLayout(card)
        lay.setContentsMargins(14, 14, 14, 14)
        lay.setSpacing(10)
        top = QHBoxLayout()
        top.setSpacing(8)
        self.layer_dot = QLabel()
        self.layer_dot.setFixedSize(10, 10)
        self.layer_title = QLabel()
        self.layer_title.setStyleSheet("font-weight: 600;")
        top.addWidget(self.layer_dot)
        top.addWidget(self.layer_title, 1)
        lay.addLayout(top)
        # 10.12 (потребителят): под „Layer injected“ няма постоянен текст; пълното състояние е в подсказката,
        # а отдолу излиза кратък ред само при нещо за правене (грешка, рестарт, подредба)
        self.layer_label = theme.hint("")
        self.layer_label.hide()
        self.layer_note = theme.hint("")
        self.layer_note.hide()
        lay.addWidget(self.layer_note)
        self.inject_button = theme.button(f"Inject {layer_install.DISPLAY}", "accent")
        self.inject_button.setToolTip("Copies the layer to %LOCALAPPDATA%\\PRacing-MR\\PRacingXR and registers it as an "
                                      "OpenXR layer (Windows asks for admin). Games load it the next time they start.")
        self.inject_button.clicked.connect(lambda: self.on_layer(True))
        self.remove_button = theme.button(f"Remove {layer_install.DISPLAY}")
        self.remove_button.setToolTip("Unregisters the layer: games stop loading it (after a game restart).")
        self.remove_button.clicked.connect(lambda: self.on_layer(False))
        # редът на OpenXR слоевете (layer_order): само текст и бутон, когато трябва
        self.optimize_button = theme.button("Optimize layer order", "warn")
        self.optimize_button.clicked.connect(lambda: self.on_optimize())
        self.optimize_button.hide()
        lay.addWidget(self.optimize_button)
        lay.addWidget(self.inject_button)
        lay.addWidget(self.remove_button)
        self.refresh_layer_status()
        self.layer_timer = QTimer(self)               # друга програма може да се запише след нас
        self.layer_timer.timeout.connect(lambda: self.refresh_layer_status())
        self.layer_timer.start(15000)
        return card

    def refresh_layer_status(self, note: str = "") -> None:
        installed = False
        try:
            st = layer_install.status()
            text = st.text()
            installed = st.installed
            self.remove_button.setEnabled(bool(st.entries))
        except OSError as e:
            text = f"{layer_install.DISPLAY}: can't read the registry ({e})"
        if installed and not note:
            # 12.12: нов Studio носи нов слой; инжектираното копие се обновява само (без „Re-inject“)
            try:
                if layer_install.refresh_copy():
                    note = "Layer updated. Takes effect the next time the game starts."
            except layer_install.LayerInstallError:
                note = "A newer layer is ready: it is copied when the game is closed."
        try:
            need = layer_order.needs_optimization(layer_order.chain())
        except OSError:
            need = False
        self.optimize_button.setVisible(need)
        if need:
            note = "The OpenXR layers need to be reordered." + (f"\n{note}" if note else "")
        self.layer_dot.setPixmap(theme.dot(theme.OK if installed and not need else theme.WARN))
        self.layer_title.setText("Layer injected" if installed else "Layer not injected")
        self.inject_button.setText(f"{'Re-inject' if installed else 'Inject'} {layer_install.DISPLAY}")
        # пътищата без интервали не се пренасят: невидим знак след всяка наклонена черта
        self.layer_label.setText(text + (f"\n{note}" if note else ""))
        self.layer_note.setText(note)
        self.layer_note.setVisible(bool(note))
        self.layer_title.setToolTip(text)
        self.layer_dot.setToolTip(text)

    def _on_update(self, release) -> None:
        self._update = release   # от нишката: само се запомня

    def show_update(self) -> None:
        r = self._update
        if r is not None and self.update_button.isHidden():
            self.update_button.setText(f"New version {r.version}")
            self.update_button.setToolTip("See what's new and update")
            self.update_button.show()

    @staticmethod
    def update_url(r) -> str:
        """Стабилните се свалят от сайта; бетата (19.12) - от релийза в GitHub (на сайта я няма)."""
        return r.url if r.beta else updates.SITE

    def on_update_clicked(self) -> UpdateDialog | None:
        """20.12 (потребителят): първо какво е ново и въпрос, не направо сваляне или сайта."""
        return self.show_whats_new(self._update) if self._update is not None else None

    def show_whats_new(self, r) -> UpdateDialog:
        dlg = UpdateDialog(self, r, __version__, bool(r.installer_url) and self._can_self_update())
        dlg.update_requested.connect(lambda: self.update_now(r))
        dlg.show()
        self.whats_new_dialog = dlg
        return dlg

    def on_test_builds(self, fetch=None) -> TestBuildsDialog:
        dlg = TestBuildsDialog(self, __version__, self._can_self_update(), fetch)
        dlg.install_requested.connect(self.update_now)
        dlg.notes_requested.connect(self.show_whats_new)
        dlg.show()
        self.test_builds_dialog = dlg
        return dlg

    def on_back_to_official(self, fetch=None) -> threading.Thread:
        """Намира официалната версия (фонова нишка) и я инсталира като обновяване."""
        self.back_button.setEnabled(False)
        self.back_note.hide()
        result = []

        def run():
            try:
                result.append(updates.official((fetch or updates.fetch_latest)()))
            except Exception:  # noqa: BLE001 - без интернет, лимит на API
                result.append(None)
        timer = QTimer(self, interval=100)

        def poll():
            if not result:
                return
            timer.stop()
            self.back_button.setEnabled(True)
            if result[0] is None:
                self.back_note.setText("Could not reach GitHub (no internet?). Try again.")
                self.back_note.show()
            else:
                self.update_now(result[0])
        timer.timeout.connect(poll)
        thread = threading.Thread(target=run, name="pracing-official", daemon=True)
        thread.start()
        timer.start()
        return thread

    def update_now(self, r) -> None:
        if r.installer_url and self._can_self_update():
            self.start_self_update(r)
        else:   # портабъл, от кода или релийз без инсталатор: страницата за сваляне
            QDesktopServices.openUrl(QUrl(self.update_url(r)))

    def start_self_update(self, r) -> dict:
        """19.12: сваля инсталатора с напредък (фонова нишка, таймерът обновява прозореца), после го пуска и Studio
        се затваря; инсталаторът пуска Studio отново."""
        dlg = QProgressDialog(f"Downloading PRacing MR Studio {r.version}", "Cancel", 0, 1000, self)
        dlg.setWindowTitle("Update")
        dlg.setMinimumWidth(460)
        dlg.setWindowModality(Qt.WindowModal)
        dlg.setMinimumDuration(0)
        dlg.setAutoClose(False)
        dlg.setAutoReset(False)
        state = {"done": 0, "total": r.installer_size, "path": None, "error": None, "cancel": False,
                 "finished": False}
        dlg.canceled.connect(lambda: state.update(cancel=True))

        def run():
            try:
                state["path"] = self._download(r, Path(tempfile.gettempdir()) / "PRacing-MR-update",
                                               on_progress=lambda d, t: state.update(done=d, total=t),
                                               cancelled=lambda: state["cancel"])
            except Exception as e:  # noqa: BLE001 - мрежа, диск, проверка: казва се на човека
                state["error"] = str(e) or type(e).__name__
            state["finished"] = True

        timer = QTimer(self, interval=100)

        def poll():
            total = max(1, state["total"])
            dlg.setValue(min(1000, state["done"] * 1000 // total))
            dlg.setLabelText(f"Downloading PRacing MR Studio {r.version}: "
                             f"{state['done'] / 1e6:.0f} of {total / 1e6:.0f} MB")
            if state["finished"]:
                timer.stop()
                self.finish_self_update(r, dlg, state)
        timer.timeout.connect(poll)
        thread = threading.Thread(target=run, name="pracing-update-download", daemon=True)
        self._self_update = (dlg, state, thread)
        thread.start()
        timer.start()
        dlg.show()
        return state

    def finish_self_update(self, r, dlg, state) -> bool:
        """Свалено: пуска инсталатора и затваря Studio (True). Грешка или отказ: казва и Studio си остава."""
        self._self_update = None
        cancelled = state["cancel"]   # преди close(): затварянето на QProgressDialog също пуска canceled
        if state["error"] or not state["path"]:
            dlg.close()
            if not cancelled:
                self.update_button.setToolTip(f"Last try failed: {state['error']}")
                msg = (f"The update could not be downloaded ({state['error']}). "
                             f"Try again, or download it from the release page.")
                self.update_result.setText(msg)
                self.statusBar().showMessage(msg, 15000)
            return False
        dlg.setLabelText("Starting the installer...")
        dlg.setCancelButton(None)
        QApplication.processEvents()
        _release_app_mutex()    # иначе инсталаторът (AppMutex) чака Studio
        if not self._run_installer(state["path"]):
            _hold_app_mutex()
            dlg.close()
            msg = "The installer did not start (Windows needs your permission to install). Try again."
            self.update_result.setText(msg)
            self.statusBar().showMessage(msg, 15000)
            return False
        dlg.close()
        self.close()            # настройките се записват (closeEvent); инсталаторът пуска новото Studio
        return True

    def on_optimize(self, elevate=None) -> bool:
        kw = {"elevate": elevate} if elevate else {}
        try:
            layer_install.optimize(**kw)
        except Exception as e:  # noqa: BLE001 - всяка грешка се показва, Studio не пада
            self.refresh_layer_status(f"Error: {e}")
            return False
        self.refresh_layer_status("Optimized. Takes effect the next time the game starts.")
        return True

    def on_layer(self, inject: bool, elevate=None) -> bool:
        """Инжектира или маха PRacingXR; elevate е за тестовете (иначе UAC)."""
        kw = {"elevate": elevate} if elevate else {}
        try:
            if inject:
                layer_install.inject(**kw)
            else:
                layer_install.remove(**kw)
        except Exception as e:  # noqa: BLE001 - всяка грешка се показва, Studio не пада
            self.refresh_layer_status(f"Error: {e}")
            return False
        self.refresh_layer_status("Takes effect the next time the game starts.")
        return True

    # ---------- страница "Cockpit" ----------

    def _build_cockpit_page(self) -> QWidget:
        self.wheel_view = WheelView()
        self.wheel_view.setMinimumWidth(180)
        self.wheel_view.setFixedHeight(270)     # 11.12: без празно място в плочката
        self.wheel_view.background = theme.RAISED   # като плочката
        panels = {"wheel": ObjectPanel(OBJECTS[0], [
                      ("Input", self._build_wheel_input()), ("Model", self._build_model_tab()),
                      ("Position", self._build_pose_tab()), ("Visibility", self._build_wheel_visibility())]),
                  "hands": ObjectPanel(OBJECTS[1], self._build_hands_tab())}
        self.shifter_panel = ShifterPanel(self, field)
        self.buttonbox_panel = ButtonBoxPanel(self, field)
        self.legs_panel = LegsPanel(self, field)
        rig = {"shifter": self.shifter_panel, "buttonbox": self.buttonbox_panel, "legs": self.legs_panel}
        for obj in OBJECTS[2:]:
            panels[obj.key] = ObjectPanel(obj, rig[obj.key].sections) if obj.key in rig else soon_panel(obj)
        # 26.12: първият модел след пускане чакаше библиотеките ~9 s. Чак при „Model“: заемат ~110 MB
        self._model_libs = None
        panels["wheel"].stack.currentChanged.connect(self._preload_model_libs)
        self.cockpit = CockpitPage(panels, {"wheel": self.wheel_view})
        tiles = self.cockpit.tiles
        # превключвателят на плочката = „Show ... in the game“ (двупосочно; toggled идва само при промяна)
        for check, tile in ((self.visible_check, tiles["wheel"]), (self.hands_check, tiles["hands"]),
                            (self.shifter_panel.visible_check, tiles["shifter"]),
                            (self.buttonbox_panel.visible_check, tiles["buttonbox"]),
                            (self.legs_panel.visible_check, tiles["legs"])):
            tile.switch.setChecked(check.isChecked())
            tile.switch.toggled.connect(check.setChecked)
            check.toggled.connect(tile.switch.setChecked)
        return self.cockpit

    def _preload_model_libs(self, *_args) -> None:
        if self._model_libs is None and self.cockpit.panels["wheel"].current_section() == "Model":
            self._model_libs = model_import.preload_libs()

    def refresh_tiles(self) -> None:
        """Кратко състояние под всяка плочка; оранжево, когато нещо липсва."""
        t = self.cockpit.tiles
        s = self.engine.state
        has_model = model_history.default_files().obj.exists()
        if not has_model:
            t["wheel"].set_status("No model: open Model", theme.WARN)
        elif not s.connected:
            t["wheel"].set_status("No input: open Input", theme.WARN)
        elif not self.visible_check.isChecked():
            t["wheel"].set_status("Hidden in the game")
        else:
            t["wheel"].set_status(f"Shown · {self.lock_spin.value()}° lock")
        if not self.hands_check.isChecked():
            t["hands"].set_status("Hidden in the game")
        else:
            t["hands"].set_status("Shown · " + ("real" if self.hands_mode_combo.currentData() == "passthrough"
                                                 else "silhouette"))

        t["shifter"].set_status(self.shifter_panel.status())
        t["buttonbox"].set_status(self.buttonbox_panel.status())
        t["legs"].set_status(self.legs_panel.status())

    def _build_wheel_visibility(self) -> QWidget:
        game = theme.Card("In the game")
        self.visible_check = QCheckBox("Show the wheel in the game")
        self.visible_check.toggled.connect(self.on_visible_changed)
        game.body.addWidget(self.visible_check)
        game.body.addWidget(theme.hint("Same as the switch on the wheel tile. Hidden, the game's own wheel is seen."))
        return section(game)

    def _build_view_page(self) -> QWidget:
        q = theme.Card("Antialiasing")
        self.layer_msaa_combo = QComboBox()
        for m in layer_quality.MSAA:
            self.layer_msaa_combo.addItem("off" if m == 1 else f"{m}x MSAA", m)
        self.layer_msaa_combo.currentIndexChanged.connect(self.on_layer_quality_changed)
        q.body.addWidget(field("Smooth edges of the wheel and hands", self.layer_msaa_combo))
        q.body.addWidget(theme.hint("Lower saves a little GPU (the cost is in layer.log: “our layer cost”). "
                                    "Applies after a game restart."))
        self.fov_tab.add_card(q)
        return page(self.fov_tab)

    def _build_perf_page(self) -> QWidget:
        """27.12 (потребителят): отделно от Image & performance."""
        self.perf_card = PerfCard()
        self.perf_card.set_key(key_text(bindings.load(settings.bindings_path()), "perf_toggle"))
        look = theme.Card("How it looks")
        look.body.addWidget(self.perf_card.preview, 1)
        return page(column(self.perf_card), column(look), stretch=(5, 4))

    # ---------- страница "About" ----------

    def _build_about_page(self) -> QWidget:
        """11.12 (потребителят): за приложението и за автора; проверка за нова версия на ръка."""
        hero = theme.Card()
        top = QHBoxLayout()
        top.setSpacing(18)
        logo = QLabel()
        pm = theme.emblem(84)
        if not pm.isNull():
            logo.setPixmap(pm)
        names = QVBoxLayout()
        names.setSpacing(4)
        title = QLabel(f'PRacing <span style="color: {theme.ACCENT}">MR</span> Studio')
        title.setObjectName("aboutTitle")
        names.addWidget(title)
        names.addWidget(theme.role(QLabel(f"Version {__version__}"), "muted"))
        names.addWidget(QLabel("Your real wheel and hands, inside the game. Built especially for sim racers."))
        top.addWidget(logo)
        top.addLayout(names, 1)
        hero.body.addLayout(top)
        row = QHBoxLayout()
        self.check_update_button = theme.button("Check for updates", "accent")
        self.check_update_button.clicked.connect(lambda: self.on_check_updates(ask=True))
        self.update_result = theme.hint("")
        self.update_result.linkActivated.connect(lambda _link: self.on_update_clicked())
        # 19.12: доклад за бъг от Studio (report_dialog.py): форма + логовете, към частно място на сайта
        self.report_button = theme.button("Report a problem")
        self.report_button.clicked.connect(self.on_report_problem)
        row.addWidget(self.check_update_button)
        row.addWidget(self.report_button)
        row.addWidget(self.update_result, 1)
        hero.body.addLayout(row)
        # 19.12 (потребителят): бета програма - новите неща по-рано, за да се изпробват
        self.beta_check = QCheckBox("Join the beta program")
        self.beta_check.setChecked(self.cfg.beta)
        self.beta_check.toggled.connect(self.on_beta_toggled)
        # 24.12: отворените PR-и като тестови версии, от списък (само в бета програмата)
        self.test_builds_button = theme.button("Test builds")
        self.test_builds_button.setToolTip("Try a feature that is not released yet")
        self.test_builds_button.clicked.connect(lambda: self.on_test_builds())
        # 26.12: без бета програмата го няма и на тестова версия; назад се връща с бутона вляво (test_build_card)
        self.test_builds_button.setVisible(self.cfg.beta)
        brow = QHBoxLayout()
        brow.addWidget(self.beta_check)
        brow.addWidget(self.test_builds_button)
        brow.addStretch(1)
        hero.body.addLayout(brow)
        hero.body.addWidget(theme.hint("Get new features before everyone else. They may still have problems: "
                                       "please report them."))
        # 20.12: SignPath иска мрежовите неща да могат да се изключат; Check for updates работи и без това
        self.update_check_box = QCheckBox("Check for updates when Studio starts")
        self.update_check_box.setChecked(self.cfg.update_check)
        self.update_check_box.toggled.connect(self.on_update_check_toggled)
        hero.body.addWidget(self.update_check_box)
        self.telemetry_check = QCheckBox("Share anonymous usage data")
        self.telemetry_check.setChecked(self.cfg.telemetry is True)
        self.telemetry_check.toggled.connect(self.on_telemetry_toggled)
        trow = QHBoxLayout()
        trow.addWidget(self.telemetry_check)
        what = theme.button("What is sent")
        what.clicked.connect(self.on_telemetry_preview)
        trow.addWidget(what)
        trow.addStretch(1)
        hero.body.addLayout(trow)
        hero.body.addWidget(theme.hint("Your PC, wheel base, games and PRacing MR settings, once a day, without your name. "
                                       "It shows what to test and improve."))

        app = theme.Card("What it does")
        app.body.addWidget(theme.hint(
            "PRacing MR brings your real cockpit into VR on Quest 3 with Virtual Desktop. A 3D model of your wheel, "
            "drawn in the chroma key colour, opens a window to the headset cameras exactly where the wheel is. So "
            "you see the real wheel turning in your real hands, not a virtual copy, while the game is all around you."))
        app.body.addWidget(theme.hint("Works with OpenXR games. Tested in iRacing and Assetto Corsa, lap after lap. "
                                      "Free and open source (GPLv3)."))

        me = theme.Card("Made by PRacing Lab")
        me.body.addWidget(theme.hint(
            "Made by Preslav, a sim racer who wanted his own wheel and hands in VR instead of a virtual copy. "
            "Built especially for sim racers."))
        site = QLabel(f'<a style="color: {theme.ACCENT}; font-weight: 600; text-decoration: none" '
                      f'href="{updates.SITE}">pracinglab.com &rarr;</a>')
        site.setStyleSheet("font-size: 15px;")
        site.setOpenExternalLinks(True)
        me.body.addWidget(site)
        # 20.12 (потребителят): подкрепа само тук и в README/GitHub; никъде не изскача
        me.body.addWidget(theme.hint("PRacing MR is free. If it makes your races better, you can buy me a coffee."))
        coffee = theme.button("Buy me a coffee on Ko-fi")
        coffee.setToolTip(KOFI)
        coffee.clicked.connect(lambda: QDesktopServices.openUrl(QUrl(KOFI)))
        self.coffee_button = coffee
        crow = QHBoxLayout()
        crow.addWidget(coffee)
        crow.addStretch(1)
        me.body.addLayout(crow)
        # 11.12 (потребителят): GitHub да не се набива на очи
        url = f"https://github.com/{updates.REPO}"
        gh = QLabel(f'<a style="color: {theme.MUTED}" href="{url}">Source code</a> &nbsp;·&nbsp; '
                    f'<a style="color: {theme.MUTED}" href="{url}/issues">Issues on GitHub</a>')
        gh.setStyleSheet("font-size: 12px;")
        gh.setOpenExternalLinks(True)
        me.body.addWidget(gh)
        return page(column(hero, app, me), column(), stretch=[3, 2])

    def on_check_updates(self, fetch=None, ask: bool = False) -> str:
        """Ръчна проверка (About); тестовете подават fetch и чакат отговора тук. ask (бутонът): нова версия -
        веднага прозорецът „какво е ново“ с въпроса дали да се обнови."""
        self.check_update_button.setEnabled(False)
        self.update_result.setText("Checking...")
        QApplication.processEvents()
        kw = {"fetch": fetch} if fetch else {}
        status, rel = updates.check_now(__version__, beta=self.cfg.beta, **kw)
        self.check_update_button.setEnabled(True)
        if status == "new":
            self._update = rel
            self.update_button.hide()   # бутонът горе: с текущия (бета или не)
            self.show_update()
            self.update_result.setText(f'Version {rel.version} is out. <a style="color: {theme.ACCENT}" '
                                       f'href="#new">See what\'s new</a>')
            if ask:
                self.on_update_clicked()
        elif status == "latest":
            self.update_result.setText("You have the latest version.")
        else:
            self.update_result.setText("Could not check (no internet?). Try again later.")
        return status

    # ---------- 19.12: доклад за бъг, анонимни данни ----------

    def ask_consent(self) -> ConsentDialog | None:
        """20.12: прозорец с въпроса за анонимните данни, докато човекът не отговори (лентата не се забелязваше)."""
        more = telemetry.ask_again(self.cfg)
        if self.cfg.telemetry is not None and not more:
            return None
        dlg = ConsentDialog(self, more)
        dlg.answered.connect(self.answer_new_data if more else self.set_telemetry)
        dlg.preview_requested.connect(lambda: self.on_telemetry_preview(dlg))
        dlg.open()
        dlg.raise_()
        dlg.activateWindow()
        self.consent_dialog = dlg
        return dlg

    def set_telemetry(self, on: bool) -> None:
        self.cfg.telemetry = bool(on)
        if on:
            self.cfg.telemetry_level = self.cfg.telemetry_asked = telemetry.CONSENT
        if on and not self.cfg.install_id:
            self.cfg.install_id = telemetry.new_install_id()
        self.telemetry_check.blockSignals(True)
        self.telemetry_check.setChecked(bool(on))
        self.telemetry_check.blockSignals(False)
        self.save_settings()
        if on and settings.FROZEN:
            self.telemetry_thread = telemetry.send_if_due(self.cfg, __version__, save=lambda: None,
                                                           devices=self.devices)

    def answer_new_data(self, on: bool) -> None:
        """24.12: отговорът за новите данни (базата, видео паметта); „не“ не спира старите."""
        self.cfg.telemetry_asked = telemetry.CONSENT
        if on:
            self.cfg.telemetry_level = telemetry.CONSENT
        self.save_settings()

    def on_update_check_toggled(self, on: bool) -> None:
        self.cfg.update_check = bool(on)
        self.save_settings()

    def on_telemetry_toggled(self, on: bool) -> None:
        self.set_telemetry(on)

    def telemetry_preview_body(self) -> dict:
        cfg = self.cfg
        if not cfg.install_id:   # прегледът е и преди „да“: с примерен номер
            import copy
            cfg = copy.copy(cfg)
            cfg.install_id = "(a random number, made when you say yes)"
        # който още не споделя или го питаме за новите данни, вижда всичко, което би се пращало след „да“
        full = cfg.telemetry is not True or telemetry.ask_again(cfg)
        return telemetry.payload(cfg, __version__, devices=self.devices, level=telemetry.CONSENT if full else None)

    def on_telemetry_preview(self, parent: QWidget | None = None) -> PreviewDialog:
        # parent: от прозореца с въпроса - над него (иначе модалният въпрос го държи отзад)
        dlg = PreviewDialog(parent or self, "Anonymous usage data: what is sent", self.telemetry_preview_body())
        dlg.show()
        return dlg

    def on_report_problem(self) -> ReportDialog:
        # 20.12: докладът носи анонимния номер на компютъра (ако още го няма - нов; праща се само с доклад)
        if not self.cfg.install_id:
            self.cfg.install_id = telemetry.new_install_id()
            self.save_settings()
        dlg = ReportDialog(self, __version__, install_id=self.cfg.install_id)
        dlg.show()
        return dlg

    def on_beta_toggled(self, on: bool, fetch=None) -> None:
        """Записва се веднага; проверката тръгва пак (с бетата или без нея)."""
        self.cfg.beta = bool(on)
        self.save_settings()
        self.test_builds_button.setVisible(self.cfg.beta)
        self._update = None
        self.update_button.hide()
        self.on_check_updates(fetch)

    def _build_wheel_input(self) -> QWidget:
        src = theme.Card("Input device")
        self.source_combo = QComboBox()
        self.source_combo.currentIndexChanged.connect(self.on_source_changed)
        refresh = theme.button("Refresh")
        refresh.clicked.connect(self.refresh_devices)
        row = QHBoxLayout()
        row.addWidget(self.source_combo, 1)
        row.addWidget(refresh)
        src.body.addWidget(field("Device", row))
        self.axis_combo = QComboBox()
        self.axis_combo.addItems(joystick.AXES)
        self.axis_combo.currentTextChanged.connect(self.on_axis_changed)
        src.body.addWidget(field("Steering axis", self.axis_combo))
        self.axis_bars = {}
        bars = QGridLayout()
        bars.setHorizontalSpacing(10)
        bars.setVerticalSpacing(6)
        for i, a in enumerate(joystick.AXES):
            bar = QProgressBar(maximum=1000, textVisible=False)
            bar.setFixedHeight(8)
            bars.addWidget(theme.role(QLabel(a), "muted"), i, 0)
            bars.addWidget(bar, i, 1)
            self.axis_bars[a] = bar
        src.body.addWidget(field("Axes (turn the wheel to find yours)", bars))

        cal = theme.Card("Calibration")
        self.lock_spin = QSpinBox(minimum=90, maximum=2880, singleStep=90, suffix="°")
        self.lock_spin.valueChanged.connect(self.on_calibration_changed)
        cal.body.addWidget(field("Lock-to-lock", self.lock_spin))
        cal.body.addWidget(theme.hint("As set on the wheel base (Fanatec: SEN in the menu or Fanatec App). Zero is "
                                      "the middle of the axis. Turn the wheel: the one on the map turns with it."))
        self.angle_label = theme.hint("")
        cal.body.addWidget(self.angle_label)
        return section(src, cal)

    # ---------- обект "Hands" ----------

    def _build_hands_tab(self) -> list[tuple[str, QWidget]]:
        vis = theme.Card("In the game")
        self.hands_check = QCheckBox("Show the hands in the game")
        self.hands_check.toggled.connect(self.on_hands_visible_changed)
        vis.body.addWidget(self.hands_check)
        vis.body.addWidget(theme.hint("From the headset's hand tracking. Same as the switch on the hands tile."))
        # 12.12: ръцете като устройство за играта (layer.ini hide_hands, layer game_hands.h)
        self.hide_hands_check = QCheckBox("Hide the hands from the game")
        self.hide_hands_check.toggled.connect(self.on_hide_hands_changed)
        vis.body.addWidget(self.hide_hands_check)
        vis.body.addWidget(theme.hint("The game does not get your hands or the gestures Virtual Desktop turns into "
                                      "controller buttons. Real controllers still work."))
        box = theme.Card("Tracking")
        self.hands_mode_combo = QComboBox()
        self.hands_mode_combo.addItem("Real hands (from the camera)", "passthrough")
        self.hands_mode_combo.addItem("Silhouette (like on Quest)", "silhouette")
        self.hands_mode_combo.currentIndexChanged.connect(self.on_hands_style_changed)
        box.body.addWidget(field("Style", self.hands_mode_combo))
        self.hands_margin_spin = QDoubleSpinBox(minimum=hands.MIN_MARGIN_MM, maximum=hands.MAX_MARGIN_MM,
                                                singleStep=0.5, decimals=1, suffix=" mm")
        self.hands_margin_spin.valueChanged.connect(self.on_hands_margin_changed)
        self.hands_hold_spin = QSpinBox(minimum=0, maximum=hands.MAX_HOLD_MS, singleStep=50, suffix=" ms")
        self.hands_hold_spin.valueChanged.connect(self.on_hands_style_changed)
        # 16.12: дължина на пръстите (изрезката стърчеше пред истинските пръсти); и в overlay-а
        self.hands_finger_spin = QDoubleSpinBox(minimum=hands.MIN_FINGER_MM, maximum=hands.MAX_FINGER_MM,
                                                singleStep=1.0, decimals=1, suffix=" mm")
        self.hands_finger_spin.valueChanged.connect(self.on_hands_style_changed)
        grid = QGridLayout()
        grid.setHorizontalSpacing(14)
        grid.addWidget(field("Margin around the hands", self.hands_margin_spin), 0, 0)
        grid.addWidget(field("Hold when a hand is lost", self.hands_hold_spin), 0, 1)
        grid.addWidget(field("Finger length", self.hands_finger_spin), 1, 0)
        box.body.addLayout(grid)
        box.body.addWidget(theme.hint("A bigger margin covers the lag in fast moves but joins the fingers. With gloves "
                                      "the headset loses the hand for a moment: the hand stays in place this long "
                                      "instead of blinking. With gloves also use a bigger margin (6–10 mm). "
                                      "Finger length below 0 shortens the fingertips if they reach past your fingers."))

        # 24.12: ръкавици (идея на потребителя): изгубена ръка на волана остава на него и завива с него
        gloves = theme.Card("Gloves")
        self.gloves_check = QCheckBox("Keep lost hands on the wheel (experimental)")
        self.gloves_check.toggled.connect(self.on_hands_style_changed)
        gloves.body.addWidget(self.gloves_check)
        gloves.body.addWidget(theme.hint("For driving with gloves: when the headset loses a hand that was holding the "
                                         "wheel, it stays visible there and turns with the wheel until the headset "
                                         "sees it again. Only for real hands, not for the silhouette. The wheel model "
                                         "must sit on the real wheel."))

        # 30.12: целите ръце до раменете (идея на потребителя): изрезката свършваше на китките
        arms = theme.Card("Arms")
        self.arms_check = QCheckBox("Show my arms (experimental)")
        self.arms_check.toggled.connect(self.on_arms_changed)
        arms.body.addWidget(self.arms_check)
        self.arm_margin_spin = QDoubleSpinBox(minimum=hands.MIN_ARM_MARGIN_MM, maximum=hands.MAX_ARM_MARGIN_MM,
                                              singleStep=1.0, decimals=1, suffix=" mm")
        self.arm_margin_spin.valueChanged.connect(self.on_hands_style_changed)
        arms.body.addWidget(field("Margin around the arms", self.arm_margin_spin))
        arms.body.addWidget(theme.hint("Your arms up to the shoulders, not only the hands. Works from the next start of "
                                       "the game. For thick sleeves use a bigger margin."))

        look = theme.Card("Silhouette look")
        self.hands_color = hands.HandStyle().color
        self.hands_color_button = theme.button("")
        self.hands_color_button.clicked.connect(self.on_pick_hands_color)
        self.hands_opacity_spin = QSpinBox(minimum=int(hands.MIN_OPACITY * 100), maximum=int(hands.MAX_OPACITY * 100),
                                           singleStep=5, suffix=" %")
        self.hands_opacity_spin.valueChanged.connect(self.on_hands_style_changed)
        grid = QGridLayout()
        grid.setHorizontalSpacing(14)
        grid.addWidget(field("Colour", self.hands_color_button), 0, 0)
        grid.addWidget(field("Fill inside", self.hands_opacity_spin), 0, 1)
        look.body.addLayout(grid)
        look.body.addWidget(theme.hint("Only for the silhouette: the real hands come from the camera."))
        return [("Look", section(box, gloves, arms, look)), ("Visibility", section(vis))]

    def on_hide_hands_changed(self, on: bool) -> None:
        if not self._loading:
            q = layer_quality.load(settings.layer_quality_path()) or layer_quality.LayerQuality()
            q.hide_hands = on
            layer_quality.save(q, settings.layer_quality_path())
            self.note_restart("hands for the game")

    def refresh_devices(self) -> None:
        self.devices = joystick.list_devices(self.engine.api)
        self._loading = True
        self.source_combo.clear()
        for d in self.devices:
            self.source_combo.addItem(f"{d.name}  [#{d.id + 1}]", (d.id, d.name))
        st = self.cfg.steering
        idx = -1
        dev = joystick.find_wheel(self.devices, st.device_name, st.device_id) if st.device_name else \
            joystick.first_wheel(self.devices)
        if dev:
            idx = self.devices.index(dev)
            if not st.device_name:      # 16.12: без избрано се взема първото с оси (обикновено е базата)
                st.device_id, st.device_name = dev.id, dev.name
        elif st.device_name:
            self.source_combo.addItem(f"{st.device_name} (not connected)", (st.device_id, st.device_name))
            idx = self.source_combo.count() - 1
        else:
            self.source_combo.addItem("No wheel found (connect it: it appears here by itself)", None)
            idx = self.source_combo.count() - 1
        self.source_combo.setCurrentIndex(idx)
        self._loading = False
        self.shifter_panel.fill_devices(self.devices)
        self.buttonbox_panel.fill_devices(self.devices)
        self.engine.reconfigure()

    def poll_devices(self) -> None:
        """27.12 (потребителят): „закачих фанатека след пуснато студио и искаше да дам рефреш“. Докато волана го няма,
        двигателят го търси сам (RETRY_S); тук само се показва намереното. Отворен списък не се пипа."""
        found = [(d.id, d.name) for d in self.engine._devices]
        if found == [(d.id, d.name) for d in self.devices] or self.source_combo.view().isVisible():
            return
        was = (self.cfg.steering.device_id, self.cfg.steering.device_name)
        self.refresh_devices()
        if was != (self.cfg.steering.device_id, self.cfg.steering.device_name):
            self.changed()

    def on_source_changed(self, _i) -> None:
        if self._loading or self.source_combo.currentData() is None:
            return
        st = self.cfg.steering
        st.device_id, st.device_name = self.source_combo.currentData()
        self.engine.reconfigure()
        self.changed()

    def on_axis_changed(self, axis: str) -> None:
        if self._loading:
            return
        self.cfg.steering.axis = axis
        self.engine.reconfigure()
        self.changed()

    def on_calibration_changed(self, *_):
        if self._loading:
            return
        self.cfg.steering.lock_deg = float(self.lock_spin.value())
        self.engine.reconfigure()
        self.changed()

    def on_visible_changed(self, on: bool) -> None:
        if not self._loading:
            self.cfg.wheel_visible = on
            self.changed()

    def on_hands_visible_changed(self, on: bool) -> None:
        if not self._loading:
            self.cfg.hands_visible = on
            self.changed()

    def on_hands_margin_changed(self, v: float) -> None:
        self.on_hands_style_changed()

    def on_layer_quality_changed(self, *_args) -> None:
        if not self._loading:
            # edge (черната ивица) няма поле в Studio: ръчно сложената стойност във файла се пази
            q = layer_quality.load(settings.layer_quality_path()) or layer_quality.LayerQuality()
            q.msaa = self.layer_msaa_combo.currentData()
            layer_quality.save(q, settings.layer_quality_path())
            self.note_restart("edge smoothing")

    def note_restart(self, what: str) -> None:
        """Настройка, която слоят чете само при старта на играта: ако играта е пусната, жълта лента отгоре."""
        if not settings.game_running():
            return
        if what not in self._restart_items:
            self._restart_items.append(what)
        self.restart_banner.setText("Restart the game to apply: " + ", ".join(self._restart_items) + ".")
        self.restart_banner.show()

    def hands_style_from_widgets(self) -> hands.HandStyle:
        return hands.HandStyle(margin_mm=float(self.hands_margin_spin.value()),
                               mode=self.hands_mode_combo.currentData(), color=tuple(self.hands_color),
                               opacity=self.hands_opacity_spin.value() / 100.0,
                               hold_ms=self.hands_hold_spin.value(),
                               finger_mm=float(self.hands_finger_spin.value()),
                               gloves=self.gloves_check.isChecked(), arms=self.arms_check.isChecked(),
                               arm_margin_mm=float(self.arm_margin_spin.value()))

    def _hands_file_mtime(self):
        try:
            return settings.hands_path().stat().st_mtime_ns
        except OSError:
            return None

    def _load_hands_widgets(self) -> None:
        """hands.ini -> полетата (10.12: и когато слоят го смени с клавишите в играта; иначе следващата промяна
        в Studio връщаше старите стойности)."""
        was = self._loading
        self._loading = True
        hs = hands.load(settings.hands_path()) or hands.HandStyle()
        self.hands_margin_spin.setValue(hs.margin_mm)
        self.hands_mode_combo.setCurrentIndex(max(0, self.hands_mode_combo.findData(hs.mode)))
        self.hands_opacity_spin.setValue(round(hs.opacity * 100))
        self.hands_hold_spin.setValue(hs.hold_ms)
        self.hands_finger_spin.setValue(hs.finger_mm)
        self.gloves_check.setChecked(hs.gloves)
        self.arms_check.setChecked(hs.arms)
        self.arm_margin_spin.setValue(hs.arm_margin_mm)
        self.arm_margin_spin.setEnabled(hs.arms)
        self.set_hands_color(hs.color)
        virtual = hs.mode != "passthrough"
        self.hands_color_button.setEnabled(virtual)
        self.hands_opacity_spin.setEnabled(virtual)
        self.gloves_check.setEnabled(not virtual)
        self._hands_mtime = self._hands_file_mtime()
        self._loading = was

    def on_arms_changed(self, on: bool) -> None:
        self.on_hands_style_changed()
        if on and not self._loading:   # слоят иска проследяване на тялото само при старта на играта
            self.note_restart("my arms")

    def on_hands_style_changed(self, *_args) -> None:
        """Всички настройки на ръцете отиват заедно в hands.ini (слоят го следи)."""
        virtual = self.hands_mode_combo.currentData() != "passthrough"
        self.hands_color_button.setEnabled(virtual)
        self.hands_opacity_spin.setEnabled(virtual)
        self.gloves_check.setEnabled(not virtual)
        self.arm_margin_spin.setEnabled(self.arms_check.isChecked())
        if not self._loading:
            hands.save(self.hands_style_from_widgets(), settings.hands_path())
            self._hands_mtime = self._hands_file_mtime()

    def set_hands_color(self, rgb: tuple[int, int, int]) -> None:
        self.hands_color = tuple(int(c) for c in rgb)
        r, g, b = self.hands_color
        self.hands_color_button.setText(f"{r}, {g}, {b}")
        text = "black" if (r * 299 + g * 587 + b * 114) / 1000 > 128 else "white"
        self.hands_color_button.setStyleSheet(f"background-color: rgb({r},{g},{b}); color: {text}; border: 0;")
        self.on_hands_style_changed()

    def on_pick_hands_color(self) -> None:
        c = QColorDialog.getColor(QColor(*self.hands_color), self, "Silhouette colour")
        if c.isValid():
            self.set_hands_color((c.red(), c.green(), c.blue()))

    # ---------- обект "Wheel": Model ----------

    def _build_model_tab(self) -> QWidget:
        """10.12 (потребителят): Studio не прави модели, само внася готов (скан, CAD) с мащаб, изглаждане и ореол.
        11.12 (потребителят): „Browse“ и „Import“ отдолу объркваха. Сега: избираш файла -> прегледът се строи сам
        (и при всяка промяна); звездичка = различно от модела в играта; Save го праща в играта, Revert връща."""
        form = theme.Card("Your wheel as a 3D file")
        self.model_form = form
        self.model_path_edit = QLineEdit(form)      # пътят на файла; 27.12: не се вижда, показва се името на модела
        self.model_path_edit.hide()
        # 27.12 (потребителят): един прозорец за всичко: отваряне на файл, моите, чуждите, споделяне; тук - името
        self.model_name = QLabel()
        self.model_name.setTextFormat(Qt.PlainText)
        self.model_name.setStyleSheet("font-size: 16px; font-weight: 600;")
        self.library_button = theme.button("Wheel models...")
        self.library_button.setToolTip("Open your own 3D file, choose from the models on this PC or the ones shared by "
                                       "other people, or share yours.")
        self.library_button.clicked.connect(lambda: self.on_library())
        row = QHBoxLayout()
        row.addWidget(self.model_name, 1)
        row.addWidget(self.library_button)
        form.body.addWidget(field("Model", row))

        def spin(lo, hi, step, suffix=" mm", dec=1):
            s = QDoubleSpinBox(minimum=lo, maximum=hi, singleStep=step, decimals=dec, suffix=suffix)
            s.valueChanged.connect(self.on_model_option)
            return s

        self.size_spin = spin(100, 600, 1)
        # 11.12: в проценти; 100 % = SMOOTH_MAX_MM (над него крайният модел не се променя: опростяването на 3 мм)
        self.smooth_spin = QSpinBox(minimum=0, maximum=100, singleStep=10, suffix=" %")
        self.smooth_spin.valueChanged.connect(self.on_model_option)
        self.margin_spin = spin(-10, 20, 0.5)
        self.inner_spin = spin(-10, 20, 0.5)
        self.depth_spin = spin(0, model_import.MAX_DEPTH_MM, 5)
        self.depth_spin.setSpecialValueText("whole")
        self.rotate_spin = spin(-180, 180, 1, suffix="°")
        self.axis_x_spin = spin(-100, 100, 1)
        self.axis_y_spin = spin(-100, 100, 1)
        grid = QGridLayout()
        grid.setHorizontalSpacing(14)
        grid.setVerticalSpacing(12)
        cells = (
            ("Diameter (outside)", self.size_spin, "The outer diameter of the wheel (widest point, seen from the "
                                                   "front)."),
            ("Depth", self.depth_spin, "How deep the model is, from the face back: cuts off what is behind the wheel "
                                       "(the base, the quick release). Whole = the whole file."),
            ("Smoothing", self.smooth_spin, "Removes steps and scan noise. Too much makes thin parts thinner. In the "
                                            "game only the outline counts: the wheel is one flat colour."),
            ("Halo outside", self.margin_spin, "The outer edge of the rim grows this much: a thin strip of the real "
                                               "room around the wheel hides the small mismatch with the camera (no "
                                               "pink or game at the edge). Minus = smaller."),
            ("Halo in the openings", self.inner_spin, "The same between the spokes and on the inner edge of the rim: "
                                                      "+ makes the openings smaller, minus bigger. 0 = as in the "
                                                      "file."),
            ("Axis offset right", self.axis_x_spin, "Where the wheel turns: right of the centre."),
            ("Axis offset up", self.axis_y_spin, "Where the wheel turns: above the centre."),
            ("Rotate", self.rotate_spin, "Around the axis, + = clockwise. The top of the wheel must be up."),
        )
        for i, (cap, w, tip) in enumerate(cells):
            grid.addWidget(field(cap, w, tip), i // 2, i % 2)
        form.body.addLayout(grid)
        self.auto_orient_check = QCheckBox("Detect the front automatically")
        self.auto_orient_check.setToolTip(
            "Finds which way the wheel faces: the thinnest direction is front to back, the hub goes to the back. "
            "Off: the axes of the file are used (x right, y up, z to you).")
        self.auto_orient_check.toggled.connect(self.on_model_option)
        form.body.addWidget(self.auto_orient_check)
        self.flip_check = QCheckBox("Flip front / back")
        self.flip_check.toggled.connect(self.on_model_option)
        form.body.addWidget(self.flip_check)
        buttons = QHBoxLayout()
        buttons.setSpacing(10)
        self.save_model_button = theme.button("Save to game", "accent")
        self.save_model_button.setToolTip("The model in the preview goes to the game (within half a second).")
        self.save_model_button.clicked.connect(self.on_save_model)
        self.revert_model_button = theme.button("Revert")
        self.revert_model_button.setToolTip("Back to the settings of the model in the game.")
        self.revert_model_button.clicked.connect(self.on_revert_model)
        self.previous_model_button = theme.button("Previous model", "ghost")
        self.previous_model_button.setToolTip("Shows the model that was in the game before the last save. It goes into "
                                              "the game with Save to game.")
        self.previous_model_button.clicked.connect(self.on_previous_model)
        # 11.12 (потребителят): моделът с тези настройки и като файл (OBJ, STL, PLY, GLB)
        buttons.addWidget(self.save_model_button)
        buttons.addWidget(self.revert_model_button)
        buttons.addStretch(1)
        buttons.addWidget(self.previous_model_button)
        form.body.addLayout(buttons)

        preview = theme.Card()
        preview.setMinimumHeight(600)     # 11.12 (потребителят): по-голямо, има място
        self.model_view = MeshViewPanel()
        preview.body.addWidget(self.model_view, 1)
        # 31.12 (потребителят): „да избирам колко камери, колко картинка“; същото е и в overlay-а (таб Wheel)
        self.picture_slider = QSlider(Qt.Horizontal, minimum=0, maximum=100, singleStep=5, pageStep=10)
        self.picture_slider.setToolTip("What you see in the game: the real wheel through the cameras (pink here) or a "
                                       "drawn copy of it. The drawn part grows from the rim inwards. Colours come from "
                                       "a model file that has them (GLB, OBJ, PLY).")
        self.picture_label = QLabel()
        self.picture_slider.valueChanged.connect(self.on_picture)
        row = QHBoxLayout()
        row.addWidget(QLabel("Cameras"))
        row.addWidget(self.picture_slider, 1)
        row.addWidget(QLabel("Drawn"))
        row.addWidget(self.picture_label)
        preview.body.addWidget(field("Drawn wheel (experimental)", row))
        self._picture_stamp = None
        self.load_picture_amount()
        self.mesh_info = theme.hint("")
        preview.body.addWidget(self.mesh_info)
        self.model_state = QLabel()
        self.model_state.setWordWrap(True)
        preview.body.addWidget(self.model_state)
        # 27.12: познат файл, въведен някога с чужд диаметър (Neo GT: 330 вместо 301): един ред с бутон, само тогава
        self.file_size_button = theme.button("", "accent")
        self.file_size_button.clicked.connect(self.on_file_size)
        self.keep_size_button = theme.button("")        # 27.12 (потребителят): „ако човек не иска да го скейлва“
        self.keep_size_button.clicked.connect(self.on_keep_size)
        self.file_size_text = QLabel()
        self.file_size_text.setWordWrap(True)
        self.file_size_row = QWidget()
        row = QHBoxLayout(self.file_size_row)
        row.setContentsMargins(0, 0, 0, 0)
        row.addWidget(self.file_size_text, 1)
        row.addWidget(self.file_size_button)
        row.addWidget(self.keep_size_button)
        self.file_size_row.hide()
        preview.body.addWidget(self.file_size_row)
        self._size_check = None         # (future, пътят)
        self._real_size = ("", 0.0)     # файл, чийто диаметър е върнат към истинския: и Model size отпада
        self.size_poll = QTimer(self, interval=100)
        self.size_poll.timeout.connect(self.poll_file_size)
        self.importer = model_import.Importer()
        # прегледът се строи във фонова нишка (голям скан: секунди), след кратка пауза в пипането
        from concurrent.futures import ThreadPoolExecutor
        self._pool = ThreadPoolExecutor(max_workers=1)
        self._build = None              # (future, настройките)
        self._models_open = None        # (прозорецът Wheel models, библиотеката му), докато е отворен
        self._preview_of = ("", "")     # 27.12: от кой файл е прегледът (ключ) и SHA-256 на самия преглед
        if self.cfg.model.path and model_history.default_files().has_new():
            self._preview_of = (self.cfg._model_key(self.cfg.model.path),
                                model_library.sha_of(model_history.default_files().new_obj))
        self._new_file = ""             # 23.12: файл за пръв път: диаметърът се взима от него
        self._build_again = False
        self.preview_timer = QTimer(self, singleShot=True, interval=700)
        self.preview_timer.timeout.connect(self.start_preview)
        self.build_poll = QTimer(self, interval=100)
        self.build_poll.timeout.connect(self.poll_preview)
        return section(preview, form)

    def adopt_game_model(self) -> bool:
        """11.12 (потребителят): „имам зареден файл, искам него да оптимизирам“. Без изходен файл моделът в играта
        става изходният (копие, за да не се пипа от Save) с настройки, с които излиза същият."""
        files = model_history.default_files()
        try:
            mesh = wheel_mesh.read_obj(files.obj)
            src = settings.wheel_source_path()
            src.write_bytes(files.obj.read_bytes())
        except (OSError, ValueError):
            return False
        m = settings.ModelSettings(path=str(src), **model_import.settings_for_existing(mesh.vertices))
        self.cfg.model = m
        self.cfg.model_live = settings.ModelSettings(**vars(m))
        self._model_into_widgets(m)
        self.save_settings()
        return True

    def on_library(self, library=None, sync: bool = True) -> LibraryDialog:
        lib = self.my_models(library)
        dlg = LibraryDialog(self, lib, lib.find(model_history.default_files().obj) or IN_GAME, sync, self.shown_model(lib))
        dlg.setAttribute(Qt.WA_DeleteOnClose)
        dlg.load_requested.connect(lambda mid: self.load_library_model(lib, mid))
        dlg.share_requested.connect(lambda mid: self.on_share_model(mid, lib))
        dlg.removed.connect(self.forget_previous)
        dlg.file_requested.connect(self.choose_model)
        dlg.finished.connect(lambda _r: self.refresh_model_buttons())       # може да е преименуван
        self._models_open = (dlg, lib)
        dlg.finished.connect(lambda _r: setattr(self, "_models_open", None))
        dlg.open()
        return dlg

    def shown_model(self, lib) -> str:
        """Кой от списъка е зареден точно както е там; "" = никой или с променени настройки."""
        files = model_history.default_files()
        if PREVIEW in lib.own:
            return PREVIEW
        if not self.model_dirty():
            return lib.find(files.obj) or IN_GAME
        if self._build is not None or self.preview_timer.isActive() or not files.has_new() \
                or self.model_settings_from_widgets() != self.cfg.model:
            return ""
        same = files.has_prev() and files.new_obj.read_bytes() == files.prev_obj.read_bytes()
        return lib.find(files.new_obj) or (BEFORE if same else "")

    def forget_previous(self, sha: str) -> None:
        """Изтритият от списъка е и предишният в играта: иначе щеше да се появи пак."""
        files = model_history.default_files()
        if sha == self._preview_of[1] and not files.has_new():      # изтрит е прегледът: обратно към този в играта
            self._preview_of = ("", "")
            if self.cfg.model_live is None:
                self._model_into_widgets(settings.ModelSettings())
                self.cfg.model = self.model_settings_from_widgets()
            self.on_revert_model()
            self.save_settings()
            return
        if files.has_prev() and model_library.sha_of(files.prev_obj) != sha:
            return
        files.prev_obj.unlink(missing_ok=True)
        files.prev_pose.unlink(missing_ok=True)
        self.cfg.model_prev = None
        self.save_settings()
        self.refresh_model_buttons()

    def my_models(self, library=None) -> model_library.Library:
        """27.12: библиотеката + моделът в играта и предишният, ако ги няма в нея."""
        lib = library or model_library.Library()
        lib.own.clear()
        files = model_history.default_files()
        live, prev = self.cfg.model_live, self.cfg.model_prev
        for mid, path, m in ((IN_GAME, files.obj, live), (BEFORE, files.prev_obj, prev)):
            if mid == BEFORE and live and prev and live.path and prev.path and \
                    self.cfg._model_key(live.path) == self.cfg._model_key(prev.path):
                continue        # същият волан с предишните си настройки: не е друг модел (Previous model го връща)
            lib.add_own(mid, path, self.file_name(m), render_photo)
        # 27.12 (потребителят): „зареждам новия модел, но не се появява“: отвореният файл е в списъка и преди Save.
        # Не и когато е волан от списъка с други настройки
        key, path = self.cfg._model_key, self.cfg.model.path
        if path and files.has_new() and self._preview_of[0] == key(path) and lib.root not in Path(path).parents and \
                key(path) not in [key(m.path) for m in (live, prev) if m and m.path]:
            lib.add_own(PREVIEW, files.new_obj, self.file_name(self.cfg.model), render_photo)
        return lib

    def _preview_built(self, path: str) -> None:
        """Прегледът е нов файл: името, дадено на предишния от същия волан, остава; отвореният списък го показва."""
        was, new = self._preview_of, model_library.sha_of(model_history.default_files().new_obj)
        self._preview_of = (self.cfg._model_key(path), new)
        if was[0] == self._preview_of[0] and was[1] != new:
            model_library.Library().carry_label(was[1], new)
        if self._models_open:
            dlg, lib = self._models_open
            self.my_models(lib)
            dlg.shown = self.shown_model(lib)
            dlg.reload()

    @staticmethod
    def file_name(m) -> str:
        """Името на файла, от който е моделът; тези в нашата папка (wheel_source.obj) не казват нищо."""
        src = Path(m.path) if m and m.path else None
        return src.stem if src and settings.data_dir() not in src.parents else ""

    def model_title(self, path: str) -> str:
        """27.12 (потребителят): името на модела, същото като в Wheel models, вместо пътя до файла."""
        if not path:
            return ""
        lib, p, files = model_library.Library(), Path(path), model_history.default_files()
        if lib.root in p.parents:
            e = lib.installed().get(p.parent.name)
            return e.title if e else "My wheel"
        key = self.cfg._model_key
        of_preview = self.cfg.model if files.has_new() and self._preview_of[0] == key(path) else None
        for obj, m in ((files.new_obj, of_preview), (files.obj, self.cfg.model_live), (files.prev_obj, self.cfg.model_prev)):
            if m and m.path and key(m.path) == key(path):
                d = lib.labels().get(model_library.sha_of(obj), {})
                if d.get("brand") or d.get("model"):
                    return f"{d['brand']} {d['model']}".strip()
        return f"My wheel {self.file_name(settings.ModelSettings(path=path))}".strip()

    def load_library_model(self, lib, mid: str) -> bool:
        """Моделът от библиотеката като преглед (Save го праща в играта). Готов е за слоя: без нов внос. Моделът в
        играта, ако го няма в списъка, първо се пази там като „My wheel“: предишният е само един."""
        if mid == PREVIEW:      # той вече се вижда
            return True
        self.preview_timer.stop()
        self._build_again = False
        if self._build is not None:
            self.poll_preview(wait=True)
        files = model_history.default_files()
        if files.obj.exists() and mid == (lib.find(files.obj) or IN_GAME):
            # 27.12 (потребителят): „не мога да лоудна кръглия“: той е в играта, а се гледа друг. Същото като Revert
            self.on_revert_model()
            self._model_state("This is the model in the game.", theme.MUTED)
            return True
        kept = None
        try:
            if mid in lib.own:      # предишният: копие в библиотеката, защото Save сменя самия файл
                e, path, photo = lib.own.pop(mid)
                m = self.cfg.model_prev
                mid = lib.keep(path, photo.read_bytes() if photo else b"", asdict(m) if m else None, e.model).id
            src = lib.obj(mid)
            opts = model_import.settings_for_existing(wheel_mesh.read_obj(src).vertices)
            if files.obj.exists() and not lib.find(files.obj):
                kept = lib.keep(files.obj, render_photo(files.obj), asdict(self.cfg.model_live) if self.cfg.model_live else None)
                if kept:        # 23.12: със своя Model size, когато се върне
                    own = lib.obj(kept.id)
                    self.cfg.remember_model(settings.ModelSettings(path=str(own), **model_import.settings_for_existing(
                        wheel_mesh.read_obj(own).vertices)), self._live_scale())
            files.new_obj.write_bytes(src.read_bytes())
            files.new_pose.unlink(missing_ok=True)
        except (OSError, ValueError, IndexError, model_library.LibraryError) as e:
            self._model_state(f"The model cannot be loaded: {e}", theme.WARN)
            return False
        self.cfg.remember_model(self.cfg.model)
        self._size_check = None
        self.file_size_row.hide()
        self._new_file = ""
        self._model_into_widgets(settings.ModelSettings(path=str(src), **opts))
        self.cfg.model = self.model_settings_from_widgets()    # закръглени като полетата: Save не го строи наново
        known = self.cfg.recall_model(str(src))
        self.model_view.set_ghost(None)
        self.load_mesh_preview()
        if known and known[0] != self.cfg.model:       # 23.12: с настройките, въведени за него
            self._model_into_widgets(known[0])
            self.start_preview()
        self.save_settings()
        d = lib.source(mid) if mid.startswith("my-") else None
        self.check_file_size(settings.StudioSettings.from_dict({"model_live": d}).model_live if d else None)
        if kept:
            self._model_state("Preview: NOT in the game yet. Save to game, or Revert. Your own model is kept in Wheel "
                              f"models as {kept.title}.", theme.WARN)
        return True

    def on_share_model(self, mid: str = "", library=None) -> ShareDialog | None:
        """mid: кой от моите модели (Share... в списъка); по подразбиране този в играта."""
        files = model_history.default_files()
        if not files.obj.exists():
            self._model_state("No model to share yet: save one to the game first.", theme.WARN)
            return None
        lib = self.my_models(library)
        live = lib.find(files.obj) or IN_GAME
        mine = {k: e for k, e in lib.installed().items() if e.mine}
        if not mid and files.has_new():
            self._model_state("Save the preview to the game first: the model in the game is the one shared.",
                              theme.WARN)
            return None
        mid = mid or live

        if mid not in mine:            # в играта е свален от другите: той вече е споделен
            self._model_state("The model in the game is already shared. To share your own, choose it in Wheel models.",
                              theme.WARN)
            return None
        m = self.cfg.model_live if mid == live else self.cfg.model_prev if mid == BEFORE else \
            self.cfg.model if mid == PREVIEW else None
        if m is None and lib.source(mid):
            m = settings.StudioSettings.from_dict({"model_live": lib.source(mid)}).model_live
        dlg = ShareDialog(self, self.obj_to_share(lib.obj(mid), m), __version__,
                          name=f"{mine[mid].title} \u00b7 {mine[mid].size_mm:.0f} mm", known=lib.label(mine[mid]))
        sha = model_library.sha_of(lib.obj(mid))
        dlg.sent.connect(lambda gz: lib.mark_sent(sha, gz))
        dlg.setAttribute(Qt.WA_DeleteOnClose)
        dlg.open()
        return dlg

    def obj_to_share(self, live_obj: Path, m) -> Path:
        """23.12 (потребителят): личните настройки не се качват. Ореолът е според камерата на човека, затова споделеният
        модел се строи без него; размерът, оста и изглаждането са от самия волан."""
        if m is None or not (m.margin_mm or m.inner_mm) or not Path(m.path).is_file():
            return live_obj
        from dataclasses import replace
        self._share_dir = tempfile.TemporaryDirectory(prefix="pracing-share-")     # до следващото споделяне
        out = Path(self._share_dir.name) / "wheel.obj"
        QApplication.setOverrideCursor(Qt.WaitCursor)
        try:
            self._pool.submit(self.importer.run, m.path, replace(m, margin_mm=0.0, inner_mm=0.0).options(), out).result()
        except Exception:  # noqa: BLE001 - изходният файл е повреден/сменен: моделът от играта
            return live_obj
        finally:
            QApplication.restoreOverrideCursor()
        # 27.12: файлът може вече да е с друг волан (wheel_source.obj се презаписва): тогава - моделът, който се вижда
        try:
            grew = [np.ptp(wheel_mesh.read_obj(p).vertices[:, :2], axis=0) * 1000 for p in (live_obj, out)]
        except (OSError, ValueError, IndexError):
            return live_obj
        return out if np.abs(grew[0] - grew[1] - 2 * max(0.0, m.margin_mm)).max() < 8 else live_obj

    def choose_model(self, path: str) -> None:
        """23.12 (потребителят): познат файл идва с въведените за него настройки; нов - с тези по подразбиране и
        диаметъра от файла (Neo GT беше излязъл с диаметъра на предишния волан)."""
        self.cfg.remember_model(self.cfg.model)       # тези на досегашния
        known = self.cfg.recall_model(path)
        self._new_file = "" if known else path
        self.file_size_row.hide()
        self._size_check = None
        self._model_into_widgets(known[0] if known else settings.ModelSettings(path=path))
        self.cfg.model = self.model_settings_from_widgets()
        self.changed()
        if known:
            self.check_file_size(known[0])
        self.start_preview()        # нов файл: веднага
        if self._build is not None:
            self.model_view.set_busy("Loading the new model...")

    def check_file_size(self, m) -> None:
        """Диаметърът в изходния файл на заредения модел (m: от какво е направен) във фона -> poll_file_size.
        27.12 (потребителят): Neo GT пак беше 330 мм, защото дойде с Previous model, а проверката беше само за файл."""
        self.file_size_row.hide()
        self._size_check = None
        if m is None or not Path(m.path).is_file() or self.cfg._model_key(m.path) in self.cfg.keep_size:
            return
        path, opt = m.path, m.options()
        self._size_check = (self._pool.submit(lambda: model_import.guess_size(*self.importer.load(path), opt)), path,
                            self.model_path_edit.text().strip())
        self.size_poll.start()

    def poll_file_size(self, wait: bool = False) -> None:
        if self._size_check is None:
            self.size_poll.stop()
            return
        fut, path, shown = self._size_check
        if not wait and not fut.done():
            return
        self.size_poll.stop()
        self._size_check = None
        try:
            size = fut.result()
        except Exception:  # noqa: BLE001 - грешката във файла я показва прегледът
            return
        now = self.size_spin.value()
        if size and self.model_path_edit.text().strip() == shown and abs(size - now) > 0.02 * size:
            self._real_size = (path, size)
            self.file_size_text.setText(f"The file says {size:g} mm, this model is {now:g} mm.")
            self.file_size_button.setText(f"Use {size:g} mm")
            self.keep_size_button.setText(f"Keep {now:g} mm")
            self.file_size_row.show()

    def on_keep_size(self) -> None:
        """Диаметърът остава, както е въведен, и за този файл повече не се пита."""
        key = self.cfg._model_key(self._real_size[0])
        self.cfg.keep_size = [k for k in self.cfg.keep_size if k != key][-39:] + [key]
        self.file_size_row.hide()
        self.save_settings()

    def on_file_size(self) -> None:
        """Model size от overlay-а е нагласяван за сбъркания диаметър: и той се връща на 100 %."""
        path, size = self._real_size
        if self.model_path_edit.text().strip() != path:     # от списъка е зареден готовият модел: строи се от файла му
            self.choose_model(path)
        self.file_size_row.hide()
        self._size_check = None
        self._new_file = ""
        self.size_spin.setValue(size)
        self._fixed_size = path

    def _fix_copies(self, m: settings.ModelSettings) -> None:
        """27.12 (потребителят): „оправя го, на следващия Load пак същото“: в списъка оставаше копието със сбъркания
        диаметър. След бутона и то се прави от новия преглед."""
        path, size = self._real_size
        if not path or self._fixed_size != path or m.path != path or abs(m.size_mm - size) > 0.06:
            return
        lib, new, photo = model_library.Library(), model_history.default_files().new_obj, b""
        for mid, e in lib.stored().items():
            src = settings.StudioSettings.from_dict({"model_live": lib.source(mid)}).model_live if e.mine else None
            if src and src.path and self.cfg._model_key(src.path) == self.cfg._model_key(path) \
                    and abs(src.size_mm - size) > 0.02 * size:
                try:
                    photo = photo or render_photo(new)
                    lib.replace(mid, new, asdict(m), photo)
                    self.cfg.model_memory.pop(self.cfg._model_key(str(lib.obj(mid))), None)     # помнеше стария размер
                except (OSError, ValueError, IndexError, model_library.LibraryError):
                    pass        # остава старото; прегледът е верен

    _fixed_size = ""

    def model_settings_from_widgets(self) -> settings.ModelSettings:
        return settings.ModelSettings(
            path=self.model_path_edit.text().strip(), size_mm=self.size_spin.value(),
            smooth_mm=round(self.smooth_spin.value() / 100 * SMOOTH_MAX_MM, 3),
            margin_mm=self.margin_spin.value(), inner_mm=self.inner_spin.value(), depth_mm=self.depth_spin.value(),
            auto_orient=self.auto_orient_check.isChecked(), flip=self.flip_check.isChecked(),
            rotate_deg=self.rotate_spin.value(), axis_x_mm=self.axis_x_spin.value(), axis_y_mm=self.axis_y_spin.value())

    def _model_into_widgets(self, m: settings.ModelSettings) -> None:
        was, self._loading = self._loading, True
        self.model_path_edit.setText(m.path)
        self.size_spin.setValue(m.size_mm)
        self.smooth_spin.setValue(round(min(m.smooth_mm, SMOOTH_MAX_MM) / SMOOTH_MAX_MM * 100))
        self.margin_spin.setValue(m.margin_mm)
        self.inner_spin.setValue(m.inner_mm)
        self.depth_spin.setValue(m.depth_mm)
        self.auto_orient_check.setChecked(m.auto_orient)
        self.flip_check.setChecked(m.flip)
        self.rotate_spin.setValue(m.rotate_deg)
        self.axis_x_spin.setValue(m.axis_x_mm)
        self.axis_y_spin.setValue(m.axis_y_mm)
        self._loading = was

    def model_dirty(self) -> bool:
        """Прегледът/настройките не са като модела в играта."""
        files = model_history.default_files()
        if files.has_new():
            return True
        live = self.cfg.model_live
        if live is None:        # незнайно с какво е направен моделът в играта: само при файл без модел
            return bool(self.cfg.model.path) and not files.obj.exists()
        return self.model_settings_from_widgets() != live

    def refresh_model_buttons(self) -> None:
        dirty = self.model_dirty()
        files = model_history.default_files()
        self.model_form.title_label.setText("Your wheel as a 3D file" + ("  *" if dirty else ""))
        building = self._build is not None
        has_file = bool(self.cfg.model.path) and Path(self.cfg.model.path).is_file()
        self.library_button.setProperty("role", "" if self.cfg.model.path else "accent")
        self.library_button.style().unpolish(self.library_button)
        self.library_button.style().polish(self.library_button)
        self.model_name.setText(self.model_title(self.cfg.model.path) or "No model yet")
        self.model_name.setToolTip(self.cfg.model.path)
        self.save_model_button.setEnabled(dirty and has_file and not building)
        self.revert_model_button.setEnabled(dirty)
        self.previous_model_button.setEnabled(files.has_prev())

    def on_model_option(self, *_args) -> None:
        if not self._loading:
            self.cfg.model = self.model_settings_from_widgets()
            self.cfg.remember_model(self.cfg.model)
            self.changed()
            self.preview_timer.start()
            self.refresh_model_buttons()

    def start_preview(self) -> None:
        """Нов преглед от файла с настройките (фоново); ако вече се строи, после още веднъж."""
        self.preview_timer.stop()
        m = self.cfg.model = self.model_settings_from_widgets()
        if not m.path:
            # 11.12: потребителят пипаше настройките без файл (моделът в играта е от стария скан) и нищо не ставаше
            self._model_state("Choose your wheel's 3D file first: these settings build the model from it.",
                              theme.WARN)
            return
        if self._build is not None:
            self._build_again = True
            return
        if m == self.cfg.model_live and not model_history.default_files().has_new():
            self.load_mesh_preview()        # същото като в играта: нищо за строене
            return
        run = self.importer.run_new if m.path == self._new_file else self.importer.run
        fut = self._pool.submit(run, m.path, m.options(), model_history.default_files().new_obj)
        self._build = (fut, m)
        self._model_state("Building the preview...", theme.MUTED)
        self.refresh_model_buttons()
        self.build_poll.start()

    def poll_preview(self, wait: bool = False) -> bool:
        """Готов ли е прегледът (wait: изчаква). -> True, ако е построен без грешка."""
        if self._build is None:
            return False
        fut, m = self._build
        if not wait and not fut.done():
            return False
        self.build_poll.stop()
        self._build = None
        try:
            res = fut.result()
        except Exception as e:  # noqa: BLE001 - грешката отива при потребителя, Studio не пада
            self.model_view.set_busy("")
            self.mesh_info.setText(f"Error: {e}")
            self._model_state("", theme.MUTED)
            self.refresh_model_buttons()
            return False
        sized = self._take_size(m, res)
        self._fix_copies(m)
        self._preview_built(m.path)
        self.load_mesh_preview()
        self.model_view.set_ghost(res.source)      # 11.12: файлът в сиво под модела
        self.mesh_info.setText(res.text())
        if sized:
            self._model_state(sized, theme.WARN)
        if self._build_again:
            self._build_again = False
            if self.model_settings_from_widgets() != m:
                self.start_preview()
        if self._build is None:
            self.model_view.set_busy("")
        return True

    def _take_size(self, m: settings.ModelSettings, res) -> str:
        """Първото зареждане на файл: диаметърът от него в полето (ако човекът не го е сменил междувременно).
        -> какво да пише под изгледа."""
        if m.path != self._new_file:
            return ""
        self._new_file = ""
        now = self.model_settings_from_widgets()
        if now.path != m.path or now.size_mm != m.size_mm:
            return ""
        if res.size_mm:
            was, self._loading = self._loading, True
            self.size_spin.setValue(res.size_mm)
            self._loading = was
            m.size_mm = self.size_spin.value()          # прегледът вече е с него: не се строи наново
            self.cfg.model = self.model_settings_from_widgets()
        self.cfg.remember_model(self.cfg.model)
        self.changed()
        if res.size_mm:
            return f"Diameter from the file: {res.size_mm:g} mm. Check it, then Save to game."
        return "The file does not say its size: measure your wheel and set the diameter."

    def on_import(self) -> bool:
        """Прегледът веднага (без нишката и паузата): за Save и тестовете."""
        self.preview_timer.stop()
        if self._build is not None:
            self.poll_preview(wait=True)
        m = self.cfg.model = self.model_settings_from_widgets()
        self.save_settings()
        if not m.path:
            self.mesh_info.setText("Choose the model file.")
            return False
        QApplication.setOverrideCursor(Qt.WaitCursor)
        try:
            res = self.importer.run(m.path, m.options(), model_history.default_files().new_obj)   # предложение
        except Exception as e:  # noqa: BLE001 - грешката отива при потребителя, Studio не пада
            self.mesh_info.setText(f"Error: {e}")
            self.refresh_model_buttons()
            return False
        finally:
            QApplication.restoreOverrideCursor()
        self.load_mesh_preview()
        self.model_view.set_ghost(res.source)      # 11.12: файлът в сиво под модела
        self.mesh_info.setText(res.text())
        self._fix_copies(m)
        self._preview_built(m.path)
        return True

    def _model_state(self, text: str, color: str) -> None:
        self.model_state.setText(text)
        self.model_state.setStyleSheet(f"color: {color};")

    @staticmethod
    def _picture_file_stamp():
        try:
            return wheel_color.overlay_path().stat().st_mtime_ns
        except OSError:
            return None

    def load_picture_amount(self) -> None:
        """overlay.ini -> плъзгачът (и когато е сменен от overlay-а в играта)."""
        self._picture_stamp = self._picture_file_stamp()
        self.picture_slider.blockSignals(True)
        self.picture_slider.setValue(round(wheel_color.load_amount() * 100))
        self.picture_slider.blockSignals(False)
        self._show_picture_amount()

    def _show_picture_amount(self) -> None:
        v = self.picture_slider.value()
        self.picture_label.setText("cameras only" if v == 0 else "all drawn" if v == 100 else f"{v} %, rim first")
        self.model_view.set_amount(v / 100)

    def on_picture(self) -> None:
        self._show_picture_amount()
        try:
            wheel_color.save_amount(self.picture_slider.value() / 100)
        except OSError as e:
            self._model_state(f"Cannot save: {e}", theme.WARN)
        self._picture_stamp = self._picture_file_stamp()

    def load_mesh_preview(self) -> None:
        """Model: прегледът, ако има (иначе моделът в играта); плочката на волана: моделът в играта."""
        files = model_history.default_files()

        def read(path):
            try:
                return wheel_mesh.read_obj(path) if path.exists() else None
            except (OSError, ValueError):
                return None
        live = read(files.obj)
        self.wheel_view.set_mesh(live)
        path = files.preview_obj()
        mesh = read(path) if path != files.obj else live
        self.model_view.view.set_mesh(mesh)
        self.model_view.set_picture(wheel_color.for_model(path) if mesh is not None else None)
        if mesh is None:
            self.mesh_info.setText("No model yet. Choose your wheel's 3D file.")
        else:
            size = (mesh.vertices.max(axis=0) - mesh.vertices.min(axis=0)) * 1000
            self.mesh_info.setText(f"{len(mesh.faces)} triangles, {size[0]:.0f} x {size[1]:.0f} x {size[2]:.0f} mm")
        if files.has_new():
            self._model_state("Preview: NOT in the game yet. Save to game, or Revert.", theme.WARN)
        elif mesh is not None:
            self._model_state("This is the model in the game.", theme.MUTED)
        else:
            self._model_state("", theme.MUTED)
        self.refresh_model_buttons()

    def on_save_model(self) -> bool:
        while self._build is not None:      # и вторият строеж, ако настройка е сменена, докато се строи
            self.poll_preview(wait=True)
        files = model_history.default_files()
        # 23.12: таймерът чака = настройка, сменена току-що: в играта отиваше предишният преглед
        if (not files.has_new() or self.preview_timer.isActive()
                or self.model_settings_from_widgets() != self.cfg.model):
            if not self.on_import():
                return False
        return self.on_apply_model()

    def on_apply_model(self) -> bool:
        files = model_history.default_files()
        new = self.model_settings_from_widgets()
        self._carry_model_size(files, new)
        live = self.cfg.model_live
        old = model_library.sha_of(files.obj) if live and live.path and \
            self.cfg._model_key(live.path) == self.cfg._model_key(new.path) else ""
        self._keep_previous(files, new)
        ok = files.apply()
        if ok:
            if old:
                model_library.Library().carry_label(old, model_library.sha_of(files.obj))
            self.cfg.model_prev = self.cfg.model_live
            self.cfg.model_live = new
            self.cfg.remember_model(new)
            self.save_settings()
        self.load_mesh_preview()
        self.reload_pose()
        if ok:
            self._model_state("Saved: the model is in the game. Previous model shows the old one again.", theme.OK)
        return ok

    def _keep_previous(self, files, new: settings.ModelSettings) -> None:
        """27.12: предишният се презаписва от този в играта. Ако е друг волан, отива в списъка: там се вижда, може да
        има име и бележка и не бива да изчезва сам."""
        prev, live = self.cfg.model_prev, self.cfg.model_live
        if not files.has_new() or not files.has_prev() or not prev or not prev.path or not live:
            return
        key = self.cfg._model_key
        if key(prev.path) in (key(live.path), key(new.path)):       # същият волан с други настройки
            return
        try:
            model_library.Library().keep(files.prev_obj, render_photo(files.prev_obj), asdict(prev), self.file_name(prev))
        except (OSError, ValueError, IndexError):
            pass            # записът в играта е по-важен

    def _live_scale(self) -> float | None:
        p = placement.load(settings.wheel_pose_path())
        return p.scale if p else None

    def _carry_model_size(self, files, new: settings.ModelSettings) -> None:
        """23.12: Model size от overlay-а е на модела, не на мястото: другият волан идва със своя (нов: 100 %).
        Мястото остава. Записва се като нова поза, за да влезе заедно с модела (и Previous model да я върне)."""
        live, pose = self.cfg.model_live, placement.load(files.pose)
        if not files.has_new() or live is None or pose is None or files.new_pose.exists():
            return
        fixed, self._fixed_size = self._fixed_size == new.path, ""
        if self.cfg._model_key(live.path) == self.cfg._model_key(new.path) and not fixed:
            return
        self.cfg.remember_model(live, pose.scale)
        known = self.cfg.recall_model(new.path)
        scale = 1.0 if fixed or not known else known[1]
        if fixed:
            self.cfg.remember_model(new, 1.0)
        if abs(scale - pose.scale) > 1e-6:
            pose.scale = scale
            placement.save(pose, files.new_pose)

    def on_revert_model(self) -> None:
        """Настройките на модела в играта; прегледът се маха."""
        self.preview_timer.stop()
        self._fixed_size, self._size_check = "", None
        self.file_size_row.hide()
        self._build_again = False
        if self._build is not None:
            self.poll_preview(wait=True)
        if model_history.default_files().has_new():
            model_history.default_files().back()            # само махва прегледа
        self.model_view.set_ghost(None)            # сивото беше на прегледа
        if self.cfg.model_live is not None:
            self._model_into_widgets(self.cfg.model_live)
            self.cfg.model = self.model_settings_from_widgets()
            self.changed()
        self.load_mesh_preview()
        if model_history.default_files().obj.exists():
            self._model_state("Reverted: this is the model in the game.", theme.MUTED)

    def on_previous_model(self) -> str:
        """Предишният модел като преглед, с неговите настройки; второ натискане: пак този в играта.
        27.12 (потребителят): преди двата си сменяха местата направо в играта. В играта отива само със Save to game.
        И с незаписана промяна работи: тя пада сама. -> "preview", "reverted" или "" (няма предишен)."""
        files = model_history.default_files()
        if not files.has_prev():
            return ""
        shown = files.has_new() and self._build is None and not self.preview_timer.isActive() and \
            files.new_obj.read_bytes() == files.prev_obj.read_bytes()
        self.cfg.remember_model(self.cfg.model_live, self._live_scale())
        self.on_revert_model()
        self._new_file = ""
        if shown:
            return "reverted"
        m = self.cfg.model_prev
        if m is None or not Path(m.path).is_file():     # изходният файл го няма: от копие в списъка
            lib = model_library.Library()
            mid = lib.find(files.prev_obj)
            if not mid:
                try:
                    kept = lib.keep(files.prev_obj, render_photo(files.prev_obj), asdict(m) if m else None, self.file_name(m))
                except (OSError, ValueError, IndexError) as e:
                    self._model_state(f"The model cannot be loaded: {e}", theme.WARN)
                    return ""
                mid = kept.id
            if not self.load_library_model(lib, mid):
                return ""
        else:
            files.new_obj.write_bytes(files.prev_obj.read_bytes())
            files.new_pose.unlink(missing_ok=True)
            self._model_into_widgets(m)
            self.cfg.model = self.model_settings_from_widgets()     # закръглени: Save не го строи наново
            self.save_settings()
            self.load_mesh_preview()
            self.check_file_size(m)
        self._model_state("Preview: the previous model. NOT in the game yet: Save to game, or Revert.", theme.WARN)
        return "preview"

    # ---------- обект "Wheel": Position ----------

    def _build_pose_tab(self) -> QWidget:
        box = theme.Card("Model position in the room")
        self.pose_label = QLabel()
        self.pose_label.setWordWrap(True)
        self.pose_label.setStyleSheet('font-family: "JetBrains Mono", Consolas, monospace;')
        box.body.addWidget(self.pose_label)
        self.overlay_hint_label = theme.hint("")
        box.body.addWidget(self.overlay_hint_label)

        # 10.12: рецентриране като в играта (layer seat.h); 28.12: по желание и с нулирането от очилата (Meta)
        rc = theme.Card("Recenter")
        self.recenter_hint_label = theme.hint("")
        rc.body.addWidget(self.recenter_hint_label)
        self.recenter_headset_check = QCheckBox("Also recenter with the headset (hold the Meta button)")
        self.recenter_headset_check.toggled.connect(self.on_recenter_headset_changed)
        rc.body.addWidget(self.recenter_headset_check)
        rc.body.addWidget(theme.hint("Sit as you drive and look straight ahead when you hold it. Putting the headset "
                                     "back on can recenter too: if the wheel is off then, hold Meta once more."))
        self.refresh_key_hints()
        return section(rc, box)

    def on_recenter_headset_changed(self, on: bool) -> None:
        if not self._loading:
            q = layer_quality.load(settings.layer_quality_path()) or layer_quality.LayerQuality()
            q.recenter_headset = on
            layer_quality.save(q, settings.layer_quality_path())
            self.note_restart("recenter with the headset")

    def refresh_key_hints(self) -> None:
        """Текстовете с клавиши: от bindings.ini (вика се и от Controls при смяна)."""
        keys = bindings.load(settings.bindings_path())
        if hasattr(self, "overlay_hint_label"):
            self.overlay_hint_label.setText(overlay_hint(keys))
            self.recenter_hint_label.setText(recenter_hint(keys))
        if hasattr(self, "shifter_panel"):
            self.shifter_panel.refresh_keys()
            self.buttonbox_panel.refresh_keys()
            self.legs_panel.refresh_keys()
        if hasattr(self, "perf_card"):
            self.perf_card.set_key(key_text(keys, "perf_toggle"))

    def reload_pose(self) -> None:
        path = settings.wheel_pose_path()
        try:
            mtime = path.stat().st_mtime_ns
        except OSError:
            mtime = None
        self._pose_mtime = mtime
        p = placement.load(path)
        if p is None:
            self.pose_label.setText(NO_POSE)
        else:
            self.pose_label.setText(f"x {p.x * 1000:.0f}  y {p.y * 1000:.0f}  z {p.z * 1000:.0f} mm   "
                                    f"turn {p.yaw_deg:.1f}°  tilt {-p.pitch_deg:.1f}°  size {p.scale * 100:.1f} %  "
                                    "(STAGE)")

    # ---------- общо ----------

    def _load_into_widgets(self) -> None:
        self._loading = True
        st, m = self.cfg.steering, self.cfg.model
        self.axis_combo.setCurrentText(st.axis)
        self.lock_spin.setValue(int(st.lock_deg))
        self.visible_check.setChecked(self.cfg.wheel_visible)
        self.hands_check.setChecked(self.cfg.hands_visible)
        lqs = layer_quality.load(settings.layer_quality_path()) or layer_quality.LayerQuality()
        self.layer_msaa_combo.setCurrentIndex(max(0, self.layer_msaa_combo.findData(lqs.msaa)))
        self.hide_hands_check.setChecked(lqs.hide_hands)
        self.recenter_headset_check.setChecked(lqs.recenter_headset)
        self._load_hands_widgets()
        self._model_into_widgets(m)
        self._loading = False

    def changed(self) -> None:
        self.save_timer.start()

    def save_settings(self) -> None:
        self.cfg.save(self.settings_path)

    def tick(self) -> None:
        s = self.engine.state
        self.wheel_view.set_angle(s.angle_deg)
        conn = "connected" if s.connected else "NO DATA"
        raw = "-" if s.raw is None else f"{s.raw:.0f}"
        self.angle_label.setText(f"Source: {s.source} ({conn}), raw {raw}, angle {s.angle_deg:+.1f}°")
        self.shifter_panel.tick()
        self.angle_pill.setText(f"{s.angle_deg:+.1f}° · {s.rate_hz:.0f} Hz")
        src = self.engine._source
        values = src.read_all() if isinstance(src, joystick.JoystickSource) else None
        for a, bar in self.axis_bars.items():
            if values is None:
                bar.setValue(0)
            else:
                lo, hi = src.device.ranges.get(a, (0, 65535))
                bar.setValue(int(1000 * (values[a] - lo) / max(hi - lo, 1)))

    def game_text(self) -> str:
        app = game_state.running_app()
        if not app:
            return "No game running"
        in_car = self.engine.state.in_car
        where = "" if in_car is None else (" · in car" if in_car else " · in menu")
        return Path(app).stem + where

    def slow_tick(self) -> None:
        self.show_update()
        self.poll_devices()
        if not self.restart_banner.isHidden() and not settings.game_running():
            self.restart_banner.hide()  # играта е затворена: при следващото пускане всичко важи
            self._restart_items.clear()
        self.game_pill.setText(self.game_text())
        self.refresh_tiles()
        layer = self._layer_status()
        self.status.setText(layer)
        try:
            mtime = settings.wheel_pose_path().stat().st_mtime_ns
        except OSError:
            mtime = None
        if mtime != self._pose_mtime:
            self.reload_pose()  # слоят е преместил модела (клавиши в играта)
        if self.fov_tab.file_stamp() != getattr(self.fov_tab, "_fov_stamp", None):
            self.fov_tab.sync_from_file()  # 17.12: полето е записано от overlay-а в играта
        self.shifter_panel.slow_tick()
        self.buttonbox_panel.slow_tick()
        self.legs_panel.slow_tick()
        if self._hands_file_mtime() != self._hands_mtime:
            self._load_hands_widgets()  # слоят е сменил ръцете (клавиши в играта)
        if self._picture_file_stamp() != self._picture_stamp:
            self.load_picture_amount()      # 31.12: рисуваният волан, от overlay-а в играта
        self.perf_card.poll_file()      # 24.12: панелът с производителността, от клавиша или overlay-а

    @staticmethod
    def _layer_status() -> str:
        path = settings.layer_log_path()
        try:
            lines = path.read_text(encoding="utf-8", errors="replace").splitlines()
        except OSError:
            return "The layer has not run yet (no layer.log)."
        return f"Layer: {lines[-1]}" if lines else "Layer: empty log."

    def closeEvent(self, event):
        self.preview_timer.stop()
        if self.perf_card.save_timer.isActive():
            self.perf_card.save()
        self._pool.shutdown(wait=True, cancel_futures=True)
        self.save_settings()
        self.engine.stop()
        if hasattr(self.engine.api, "close"):    # помощният процес за волана (joy_process)
            self.engine.api.close()
        super().closeEvent(event)


# 12.12: по него инсталаторът и деинсталаторът (AppMutex в packaging/studio.iss) виждат, че Studio е пуснато,
# и искат да се затвори. Не е за „само едно Studio“: второ пускане пак тръгва.
APP_MUTEX = "PRacingMRStudio"
_app_mutex = None


def _hold_app_mutex() -> None:
    global _app_mutex
    if sys.platform == "win32" and _app_mutex is None:
        import ctypes
        _app_mutex = ctypes.windll.kernel32.CreateMutexW(None, False, APP_MUTEX)  # живее до края на процеса


def _release_app_mutex() -> None:
    """19.12: преди самообновяването: инсталаторът не пуска, докато мютексът е жив."""
    global _app_mutex
    if sys.platform == "win32" and _app_mutex:
        import ctypes
        ctypes.windll.kernel32.CloseHandle(_app_mutex)
    _app_mutex = None


def main(argv: list[str] | None = None) -> int:
    args = sys.argv if argv is None else argv
    if len(args) > 1 and args[1] == "--layer-install":   # exe като администратор (layer_install.run_elevated)
        return layer_install.main(args[2:])
    _hold_app_mutex()
    migrate.migrate(settings.data_dir())   # 17.12: старите .txt -> .ini (преди новия слой да стигне до играта)
    app = QApplication(args)
    theme.apply(app)
    win = MainWindow()
    win.engine.start()
    win.resize(1280, 800)    # 11.12: на цял екран; размерът е за връщане от „цял екран“
    win.showMaximized()
    win.raise_()
    win.activateWindow()
    QTimer.singleShot(300, win.ask_consent)   # 20.12: след като прозорецът се покаже
    return app.exec()


if __name__ == "__main__":
    raise SystemExit(main())
