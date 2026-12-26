"""Внасяне на готов модел (10.12): произволни оси, мащаб и място -> моделът за слоя (размер, лице, ореол, оста)."""
import numpy as np
import pytest

trimesh = pytest.importorskip("trimesh")
pytest.importorskip("scipy")
pytest.importorskip("skimage")

from pracing_mr import model_import as mi  # noqa: E402
from pracing_mr import wheel_mesh  # noqa: E402

R_RIM, RIM_R = 150.0, 15.0          # мм: външният диаметър 330


def wheel():
    """Рим (тор), спица надолу и хъб с бърза връзка 90 мм назад (-z); лицето е към +z."""
    rim = trimesh.creation.torus(major_radius=R_RIM, minor_radius=RIM_R)
    spoke = trimesh.creation.box(extents=[30, R_RIM, 12])
    spoke.apply_translation([0, -R_RIM / 2, 0])
    hub = trimesh.creation.cylinder(radius=35, height=90)
    hub.apply_translation([0, 0, -45 + 6])
    return trimesh.util.concatenate([rim, spoke, hub])


def placed(m, scale, seed):
    """Друга програма: метри/сантиметри, завъртян и изместен."""
    m = m.copy()
    m.apply_scale(scale)
    rng = np.random.default_rng(seed)
    T = trimesh.transformations.random_rotation_matrix(rng.random(3))
    T[:3, 3] = rng.normal(size=3) * 5 * scale * 100
    m.apply_transform(T)
    return m


def run(tmp_path, m, **kw):
    f = tmp_path / "w.obj"
    m.export(f)
    return mi.build(*mi.load(f), mi.ImportOptions(**kw))


def radius_mm(res):
    v = res.mesh.vertices * 1000
    return np.hypot(v[:, 0], v[:, 1]).max()


@pytest.mark.parametrize("scale,seed", [(0.001, 1), (0.1, 2), (1.0, 3)])
def test_any_axes_and_units_become_the_wheel(tmp_path, scale, seed):
    res = run(tmp_path, placed(wheel(), scale, seed), margin_mm=0, smooth_mm=0.5)
    assert abs(res.scale - 1.0 / scale) / (1.0 / scale) < 0.03
    v = res.mesh.vertices * 1000
    # диаметърът е въведеният (кубчетата и изглаждането: до 2 мм)
    assert abs(2 * radius_mm(res) - 330) < 4
    # лицето на z = 0, хъбът отзад: най-далечното е в средата (бързата връзка), не на рима
    assert abs(v[:, 2].max()) < 2 and abs(res.depth_mm - (90 - 6 + RIM_R)) < 4
    deep = v[v[:, 2] < -40]
    assert len(deep) and np.hypot(deep[:, 0], deep[:, 1]).max() < 40
    # спицата е долу (y < 0): автоматичното завъртане не я обръща нагоре, когато файлът е в правилните оси
    # (тук осите са случайни, затова само: има я и е от едната страна)
    assert 20_000 < len(res.mesh.faces) < 400_000


def spoke_of(v):
    """Върховете между хъба и рима (лицето на рима е на +15 мм, затова спицата е на ~-21..-9 мм)."""
    r = np.hypot(v[:, 0], v[:, 1])
    return v[(r > 50) & (r < 110)]


def test_file_axes_keep_top_and_rotate_turns_clockwise(tmp_path):
    res = run(tmp_path, wheel(), auto_orient=False, margin_mm=0)
    v = res.mesh.vertices * 1000
    spoke = spoke_of(v)
    assert spoke[:, 1].mean() < -40 and abs(spoke[:, 0].mean()) < 10          # спицата долу
    res = run(tmp_path, wheel(), auto_orient=False, margin_mm=0, rotate_deg=90)
    v = res.mesh.vertices * 1000
    spoke = spoke_of(v)
    assert spoke[:, 0].mean() < -40          # долу + 90° по часовниковата стрелка (гледано отпред) = вляво


