"""26.12: скоростният лост: файлът (същият като в C++), моделът, предавката от бутоните, картата в Studio."""
import math

import numpy as np
import pytest

from pracing_mr import bindings, settings, shifter, shm, wheel_mesh
from pracing_mr.engine import Engine
from pracing_mr.settings import StudioSettings
from test_joystick import FakeApi


def test_file_is_the_same_as_the_layer_writes(tmp_path):
    # същият текст се проверява и в layer/tests/test_layer.cpp
    assert shifter.format_place(shifter.ShifterPlace()) == (
        "[shifter]\nposition = 0.36000 -0.14000 0.02000\nyaw = 0.000\npitch = 0.000\nscale = 1.0000\n"
        "reverse = right\ntravel_mm = 18.0\ngate_mm = 16.3\n")
    p = shifter.ShifterPlace(0.3, -0.1, 0.05, 12.5, -3.0, 1.1, "left", 15.0, 20.0)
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
    assert size == pytest.approx([89, 106, 130]) and body.vertices[:, 1].max() == 0
    assert lever.vertices[:, 1].max() * 1000 == pytest.approx(142)
    assert np.hypot(lever.vertices[:, 0], lever.vertices[:, 2]).max() * 1000 == pytest.approx(17.5)
    assert _closed_and_outward(body) > 0 and _closed_and_outward(lever) > 0
    fat = shifter.body_mesh(shifter.ShifterSize(margin=5))          # ореолът е от всички страни
    assert (fat.vertices.max(0) - fat.vertices.min(0)) * 1000 == pytest.approx([99, 116, 140])
    for lever_mm in (30, 60, 500):                                  # всяка позволена мярка дава цял лост, отдолу нагоре
        m = shifter.lever_mesh(shifter.ShifterSize(lever=lever_mm))
        assert _closed_and_outward(m) > 0 and np.isfinite(m.vertices).all(), lever_mm


def test_broken_sizes_in_the_settings_fall_back():
    s = shifter.size_from_dict({"width": "x", "depth": math.nan, "lever": 9999, "knob": True, "height": 80, "other": 1})
    d = shifter.ShifterSize()
    assert (s.width, s.depth, s.lever, s.knob, s.height) == (d.width, d.depth, 500, d.knob, 80)
    assert shifter.size_from_dict(None) == d


def test_gear_from_the_buttons():
    # 29.12: вече бутон за всяка предавка (преди: първата и задната, останалите поред)
    plain, back = [1, 2, 3, 4, 5, 6, 7], [7, 6, 5, 4, 3, 2, 1]
    assert [shifter.gear_of(1 << i, plain) for i in range(8)] == [1, 2, 3, 4, 5, 6, 7, 0]
    assert [shifter.gear_of(1 << i, back) for i in range(8)] == [7, 6, 5, 4, 3, 2, 1, 0]    # лостът на потребителя
    assert shifter.gear_of(0, plain) == 0 and shifter.gear_of(1 << 31, [32, 0, 0, 0, 0, 0, 0]) == 1
    assert shifter.gear_of(1 << 5, [1, 2, 3, 4, 5, 0, 7]) == 0                     # без 6-та
    for bad in (None, [1, 2], [1, 2, 3, 4, 5, 6, "7"], [1, 2, 3, 4, 5, 6, 99]):
        assert shifter.gears_from(bad) == plain
    assert shifter.with_found(plain, {1: 7}) == [7, 2, 3, 4, 5, 6, 0]               # бутонът вече е на друга


def test_buttons_of_a_device_that_comes_after_the_wheel_work():
    # 29.12: рецентърът от волана (PE GT2) не стигаше до играта: появява се след базата, а тя вече беше намерена
    s, api = StudioSettings(), FakeApi()
    other = api.positions.pop(3)
    s.steering.device_name = "Simagic Alpha"
    s.buttons["recenter"] = {"device": "Generic", "device_id": 3, "button": 5}
    s.shifter.device_name, s.shifter.device_id = "Generic", 3
    eng = Engine(s, block=shm.SharedBlock(), api=api, clock=lambda: 0.0)
    api.buttons[0] = 1 << 4                                                      # същият бутон на друг уред: не е той
    assert eng.step(now=0.5).connected and eng.state.actions == 0 and eng.state.gear == shifter.GEAR_NONE
    api.positions[3], api.buttons[3] = other, 1 << 4
    eng.step(now=3.0)
    assert eng.state.connected and eng.state.actions == 1 << bindings.NAMES.index("recenter") and eng.state.gear == 5


