"""Клавиши (bindings.ini, общ golden с C++) и бутони от волана/бутон бокса -> битове в споделената памет."""
import re
from pathlib import Path

import pytest

from pracing_mr import bindings, joystick, migrate, shm
from pracing_mr.bindings import ButtonBinding
from pracing_mr.engine import Engine
from pracing_mr.settings import StudioSettings
from test_joystick import FakeApi

ROOT = Path(__file__).resolve().parents[2]
GOLDEN = ROOT / "tests_golden" / "bindings.ini"


def test_right_ctrl_is_taken_too(monkeypatch):
    # 31.12 (потребителят): десен Ctrl + F9 се записваше само като F9
    import os
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    from PySide6.QtCore import QEvent, Qt
    from PySide6.QtGui import QKeyEvent
    from PySide6.QtWidgets import QApplication
    from pracing_mr import bindings_tab
    QApplication.instance() or QApplication([])

    def press(d, key, down=True):
        ev = QKeyEvent(QEvent.KeyPress if down else QEvent.KeyRelease, key, Qt.NoModifier)     # Qt не казва за Ctrl
        (d.keyPressEvent if down else d.keyReleaseEvent)(ev)
    held = []
    monkeypatch.setattr(bindings_tab, "ctrl_down", lambda: bool(held))
    d = bindings_tab.KeyCaptureDialog(None, "x")
    press(d, Qt.Key_Control)
    press(d, Qt.Key_F9)
    assert d.combo == "ctrl+F9"
    d = bindings_tab.KeyCaptureDialog(None, "x")
    press(d, Qt.Key_Control)
    press(d, Qt.Key_Control, down=False)
    press(d, Qt.Key_F9)
    assert d.combo == "F9"
    held.append(1)                      # Qt не е пратил и самия Ctrl, но Windows казва, че е натиснат
    d = bindings_tab.KeyCaptureDialog(None, "x")
    press(d, Qt.Key_F9)
    assert d.combo == "ctrl+F9"


def test_golden_roundtrip():
    text = GOLDEN.read_bytes().decode("ascii")
    keys = bindings.parse_bindings(text)
    # 16.12: hands_mode/border/reload/запасът са махнати: hands_toggle и recenter поеха пренаредените клавиши
    assert keys["wheel_toggle"] == "F5" and keys["hands_toggle"] == "ctrl+V"
    assert keys["pause"] == "none" and keys["recenter"] == "alt+Space"
    assert bindings.format_bindings(keys) == text


def test_old_file_with_removed_actions_still_loads():
    # 14.12: махнати са move_*/tilt_*/yaw_* и wheel_place (overlay-ът ги замества); стар файл с тях се чете,
    # махнатите се пропускат, новите са по подразбиране. 17.12: старият файл е .txt, минава през migrate.
    keys = bindings.parse_bindings(migrate.convert_legacy(
        "pracing-bindings 1\nwheel_place ctrl+alt+C\nmove_left ctrl+alt+Left\n"
        "reload ctrl+R\nhands_mode ctrl+alt+V\nborder ctrl+alt+B\npause ctrl+P\n"))
    # 16.12: и reload, hands_mode, border се пропускат; запазените (pause) си остават
    assert keys["pause"] == "ctrl+P" and "wheel_place" not in keys and "move_left" not in keys
    assert not {"reload", "hands_mode", "border", "hands_margin_less"} & set(keys)
    assert keys["overlay"] == "ctrl+F12" and keys["menu_up"] == "ctrl+Up"


