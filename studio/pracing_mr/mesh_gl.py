"""3D изгледът на модела на видеокартата (OpenGL), 11.12.

QPainter изгледът (mesh_view.MeshView3D) рисува триъгълниците един по един и затова опростява модела до 40 000;
тогава ореолът от 2 мм, изглаждането и дълбочината не личат (потребителят: „нито една не се вижда какво прави“).
Тук се рисува целият модел, с меко осветяване, зуум до 40x към курсора, а оригиналният файл (сиво) може да е под
него: ореолът е розовата ивица около сивото, дълбочината - докъде стига розовото.

Същите гледни точки и мишка като в MeshView3D. Без OpenGL (тестовете без екран) панелът ползва QPainter изгледа.
"""
from __future__ import annotations

import numpy as np
from PySide6.QtCore import QPointF, Qt
from PySide6.QtGui import QColor, QMatrix4x4, QPainter, QPen, QVector3D
from PySide6.QtOpenGL import QOpenGLBuffer, QOpenGLShader, QOpenGLShaderProgram
from PySide6.QtOpenGLWidgets import QOpenGLWidget

from . import theme, wheel_mesh
from .mesh_view import VIEWS, paint_busy, rotation, vertex_normals

GL_TRIANGLES, GL_FLOAT = 0x0004, 0x1406
GL_DEPTH_TEST, GL_BLEND, GL_CULL_FACE = 0x0B71, 0x0BE2, 0x0B44
GL_COLOR_BUFFER_BIT, GL_DEPTH_BUFFER_BIT = 0x4000, 0x0100
GL_SRC_ALPHA, GL_ONE_MINUS_SRC_ALPHA = 0x0302, 0x0303
GL_LEQUAL = 0x0203

MIN_ZOOM, MAX_ZOOM = 0.3, 40.0
KEY = QVector3D(1.0, 0.0, 1.0)
GHOST = QVector3D(0.62, 0.65, 0.70)
# 11.12: сивото се рисува толкова назад (метри): където файлът и моделът почти съвпадат (без ореол: ~0.5 мм от
# кубчетата), сивото „пробиваше“ розовото по ръбовете и изглеждаше, че моделът е по-малък (а е 0.45 мм по-голям)
GHOST_BACK_M = 0.0015

VERT = """
attribute vec3 pos;
attribute vec3 nrm;
uniform mat4 mvp;
uniform mat4 rot;
uniform float zbias;
varying vec3 n;
void main() {
    n = (rot * vec4(nrm, 0.0)).xyz;
    gl_Position = mvp * vec4(pos, 1.0);
    gl_Position.z += zbias * gl_Position.w;
}
"""
FRAG = """
varying vec3 n;
uniform vec3 color;
uniform float alpha;
void main() {
    vec3 l = normalize(vec3(-0.35, 0.5, 0.8));
    float s = 0.45 + 0.55 * abs(dot(normalize(n), l));
    gl_FragColor = vec4(color * s, alpha);
}
"""


def interleave(mesh: wheel_mesh.Mesh) -> np.ndarray:
    """Триъгълниците без индекси: за всеки връх позиция и нормала (меко осветяване), float32."""
    v = np.asarray(mesh.vertices, np.float64)
    f = np.asarray(mesh.faces, np.int64)
    vn = vertex_normals(v, f)
    return np.hstack([v[f].reshape(-1, 3), vn[f].reshape(-1, 3)]).astype(np.float32)


def view_matrix(yaw: float, pitch: float, scale: float, pan: tuple[float, float], size: tuple[int, int],
                depth: float) -> np.ndarray:
    """Ортогонално, както MeshView3D: s пиксела на метър, pan в пиксели (y надолу), дълбочина ±depth метра.
    z на модела е към камерата: по-голямото z е по-близо (по-малка дълбочина в OpenGL)."""
    w, h = size
    R = rotation(yaw, pitch)
    m = np.eye(4)
    m[:3, :3] = R
    p = np.diag([2 * scale / w, 2 * scale / h, -1.0 / depth, 1.0])
    p[0, 3] = 2 * pan[0] / w
    p[1, 3] = -2 * pan[1] / h
    return p @ m