def test_engine_sends_the_gear_and_the_switch():
    s = StudioSettings()
    block, api = shm.SharedBlock(), FakeApi()
    eng = Engine(s, block=block, api=api, clock=lambda: 0.0)
    api.buttons[3] = 1 << 2
    eng.step(now=1.0)
    d = block.read()
    assert d["gear"] == shifter.GEAR_NONE and not d["visible_mask"] >> shm.OBJ_SHIFTER & 1      # по подразбиране: няма лост
    s.shifter.visible = True
    s.shifter.device_id, s.shifter.device_name = 3, eng._devices[1].name
    eng.step(now=1.1)
    d = block.read()
    assert d["gear"] == 3 and d["visible_mask"] >> shm.OBJ_SHIFTER & 1
    del api.positions[3]                                                        # откачен: лостът прав, без грешка
    eng.step(now=1.2)
    assert block.read()["gear"] == shifter.GEAR_NONE     # 29.12: и без последния наклон (беше 0)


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
        assert np.ptp(after[:, 0]) - np.ptp(before[:, 0]) == pytest.approx(0.061, abs=1e-4)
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
        p.travel_spin.setValue(0)
        p.gate_spin.setValue(25)
        got = shifter.load(settings.shifter_path())
        assert (got.travel_mm, got.gate_mm, got.x) == (0, 25, 0.41)
        p.on_default_movement()
        got = shifter.load(settings.shifter_path())
        assert (got.travel_mm, got.gate_mm, got.x) == (18, 16.3, 0.41)
    finally:
        win.close()
        app.processEvents()


def test_the_finder_takes_one_held_button_for_each_gear():
    f = shifter.Finder({0: 0b100, 3: 0b1}, [1, 2, 7])           # бутон, който стои натиснат, и лост в 3-та
    assert not f.feed(0, {0: 0b100, 3: 0b1}) and not f.feed(9, {0: 0b100, 3: 0b1})
    assert not f.feed(10, {0: 0b100, 3: 1 << 2}) and not f.feed(10.2, {0: 0b100, 3: 0})     # минава през друга
    assert not f.feed(10.3, {0: 0b100, 3: 1 << 4}) and f.feed(10.9, {0: 0b100, 3: 1 << 4})
    assert (f.device, f.found, f.gear) == (3, {1: 5}, 2)
    assert not f.feed(12, {0: 0b110, 3: 1 << 4}) and not f.feed(15, {0: 0b110, 3: 1 << 4})  # чужд бутон, още е на 1-ва
    f.skip()
    assert not f.feed(16, {0: 0, 3: 1 << 10}) and f.feed(16.6, {0: 0, 3: 1 << 10})
    assert f.gear == 0 and f.found == {1: 5, 2: 0, 7: 11} and not f.feed(20, {3: 1})
    one = shifter.Finder({3: 1 << 6}, [1], device=3)            # само една, и лостът вече е в нея
    assert not one.feed(0, {3: 1 << 6}) and one.feed(1, {3: 1 << 6}) and one.found == {1: 7}


def test_gears_are_set_one_by_one_in_any_order_of_buttons(tmp_path, monkeypatch):
    # 29.12 (потребителят): „моя шифтър бутоните са на обратно, трябва меню да вкараш всяка една предавка“
    pytest.importorskip("PySide6")
    from PySide6.QtWidgets import QApplication
    from pracing_mr.gui import MainWindow
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path))
    app = QApplication.instance() or QApplication([])
    cfg, api = StudioSettings(), FakeApi()
    win = MainWindow(cfg, Engine(cfg, block=shm.SharedBlock(), api=api), settings_path=tmp_path / "studio.json")
    try:
        p = win.shifter_panel
        clock = [0.0]
        monkeypatch.setattr("pracing_mr.shifter_panel.time.monotonic", lambda: clock[0])

        def put(button):
            api.buttons[3] = 1 << (button - 1)
            for _ in range(2):
                p.tick()
                clock[0] += 1

        assert "No shifter chosen" in p.find_label.text()
        p.on_find()
        put(4)
        p.on_find()                                              # отказ: нищо не е сменено
        assert cfg.shifter.gears == [1, 2, 3, 4, 5, 6, 7] and not cfg.shifter.device_name and p.finder is None
        api.buttons[3] = 0
        p.on_find()
        for name, button in zip(shifter.GEAR_NAMES, (7, 6, 5, 4, 3, 2, 1)):
            assert name.lower() in p.find_label.text().lower()
            put(button)
        assert (cfg.shifter.device_id, cfg.shifter.gears) == (3, [7, 6, 5, 4, 3, 2, 1])
        assert p.finder is None and "Done" in p.find_label.text() and p.device_combo.currentData()[0] == 3
        assert [s.value() for s in p.gear_spins] == [7, 6, 5, 4, 3, 2, 1]
        win.engine.step()
        p.tick()
        assert p.gear_label.text() == "Gear now: reverse"
        p.set_buttons[0].click()                                 # само 1-ва наново
        put(9)
        assert cfg.shifter.gears == [9, 6, 5, 4, 3, 2, 1] and p.finder is None
        p.gear_spins[5].setValue(0)                              # и на ръка
        assert cfg.shifter.gears == [9, 6, 5, 4, 3, 0, 1]
    finally:
        win.close()
        app.processEvents()


