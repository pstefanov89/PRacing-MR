"""23.12 (потребителят): новият файл сам дава диаметъра си, а всеки волан помни настройките и мащаба си. Поводът:
Neo GT (301 мм) излезе с 330 от стария волан, намален беше на 93 % в играта, а после и старият остана с 93 %."""
import json

import numpy as np
import pytest

from test_gui import window  # noqa: F401

from pracing_mr import model_history, model_import, placement, settings, wheel_mesh
from pracing_mr.settings import ModelSettings, StudioSettings


def wheel_file(path, diameter: float, unit_mm: float = 1.0):
    """Рим с външен диаметър diameter мм, записан в единици по unit_mm."""
    import trimesh
    r = diameter / unit_mm / 2
    trimesh.creation.torus(major_radius=r * 0.9, minor_radius=r * 0.1).export(path)
    return str(path)


def choose(window, path):  # noqa: F811
    window.choose_model(path)
    assert window.poll_preview(wait=True)


@pytest.mark.parametrize("diameter, unit_mm, want", [
    (301, 1.0, 301), (280, 10.0, 280), (330, 1000.0, 330),   # мм, см, м
    (301, 25.4, None), (301, 150.0, None), (900, 1.0, None),  # инчове, скан без мерки, не е волан
])
def test_size_from_the_file(tmp_path, diameter, unit_mm, want):
    V, F = model_import.load(wheel_file(tmp_path / "w.obj", diameter, unit_mm))
    for opt in (model_import.ImportOptions(), model_import.ImportOptions(size_mm=250, auto_orient=False)):
        got = model_import.guess_size(V, F, opt)
        assert got == want or got == pytest.approx(want, abs=0.5)


def test_new_file_takes_its_diameter_and_a_known_one_its_settings(window, tmp_path):  # noqa: F811
    a, b = wheel_file(tmp_path / "a.obj", 300), wheel_file(tmp_path / "b.obj", 270)
    choose(window, a)
    assert window.size_spin.value() == pytest.approx(300, abs=0.5) and "Diameter from the file" in window.model_state.text()
    mesh = wheel_mesh.read_obj(model_history.default_files().new_obj)
    # прегледът вече е с този диаметър (+ ореолът 2 мм от всяка страна), не с 330
    assert np.ptp(mesh.vertices[:, 0]) * 1000 == pytest.approx(304, abs=2.5) and window._build is None
    window.size_spin.setValue(296)
    window.margin_spin.setValue(0)
    window.rotate_spin.setValue(5)
    choose(window, b)
    assert window.size_spin.value() == pytest.approx(270, abs=0.5)
    assert window.margin_spin.value() == 2 and window.rotate_spin.value() == 0       # не от предишния волан
    choose(window, a)
    assert (window.size_spin.value(), window.margin_spin.value(), window.rotate_spin.value()) == (296, 0, 5)
    window.save_settings()                                                            # и след нов старт
    again = StudioSettings.load(window.settings_path)
    assert again.recall_model(a)[0].size_mm == 296 and again.recall_model(str(tmp_path / "other.obj")) is None


def test_file_without_a_size_asks_and_what_you_type_wins(window, tmp_path):  # noqa: F811
    choose(window, wheel_file(tmp_path / "scan.obj", 301, 150.0))
    assert "does not say its size" in window.model_state.text() and window.size_spin.value() == 330
    window.choose_model(wheel_file(tmp_path / "c.obj", 280))
    window.size_spin.setValue(290)                    # докато се зарежда
    window.poll_preview(wait=True)
    assert window.size_spin.value() == 290


def test_model_size_in_the_game_goes_with_the_wheel(window, tmp_path):  # noqa: F811
    a, b = wheel_file(tmp_path / "a.obj", 300), wheel_file(tmp_path / "b.obj", 270)
    pose = settings.wheel_pose_path()

    def scale():
        return placement.load(pose).scale

    placement.save(placement.WheelPlacement(0.1, 1.0, -0.4, 3.0, -15.0), pose)
    choose(window, a)
    assert window.on_save_model()
    placement.save(placement.WheelPlacement(0.1, 1.0, -0.4, 3.0, -15.0, 0.93), pose)   # от overlay-а
    window.smooth_spin.setValue(50)
    assert window.on_save_model() and scale() == pytest.approx(0.93)                   # същият волан: остава
    choose(window, b)
    assert scale() == pytest.approx(0.93)                                              # само преглед: играта не се пипа
    assert window.on_save_model() and scale() == 1.0
    p = placement.load(pose)
    assert (p.x, p.y, p.z, p.pitch_deg) == (0.1, 1.0, -0.4, -15.0)                     # мястото не мърда
    choose(window, a)
    assert window.on_save_model() and scale() == pytest.approx(0.93)
    assert window.on_previous_model() == "preview" and scale() == pytest.approx(0.93)     # 27.12: в играта - чак със Save
    assert window.on_save_model() and scale() == 1.0
    assert window.size_spin.value() == pytest.approx(270, abs=0.5)


