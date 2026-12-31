"""Раздел „Клавиши и бутони“ на Studio: за всяко действие на слоя в играта клавиш (bindings.ini) и бутон от волана
или бутон бокса (studio.json; Studio праща натиснатото в споделената памет). Записът е с натискане."""
from __future__ import annotations

import sys

from PySide6.QtCore import Qt, QTimer
from PySide6.QtWidgets import (QDialog, QGridLayout, QHBoxLayout, QLabel, QPushButton, QScrollArea, QVBoxLayout,
                               QWidget)

from . import bindings, settings, theme
from .bindings import ButtonBinding

# Qt клавиш -> име като в actions.h / bindings.KEY_NAMES
_QT_KEYS = {Qt.Key_Left: "Left", Qt.Key_Right: "Right", Qt.Key_Up: "Up", Qt.Key_Down: "Down",
            Qt.Key_PageUp: "PageUp", Qt.Key_PageDown: "PageDown", Qt.Key_Home: "Home", Qt.Key_End: "End",
            Qt.Key_Insert: "Insert", Qt.Key_Delete: "Delete", Qt.Key_Space: "Space",
            Qt.Key_Return: "Enter", Qt.Key_Enter: "Enter",
            Qt.Key_BracketLeft: "[", Qt.Key_BracketRight: "]", Qt.Key_Semicolon: ";", Qt.Key_Apostrophe: "'",
            Qt.Key_Backslash: "\\", Qt.Key_Comma: ",", Qt.Key_Period: ".", Qt.Key_Slash: "/",
            Qt.Key_Minus: "-", Qt.Key_Equal: "="}
BUTTON_CAPTURE_MS = 6000


def qt_key_name(key: int) -> str | None:
    if Qt.Key_A <= key <= Qt.Key_Z or Qt.Key_0 <= key <= Qt.Key_9:
        return chr(key)
    if Qt.Key_F1 <= key <= Qt.Key_F12:
        return f"F{key - Qt.Key_F1 + 1}"
    return _QT_KEYS.get(Qt.Key(key) if not isinstance(key, Qt.Key) else key)


def combo_from_event(key: int, modifiers) -> str | None:
    name = qt_key_name(key)
    if name is None:
        return None
    ctrl = bool(modifiers & Qt.ControlModifier)
    alt = bool(modifiers & Qt.AltModifier)
    return ("ctrl+" if ctrl else "") + ("alt+" if alt else "") + name


def combo_label(combo: str) -> str:
    return "—" if combo == "none" else combo.replace("ctrl+", "Ctrl+").replace("alt+", "Alt+")


def ctrl_down() -> bool:
    """Левият или десният Ctrl, както ги чете слоят (GetAsyncKeyState)."""
    if sys.platform != "win32":
        return False
    import ctypes
    return any(ctypes.windll.user32.GetAsyncKeyState(vk) & 0x8000 for vk in (0x11, 0xA3))


class KeyCaptureDialog(QDialog):
    """Натисни клавиш (с Ctrl/Alt по желание). Esc = отказ, Backspace = без клавиш."""

    def __init__(self, parent, title: str):
        super().__init__(parent)
        self.setWindowTitle(title)
        self.combo: str | None = None
        self._ctrl = False       # 31.12 (потребителят): с десния Ctrl се записваше само F9
        lay = QVBoxLayout(self)
        lay.addWidget(QLabel("Press a key (with Ctrl and/or Alt if you like).\n"
                             "Shift is kept for finer steps.\nEsc = cancel, Backspace = no key."))

    def keyPressEvent(self, e):
        key = e.key()
        if key == Qt.Key_Control:
            self._ctrl = True
        if key in (Qt.Key_Control, Qt.Key_Alt, Qt.Key_Shift, Qt.Key_Meta, Qt.Key_AltGr):
            return
        if key == Qt.Key_Escape:
            self.reject()
            return
        if key == Qt.Key_Backspace:
            self.combo = "none"
            self.accept()
            return
        held = self._ctrl or ctrl_down()
        combo = combo_from_event(key, e.modifiers() | Qt.ControlModifier if held else e.modifiers())
        if combo:
            self.combo = combo
            self.accept()

    def keyReleaseEvent(self, e):
        if e.key() == Qt.Key_Control:
            self._ctrl = False
        super().keyReleaseEvent(e)