def test_flip_puts_the_hub_in_front(tmp_path):
    res = run(tmp_path, wheel(), auto_orient=False, flip=True, margin_mm=0)
    v = res.mesh.vertices * 1000
    r = np.hypot(v[:, 0], v[:, 1])
    assert r[v[:, 2] > -5].max() < 40                 # най-отпред е бързата връзка
    assert r[v[:, 2] < v[:, 2].min() + 5].min() > 120  # най-отзад е римът


def test_margin_grows_and_depth_cuts(tmp_path):
    base = run(tmp_path, wheel(), auto_orient=False, margin_mm=0)
    halo = run(tmp_path, wheel(), auto_orient=False, margin_mm=5)
    assert abs(radius_mm(halo) - radius_mm(base) - 5) < 1.5
    cut = run(tmp_path, wheel(), auto_orient=False, margin_mm=0, depth_mm=40)
    v = cut.mesh.vertices * 1000
    assert -42 < v[:, 2].min() < -38
    inner = run(tmp_path, wheel(), auto_orient=False, margin_mm=-3)
    assert abs(radius_mm(base) - radius_mm(inner) - 3) < 1.5


def test_axis_offset_moves_the_origin(tmp_path):
    base = run(tmp_path, wheel(), auto_orient=False, margin_mm=0)
    moved = run(tmp_path, wheel(), auto_orient=False, margin_mm=0, axis_x_mm=10, axis_y_mm=-4)
    def center(r):
        v = r.mesh.vertices
        return (v.max(axis=0) + v.min(axis=0)) / 2
    # габаритът, не средното на върховете: решетката на опростяването е неподвижна и средното се мести с ~0.3 мм
    d = center(moved) - center(base)
    assert np.allclose(d[:2] * 1000, [-10, 4], atol=0.6)


def test_mesh_is_outward_and_keeps_the_volume(tmp_path):
    res = run(tmp_path, wheel(), auto_orient=False, margin_mm=0, smooth_mm=0)
    m = trimesh.Trimesh(res.mesh.vertices * 1000, res.mesh.faces, process=True)
    # триъгълниците гледат навън (отзад слоят ги реже). Не is_watertight: marching cubes оставя няколко ребра с 4
    # триъгълника (двусмислени кубчета; 10.12: 3 на целия волан), без дупки; обемът е проверката
    ref = wheel().volume                      # сборът на частите (римът, спицата, хъбът): 1.06 л
    # измерено 10.12: +5.7 % (кубчетата 1 мм по ръба); до -3..+8 % = нищо не е изгубено или добавено
    assert ref * 0.97 < m.volume < ref * 1.08


def test_importer_writes_and_caches(tmp_path, monkeypatch):
    f = tmp_path / "w.stl"
    wheel().export(f)
    imp = mi.Importer()
    out = tmp_path / "wheel_new.obj"
    imp.run(f, mi.ImportOptions(margin_mm=1), out)
    calls = []
    monkeypatch.setattr(mi, "load", lambda p: calls.append(p))
    res = imp.run(f, mi.ImportOptions(margin_mm=3), out)     # друга настройка: файлът не се чете пак
    assert calls == []
    assert len(wheel_mesh.read_obj(out).faces) == len(res.mesh.faces)


def test_bad_files(tmp_path):
    with pytest.raises(ValueError):
        mi.load(tmp_path / "w.txt")
    f = tmp_path / "flat.obj"
    f.write_text("v 0 0 0\nv 1 0 0\nv 2 0 0\nf 1 2 3\n")
    with pytest.raises(ValueError):
        mi.build(*mi.load(f), mi.ImportOptions())


def test_enclosing_circle():
    """10.12: без OpenCV; сравнено с известни случаи."""
    rng = np.random.default_rng(3)
    a = rng.uniform(0, 2 * np.pi, 5000)
    ring = np.column_stack([10 + 150 * np.cos(a), -4 + 150 * np.sin(a)])
    inner = rng.uniform(-80, 80, (2000, 2))
    (cx, cy), r = mi.enclosing_circle(np.vstack([ring, inner]))
    assert abs(cx - 10) < 0.05 and abs(cy + 4) < 0.05 and abs(r - 150) < 0.05
    (cx, cy), r = mi.enclosing_circle(np.array([[0, 0], [4, 0], [2, 1]]))   # тъп триъгълник: диаметърът
    assert (cx, cy, r) == (2.0, 0.0, 2.0)
    (cx, cy), r = mi.enclosing_circle(np.array([[0, 0], [1, 0], [2, 0]]))   # на една права
    assert (cx, cy, r) == (1.0, 0.0, 1.0)
    sq = np.array([[0, 0], [2, 0], [2, 2], [0, 2]])
    (cx, cy), r = mi.enclosing_circle(sq)
    assert np.allclose([cx, cy, r], [1, 1, np.sqrt(2)])


