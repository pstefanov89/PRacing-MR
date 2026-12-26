"""26.12: скоростният лост: файлът (същият като в C++), моделът, предавката от бутоните, картата в Studio."""
import math

import numpy as np
import pytest

from pracing_mr import settings, shifter, shm, wheel_mesh
from pracing_mr.engine import Engine
from pracing_mr.settings import StudioSettings
from test_joystick import FakeApi


def test_file_is_the_same_as_the_layer_writes(tmp_path):
    # същият текст се проверява и в layer/tests/test_layer.cpp
    assert shifter.format_place(shifter.ShifterPlace()) == (
        "[shifter]\nposition = 0.36000 -0.14000 0.02000\nyaw = 0.000\npitch = 0.000\nscale = 1.0000\n"
        "reverse = right\ntravel_mm = 21.0\n")
    p = shifter.ShifterPlace(0.3, -0.1, 0.05, 12.5, -3.0, 1.1, "left", 18.0)
    shifter.save(p, tmp_path / "shifter.ini")
    assert shifter.load(tmp_path / "shifter.ini") == p
    got = shifter.parse_place("[shifter]\nyaw = 5\nnew_key = a b\nscale = 9\n")   # непознат ключ; извън границите
    assert got.yaw_deg == 5 and got.scale == 2.0 and got.reverse == "right"
    for bad in ("", "[shifter]\nposition = 1 2\n", "[shifter]\nreverse = up\n", "[shifter]\nyaw = nan\n", "[wheel_pose]\nyaw = 1\n"):
        with pytest.raises(ValueError):
            shifter.parse_place(bad)


def _closed_and_outward(mesh) -> float:
    """Всяка страна е на точно два триъгълника с обратна посока (плътно, без дупки); връща обема в cm3."""
    e = np.vstack([mesh.faces[:, [0, 1]], mesh.faces[:, [1, 2]], mesh.faces[:, [2, 0]]])
    fwd = {tuple(x) for x in e}
    assert len(fwd) == len(e) and all((b, a) in fwd for a, b in fwd)
    t = mesh.vertices[mesh.faces]
    return float(np.einsum("ij,ij->i", t[:, 0], np.cross(t[:, 1], t[:, 2])).sum() / 6 * 1e6)


def test_model_has_the_measured_size():
    s = shifter.ShifterSize(margin=0)
    body, lever = shifter.body_mesh(s), shifter.lever_mesh(s)
    size = (body.vertices.max(0) - body.vertices.min(0)) * 1000
    assert size == pytest.approx([105, 126, 155]) and body.vertices[:, 1].max() == 0
    assert lever.vertices[:, 1].max() * 1000 == pytest.approx(168)
    assert np.hypot(lever.vertices[:, 0], lever.vertices[:, 2]).max() * 1000 == pytest.approx(20.5)
    assert _closed_and_outward(body) > 0 and _closed_and_outward(lever) > 0
    fat = shifter.body_mesh(shifter.ShifterSize(margin=5))          # ореолът е от всички страни
    assert (fat.vertices.max(0) - fat.vertices.min(0)) * 1000 == pytest.approx([115, 136, 165])
    for lever_mm in (30, 60, 500):                                  # всяка позволена мярка дава цял лост, отдолу нагоре
        m = shifter.lever_mesh(shifter.ShifterSize(lever=lever_mm))
        assert _closed_and_outward(m) > 0 and np.isfinite(m.vertices).all(), lever_mm


def test_broken_sizes_in_the_settings_fall_back():
    s = shifter.size_from_dict({"width": "x", "depth": math.nan, "lever": 9999, "knob": True, "height": 80, "other": 1})
    d = shifter.ShifterSize()
    assert (s.width, s.depth, s.lever, s.knob, s.height) == (d.width, d.depth, 500, d.knob, 80)
    assert shifter.size_from_dict(None) == d


