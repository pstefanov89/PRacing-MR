"""OpenGL изгледът (mesh_gl): без екран контекст няма, затова тук е математиката му - същата картина като QPainter
изгледа (mesh_view.project), зуумът към курсора и данните за видеокартата."""
import os

import numpy as np
import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
pytest.importorskip("PySide6")

from PySide6.QtCore import QPointF  # noqa: E402

from pracing_mr import mesh_gl, mesh_view, wheel_mesh  # noqa: E402


def test_view_matrix_matches_the_painter_view():
    """Точка от модела отива на същия пиксел като в QPainter изгледа (s пиксела на метър, pan, y надолу)."""
    rng = np.random.default_rng(1)
    pts = rng.uniform(-0.2, 0.2, (20, 3))
    w, h, s, pan, yaw, pitch = 700, 500, 900.0, (35.0, -20.0), 30.0, -15.0
    m = mesh_gl.view_matrix(yaw, pitch, s, pan, (w, h), 0.5)
    ndc = (np.c_[pts, np.ones(len(pts))] @ m.T)[:, :3]
    px = np.c_[(ndc[:, 0] + 1) * w / 2, (1 - ndc[:, 1]) * h / 2]
    xy, _, _ = mesh_view.project(pts, np.array([[0, 1, 2]]), yaw, pitch)
    expect = np.c_[w / 2 + pan[0] + xy[:, 0] * s, h / 2 + pan[1] - xy[:, 1] * s]
    assert np.allclose(px, expect, atol=1e-6)
    # по-близо до камерата (по-голямо z след въртенето) = по-малка дълбочина
    near, far = (np.array([[0, 0, z, 1.0]]) @ mesh_gl.view_matrix(0, 0, s, (0, 0), (w, h), 0.5).T for z in (0.1, -0.1))
    assert near[0, 2] < far[0, 2] and abs(near[0, 2]) <= 1


class FakeView:
    def __init__(self):
        self.zoom, self.pan = 1.0, QPointF(0, 0)

    def width(self):
        return 600

    def height(self):
        return 400


def test_zoom_keeps_the_point_under_the_mouse_and_goes_to_40x():
    v = FakeView()
    mouse = QPointF(450, 120)
    before = (mouse - QPointF(300, 200) - v.pan) / v.zoom      # точката от модела под мишката (в "пиксели при 1x")
    for _ in range(40):
        mesh_gl.zoom_at(v, mouse, +120)
    after = (mouse - QPointF(300, 200) - v.pan) / v.zoom
    assert v.zoom == mesh_gl.MAX_ZOOM == 40.0
    assert after.x() == pytest.approx(before.x()) and after.y() == pytest.approx(before.y())
    for _ in range(60):
        mesh_gl.zoom_at(v, mouse, -120)
    assert v.zoom == mesh_gl.MIN_ZOOM


def test_interleave_is_every_corner_with_a_soft_normal():
    v = np.array([[0, 0, 0], [1, 0, 0], [0, 1, 0], [0, 0, 1.0]])
    f = np.array([[0, 1, 2], [0, 3, 1]])
    d = mesh_gl.interleave(wheel_mesh.Mesh(v, f))
    assert d.shape == (6, 6) and d.dtype == np.float32
    assert np.allclose(d[:3, :3], v[f[0]]) and np.allclose(np.linalg.norm(d[:, 3:], axis=1), 1, atol=1e-5)
    # връх 0 е в двата триъгълника: нормалата му е средна (меко), не на единия
    assert not np.allclose(d[0, 3:], [0, 0, 1])


def test_no_gl_without_a_screen():
    from PySide6.QtWidgets import QApplication
    # пуснат пръв (без приложение) падаше: платформата беше "" и излизаше, че има OpenGL
    assert QApplication.instance() is None or not mesh_gl.gl_usable()
    QApplication.instance() or QApplication([])
    assert not mesh_gl.gl_usable()    # тестовете: offscreen -> QPainter изгледът
