"""27.12: отворът към краката в Studio: превключвателят, битът към слоя, описанието, връщането на формата."""
import pytest

from pracing_mr import settings, shm
from pracing_mr.engine import Engine
from pracing_mr.legs_panel import describe
from pracing_mr.settings import StudioSettings
from test_joystick import FakeApi

TEXT = ("[legs]\nposition = 0.00000 -0.25000 -0.08000\nyaw = 0.000\npitch = 0.000\nscale = 1.0000\nwidth = 0.6000\n"
        "sides = 0.2200\nback = 0.8500\n")       # както го пише слоят (FormatLegs)


def test_description_never_fails():
    assert describe(TEXT) == "Dashboard edge: 250 mm below the wheel, 80 mm farther. Opening: 600 mm wide"
    for broken in ("", "[legs]\nwidth = x\n", "[legs]\nposition = 1\n", "[shifter]\nyaw = 1\n"):
        assert describe(broken) == "The start shape"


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
        assert "250 mm below" in p.place_label.text() and p.reset_button.isEnabled()
        p.reset_button.click()
        assert not settings.legs_path().exists() and p.place_label.text() == "The start shape"
        assert "Ctrl+Alt+C" in p.compare_label.text() or "ctrl+alt+C" in p.compare_label.text()
    finally:
        win.close()
        app.processEvents()