def test_halo_outside_and_in_the_openings_are_separate():
    """11.12 (потребителят): ореолът навън не „изпилва“ спиците; отворите имат своя настройка.
    Рим 330/260 мм със спица и главина: навън +5 -> диаметърът +10, вътрешният ръб на място; в отворите +5 ->
    вътрешният ръб 5 мм навътре, диаметърът същият; -3 -> отворите по-големи."""
    ring = trimesh.creation.annulus(0.13, 0.165, 0.03)
    m = trimesh.util.concatenate([ring, trimesh.creation.box((0.27, 0.03, 0.03)), trimesh.creation.cylinder(0.04, 0.03)])
    V, F = m.vertices * 1000, m.faces

    def measure(**kw):
        v = mi.build(V, F, mi.ImportOptions(size_mm=330, smooth_mm=0, auto_orient=False, **kw)).mesh.vertices * 1000
        r = np.hypot(v[:, 0], v[:, 1])
        top = (np.abs(v[:, 0]) < 10) & (v[:, 1] > 60)       # горе, далеч от спицата
        return r.max() * 2, r[top].min()

    d0, i0 = measure(margin_mm=0)
    d, i = measure(margin_mm=5)
    assert d == pytest.approx(d0 + 10, abs=1.5) and i == pytest.approx(i0, abs=0.5)
    d, i = measure(margin_mm=0, inner_mm=5)
    assert d == pytest.approx(d0, abs=0.5) and i == pytest.approx(i0 - 5, abs=1.0)
    d, i = measure(margin_mm=0, inner_mm=-3)
    assert d == pytest.approx(d0, abs=0.5) and i == pytest.approx(i0 + 3, abs=1.0)


def test_result_has_the_file_in_the_same_axes():
    """11.12: изгледът показва файла (сиво) под модела: същите оси и мащаб (ореолът е разликата между тях)."""
    ring = trimesh.creation.annulus(0.13, 0.165, 0.03)
    r = mi.build(ring.vertices * 1000, ring.faces, mi.ImportOptions(size_mm=330, margin_mm=4, smooth_mm=0,
                                                                   auto_orient=False))
    src = np.hypot(*r.source.vertices[:, :2].T).max() * 2000
    out = np.hypot(*r.mesh.vertices[:, :2].T).max() * 2000
    assert src == pytest.approx(330, abs=1) and out == pytest.approx(338, abs=1.5)


def test_surface_points_lie_on_the_triangles_and_follow_the_area():
    """26.12: собственото разпръскване на точки (вместо trimesh): по площта и само в триъгълниците."""
    P = np.array([[0, 0, 0], [30, 0, 0], [0, 30, 0], [100, 0, 5], [110, 0, 5], [100, 10, 5]], float)
    F = np.array([[0, 1, 2], [3, 4, 5], [0, 0, 1]])           # 450 mm2, 50 mm2 и един без площ
    pts = mi.surface_points(P, F, 100.0)
    assert len(pts) == 50000
    big = pts[pts[:, 0] < 50]
    small = pts[pts[:, 0] >= 50]
    assert abs(len(big) / len(pts) - 0.9) < 0.001
    assert np.allclose(big[:, 2], 0) and np.allclose(small[:, 2], 5)
    assert (big[:, :2] >= -1e-4).all() and (big[:, 0] + big[:, 1] <= 30 + 1e-3).all()
    assert np.allclose(big.mean(axis=0), [10, 10, 0], atol=0.1)      # равномерно: центърът на триъгълника
