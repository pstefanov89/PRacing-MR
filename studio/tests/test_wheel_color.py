"""Цветовете за рисувания волан (31.12): от файла на човека, поставени точно върху wheel.obj."""
import numpy as np
import pytest

trimesh = pytest.importorskip("trimesh")
pytest.importorskip("scipy")
pytest.importorskip("skimage")

from PIL import Image  # noqa: E402
from trimesh.visual import TextureVisuals  # noqa: E402
from trimesh.visual.material import PBRMaterial  # noqa: E402

from pracing_mr import model_history, settings, wheel_color  # noqa: E402
from pracing_mr import model_import as mi  # noqa: E402

RED, BLUE = (200, 30, 40), (20, 60, 220)


@pytest.fixture
def data(tmp_path, monkeypatch):
    monkeypatch.setattr(settings, "data_dir", lambda: tmp_path / "data")
    (tmp_path / "data").mkdir()
    return tmp_path / "data"


def linear(rgb):
    c = np.array(rgb) / 255
    return [*np.round(255 * np.where(c <= 0.04045, c / 12.92, ((c + 0.055) / 1.055) ** 2.4)).astype(int), 255]


def wheel_glb(path, texture=False):
    """Червен рим и синьо копче горе вляво, в метри, преместени и по-големи."""
    rim = trimesh.creation.torus(major_radius=0.15, minor_radius=0.015)
    knob = trimesh.creation.box(extents=[0.02, 0.02, 0.02])
    knob.apply_translation([-0.05, 0.06, 0.0])
    scene = trimesh.Scene()
    for name, m, rgb in (("rim", rim, RED), ("knob", knob, BLUE)):
        if texture:
            mat = PBRMaterial(baseColorTexture=Image.new("RGB", (8, 8), rgb), roughnessFactor=0.2)
        else:
            mat = PBRMaterial(baseColorFactor=linear(rgb), roughnessFactor=0.2)
        m.visual = TextureVisuals(uv=np.full((len(m.vertices), 2), 0.5), material=mat)
        m.apply_translation([1.0, 2.0, 3.0])
        scene.add_geometry(m, geom_name=name, node_name=name)
    scene.export(path)
    return path


def is_colour(cols, rgb):
    return (np.abs(cols[:, 0, :3].astype(int) - rgb).max(axis=1) <= 4)


@pytest.mark.parametrize("texture", [False, True])
def test_colours_land_on_the_model(data, tmp_path, texture):
    f = wheel_glb(tmp_path / "w.glb", texture)
    out = data / "wheel_new.obj"
    res = mi.Importer().run(f, mi.ImportOptions(auto_orient=False, axis_x_mm=3.0), out)
    assert res.colors and res.text().endswith("in colour")
    tris, cols = wheel_color.read(wheel_color.path_for(out))
    knob = tris[is_colour(cols, BLUE)].reshape(-1, 3)
    assert len(knob) == 36 and is_colour(cols, RED).sum() == len(tris) - 12
    assert knob.mean(axis=0) * 1000 == pytest.approx([-53, 60, -15], abs=1.0)      # оста е на 3 мм надясно
    assert (cols[..., 3] == 204).all()                                              # блясъкът = 1 - roughness
    lo, hi = tris.reshape(-1, 3).min(axis=0), tris.reshape(-1, 3).max(axis=0)
    grown = res.mesh.vertices.max(axis=0)
    assert hi[0] <= grown[0] and grown[0] - hi[0] < 0.004 and (hi - lo)[0] == pytest.approx(0.33, abs=0.002)
    # Save само мести файла: цветовете се намират пак
    files = model_history.ModelFiles(data / "wheel.obj", data / "wheel_pose.ini")
    was = wheel_color.path_for(out)
    assert files.apply() and wheel_color.path_for(files.obj) == was and was.exists()


def test_colours_stay_when_the_finished_model_is_edited(data, tmp_path):
    first = data / "a.obj"
    mi.Importer().run(wheel_glb(tmp_path / "w.glb"), mi.ImportOptions(auto_orient=False), first)
    again = data / "b.obj"
    res = mi.Importer().run(first, mi.ImportOptions(size_mm=165, margin_mm=0, smooth_mm=0, auto_orient=False), again)
    tris, cols = wheel_color.read(wheel_color.path_for(again))
    assert res.colors and is_colour(cols, BLUE).sum() == 12
    assert np.ptp(tris.reshape(-1, 3)[:, 0]) == pytest.approx(0.163, abs=0.004)       # наполовина, заедно с модела