class MeshViewGL(QOpenGLWidget):
    """Ляв бутон: върти; десен (или среден): мести; колелце: зуум към курсора; двоен клик: от седалката."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setMinimumSize(320, 260)
        self.yaw, self.pitch = VIEWS["seat"]
        self.zoom = 1.0
        self.pan = QPointF(0, 0)
        self.extent = 0.17
        self.info = ""
        self.busy = ""
        self.mesh_data: np.ndarray | None = None
        self.ghost_data: np.ndarray | None = None
        self.show_ghost = False      # 11.12: само при „Compare with the original file“
        self._dirty = {"mesh": False, "ghost": False}
        self._buf = {}
        self._count = {"mesh": 0, "ghost": 0}
        self._drag = None
        self._prog = None
        self.f = np.zeros((0, 3), np.int64)        # като MeshView3D (тестовете гледат len(view.f))

    # --- данни ---
    def set_mesh(self, mesh: wheel_mesh.Mesh | None, info: str = "") -> None:
        if mesh is None or len(mesh.faces) == 0:
            self.mesh_data, self.f = None, np.zeros((0, 3), np.int64)
        else:
            self.mesh_data, self.f = interleave(mesh), np.asarray(mesh.faces)
            self.extent = float(np.linalg.norm(mesh.vertices, axis=1).max()) or 0.17
        self.info = info
        self._dirty["mesh"] = True
        self.update()

    def set_ghost(self, mesh: wheel_mesh.Mesh | None) -> None:
        """Оригиналният файл в осите на волана (сиво, под модела); None = без него."""
        self.ghost_data = interleave(mesh) if mesh is not None and len(mesh.faces) else None
        self._dirty["ghost"] = True
        self.update()

    def set_view(self, name: str) -> None:
        self.yaw, self.pitch = VIEWS[name]
        self.zoom = 1.0
        self.pan = QPointF(0, 0)
        self.update()

    def scale(self) -> float:
        return 0.45 * min(self.width(), self.height()) / self.extent * self.zoom

    # --- OpenGL ---
    def initializeGL(self):
        self._prog = QOpenGLShaderProgram(self)
        self._prog.addShaderFromSourceCode(QOpenGLShader.Vertex, VERT)
        self._prog.addShaderFromSourceCode(QOpenGLShader.Fragment, FRAG)
        self._prog.bindAttributeLocation("pos", 0)
        self._prog.bindAttributeLocation("nrm", 1)
        if not self._prog.link():
            self._prog = None
        for k in ("mesh", "ghost"):
            b = QOpenGLBuffer(QOpenGLBuffer.VertexBuffer)
            b.create()
            self._buf[k] = b
            self._dirty[k] = True

    def _upload(self, key: str) -> None:
        data = self.mesh_data if key == "mesh" else self.ghost_data
        b = self._buf[key]
        b.bind()
        if data is None:
            self._count[key] = 0
        else:
            b.allocate(data.tobytes(), data.nbytes)
            self._count[key] = len(data)
        b.release()
        self._dirty[key] = False

    def _draw(self, key: str, mvp: QMatrix4x4, rot: QMatrix4x4, color: QVector3D, alpha: float,
              zbias: float = 0.0) -> None:
        if not self._count[key]:
            return
        p, b = self._prog, self._buf[key]
        b.bind()
        p.enableAttributeArray(0)
        p.enableAttributeArray(1)
        p.setAttributeBuffer(0, GL_FLOAT, 0, 3, 24)
        p.setAttributeBuffer(1, GL_FLOAT, 12, 3, 24)
        p.setUniformValue("mvp", mvp)
        p.setUniformValue("rot", rot)
        p.setUniformValue("color", color)
        p.setUniformValue1f("alpha", float(alpha))
        p.setUniformValue1f("zbias", float(zbias))
        self.context().functions().glDrawArrays(GL_TRIANGLES, 0, self._count[key])
        p.disableAttributeArray(0)
        p.disableAttributeArray(1)
        b.release()

    def paintGL(self):
        gl = self.context().functions()
        bg = QColor(theme.PANEL)
        gl.glClearColor(bg.redF(), bg.greenF(), bg.blueF(), 1.0)
        gl.glClear(GL_COLOR_BUFFER_BIT | GL_DEPTH_BUFFER_BIT)
        if self._prog is not None:
            for k in ("mesh", "ghost"):
                if self._dirty[k]:
                    self._upload(k)
            ratio = self.devicePixelRatioF()
            w, h = max(self.width(), 1), max(self.height(), 1)
            m = view_matrix(self.yaw, self.pitch, self.scale(), (self.pan.x(), self.pan.y()), (w, h),
                            self.extent * 2)
            mvp = QMatrix4x4(*m.flatten().tolist())
            rot = QMatrix4x4(*np.pad(rotation(self.yaw, self.pitch), ((0, 1), (0, 1))).flatten().tolist())
            gl.glViewport(0, 0, int(w * ratio), int(h * ratio))
            gl.glEnable(GL_DEPTH_TEST)
            gl.glDepthFunc(GL_LEQUAL)
            self._prog.bind()
            ghost = self.show_ghost and self._count["ghost"]
            if ghost:
                # дълбочината е -z / depth (view_matrix): назад с GHOST_BACK_M метра
                self._draw("ghost", mvp, rot, GHOST, 1.0, GHOST_BACK_M / (self.extent * 2))
                # моделът отгоре, полупрозрачен: сивото личи вътре, розовото извън него е ореолът
                gl.glEnable(GL_BLEND)
                gl.glBlendFunc(GL_SRC_ALPHA, GL_ONE_MINUS_SRC_ALPHA)
                self._draw("mesh", mvp, rot, KEY, 0.55)
                gl.glDisable(GL_BLEND)
            else:
                self._draw("mesh", mvp, rot, KEY, 1.0)
            self._prog.release()
            gl.glDisable(GL_DEPTH_TEST)
        self._overlay()

    def _overlay(self) -> None:
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        if self.mesh_data is not None:
            s = self.scale()
            cx, cy = self.width() / 2 + self.pan.x(), self.height() / 2 + self.pan.y()
            ax = np.array([[0.0, 0.0, 0.06], [0.0, 0.0, -0.2]]) @ rotation(self.yaw, self.pitch).T
            p.setPen(QPen(QColor(255, 220, 60), 2, Qt.DashLine))
            p.drawLine(QPointF(cx + ax[0, 0] * s, cy - ax[0, 1] * s), QPointF(cx + ax[1, 0] * s, cy - ax[1, 1] * s))
            p.setBrush(QColor(255, 220, 60))
            p.drawEllipse(QPointF(cx + ax[0, 0] * s, cy - ax[0, 1] * s), 3, 3)
        else:
            p.setPen(QColor(220, 220, 220))
            p.drawText(self.rect(), Qt.AlignCenter, "no model")
        p.setPen(QColor(235, 235, 235))
        p.drawText(10, 20, "left drag: rotate   right drag: move   wheel: zoom   double-click: driver's view")
        p.drawText(10, self.height() - 10, f"zoom {self.zoom:.1f}x" + (f"   {self.info}" if self.info else ""))
        paint_busy(p, self.rect(), self.busy)
        p.end()

    # --- мишка ---
    def mousePressEvent(self, e):
        moving = e.button() in (Qt.RightButton, Qt.MiddleButton)
        self._drag = (e.position(), self.yaw, self.pitch, QPointF(self.pan), moving)

    def mouseMoveEvent(self, e):
        if self._drag is None:
            return
        p0, y0, x0, pan0, moving = self._drag
        d = e.position() - p0
        if moving:
            self.pan = pan0 + d
        else:
            self.yaw = y0 + d.x() * 0.5
            self.pitch = max(-89.0, min(89.0, x0 - d.y() * 0.5))
        self.update()

    def mouseReleaseEvent(self, e):
        self._drag = None

    def mouseDoubleClickEvent(self, e):
        self.set_view("seat")

    def wheelEvent(self, e):
        zoom_at(self, e.position(), e.angleDelta().y())
        self.update()


def zoom_at(view, pos: QPointF, delta: int) -> None:
    """Зуум към курсора: точката под мишката остава под нея (pan се мести със същия множител)."""
    old = view.zoom
    new = max(MIN_ZOOM, min(MAX_ZOOM, old * (1.2 if delta > 0 else 1 / 1.2)))
    k = new / old
    c = QPointF(view.width() / 2, view.height() / 2)
    view.pan = (view.pan - (pos - c)) * k + (pos - c)
    view.zoom = new


def gl_usable() -> bool:
    """Без екран (тестовете: offscreen) няма OpenGL контекст: QPainter изгледът."""
    from PySide6.QtGui import QGuiApplication
    import os
    if QGuiApplication.instance() is None:      # без приложение няма и екран (платформата е "")
        return False
    return QGuiApplication.platformName() not in ("offscreen", "minimal") and not os.environ.get("PRACING_NO_GL")