def test_gear_from_the_buttons():
    assert [shifter.gear_of(1 << i, 1, 7) for i in range(8)] == [1, 2, 3, 4, 5, 6, 7, 0]
    assert shifter.gear_of(0, 1, 7) == 0
    assert shifter.gear_of(1 << 11, 9, 8) == 4 and shifter.gear_of(1 << 7, 9, 8) == 7   # друг ред на бутоните


def test_engine_sends_the_gear_and_the_switch():
    s = StudioSettings()
    block, api = shm.SharedBlock(), FakeApi()
    eng = Engine(s, block=block, api=api, clock=lambda: 0.0)
    api.buttons[3] = 1 << 2
    eng.step(now=1.0)
    d = block.read()
    assert d["gear"] == 0 and not d["visible_mask"] >> shm.OBJ_SHIFTER & 1      # по подразбиране: няма лост
    s.shifter.visible = True
    s.shifter.device_id, s.shifter.device_name = 3, eng._devices[1].name
    eng.step(now=1.1)
    d = block.read()
    assert d["gear"] == 3 and d["visible_mask"] >> shm.OBJ_SHIFTER & 1
    del api.positions[3]                                                        # откачен: лостът прав, без грешка
    eng.step(now=1.2)
    assert block.read()["gear"] == 0


def test_settings_survive_a_restart_and_old_files(tmp_path):
    s = StudioSettings()
    s.shifter.visible, s.shifter.device_name, s.shifter.size = True, "H", {"width": 120.0}
    s.save(tmp_path / "studio.json")
    assert StudioSettings.load(tmp_path / "studio.json").shifter == s.shifter
    assert StudioSettings.from_dict({}).shifter == settings.ShifterSettings()    # studio.json от преди лоста
    assert StudioSettings.from_dict({"shifter": "?"}).shifter == settings.ShifterSettings()


def test_shifter_in_studio(tmp_path, monkeypatch):
    pytest.importorskip("PySide6")
    from PySide6.QtWidgets import QApplication
    from pracing_mr.gui import MainWindow
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path))
    app = QApplication.instance() or QApplication([])
    cfg = StudioSettings()
    api = FakeApi()
    win = MainWindow(cfg, Engine(cfg, block=shm.SharedBlock(), api=api), settings_path=tmp_path / "studio.json")
    try:
        p, tile, data = win.shifter_panel, win.cockpit.tiles["shifter"], settings.data_dir()
        assert not tile.switch.isChecked() and not (data / "shifter.obj").exists()   # който няма лост: нито файл
        tile.switch.setChecked(True)                             # от плочката
        assert cfg.shifter.visible and p.visible_check.isChecked()
        win.refresh_tiles()
        assert "no input" in tile.status.text()
        before = wheel_mesh.read_obj(data / "shifter.obj").vertices
        p.size_spins["width"].setValue(150)
        p.write_model()
        after = wheel_mesh.read_obj(data / "shifter.obj").vertices
        assert np.ptp(after[:, 0]) - np.ptp(before[:, 0]) == pytest.approx(0.045, abs=1e-4)
        p.device_combo.setCurrentIndex(2)                        # 0 = без лост, после устройствата
        assert cfg.shifter.device_id == 3 and cfg.shifter.device_name
        api.buttons[3] = 1 << 6
        win.engine.step()
        p.tick()
        assert p.gear_label.text() == "Gear now: reverse"
        # мястото е на overlay-а: смяна на задната в Studio не го връща назад, и обратното се вижда тук
        shifter.save(shifter.ShifterPlace(x=0.41, yaw_deg=7), settings.shifter_path())
        win.slow_tick()
        assert "410 mm right" in p.place_label.text()
        p.reverse_combo.setCurrentIndex(1)
        got = shifter.load(settings.shifter_path())
        assert (got.x, got.yaw_deg, got.reverse) == (0.41, 7, "left")
    finally:
        win.close()
        app.processEvents()