@pytest.mark.parametrize("in_game", [True, False])
def test_old_wrong_diameter_is_offered_from_the_file(window, tmp_path, in_game):  # noqa: F811
    """27.12: Neo GT (301 мм) беше внесен с 330 от предишния волан и смален до 93 % в играта; файлът се помни с 330."""
    pose = settings.wheel_pose_path()
    placement.save(placement.WheelPlacement(0.1, 1.0, -0.4), pose)
    neo, other = wheel_file(tmp_path / "neo.obj", 301), wheel_file(tmp_path / "other.obj", 270)
    choose(window, neo)
    window.size_spin.setValue(330)
    assert window.on_save_model()
    placement.save(placement.WheelPlacement(0.1, 1.0, -0.4, scale=0.93), pose)
    if not in_game:
        choose(window, other)
        window.poll_file_size(wait=True)
        assert window.file_size_row.isHidden() and window.on_save_model()     # нов файл: няма разлика
    window.choose_model(str(neo))               # в играта е същият: няма какво да се строи, но разликата пак се казва
    window.poll_preview(wait=True)
    window.poll_file_size(wait=True)
    assert window.size_spin.value() == 330 and not window.file_size_row.isHidden()
    assert "301" in window.file_size_button.text()
    window.on_file_size()
    assert window.size_spin.value() == pytest.approx(301, abs=0.5) and window.file_size_row.isHidden()
    assert window.on_save_model() and placement.load(pose).scale == 1.0
    choose(window, other)
    choose(window, neo)                                                          # вече е верен: не пита пак
    window.poll_file_size(wait=True)
    assert window.size_spin.value() == pytest.approx(301, abs=0.5) and window.file_size_row.isHidden()


@pytest.mark.parametrize("way", ["previous", "list"])
def test_wrong_diameter_is_offered_however_it_is_loaded(window, tmp_path, way):  # noqa: F811
    pose = settings.wheel_pose_path()
    placement.save(placement.WheelPlacement(0.1, 1.0, -0.4), pose)
    neo, other = wheel_file(tmp_path / "neo.obj", 301), wheel_file(tmp_path / "other.obj", 270)
    choose(window, neo)
    window.size_spin.setValue(330)
    assert window.on_save_model()
    placement.save(placement.WheelPlacement(0.1, 1.0, -0.4, scale=0.93), pose)
    choose(window, other)
    assert window.on_save_model()
    if way == "previous":
        assert window.on_previous_model() == "preview"
    else:
        assert window.load_library_model(window.my_models(), "before-it")
    window.poll_file_size(wait=True)
    assert not window.file_size_row.isHidden() and "301" in window.file_size_button.text()
    window.on_file_size()
    assert window.size_spin.value() == pytest.approx(301, abs=0.5) and window.file_size_row.isHidden()
    assert window.on_save_model() and placement.load(pose).scale == 1.0
    width = np.ptp(wheel_mesh.read_obj(model_history.default_files().obj).vertices[:, 0]) * 1000
    assert width == pytest.approx(301 + 2 * window.margin_spin.value(), abs=2.5)
    window.poll_file_size(wait=True)
    assert window.file_size_row.isHidden()


@pytest.mark.parametrize("save, twice", [(True, False), (False, False), (True, True)])
def test_fixed_diameter_is_fixed_in_the_list_too(window, tmp_path, save, twice):  # noqa: F811
    """27.12 (потребителят): след бутона следващият Load от списъка пак казваше, че размерът е грешен."""
    from dataclasses import asdict
    from pracing_mr import model_library
    neo, other = wheel_file(tmp_path / "neo.obj", 301), wheel_file(tmp_path / "other.obj", 270)
    files, lib = model_history.default_files(), model_library.Library()
    if twice:                                   # както при потребителя: верният вече е в списъка до сбъркания
        choose(window, neo)
        assert window.on_save_model()
        lib.keep(files.obj, source=asdict(window.cfg.model_live))
    choose(window, neo) if not twice else None
    window.size_spin.setValue(330)
    assert window.on_save_model()
    wrong = lib.keep(files.obj, source=asdict(window.cfg.model_live))
    lib.set_label(lib.installed()[wrong.id], brand="Simagic", model="Neo GT", note="n")
    choose(window, other)
    assert window.on_save_model()
    assert window.load_library_model(lib, wrong.id)
    window.poll_file_size(wait=True)
    assert not window.file_size_row.isHidden()
    window.on_file_size()
    if save:
        assert window.on_save_model()
    else:
        window.start_preview()
        while window._build is not None:
            window.poll_preview(wait=True)
    mine = [e for e in lib.installed().values() if e.title == "Simagic Neo GT"]
    assert len(mine) == 1 and mine[0].note == "n" and mine[0].size_mm == pytest.approx(305, abs=2.5)   # + ореолът 2 мм
    assert not [e for e in lib.stored().values() if e.size_mm > 320]
    window.on_revert_model()
    window.load_library_model(lib, mine[0].id)
    window.poll_file_size(wait=True)
    assert window.file_size_row.isHidden()