# --- готов 3D модел и споделяне (като при волана) ---

def _export(tmp_path, scale=1.0, up="z", turn=0.0, extra=None):
    """Моделът по размери като чужд файл: други единици, друга ос нагоре, завъртян, изместен."""
    import trimesh
    from pracing_mr import shifter_model as sm
    m = shifter.both_meshes(shifter.ShifterSize(margin=0))
    v, f = m.vertices, m.faces
    if extra is not None:
        v, f = np.vstack([v, extra.vertices]), np.vstack([f, np.asarray(extra.faces) + len(v)])
    a = math.radians(turn)
    v = v @ np.array([[math.cos(a), 0, math.sin(a)], [0, 1, 0], [-math.sin(a), 0, math.cos(a)]])   # обратното на place()
    v = v @ sm.UP[up] * scale + [3.0, -7.0, 1.0]
    p = tmp_path / "their.stl"
    trimesh.Trimesh(v, f, process=False).export(str(p))
    return p


@pytest.mark.parametrize("scale,up,turn", [(1000, "z", 0), (1, "y", 90), (39.37, "-x", 35)])
def test_file_in_any_units_and_axes_becomes_the_same_shifter(tmp_path, scale, up, turn):
    pytest.importorskip("skimage")
    from pracing_mr import shifter_model as sm
    p = _export(tmp_path, scale, up, turn)
    got = sm.import_file(p, sm.ImportOptions(up=up, turn_deg=turn), 0.0)
    want = shifter.ShifterSize(margin=0)
    b, l = got.body.vertices * 1000, got.lever.vertices * 1000
    assert np.ptp(b, axis=0) == pytest.approx([want.width, want.height, want.base], abs=2.5)
    assert b[:, 1].max() == pytest.approx(0, abs=1.5) and l[:, 1].max() == pytest.approx(want.lever, abs=1.5)
    assert l[:, 1].min() == pytest.approx(-sm.ROD_MM, abs=2)                       # продължава в кутията
    assert np.abs((l.max(0) + l.min(0))[[0, 2]] / 2).max() < 1.5                   # оста на лоста е в нулата
    assert np.hypot(l[:, 0], l[:, 2]).max() == pytest.approx(want.knob / 2, abs=1.5)


def test_what_is_above_the_box_but_not_the_lever_stays_with_the_box(tmp_path):
    pytest.importorskip("skimage")
    import trimesh
    from pracing_mr import shifter_model as sm
    screw = trimesh.creation.box(extents=[0.008, 0.012, 0.008], transform=trimesh.transformations.translation_matrix([0.035, 0.002, 0.035]))
    got = sm.import_file(_export(tmp_path, 1000, extra=screw), sm.ImportOptions(), 0.0)
    assert got.body.vertices[:, 1].max() * 1000 == pytest.approx(8, abs=1.5)
    assert np.hypot(got.lever.vertices[:, 0], got.lever.vertices[:, 2]).max() * 1000 < 20


def test_shared_file_gives_the_same_parts_and_my_margin_stays_here(tmp_path):
    pytest.importorskip("skimage")
    from pracing_mr import shifter_model as sm
    first = sm.import_file(_export(tmp_path, 1000), sm.ImportOptions(), 6.0)
    sm.write(first, tmp_path)
    other = sm.from_ready(tmp_path / "shifter_model.obj", 0.0)                     # друг човек, без ореол
    assert np.ptp(first.whole.vertices[:, 0]) * 1000 == pytest.approx(89, abs=2)
    assert np.ptp(first.body.vertices[:, 0]) * 1000 == pytest.approx(101, abs=2.5)
    assert np.ptp(other.body.vertices[:, 0]) * 1000 == pytest.approx(89, abs=2)
    assert other.lever.vertices[:, 1].max() * 1000 == pytest.approx(142, abs=2)