def test_file_without_colours(data, tmp_path):
    m = trimesh.creation.torus(major_radius=0.15, minor_radius=0.015)
    m.export(tmp_path / "w.stl")
    res = mi.Importer().run(tmp_path / "w.stl", mi.ImportOptions(auto_orient=False), data / "wheel.obj")
    assert not res.colors and "colour" not in res.text() and not wheel_color.folder().exists()


def test_broken_colours_do_not_stop_the_import(data, tmp_path, monkeypatch):
    monkeypatch.setattr(wheel_color, "from_file", lambda _p: 1 / 0)
    res = mi.Importer().run(wheel_glb(tmp_path / "w.glb"), mi.ImportOptions(auto_orient=False), data / "wheel.obj")
    assert not res.colors and (data / "wheel.obj").exists()


def test_big_scan_keeps_colours_with_fewer_triangles(monkeypatch):
    m = trimesh.creation.icosphere(subdivisions=5, radius=0.1)
    tris = np.asarray(m.vertices)[m.faces]
    cols = np.full((len(tris), 3, 4), (*RED, 90), np.uint8)
    cols[tris[..., 0] > 0] = (*BLUE, 90)
    monkeypatch.setattr(wheel_color, "MAX_FACES", 4000)
    t, c = wheel_color.fewer(tris, cols)
    assert 500 < len(t) <= 4000
    far = np.abs(t[..., 0]) > 0.02
    assert (c[far & (t[..., 0] > 0)][:, :3] == BLUE).all() and (c[far & (t[..., 0] < 0)][:, :3] == RED).all()


def test_old_previews_are_removed_but_not_the_models_in_use(data):
    import os
    (data / "wheel.obj").write_text("v 0 0 0\n")
    t, c = np.zeros((1, 3, 3)), np.zeros((1, 3, 4), np.uint8)
    mine = wheel_color.path_for(data / "wheel.obj")
    for i, p in enumerate([mine, *(wheel_color.folder() / f"{i:08x}.bin" for i in range(20))]):
        wheel_color.write(t, c, p)
        os.utime(p, (1000 + i, 1000 + i))
    wheel_color.prune()
    left = set(wheel_color.folder().glob("*.bin"))
    assert mine in left and len(left) == wheel_color.KEEP + 1
    mine.write_bytes(b"broken")
    assert wheel_color.read(mine) is None


def test_amount_is_one_line_in_the_overlay_file(data):
    f = wheel_color.overlay_path()
    assert wheel_color.load_amount() == 0.0
    wheel_color.save_amount(0.35)
    assert f.read_text() == "[overlay]\nwheel_picture = 0.35\n"
    f.write_text("[overlay]\nx = 0.100\nwheel_picture = 0.35\nhands_behind = 0.0150\n")
    wheel_color.save_amount(1.0)
    assert wheel_color.load_amount() == 1.0
    assert sorted(f.read_text().split("\n")[1:-1]) == ["hands_behind = 0.0150", "wheel_picture = 1.00", "x = 0.100"]
    f.write_text("[overlay]\nwheel_picture = nan\n")
    assert wheel_color.load_amount() == 0.0


def test_preview_data_is_smooth_but_keeps_edges():
    from pracing_mr import mesh_gl
    box = trimesh.creation.box(extents=[0.1, 0.1, 0.1])
    ball = trimesh.creation.icosphere(subdivisions=3, radius=0.1)
    for m, smooth in ((box, False), (ball, True)):
        t = np.asarray(m.vertices)[m.faces]
        d = mesh_gl.picture_data(t, np.full((len(t), 3, 4), (255, 0, 51, 9), np.uint8))
        assert d.shape == (3 * len(t), 9) and np.allclose(d[:, 6:], [1, 0, 0.2])
        expect = d[:, :3] / 0.1 if smooth else np.repeat(m.face_normals, 3, axis=0)
        assert np.abs(d[:, 3:6] - expect).max() < (0.03 if smooth else 1e-6)
