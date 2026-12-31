"""3D изглед на модела на волана, който се върти с мишката (както се вижда в очилата: в цвета на ключа).

Без OpenGL (работи и без екран, в тестовете): триъгълниците се рисуват с QPainter отзад напред, с плътно
осветяване. Големите мешове (3D от снимките: ~300 000 триъгълника) се опростяват до ~15 000 (сливане на върховете
в кубчета), иначе въртенето е бавно; за гледане е достатъчно.
Осите на модела: x надясно, y нагоре, z към пилота (лицето на рима е при z = 0, хъбът е назад, z < 0).
"""
from __future__ import annotations

import math

import numpy as np
from PySide6.QtCore import QPointF, Qt
from PySide6.QtGui import QColor, QPainter, QPen, QPolygonF
from PySide6.QtWidgets import QCheckBox, QHBoxLayout, QPushButton, QVBoxLayout, QWidget

from . import theme, wheel_mesh

KEY = np.array([255.0, 0.0, 255.0])   # цветът на ключа (магента)
BG = QColor(theme.PANEL)               # фонът на картите (10.12, тъмната тема)

# готови гледни точки (yaw, pitch в градуси); 11.12 (потребителят): от седалката = леко отдолу (беше отгоре)
VIEWS = {"seat": (0.0, 15.0), "front": (0.0, 0.0), "side": (-90.0, 0.0), "top": (0.0, -89.0)}


def decimate(v: np.ndarray, f: np.ndarray, max_faces: int = 15000) -> tuple[np.ndarray, np.ndarray]:
    """По-малко триъгълници, докато станат под max_faces; ръбовете остават (wheel_mesh.simplify)."""
    if len(f) <= max_faces:
        return v, f
    span = float(np.ptp(v, axis=0).max()) or 1.0
    # броят пада ~ с квадрата на клетката: всеки път клетката от това колко още трябва (2-3 опита, не 8)
    t = v[f]
    cell = float(np.linalg.norm(t[:, 1] - t[:, 0], axis=1).mean()) * math.sqrt(len(f) / max_faces)
    cell = max(cell, span / 400.0)
    while True:
        nv, nf = wheel_mesh.simplify(v, f, cell)
        if len(nf) <= max_faces or cell > span / 20:
            return nv, nf
        cell *= max(1.05, 1.02 * math.sqrt(len(nf) / max_faces))


def rotation(yaw_deg: float, pitch_deg: float) -> np.ndarray:
    """Въртене на модела пред камерата: yaw около y (вертикалата), после pitch около x."""
    a, b = math.radians(yaw_deg), math.radians(pitch_deg)
    Ry = np.array([[math.cos(a), 0, math.sin(a)], [0, 1, 0], [-math.sin(a), 0, math.cos(a)]])
    Rx = np.array([[1, 0, 0], [0, math.cos(b), -math.sin(b)], [0, math.sin(b), math.cos(b)]])
    return Rx @ Ry


def vertex_normals(v: np.ndarray, f: np.ndarray) -> np.ndarray:
    """Нормала във всеки връх: средното на триъгълниците около него (по площ)."""
    t = v[f]
    n = np.cross(t[:, 1] - t[:, 0], t[:, 2] - t[:, 0])
    vn = np.zeros_like(v, dtype=float)
    for k in range(3):
        np.add.at(vn, f[:, k], n)
    return vn / (np.linalg.norm(vn, axis=1, keepdims=True) + 1e-12)


def project(v: np.ndarray, f: np.ndarray, yaw: float, pitch: float, cull: bool = False, vn: np.ndarray | None = None):
    """-> (2D точки в мм, ред на рисуване отзад напред, яркост на всеки триъгълник 0..1). cull: без обърнатите
    назад (затворен меш с нормали навън: не се виждат, а рисуването е бавно). vn: нормалите във върховете
    (11.12: меко осветяване, иначе грубото опростяване за гледане личи като гранки, а в играта ги няма)."""
    R = rotation(yaw, pitch)
    p = v @ R.T
    tri = p[f]
    n = np.cross(tri[:, 1] - tri[:, 0], tri[:, 2] - tri[:, 0])
    n /= np.linalg.norm(n, axis=1, keepdims=True) + 1e-12
    light = np.array([-0.35, 0.5, 0.8])
    light /= np.linalg.norm(light)
    lit = n if vn is None else (vn @ R.T)[f].mean(axis=1)
    shade = 0.45 + 0.55 * np.abs(lit @ light)
    order = np.argsort(tri[:, :, 2].mean(axis=1))      # z към камерата: най-малкото е най-далеч
    if cull:
        order = order[n[order, 2] > 0]
    return p[:, :2], order, shade


