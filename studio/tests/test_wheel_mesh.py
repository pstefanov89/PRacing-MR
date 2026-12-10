import numpy as np

from pracing_mr import wheel_mesh


def box(n=20):
    """Куб 100 мм с гъста решетка по стените (като от marching cubes)."""
    import itertools
    t = np.linspace(-0.05, 0.05, n)
    v, f = [], []
    for ax, sign in itertools.product(range(3), (-1, 1)):
        u, w = [a for a in range(3) if a != ax]
        base = len(v)
        for i, j in itertools.product(range(n), range(n)):
            p = np.zeros(3)
            p[ax], p[u], p[w] = sign * 0.05, t[i], t[j]
            v.append(p)
        for i, j in itertools.product(range(n - 1), range(n - 1)):
            a, b, c, d = (base + i * n + j, base + (i + 1) * n + j, base + (i + 1) * n + j + 1, base + i * n + j + 1)
            f += [[a, b, c], [a, c, d]]
    return np.array(v), np.array(f)


def test_simplify_keeps_sharp_edges():
    v, f = box()
    v2, f2 = wheel_mesh.simplify(v, f, 0.02)
    assert len(f2) < len(f) / 10
    # върховете остават по стените (квадриките пазят ъглите и ръбовете, не ги заоблят)
    assert np.allclose(np.abs(v2).max(axis=1), 0.05, atol=1e-5)   # измерено: до 2 мкм (теглото към средата)
    assert np.allclose(v2.max(axis=0), 0.05) and np.allclose(v2.min(axis=0), -0.05)


def test_obj_roundtrip(tmp_path):
    v, f = box(4)
    wheel_mesh.write_obj(wheel_mesh.Mesh(v, f), tmp_path / "w.obj")
    m = wheel_mesh.read_obj(tmp_path / "w.obj")
    assert np.allclose(m.vertices, v, atol=1e-6) and (m.faces == f).all()


def test_read_obj_quads_and_slashes(tmp_path):
    (tmp_path / "q.obj").write_text("v 0 0 0\nv 1 0 0\nv 1 1 0\nv 0 1 0\nvn 0 0 1\nf 1//1 2//1 3//1 4//1\n")
    assert wheel_mesh.read_obj(tmp_path / "q.obj").faces.tolist() == [[0, 1, 2], [0, 2, 3]]