def test_wrong_files_say_what_is_wrong(tmp_path):
    from pracing_mr import shifter_model as sm
    p = _export(tmp_path, 1000)
    with pytest.raises(ValueError, match="lower than the whole"):
        sm.import_file(p, sm.ImportOptions(height_mm=100, box_mm=100), 0)
    flat = tmp_path / "flat.obj"
    flat.write_text("v 0 0 0\nv 1 0 0\nv 0 1 0\nf 1 2 3\n")
    with pytest.raises(ValueError):
        sm.import_file(flat, sm.ImportOptions(up="z"), 0)


def test_library_keeps_wheels_and_shifters_apart(tmp_path):
    from pracing_mr import model_library as ml
    row = {"id": "a-b", "brand": "B", "model": "M", "obj_sha256": "0" * 64}
    data = {"models": [row], "shifters": [{**row, "id": "c-d"}]}
    assert [e.id for e in ml.parse_index(data)] == ["a-b"] and [e.id for e in ml.parse_index(data, ml.SHIFTER)] == ["c-d"]
    assert ml.parse_index({"models": [row]}, ml.SHIFTER) == []                     # списък отпреди лостовете
    p = tmp_path / "m.obj"
    wheel_mesh.write_obj(shifter.both_meshes(shifter.ShifterSize(margin=0)), p)
    body = ml.share_payload(p, b"\xff\xd8\xffx", "0.21.0", "DIY", "H", kind=ml.SHIFTER)
    assert body["kind"] == "shifter" and body["size_mm"] == pytest.approx(248, abs=0.5)
    lib = ml.Library(tmp_path / "lib", kind=ml.SHIFTER)
    e = lib.keep(p)
    assert e.brand == "My shifter" and lib.find(p) == e.id


def test_shifter_model_in_studio(tmp_path, monkeypatch):
    pytest.importorskip("PySide6")
    pytest.importorskip("skimage")
    from PySide6.QtWidgets import QApplication
    from pracing_mr import model_library as ml
    from pracing_mr.gui import MainWindow
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path))
    app = QApplication.instance() or QApplication([])
    cfg = StudioSettings()
    win = MainWindow(cfg, Engine(cfg, block=shm.SharedBlock(), api=FakeApi()), settings_path=tmp_path / "studio.json")
    try:
        p, data = win.shifter_panel, settings.data_dir()
        win.cockpit.tiles["shifter"].switch.setChecked(True)
        simple = (data / "shifter.obj").read_bytes()
        assert p.file_card.isHidden() and not p.size_card.isHidden()
        p.on_file(str(_export(tmp_path, 1000)))
        p.jobs.wait()
        mine = (data / "shifter.obj").read_bytes()
        assert mine != simple and not p.file_card.isHidden() and p.size_card.isHidden()
        # счупен файл: казва го, а в играта остава последният добър
        bad = tmp_path / "bad.stl"
        bad.write_text("nothing")
        p.on_file(str(bad))
        p.jobs.wait()
        assert "cannot be loaded" in p.model_label.text() and (data / "shifter.obj").read_bytes() == mine
        p.on_file(str(_export(tmp_path, 1000)))
        p.jobs.wait()
        dlg = p.on_library(sync=False)      # 29.12: същият прозорец като на волана: и моят в играта, и готовият
        assert [dlg.list.item(i).text().split("\n")[0] for i in range(dlg.list.count())][0] == "Simple box and lever"
        assert dlg.selected_id() == dlg.current == p.library().find(data / p.WHOLE)   # вече е запазен в списъка
        dlg.close()
        # споделен модел: моят остава в списъка като „My shifter“ и се връща
        lib = p.library()
        lib.add_own(ml.IN_GAME, data / p.WHOLE, "x")
        dlg = p.on_share(ml.IN_GAME if ml.IN_GAME in lib.own else next(iter(lib.stored())), lib)
        assert dlg.kind is ml.SHIFTER and dlg.windowTitle() == "Share your shifter model" and dlg.jpeg
        dlg.close()
        own = next(iter(lib.stored().values()))      # запазен сам при избора на друг файл
        p.load_from_list(lib, own.id)
        p.jobs.wait()
        assert cfg.shifter.ready and p.file_card.isHidden()
        p.margin_spin.setValue(8)
        p.write_timer.stop()
        p.write_model()
        p.jobs.wait()
        wide = wheel_mesh.read_obj(data / "shifter.obj").vertices[:, 0]
        assert np.ptp(wide) * 1000 == pytest.approx(89 + 16, abs=3)
        p.load_from_list(lib, "ready-shifter")
        assert not cfg.shifter.path and not p.size_card.isHidden()
        assert [e.brand for e in lib.stored().values()] == ["My shifter"]       # не се трупа втори път
        again = StudioSettings.from_dict(cfg.to_dict())
        assert again.shifter == cfg.shifter
    finally:
        win.close()
        app.processEvents()