def paint_busy(p: QPainter, rect, text: str) -> None:
    """22.12: докато нов файл се строи, старият волан е затъмнен с надпис (иначе изглежда, че нищо не става)."""
    if text:
        veil = QColor(theme.PANEL)
        veil.setAlpha(200)
        p.fillRect(rect, veil)
        p.setPen(QColor(235, 235, 235))
        p.drawText(rect, Qt.AlignCenter, text)


class MeshView3D(QWidget):
    """Ляв бутон: върти; десен (или среден): мести; колелце: мащаб; двоен клик: от седалката."""

    def __init__(self, parent=None, max_faces: int = 40000, drag_faces: int = 10000):
        super().__init__(parent)
        self.setMinimumSize(320, 260)
        self.max_faces = max_faces
        self.drag_faces = drag_faces      # 09.12: докато се върти с мишката, по-грубият (рисуването е с QPainter)
        self.v = np.zeros((0, 3))
        self.f = np.zeros((0, 3), np.int64)
        self.coarse = (self.v, self.f)
        self.closed = False
        self.yaw, self.pitch = VIEWS["seat"]
        self.zoom = 1.0
        self.extent = 0.17
        self.info = ""
        self.hud = True                   # 22.12: False = само моделът (картинка за библиотеката)
        self.busy = ""
        self._drag = None
        self.pan = QPointF(0, 0)          # 11.12: отместване на картинката (пиксели), десният бутон
        self.vn = self.v
        self.coarse_vn = self.v

    # --- данни ---
    def set_mesh(self, mesh: wheel_mesh.Mesh | None, info: str = "") -> None:
        if mesh is None or len(mesh.faces) == 0:
            self.v, self.f = np.zeros((0, 3)), np.zeros((0, 3), np.int64)
            self.coarse = (self.v, self.f)
        else:
            self.v, self.f = decimate(np.asarray(mesh.vertices, float), np.asarray(mesh.faces), self.max_faces)
            self.extent = float(np.linalg.norm(self.v, axis=1).max()) or 0.17
            # нормалите навън (обемът > 0): обърнатите назад не се рисуват; иначе (отворен/обърнат меш) всички
            t = self.v[self.f]
            vol = float(np.einsum("ij,ij->i", t[:, 0], np.cross(t[:, 1], t[:, 2])).sum()) / 6
            self.closed = vol > 0
            self.coarse = decimate(self.v, self.f, self.drag_faces)
        self.vn = vertex_normals(self.v, self.f) if len(self.f) else self.v
        self.coarse_vn = vertex_normals(*self.coarse) if len(self.coarse[1]) else self.coarse[0]
        self.info = info
        self.update()

    def fit(self, part: float = 0.9) -> None:
        """Целият модел в средата, при сегашното завъртане: по-тясната посока заема part от прозореца."""
        if not len(self.v):
            return
        xy = (self.v @ rotation(self.yaw, self.pitch).T)[:, :2]
        lo, hi = xy.min(axis=0), xy.max(axis=0)
        s = part * min(self.width() / max(hi[0] - lo[0], 1e-6), self.height() / max(hi[1] - lo[1], 1e-6))
        self.zoom = s * self.extent / (0.45 * min(self.width(), self.height()))
        mid = (lo + hi) / 2 * s
        self.pan = QPointF(-mid[0], mid[1])
        self.update()

    def set_view(self, name: str) -> None:
        self.yaw, self.pitch = VIEWS[name]
        self.zoom = 1.0
        self.pan = QPointF(0, 0)
        self.update()

    def set_ghost(self, mesh) -> None:
        """Сивият файл е само в OpenGL изгледа (тук: опростен модел, бавно рисуване)."""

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
        self.update()                     # подробният отново

    def mouseDoubleClickEvent(self, e):
        self.set_view("seat")

    def wheelEvent(self, e):
        from .mesh_gl import zoom_at   # 11.12: до 40x и към курсора (беше до 6x, към средата)
        zoom_at(self, e.position(), e.angleDelta().y())
        self.update()

    # --- рисуване ---
    def paintEvent(self, _e):
        p = QPainter(self)
        p.fillRect(self.rect(), BG)
        dragging = self._drag is not None
        V, Fc = self.coarse if dragging else (self.v, self.f)
        if len(Fc):
            xy, order, shade = project(V, Fc, self.yaw, self.pitch, cull=self.closed,
                                       vn=self.coarse_vn if dragging else self.vn)
            s = 0.45 * min(self.width(), self.height()) / self.extent * self.zoom
            cx, cy = self.width() / 2 + self.pan.x(), self.height() / 2 + self.pan.y()
            sx, sy = cx + xy[:, 0] * s, cy - xy[:, 1] * s
            cols = np.clip(KEY[None, :] * shade[:, None], 0, 255).astype(int)
            for i in order:
                a, b, c = Fc[i]
                col = QColor(*cols[i])
                p.setPen(QPen(col, 1))      # контур в същия цвят: без пукнатини между триъгълниците
                p.setBrush(col)
                p.drawPolygon(QPolygonF([QPointF(sx[a], sy[a]), QPointF(sx[b], sy[b]), QPointF(sx[c], sy[c])]))
            if not self.hud:
                return
            # 04.12: оста на въртене (началото на меша, по z), най-отгоре: къде ще се върти воланът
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
        if self.info:
            p.drawText(10, self.height() - 10, self.info)
        paint_busy(p, self.rect(), self.busy)