def test_actions_match_cpp_enum_order():
    # Номерът на бита е редът в enum Action (actions.h): иначе бутонът ще задейства друго действие
    header = (ROOT / "layer" / "include" / "pracing" / "actions.h").read_text(encoding="utf-8")
    cpp = re.findall(r'\{"(\w+)", \{', header)
    assert cpp == bindings.NAMES
    # по подразбиране и в C++ всички са с Ctrl; 14.12: overlay-ът и стрелките му само с Ctrl (Ctrl+F12, Ctrl+стрелки,
    # както поиска потребителят), останалите с Ctrl+Alt както досега; 15.12: и Ctrl+Enter (натиска бутона в overlay-а)
    only_ctrl = {"overlay", "menu_up", "menu_down", "menu_left", "menu_right", "menu_select"}
    assert len(re.findall(r'\{"\w+", \{true, true, ', header)) == len(bindings.NAMES) - len(only_ctrl)
    assert len(re.findall(r'\{"\w+", \{true, false, ', header)) == len(only_ctrl)
    assert all(bindings.DEFAULTS[n].startswith("ctrl+alt+") for n in bindings.NAMES if n not in only_ctrl)
    assert all(bindings.DEFAULTS[n].startswith("ctrl+") and "alt" not in bindings.DEFAULTS[n] for n in only_ctrl)


@pytest.mark.parametrize("raw,canon", [("ctrl+alt+m", "ctrl+alt+M"), ("alt+ctrl+F12", "ctrl+alt+F12"),
                                       ("[", "["), ("none", "none"), ("ctrl+PageDown", "ctrl+PageDown")])
def test_normalize(raw, canon):
    assert bindings.normalize_combo(raw) == canon


@pytest.mark.parametrize("bad", ["ctrl+alt+Nope", "F13", "ctrl+", ""])
def test_normalize_rejects(bad):
    with pytest.raises(ValueError):
        bindings.normalize_combo(bad)


def test_missing_file_gives_defaults_and_unknown_action_ignored(tmp_path):
    assert bindings.load(tmp_path / "none.txt") == bindings.DEFAULTS
    keys = bindings.parse_bindings("[bindings]\nfuture_action = ctrl+Q\npause = none\n")
    assert keys["pause"] == "none" and "future_action" not in keys and keys["wheel_toggle"] == "ctrl+alt+M"


def test_actions_mask_by_device_name():
    api = FakeApi()
    devices = joystick.list_devices(api)
    buttons = {"wheel_toggle": ButtonBinding("Simagic Alpha", 7, 3),  # номерът е стар, името е вярно (0)
               "pause": ButtonBinding("Generic", 3, 1)}
    assert bindings.actions_mask(buttons, {0: 0b100, 3: 0}, devices) == 1 << bindings.NAMES.index("wheel_toggle")
    both = bindings.actions_mask(buttons, {0: 0b100, 3: 0b1}, devices)
    assert both == (1 << bindings.NAMES.index("wheel_toggle")) | (1 << bindings.NAMES.index("pause"))
    assert bindings.actions_mask({"pause": ButtonBinding("Missing", 9, 1)}, {3: 1}, devices) == 0


def test_engine_writes_pressed_actions_to_shared_memory():
    s = StudioSettings()
    s.buttons = {"hands_toggle": {"device": "Generic", "device_id": 3, "button": 2},
                 "bogus_action": {"device": "Generic", "device_id": 3, "button": 1},
                 "recenter": {"device": "Generic"}}  # повреден запис: пропуска се
    api = FakeApi()
    block = shm.SharedBlock()
    eng = Engine(s, block=block, api=api, clock=lambda: 0.0)
    eng.step(now=1.0)
    assert block.read()["actions"] == 0
    api.buttons[3] = 0b10  # бутон 2 на бутон бокса
    eng.step(now=1.01)
    assert block.read()["actions"] == 1 << bindings.NAMES.index("hands_toggle")
    assert eng.read_buttons() == {0: 0, 3: 0b10}


def test_settings_roundtrip_buttons(tmp_path):
    s = StudioSettings()
    s.buttons = {"pause": {"device": "Fanatec Podium", "device_id": 1, "button": 12}}
    s.save(tmp_path / "studio.json")
    again = StudioSettings.load(tmp_path / "studio.json")
    assert again.button_bindings() == {"pause": ButtonBinding("Fanatec Podium", 1, 12)}