def test_other_diameter_can_be_kept(window, tmp_path):  # noqa: F811
    """27.12 (потребителят): който нарочно е сложил друг размер, да може да махне подсказката; помни се."""
    neo, other = wheel_file(tmp_path / "neo.obj", 301), wheel_file(tmp_path / "other.obj", 270)
    choose(window, neo)
    window.size_spin.setValue(330)
    assert window.on_save_model()
    choose(window, other)
    assert window.on_save_model() and window.on_previous_model() == "preview"
    window.poll_file_size(wait=True)
    assert not window.file_size_row.isHidden() and window.keep_size_button.text() == "Keep 330 mm"
    window.on_keep_size()
    assert window.file_size_row.isHidden() and window.size_spin.value() == 330
    for load in (lambda: window.choose_model(str(neo)), window.on_previous_model,
                 lambda: window.load_library_model(window.my_models(), "before-it")):
        window.on_revert_model()
        load()
        window.poll_file_size(wait=True)
        window.poll_preview(wait=True)
        assert window.file_size_row.isHidden() and window.size_spin.value() == pytest.approx(330, abs=7)   # измерено 335.2: + ореолът 2 мм
    window.save_settings()
    assert StudioSettings.load(window.settings_path).keep_size == window.cfg.keep_size != []
    assert StudioSettings.from_dict({"keep_size": 5}).keep_size == []


def test_previous_model_without_revert_first(window, tmp_path):  # noqa: F811
    """27.12 (потребителят): след промяна на оста „Previous model“ изчезваше до Revert."""
    a, b = wheel_file(tmp_path / "a.obj", 300), wheel_file(tmp_path / "b.obj", 270)
    for f in (a, b):
        choose(window, f)
        assert window.on_save_model()
    files = model_history.default_files()
    for ready in (False, True):                     # промяната още се строи; прегледът вече е готов
        live, prev = files.obj.read_bytes(), files.prev_obj.read_bytes()
        window.axis_x_spin.setValue(window.axis_x_spin.value() + 7)
        if ready:
            window.start_preview()
            window.poll_preview(wait=True)
            assert files.has_new()
        window.refresh_model_buttons()
        assert window.previous_model_button.isEnabled()
        assert window.on_previous_model() == "preview"
        assert (files.obj.read_bytes(), files.prev_obj.read_bytes()) == (live, prev)      # играта не се пипа
        assert window.on_previous_model() == "reverted" and not files.has_new()           # второ натискане: обратно
        assert not window.model_dirty() and files.obj.read_bytes() == live
        assert window.on_previous_model() == "preview" and window.on_save_model()
        assert (files.obj.read_bytes(), files.prev_obj.read_bytes()) == (prev, live)
        assert not files.has_new() and not window.model_dirty() and not window.preview_timer.isActive()
        assert window.axis_x_spin.value() == 0


def test_previous_model_without_its_source_file(window, tmp_path):  # noqa: F811
    a, b = wheel_file(tmp_path / "a.obj", 300), wheel_file(tmp_path / "b.obj", 270)
    for f in (a, b):
        choose(window, f)
        assert window.on_save_model()
    files = model_history.default_files()
    prev, live = files.prev_obj.read_bytes(), files.obj.read_bytes()
    (tmp_path / "a.obj").unlink()
    assert window.on_previous_model() == "preview" and files.obj.read_bytes() == live
    assert window.save_model_button.isEnabled() and window.on_save_model() and files.obj.read_bytes() == prev


def test_shared_model_has_no_personal_settings(window, tmp_path):  # noqa: F811
    from pracing_mr import model_library
    choose(window, wheel_file(tmp_path / "a.obj", 300))
    window.margin_spin.setValue(8)
    assert window.on_save_model()
    live = model_history.default_files().obj
    out = window.obj_to_share(live, window.cfg.model_live)
    width = [np.ptp(wheel_mesh.read_obj(p).vertices[:, 0]) * 1000 for p in (live, out)]
    assert width[0] == pytest.approx(316, abs=2.5) and width[1] == pytest.approx(300, abs=2.5)
    body = model_library.share_payload(out, b"\xff\xd8\xff" + b"0" * 50, "0.22.0", "Test", "Wheel")
    text = json.dumps({k: v for k, v in body.items() if k not in ("obj_gz", "photo_jpg")})
    assert "margin" not in text and "a.obj" not in text and str(tmp_path.name) not in text and "scale" not in text
    window.margin_spin.setValue(0)
    window.inner_spin.setValue(0)
    assert window.on_save_model() and window.obj_to_share(live, window.cfg.model_live) == live


def test_memory_survives_bad_data():
    c = StudioSettings.from_dict({"model_memory": {"x": 5}})
    assert c.recall_model("x") is None and c.recall_model("") is None
    c.model_memory[c._model_key("y")] = {"settings": {"size_mm": 280, "old_field": 1}, "scale": 9}
    assert c.recall_model("y") == (ModelSettings(path="y", size_mm=280), 1.0)
    for i in range(60):
        c.remember_model(ModelSettings(path=f"m{i}"))
    assert len(c.model_memory) == 40 and c.recall_model("m59") and not c.recall_model("m3")
