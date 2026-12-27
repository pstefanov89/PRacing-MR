"""27.12: бутон боксът: файлът (същият като в C++), моделът на PXN CB1, кутията по размери, 3D файл, картата в Studio."""
import math

import numpy as np
import pytest

from pracing_mr import buttonbox as bb, model_library as ml, settings, shm, wheel_mesh
from pracing_mr.engine import Engine
from pracing_mr.settings import StudioSettings
from test_joystick import FakeApi
from test_shifter import _closed_and_outward


def _size(mesh):
    return np.ptp(mesh.vertices, axis=0) * 1000


def test_file_is_the_same_as_the_layer_writes(tmp_path):
    # същият текст се проверява и в layer/tests/test_layer.cpp
    text = "[button_box]\nposition = -0.34000 -0.06000 0.00000\nyaw = 0.000\npitch = 0.000\nscale = 1.0000\n"
    assert bb.format_place(bb.BoxPlace()) == text and bb.parse_place(text) == bb.BoxPlace()
    got = bb.parse_place("[button_box]\nyaw = 5\nnew_key = a b\nscale = 9\n")
    assert got.yaw_deg == 5 and got.scale == 2.0 and got.x == -0.34
    for bad in ("", "[button_box]\nposition = 1 2\n", "[button_box]\nyaw = nan\n", "[shifter]\nyaw = 1\n"):
        with pytest.raises(ValueError):
            bb.parse_place(bad)


def test_cb1_has_the_size_from_pxn():
    m = bb.ready_mesh(bb.CB1, bb.BoxSize(), 0.0)
    assert _size(m) == pytest.approx([144, 184, 78.5]) and _closed_and_outward(m) > 0
    assert m.vertices.max(0) * 1000 == pytest.approx([72, 92, 39.25])                  # началото е средата
    assert _size(bb.ready_mesh(bb.CB1, bb.BoxSize(), 4.0)) == pytest.approx([152, 192, 86.5])
    # всяко копче е върху лицето: нищо не излиза извън кутията, ENGINE START е горе вдясно
    top = m.vertices[m.vertices[:, 2] > 0.0200]
    assert np.abs(top[:, 0]).max() < 0.072 and np.abs(top[:, 1]).max() < 0.092
    assert len(m.faces) < 5000


def test_simple_box_and_how_it_is_mounted():
    s = bb.BoxSize(200, 100, 40, 20)
    m = bb.ready_mesh(bb.BOX, s, 0.0)
    assert _size(m) == pytest.approx([200, 100, 60]) and _closed_and_outward(m) > 0
    assert _size(bb.ready_mesh(bb.BOX, bb.BoxSize(200, 100, 40, 0), 0.0)) == pytest.approx([200, 100, 40])
    for lo_hi in (0, 1):                                            # всяка позволена мярка
        extreme = bb.BoxSize(**{k: bb.SIZE_LIMITS[k][lo_hi] for k in bb.SIZE_LIMITS})
        assert _closed_and_outward(bb.ready_mesh(bb.BOX, extreme, extreme.margin)) > 0
    cb1 = bb.ready_mesh(bb.CB1, s, 0.0)
    engine = np.array([0.0439, 0.0675])                             # ENGINE START: горе вдясно
    for roll, want in ((90, (-engine[1], engine[0])), (-90, (engine[1], -engine[0])), (180, -engine)):
        r = bb.rolled(cb1, roll)
        assert _closed_and_outward(r) > 0
        near = np.hypot(*(r.vertices[:, :2] - want).T) < 0.0165
        assert r.vertices[near, 2].max() * 1000 == pytest.approx(17 + 7.75, abs=0.1)
    assert bb.size_from_dict({"width": math.nan, "depth": 9999, "height": True}) == bb.BoxSize(depth=300)


def test_a_file_of_the_cb1_and_a_shared_one_give_the_same_box(tmp_path):
    pytest.importorskip("skimage")
    import trimesh
    m = bb.ready_mesh(bb.CB1, bb.BoxSize(), 0.0)
    from pracing_mr import shifter_model as sm
    p = tmp_path / "their.stl"                                      # изправен, z нагоре, в инчове, изместен
    trimesh.Trimesh(m.vertices @ sm.UP["z"] * 39.37 + [5, 1, -2], m.faces, process=False).export(str(p))
    got = bb.import_file(p, bb.ImportOptions(up="z"), 0.0)
    assert _size(got.whole) == pytest.approx([144, 184, 78.5], abs=1) and _size(got.part) == pytest.approx([144, 184, 78.5], abs=2)
    # най-напред е само джойстикът, долу вдясно (капачето стига 29.75 mm, с вокселите малко над 30: затова 33)
    front = got.part.vertices[got.part.vertices[:, 2] > 0.033]
    assert front[:, 0].mean() * 1000 == pytest.approx(36.5, abs=2) and front[:, 1].mean() * 1000 == pytest.approx(-48.3, abs=2)
    bb.write(got, tmp_path)
    other = bb.from_ready(tmp_path / bb.WHOLE, 5.0, 90)             # друг човек: свой ореол и монтиран настрани
    assert _size(other.part) == pytest.approx([194, 154, 88.5], abs=2.5) and _size(other.whole) == pytest.approx(_size(got.whole))


