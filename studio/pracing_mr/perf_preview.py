"""27.12 (потребителят): панелът с производителността, както ще се вижда в играта, докато го нагласяваш в Studio.

Горе: самият панел, нарисуван от слоя (layer/src/perf_preview.cpp, същият код като в играта), с примерни числа.
Долу: къде стои в погледа: размер, наклон и завъртане в перспектива, гледано право напред от седалката.
"""
from __future__ import annotations

import ctypes
import math
import sys

import numpy as np
from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import QColor, QImage, QPainter, QPainterPath, QPen, QPolygonF, QTransform
from PySide6.QtWidgets import QWidget

from . import layer_install, perf, theme

FULL_W, MAX_H = 512, 640        # kPerfImageWidth, kPerfImageMaxHeight
BACK = (38, 42, 48)             # зад панела: колкото да личи прозрачният фон
HALF_W, HALF_H = 50.0, 36.0     # градуси, които показва долната картинка


def draw_panel(p: perf.Perf) -> np.ndarray | None:
    """Панелът като RGBA (h, w, 4), цветът е умножен по alpha; None: няма слой (не е Windows, стар или липсващ DLL).
    DLL-ът се пуска веднага: иначе Studio би пречил да бъде сменен."""
    dll = layer_install.build_dir() / f"{layer_install.LAYER}.dll"
    if sys.platform != "win32" or not dll.exists():
        return None
    k32 = ctypes.WinDLL("kernel32", use_last_error=True)
    k32.FreeLibrary.argtypes = [ctypes.c_void_p]
    try:
        lib = ctypes.CDLL(str(dll))
    except OSError:
        return None
    try:
        fn = lib.pracing_perf_preview
        fn.argtypes = [ctypes.c_char_p, ctypes.c_void_p, ctypes.c_int, ctypes.POINTER(ctypes.c_int),
                       ctypes.POINTER(ctypes.c_int)]
        buf = np.zeros(FULL_W * MAX_H * 4, np.uint8)
        w, h = ctypes.c_int(), ctypes.c_int()
        if not fn(perf.format_perf(p).encode("ascii"), buf.ctypes.data, buf.size, ctypes.byref(w), ctypes.byref(h)):
            return None
        return buf[: w.value * h.value * 4].reshape(h.value, w.value, 4).copy()
    except AttributeError:
        return None
    finally:
        k32.FreeLibrary(lib._handle)


def over_back(rgba: np.ndarray) -> QImage:
    """Върху фона, смесено в линейно като в очилата."""
    lin = lambda c: np.where(c <= 0.04045, c / 12.92, ((c + 0.055) / 1.055) ** 2.4)  # noqa: E731
    a = rgba[..., 3:] / 255.0
    out = lin(rgba[..., :3] / 255.0) + lin(np.array(BACK) / 255.0) * (1 - a)
    out = np.where(out <= 0.0031308, out * 12.92, 1.055 * np.maximum(out, 1e-9) ** (1 / 2.4) - 0.055)
    rgb = np.ascontiguousarray((np.clip(out, 0, 1) * 255 + 0.5).astype(np.uint8))
    return QImage(rgb.data, rgb.shape[1], rgb.shape[0], 3 * rgb.shape[1], QImage.Format_RGB888).copy()


def corners(p: perf.Perf, aspect: float, part: float = 1.0) -> list[tuple[float, float, float]]:
    """Ъглите (горе ляво, горе дясно, долу дясно, долу ляво) спрямо окото: x надясно, y нагоре, z назад. Огледало на
    PerfLocalPose; part: каква част от пълната ширина е панелът (късият е по-тесен)."""
    at = p.front if p.head else p.cockpit
    flat = math.hypot(at.x, at.z)
    yaw = (math.atan2(-at.x, at.z) if flat > 1e-4 else 0.0) - math.radians(at.turn)
    pitch = math.atan2(at.y, flat) + math.radians(at.tilt)
    hw = p.size_m * part / 2
    hh = hw * aspect
    out = []
    cr, sr = math.cos(math.radians(at.roll)), math.sin(math.radians(at.roll))      # 29.12: по часовника
    for x, y in ((-hw, hh), (hw, hh), (hw, -hh), (-hw, -hh)):
        x, y = x * cr + y * sr, -x * sr + y * cr
        yy, zz = y * math.cos(pitch), y * math.sin(pitch)
        out.append((x * math.cos(yaw) + zz * math.sin(yaw) + at.x, yy + at.y, -x * math.sin(yaw) + zz * math.cos(yaw) - at.z))
    return out