class MeshViewPanel(QWidget):
    """Изгледът + бутони за готовите гледни точки."""

    def __init__(self, parent=None):
        super().__init__(parent)
        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        from . import mesh_gl
        # 11.12: целият модел на видеокартата; без OpenGL (тестове без екран): опростеният с QPainter
        self.view = mesh_gl.MeshViewGL() if mesh_gl.gl_usable() else MeshView3D()
        lay.addWidget(self.view, 1)
        row = QHBoxLayout()
        for name, text in (("seat", "Driver's view"), ("front", "Front"), ("side", "Side"), ("top", "Top")):
            b = QPushButton(text)
            b.clicked.connect(lambda _=False, n=name: self.view.set_view(n))
            row.addWidget(b)
        lay.addLayout(row)
        # 11.12 (потребителят не разбра сивото и розовото): изключено, с ясно име; включено = преди/след
        self.ghost_check = QCheckBox("Compare with the original file (grey = file as it is, pink = model for the "
                                     "game; pink only = it grew, grey only = it was cut)")
        self.ghost_check.setChecked(False)
        self.ghost_check.toggled.connect(self._ghost_toggled)
        self.ghost_check.setVisible(False)          # само когато има файл
        lay.addWidget(self.ghost_check)

    def _ghost_toggled(self, on: bool) -> None:
        self.view.show_ghost = on
        self.view.update()

    def set_busy(self, text: str) -> None:
        self.view.busy = text
        self.view.update()

    def set_picture(self, colours) -> None:
        """Цветният модел (wheel_color.for_model) за рисувания волан; без OpenGL прегледът остава в цвета на пастру."""
        if hasattr(self.view, "set_picture"):
            self.view.set_picture(*(colours or (None, None)))

    def set_amount(self, amount: float) -> None:
        if hasattr(self.view, "set_amount"):
            self.view.set_amount(amount)

    def set_ghost(self, mesh) -> None:
        self.view.set_ghost(mesh)
        self.ghost_check.setVisible(mesh is not None and hasattr(self.view, "ghost_data"))

    def load(self, path) -> bool:
        """Мешът от .obj файла; False, ако го няма или е повреден."""
        from pathlib import Path
        path = Path(path)
        try:
            mesh = wheel_mesh.read_obj(path) if path.exists() else None
        except (OSError, ValueError):
            mesh = None
        if mesh is None:
            self.view.set_mesh(None)
            return False
        size = (mesh.vertices.max(axis=0) - mesh.vertices.min(axis=0)) * 1000
        self.view.set_mesh(mesh, f"{size[0]:.0f} x {size[1]:.0f} x {size[2]:.0f} mm (depth)")
        return True
