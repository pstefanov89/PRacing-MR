"""27.12: отворът към краката в Studio: превключвателят, битът към слоя, файлът (същият като в C++), размерите."""
import pytest

from pracing_mr import legs, settings, shm
from pracing_mr.engine import Engine
from pracing_mr.settings import StudioSettings
from test_joystick import FakeApi

DEFAULT = ("[legs]\nposition = 0.00000 -0.20000 -0.10000\nyaw = 0.000\npitch = 0.000\nscale = 1.0000\nwidth = 0.5600\n"
           "sides = 0.2200\nback = 0.8500\n")      # същият текст се проверява и в layer/tests/test_layer.cpp
TEXT = DEFAULT.replace("-0.20000 -0.10000", "-0.25000 -0.08000").replace("0.5600", "0.6000")


def test_file_is_the_same_as_the_layer_writes():
    assert legs.format_legs(legs.LegsOpening()) == DEFAULT and legs.parse_legs(DEFAULT) == legs.LegsOpening()
    got = legs.parse_legs("[legs]\nwidth = 9\nnew_key = a b\n")
    assert got.width == 1.20 and got.back == 0.85
    for bad in ("", "[legs]\nback = x\n", "[legs]\nsides = nan\n", "[legs]\nposition = 1\n", "[legs]\nback\n"):
        with pytest.raises(ValueError):
            legs.parse_legs(bad)


def test_legs_in_studio(tmp_path, monkeypatch):
    pytest.importorskip("PySide6")
    from PySide6.QtWidgets import QApplication
    from pracing_mr.gui import MainWindow
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path))
    app = QApplication.instance() or QApplication([])
    cfg = StudioSettings()
    block = shm.SharedBlock()
    win = MainWindow(cfg, Engine(cfg, block=block, api=FakeApi()), settings_path=tmp_path / "studio.json")
    try:
        p, tile = win.legs_panel, win.cockpit.tiles["legs"]
        win.engine.step(now=1.0)
        assert not tile.switch.isChecked() and not block.read()["visible_mask"] >> shm.OBJ_LEGS & 1   # изключен по начало
        tile.switch.setChecked(True)
        win.engine.step(now=2.0)
        assert p.visible_check.isChecked() and block.read()["visible_mask"] >> shm.OBJ_LEGS & 1
        assert StudioSettings.from_dict(cfg.to_dict()).legs_visible and not StudioSettings.from_dict({}).legs_visible
        assert not p.reset_button.isEnabled()
        settings.legs_path().parent.mkdir(exist_ok=True)
        settings.legs_path().write_text(TEXT, encoding="ascii")
        win.slow_tick()                                             # сменен в overlay-а
        assert p.spins["y"].value() == -250 and p.spins["z"].value() == 80 and p.reset_button.isEnabled()
        assert settings.legs_path().read_text() == TEXT             # самото четене не пише
        # от Studio: само смененото; „по-далеч“ е минус z. Другото (вкл. от overlay-а, още непрочетено) остава
        settings.legs_path().write_text(TEXT.replace("0.6000", "0.7000"), encoding="ascii")
        p.spins["z"].setValue(120)
        got = legs.load(settings.legs_path())
        assert got == legs.LegsOpening(y=-0.25, z=-0.12, width=0.7)
        win.slow_tick()
        p.spins["back"].setValue(900)
        assert legs.load(settings.legs_path()) == legs.LegsOpening(y=-0.25, z=-0.12, width=0.7, back=0.9)
        p.reset_button.click()
        assert not settings.legs_path().exists() and p.spins["y"].value() == -200 and not p.reset_button.isEnabled()
        assert "Ctrl+Alt+C" in p.compare_label.text() or "ctrl+alt+C" in p.compare_label.text()
    finally:
        win.close()
        app.processEvents()