class BindingsTab(QWidget):
    def __init__(self, window):
        super().__init__()
        self.win = window  # MainWindow: cfg, engine, changed()
        self.keys = bindings.load(settings.bindings_path())
        self.key_buttons: dict[str, QPushButton] = {}
        self.pad_buttons: dict[str, QPushButton] = {}
        self._capture_action: str | None = None
        self._capture_base: dict[int, int] = {}
        self._capture_left = 0

        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.setSpacing(14)
        hint = theme.hint("Keys work in the game without focus (Shift = finer moves). Buttons on the wheel or a "
                          "button box work while Studio is running. Click the cell in a row, then press the key or "
                          "button.")
        top = QHBoxLayout()
        top.addWidget(hint, 1)
        # 17.12: на видно място (беше под списъка и не се забелязваше)
        defaults = theme.button("Reset all keys to default")
        defaults.clicked.connect(self.reset_keys)
        top.addWidget(defaults)
        outer.addLayout(top)
        grid_host = QWidget()
        g = QGridLayout(grid_host)
        g.addWidget(theme.caption("Action"), 0, 0)
        g.addWidget(theme.caption("Key"), 0, 1)
        g.addWidget(theme.caption("Button (wheel / box)"), 0, 2)
        shown = [a for a in bindings.ACTIONS if a[0] not in bindings.HIDDEN]
        for row, (name, label, _default) in enumerate(shown, start=1):
            g.addWidget(QLabel(label), row, 0)
            kb = QPushButton()
            kb.clicked.connect(lambda _=False, n=name: self.capture_key(n))
            g.addWidget(kb, row, 1)
            pb = QPushButton()
            pb.clicked.connect(lambda _=False, n=name: self.start_button_capture(n))
            g.addWidget(pb, row, 2)
            clear = theme.button("×", "ghost")
            clear.setFixedWidth(40)
            clear.setStyleSheet("padding: 0; font-size: 18px;")
            clear.setToolTip("Remove the button")
            clear.clicked.connect(lambda _=False, n=name: self.set_button(n, None))
            g.addWidget(clear, row, 3)
            self.key_buttons[name] = kb
            self.pad_buttons[name] = pb
        # 19.12: празен ред отдолу поема височината; иначе редовете се разтягаха и падаха в дъното на страницата
        g.setRowStretch(len(shown) + 1, 1)
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setWidget(grid_host)
        outer.addWidget(scroll, 1)
        self.capture_label = QLabel()
        outer.addWidget(self.capture_label)
        self.capture_timer = QTimer(self)
        self.capture_timer.timeout.connect(self.poll_button_capture)
        self.refresh()

    # --- изглед ---

    def refresh(self) -> None:
        pads = self.win.cfg.button_bindings()
        for name in self.key_buttons:
            self.key_buttons[name].setText(combo_label(self.keys.get(name, "none")))
            b = pads.get(name)
            self.pad_buttons[name].setText(b.label() if b else "—")
        if hasattr(self.win, "refresh_key_hints"):
            self.win.refresh_key_hints()  # текстовете в другите страници (Cockpit) с новите клавиши

    # --- клавиши ---

    def set_key(self, action: str, combo: str) -> None:
        self.keys[action] = bindings.normalize_combo(combo)
        bindings.save(self.keys, settings.bindings_path())  # слоят го презарежда сам
        self.refresh()

    def reset_keys(self) -> None:
        self.keys = dict(bindings.DEFAULTS)
        bindings.save(self.keys, settings.bindings_path())
        self.refresh()

    def capture_key(self, action: str) -> None:
        dlg = KeyCaptureDialog(self, dict((a[0], a[1]) for a in bindings.ACTIONS)[action])
        if dlg.exec() and dlg.combo:
            self.set_key(action, dlg.combo)

    # --- бутони ---

    def set_button(self, action: str, b: ButtonBinding | None) -> None:
        if b is None:
            self.win.cfg.buttons.pop(action, None)
        else:
            self.win.cfg.buttons[action] = {"device": b.device, "device_id": b.device_id, "button": b.button}
        self.win.changed()
        self.refresh()

    def start_button_capture(self, action: str) -> None:
        """Чака да се натисне бутон на някое устройство (до 6 s); първият нов бутон се записва."""
        self.win.engine.reconfigure()  # новоприкачени устройства
        self._capture_action = action
        self._capture_base = self.win.engine.read_buttons()
        self._capture_left = BUTTON_CAPTURE_MS // 30
        self.capture_label.setText("Press a button on the wheel or the button box...")
        self.capture_timer.start(30)

    def poll_button_capture(self) -> bool:
        """Една проверка; True, ако бутонът е записан. (Таймерът я вика; тестовете също.)"""
        if self._capture_action is None:
            return False
        now = self.win.engine.read_buttons()
        for dev_id, bits in now.items():
            new = bits & ~self._capture_base.get(dev_id, 0)
            if new:
                button = (new & -new).bit_length()  # най-ниският нов бит, от 1
                dev = next((d for d in self.win.engine._devices if d.id == dev_id), None)
                name = dev.name if dev else f"Joystick {dev_id + 1}"
                action = self._capture_action
                self._stop_capture(f"Saved: {name} #{button}")
                self.set_button(action, ButtonBinding(name, dev_id, button))
                return True
        self._capture_base = {k: self._capture_base.get(k, 0) & v for k, v in now.items()}  # пуснатите се забравят
        self._capture_left -= 1
        if self._capture_left <= 0:
            self._stop_capture("No button was pressed.")
        return False

    def _stop_capture(self, text: str) -> None:
        self._capture_action = None
        self.capture_timer.stop()
        self.capture_label.setText(text)