def test_library_and_sharing_have_their_own_kind(tmp_path):
    row = {"id": "a-b", "brand": "B", "model": "M", "obj_sha256": "0" * 64}
    data = {"models": [], "shifters": [], "buttonboxes": [row]}
    assert [e.id for e in ml.parse_index(data, ml.BUTTONBOX)] == ["a-b"] and ml.parse_index(data, ml.SHIFTER) == []
    assert ml.parse_index({"models": [row]}, ml.BUTTONBOX) == []
    p = tmp_path / "m.obj"
    wheel_mesh.write_obj(bb.ready_mesh(bb.CB1, bb.BoxSize(), 0.0), p)
    body = ml.share_payload(p, b"\xff\xd8\xffx", "0.21.0", "PXN", "CB1", kind=ml.BUTTONBOX)
    assert body["kind"] == "buttonbox" and body["size_mm"] == pytest.approx(184, abs=0.5)


def test_button_box_in_studio(tmp_path, monkeypatch):
    pytest.importorskip("PySide6")
    pytest.importorskip("skimage")
    from PySide6.QtWidgets import QApplication
    from pracing_mr.gui import MainWindow
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path))
    app = QApplication.instance() or QApplication([])
    cfg = StudioSettings()
    block = shm.SharedBlock()
    win = MainWindow(cfg, Engine(cfg, block=block, api=FakeApi()), settings_path=tmp_path / "studio.json")
    try:
        p, tile, live = win.buttonbox_panel, win.cockpit.tiles["buttonbox"], settings.data_dir() / bb.PART
        assert p.model == bb.BOX and not tile.switch.isChecked() and not live.exists()     # който няма: нито файл
        cb1 = list(win.devices)
        cb1[0] = type(cb1[0])(**{**cb1[0].__dict__, "name": "PXN-CB1       "})
        p.fill_devices(cb1)                                         # включен CB1: моделът му е избран сам
        assert p.model_combo.currentData() == bb.CB1 and p.size_card.isHidden() and not cfg.buttonbox.model
        tile.switch.setChecked(True)
        assert cfg.buttonbox.visible and cfg.buttonbox.model == bb.CB1
        assert _size(wheel_mesh.read_obj(live)) == pytest.approx([148, 188, 82.5], abs=0.1)
        p.fill_devices([])                                          # изключен: остава
        assert p.model == bb.CB1
        win.engine.step(now=1.0)
        mask = block.read()["visible_mask"]
        assert mask >> shm.OBJ_BUTTONBOX & 1 and not mask >> shm.OBJ_SHIFTER & 1
        p.roll_combo.setCurrentIndex(1)                             # настрани
        p.write_model()
        assert _size(wheel_mesh.read_obj(live)) == pytest.approx([188, 148, 82.5], abs=0.1)
        settings.button_box_path().write_text(bb.format_place(bb.BoxPlace(x=-0.41)), encoding="ascii")
        win.slow_tick()                                             # преместен в overlay-а
        assert "410 mm left" in p.place_label.text()
        dlg = p.on_share()
        assert dlg.windowTitle() == "Share your button box model" and dlg.jpeg
        dlg.close()
        assert _size(wheel_mesh.read_obj(settings.data_dir() / bb.WHOLE)) == pytest.approx([144, 184, 78.5], abs=0.1)
        p.on_file(str(settings.data_dir() / bb.WHOLE))              # файл: изправен, y нагоре
        p.jobs.wait()
        assert not p.file_card.isHidden() and p.model_field.isHidden() and "cannot" not in p.model_label.text()
        assert _size(wheel_mesh.read_obj(live)) == pytest.approx([188, 148, 82.5], abs=2.5)
        p.on_simple()
        p.model_combo.setCurrentIndex(1)
        assert cfg.buttonbox.model == bb.BOX and not p.size_card.isHidden()
        assert [e.brand for e in p.library().installed().values()] == ["My button box"]
        assert StudioSettings.from_dict(cfg.to_dict()).buttonbox == cfg.buttonbox
        assert StudioSettings.from_dict({"buttonbox": "?"}).buttonbox == settings.ButtonBoxSettings()
    finally:
        win.close()
        app.processEvents()