class PerfPreview(QWidget):
    def __init__(self):
        super().__init__()
        self.setMinimumSize(380, 560)
        self.p = perf.Perf()
        self.image: QImage | None = None
        self.full_h = 0             # височината на Full

    def set_perf(self, p: perf.Perf) -> None:
        self.p = p
        rgba = draw_panel(p)
        self.image = None if rgba is None else over_back(rgba)
        if rgba is not None and not self.full_h:
            full = draw_panel(perf.Perf(show=perf.FULL))
            self.full_h = 0 if full is None else full.shape[0]
        self.update()

    def view_rect(self) -> QRectF:
        w = self.width()
        h = min(w * math.tan(math.radians(HALF_H)) / math.tan(math.radians(HALF_W)), self.height() * 0.5)
        return QRectF(0, self.height() - h, w, h)

    def panel_rect(self) -> QRectF:
        """Панелът горе. 27.12 (потребителят: „медиума е по-голям от цялото“): един мащаб за всички изгледи, този, при
        който се събира Full; преди всеки се вместваше сам и високият Full излизаше по-дребен."""
        room = QRectF(0, 0, self.width(), self.view_rect().top() - 40)
        s = min((room.width() - 24) / FULL_W, (room.height() - 24) / max(self.full_h, self.image.height()), 1.0)
        w, h = self.image.width() * s, self.image.height() * s
        return QRectF(room.center().x() - w / 2, room.center().y() - h / 2, w, h)

    def quad(self) -> QPolygonF | None:
        """Къде е панелът в долната картинка; None = зад човека или извън нея."""
        if self.image is None:
            return None
        r = self.view_rect()
        k = r.width() / 2 / math.tan(math.radians(HALF_W))
        pts = []
        for x, y, z in corners(self.p, self.image.height() / self.image.width(), self.image.width() / FULL_W):
            if z > -0.05:
                return None
            pts.append(QPointF(r.center().x() + k * x / -z, r.center().y() - k * y / -z))
        q = QPolygonF(pts)
        return q if q.boundingRect().intersects(r) else None

    def paintEvent(self, _event) -> None:
        g = QPainter(self)
        g.setRenderHints(QPainter.Antialiasing | QPainter.SmoothPixmapTransform)
        r = self.view_rect()
        if self.image is None:
            g.setPen(QColor(theme.MUTED))
            g.drawText(self.rect(), Qt.AlignCenter, "No preview: the layer is not here.")
            return
        # панелът, четлив
        room = QRectF(0, 0, self.width(), r.top() - 40)
        g.fillRect(room, QColor(*BACK))
        g.drawImage(self.panel_rect(), self.image)
        # къде стои
        g.setPen(QColor(theme.MUTED))
        where = "follows your head" if self.p.head else "stays in the cockpit"
        g.drawText(QRectF(0, r.top() - 28, self.width(), 22), Qt.AlignLeft | Qt.AlignVCenter, f"Looking straight ahead; it {where}")
        clip = QPainterPath()
        clip.addRoundedRect(r, 8, 8)
        g.setClipPath(clip)
        g.fillRect(r, QColor(*BACK))
        c, k = r.center(), r.width() / 2 / math.tan(math.radians(HALF_W))
        g.setPen(QPen(QColor(theme.LINE_STRONG), 2))
        if not self.p.head:                         # за ориентир: волан 30 см, 55 см напред и 35 см под очите
            rx = k * 0.15 / 0.55
            g.drawEllipse(QPointF(c.x(), c.y() + k * 0.35 / 0.55), rx, rx * 0.85)
        g.drawLine(QPointF(c.x() - 9, c.y()), QPointF(c.x() + 9, c.y()))
        g.drawLine(QPointF(c.x(), c.y() - 9), QPointF(c.x(), c.y() + 9))
        q = self.quad()
        if q is None:
            at = self.p.front if self.p.head else self.p.cockpit
            g.setPen(QColor(theme.TEXT_2))
            side = "right" if at.x > 0 else "left"
            g.drawText(r.adjusted(12, 8, -12, -8), Qt.AlignTop | (Qt.AlignRight if at.x > 0 else Qt.AlignLeft),
                       f"Out of this view: look {side} to see it")
            return
        # първо смалена гладко: умалена направо от QTransform, буквите се разпадат
        small = self.image.scaledToWidth(max(8, min(self.image.width(), round(q.boundingRect().width() * self.devicePixelRatioF()))),
                                         Qt.SmoothTransformation)
        w, h = small.width(), small.height()
        t = QTransform()
        if QTransform.quadToQuad(QPolygonF([QPointF(0, 0), QPointF(w, 0), QPointF(w, h), QPointF(0, h)]), q, t):
            g.setTransform(t, True)
            g.drawImage(0, 0, small)
