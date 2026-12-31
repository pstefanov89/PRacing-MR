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
PLAIN = (42, 42, 44)          # модел без цветове: както го рисува слоят (wheel_picture.h)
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
varying vec2 at;
void main() {
    at = pos.xy;
    n = (rot * vec4(nrm, 0.0)).xyz;
    gl_Position = mvp * vec4(pos, 1.0);
    gl_Position.z += zbias * gl_Position.w;
}
"""
FRAG = """
varying vec3 n;
varying vec2 at;
uniform vec3 color;
uniform float alpha;
uniform float inside;
void main() {
    if (length(at) >= inside) discard;
    vec3 l = normalize(vec3(-0.35, 0.5, 0.8));
    float s = 0.45 + 0.55 * abs(dot(normalize(n), l));
    gl_FragColor = vec4(color * s, alpha);
}
"""


# 31.12: рисуваният волан: цветът е във всеки връх; навътре от radius е цветът на пастру (там са камерите)
PICTURE_VERT = """
attribute vec3 pos;
attribute vec3 nrm;
attribute vec3 rgb;
uniform mat4 mvp;
uniform mat4 rot;
varying vec3 n;
varying vec2 at;
varying vec3 c;
void main() {
    at = pos.xy;
    c = rgb;
    n = (rot * vec4(nrm, 0.0)).xyz;
    gl_Position = mvp * vec4(pos, 1.0);
}
"""
PICTURE_FRAG = """
varying vec3 n;
varying vec2 at;
varying vec3 c;
uniform vec3 color;
uniform float radius;
void main() {
    vec3 m = normalize(n);
    if (m.z < 0.0) m = -m;
    if (length(at) < radius) {
        gl_FragColor = vec4(color * (0.45 + 0.55 * abs(dot(m, normalize(vec3(-0.35, 0.5, 0.8))))), 1.0);
        return;
    }
    vec3 l = normalize(vec3(-0.25, 0.8, 0.7));
    float s = 0.55 + 0.75 * max(dot(m, l), 0.0);
    float shine = 0.10 * pow(max(dot(m, normalize(l + vec3(0.0, 0.0, 1.0))), 0.0), 24.0);
    gl_FragColor = vec4(min(c * s + shine, 1.0), 1.0);
}
"""


def picture_data(tris: np.ndarray, cols: np.ndarray) -> np.ndarray:
    """За всеки връх: място, нормала, цвят (0..1). Гладко до 40 градуса, остро по ръбовете (като PictureNormals)."""
    t = np.asarray(tris, float)
    n = np.cross(t[:, 1] - t[:, 0], t[:, 2] - t[:, 0])
    unit = n / np.maximum(np.linalg.norm(n, axis=1), 1e-20)[:, None]
    _, inv = np.unique(np.round(t.reshape(-1, 3) * 20000).astype(np.int64), axis=0, return_inverse=True)
    inv = inv.reshape(-1)
    order = np.argsort(inv, kind="stable")
    start = np.flatnonzero(np.r_[True, np.diff(inv[order]) > 0])
    size = np.diff(np.r_[start, len(order)])
    first, count = np.repeat(start, size), np.repeat(size, size)      # за всеки ъгъл (по order): групата му
    out = np.zeros((len(order), 3))
    me = unit[order // 3]
    for k in range(int(size.max()) if len(size) else 0):
        ok = k < count
        other = order[first[ok] + k] // 3
        near = (me[ok] * unit[other]).sum(axis=1) > 0.766
        out[np.flatnonzero(ok)[near]] += n[other[near]]
    length = np.linalg.norm(out, axis=1)
    nrm = np.empty_like(out)
    nrm[order] = np.where(length[:, None] > 0, out / np.maximum(length, 1e-20)[:, None], me)
    return np.hstack([t.reshape(-1, 3), nrm, cols.reshape(-1, 4)[:, :3] / 255.0]).astype(np.float32)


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
        self.picture_data: np.ndarray | None = None     # 31.12: рисуваният волан (цветният модел)
        self.picture_r = 0.0                            # най-външният му радиус
        self.amount = 0.0                               # каква част от него е рисувана (0 = само камерите)
        self._dirty = {"mesh": False, "ghost": False, "picture": False}
        self._buf = {}
        self._count = {"mesh": 0, "ghost": 0, "picture": 0}
        self._drag = None
        self._prog = self._picture_prog = None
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

    def set_picture(self, tris: np.ndarray | None, cols: np.ndarray | None) -> None:
        """Цветният модел (wheel_color.for_model); None = рисуваният волан е самият модел в сиво."""
        if tris is None and self.mesh_data is not None:
            tris = self.mesh_data[:, :3].reshape(-1, 3, 3)
            cols = np.full((len(tris), 3, 4), (*PLAIN, 255), np.uint8)
        self.picture_data = picture_data(tris, cols) if tris is not None and len(tris) else None
        self.picture_r = 0.0 if self.picture_data is None else float(np.hypot(*self.picture_data[:, :2].T).max())
        self._dirty["picture"] = True
        self.update()

    def set_amount(self, amount: float) -> None:
        self.amount = amount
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
        self._picture_prog = QOpenGLShaderProgram(self)
        self._picture_prog.addShaderFromSourceCode(QOpenGLShader.Vertex, PICTURE_VERT)
        self._picture_prog.addShaderFromSourceCode(QOpenGLShader.Fragment, PICTURE_FRAG)
        for i, name in enumerate(("pos", "nrm", "rgb")):
            self._picture_prog.bindAttributeLocation(name, i)
        if not self._picture_prog.link():
            self._picture_prog = None
        for k in ("mesh", "ghost", "picture"):
            b = QOpenGLBuffer(QOpenGLBuffer.VertexBuffer)
            b.create()
            self._buf[k] = b
            self._dirty[k] = True

    def _upload(self, key: str) -> None:
        data = {"mesh": self.mesh_data, "ghost": self.ghost_data, "picture": self.picture_data}[key]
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
              zbias: float = 0.0, inside: float = 1e9) -> None:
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
        p.setUniformValue1f("inside", float(inside))
        self.context().functions().glDrawArrays(GL_TRIANGLES, 0, self._count[key])
        p.disableAttributeArray(0)
        p.disableAttributeArray(1)
        b.release()

    def _draw_picture(self, mvp: QMatrix4x4, rot: QMatrix4x4, radius: float) -> None:
        p, b = self._picture_prog, self._buf["picture"]
        p.bind()
        b.bind()
        for i in range(3):
            p.enableAttributeArray(i)
            p.setAttributeBuffer(i, GL_FLOAT, 12 * i, 3, 36)
        p.setUniformValue("mvp", mvp)
        p.setUniformValue("rot", rot)
        p.setUniformValue("color", KEY)
        p.setUniformValue1f("radius", float(radius))
        self.context().functions().glDrawArrays(GL_TRIANGLES, 0, self._count["picture"])
        for i in range(3):
            p.disableAttributeArray(i)
        b.release()
        p.release()

    def paintGL(self):
        gl = self.context().functions()
        bg = QColor(theme.PANEL)
        gl.glClearColor(bg.redF(), bg.greenF(), bg.blueF(), 1.0)
        gl.glClear(GL_COLOR_BUFFER_BIT | GL_DEPTH_BUFFER_BIT)
        if self._prog is not None:
            for k in ("mesh", "ghost", "picture"):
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
            elif self.amount > 0 and self._count["picture"] and self._picture_prog is not None:
                # 31.12 (потребителят): в цвят, а където са камерите - в цвета на пастру
                radius = self.picture_r * (1.0 - self.amount)
                if radius > 0:
                    self._draw("mesh", mvp, rot, KEY, 1.0, inside=radius)
                self._draw_picture(mvp, rot, radius)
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
