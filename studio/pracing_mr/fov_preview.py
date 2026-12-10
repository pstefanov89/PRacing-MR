"""Картинка на очилата за раздел „Поле“: какво се вижда през двете лещи и какво отрязва рязането.

Двете очи едно до друго, в тангенти (както ги вижда слоят): фонът е кокпит (скрийншот от играта или нарисуван),
отрязаното е в цвета на рамката, извън лещата е тъмно (ореол около лещата). Полето на очите е от очилата
(display_fov.txt), иначе Quest 3. Паралаксът между очите не се смята (за преценка на рязането не трябва).
10.12: рисува се с Qt (QPainter), без OpenCV (по-малък пакет). Картинките са RGB.
"""
from __future__ import annotations

import math

import numpy as np
from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import QColor, QImage, QPainter, QPen, QPolygonF

from . import fov

LENS_DARK = 0.18          # колко светло остава извън лещата (почти не се вижда)


def eyes_of(display) -> tuple:
    from .fov_check import QUEST3_LEFT
    if display is not None:
        return display.eyes
    l, r, u, d = QUEST3_LEFT
    return (l, r, u, d), (-r, -l, u, d)


def to_qimage(rgb: np.ndarray) -> QImage:
    rgb = np.ascontiguousarray(rgb, np.uint8)
    h, w = rgb.shape[:2]
    return QImage(rgb.data, w, h, 3 * w, QImage.Format_RGB888).copy()


def from_qimage(img: QImage) -> np.ndarray:
    img = img.convertToFormat(QImage.Format_RGB888)
    w, h, bpl = img.width(), img.height(), img.bytesPerLine()
    return np.frombuffer(img.constBits(), np.uint8, bpl * h).reshape(h, bpl)[:, : 3 * w].reshape(h, w, 3).copy()


def synthetic_cockpit(x0: float, x1: float, y0: float, y1: float, s: float) -> np.ndarray:
    """Нарисуван кокпит в тангенти [x0, x1] x [y0, y1] (s пиксела на тангент), RGB: небе, път, табло, колони, волан."""
    W, H = int(round((x1 - x0) * s)), int(round((y1 - y0) * s))
    px = lambda x: (x - x0) * s
    py = lambda y: (y1 - y) * s
    img = np.zeros((H, W, 3), np.uint8)
    hor = int(round(py(0.02)))
    t = np.arange(H) / max(1, hor)                           # небе: градиент
    sky = np.stack([150 - 30 * t, 200 - 40 * t, 235 - 60 * t], axis=-1)
    img[:] = np.where(np.arange(H)[:, None, None] < hor, sky[:, None, :], np.array([80, 90, 70]))
    q = to_qimage(img)
    p = QPainter(q)
    p.setPen(Qt.NoPen)
    p.setBrush(QColor(85, 85, 85))
    p.drawPolygon(QPolygonF([QPointF(px(-0.05), hor), QPointF(px(0.05), hor), QPointF(px(0.9), H),
                             QPointF(px(-0.9), H)]))
    p.setPen(QPen(QColor(220, 220, 220), max(1, int(s * 0.01))))
    p.drawLine(QPointF(px(0), hor), QPointF(px(0), H))
    p.setPen(Qt.NoPen)
    p.setBrush(QColor(80, 72, 70))                           # табло (по-светло: да не се слива с черна рамка)
    p.drawRect(QRectF(0, py(-0.30), W, H))
    p.setPen(QPen(QColor(50, 45, 45), max(2, int(s * 0.12))))
    for side in (-1, 1):                                     # колоните (A-pillar)
        p.drawLine(QPointF(px(side * 1.05), 0), QPointF(px(side * 0.70), py(-0.30)))
    p.setPen(QPen(QColor(15, 15, 15), max(2, int(s * 0.05))))
    p.setBrush(Qt.NoBrush)                                   # воланът (горната половина)
    p.drawArc(QRectF(px(0) - s * 0.36, py(-0.62) - s * 0.30, s * 0.72, s * 0.60), 0, 180 * 16)
    p.setPen(Qt.NoPen)
    p.setBrush(QColor(230, 160, 60))                         # дисплей
    p.drawRect(QRectF(px(-0.10), py(-0.36), s * 0.20, s * 0.10))
    p.end()
    return from_qimage(q)


def lens_glow(w: int, h: int) -> np.ndarray:
    """1 в лещата (елипса, вписана в полето на окото), меко към ~0 извън нея (ширина на ръба ~ w/60)."""
    y, x = np.mgrid[0:h, 0:w].astype(np.float32)
    d = np.hypot((x + 0.5 - w / 2) / (w / 2), (y + 0.5 - h / 2) / (h / 2))
    edge = max(2.0, w / 60) / (w / 2)
    return 1.0 / (1.0 + np.exp(np.clip((d - 1.0) / (0.6 * edge), -50, 50)))


def render(display, crop: fov.FovCrop, color=(0, 0, 0), background: np.ndarray | None = None,
           height: int = 300) -> np.ndarray:
    """RGB картинка: лявото и дясното око. background: RGB скрийншот (разтяга се по общото поле на двете очи)."""
    eyes = eyes_of(display)
    tl = [[math.tan(a) for a in e] for e in eyes]            # тангенти: ляво, дясно, горе, долу
    x0 = min(t[0] for t in tl)
    x1 = max(t[1] for t in tl)
    y1 = max(t[2] for t in tl)
    y0 = min(t[3] for t in tl)
    s = height / (y1 - y0)
    if background is not None:
        size = (int(round((x1 - x0) * s)), int(round((y1 - y0) * s)))
        scene = from_qimage(to_qimage(background).scaled(*size, Qt.IgnoreAspectRatio, Qt.SmoothTransformation))
    else:
        scene = synthetic_cockpit(x0, x1, y0, y1, s)
    rgb_color = np.array(color, np.uint8)
    panels = []
    for i, (eye, t) in enumerate(zip(eyes, tl)):
        cx0, cx1 = int(round((t[0] - x0) * s)), int(round((t[1] - x0) * s))
        cy0, cy1 = int(round((y1 - t[2]) * s)), int(round((y1 - t[3]) * s))
        p = scene[cy0:cy1, cx0:cx1].copy()
        h, w = p.shape[:2]
        # отрязаното -> цветът на рамката
        c = [math.tan(a) for a in fov.crop_eye(eye, crop, i)]
        kx0, kx1 = int(round((c[0] - t[0]) * s)), int(round((c[1] - t[0]) * s))
        ky0, ky1 = int(round((t[2] - c[2]) * s)), int(round((t[2] - c[3]) * s))
        keep = np.zeros((h, w), bool)
        keep[max(0, ky0):min(h, ky1), max(0, kx0):min(w, kx1)] = True
        p[~keep] = rgb_color
        # лещата: извън нея почти тъмно, ореол по ръба
        p = (p.astype(np.float32) * (LENS_DARK + (1 - LENS_DARK) * lens_glow(w, h)[..., None])).astype(np.uint8)
        q = to_qimage(p)
        painter = QPainter(q)
        painter.setBrush(Qt.NoBrush)
        if not keep.all():                                    # границата на изрязаното: тънка жълта линия
            painter.setPen(QPen(QColor(255, 210, 0), 1))
            painter.drawRect(max(0, kx0), max(0, ky0), min(w, kx1) - 1 - max(0, kx0), min(h, ky1) - 1 - max(0, ky0))
        painter.setRenderHint(QPainter.Antialiasing)
        painter.setPen(QPen(QColor(200, 200, 200), 1))
        painter.drawEllipse(QRectF(1, 1, w - 2, h - 2))
        painter.end()
        panels.append(from_qimage(q))
    hh = max(p.shape[0] for p in panels)
    pad = lambda p: np.vstack([p, np.full((hh - p.shape[0], p.shape[1], 3), 12, np.uint8)])
    gap = np.full((hh, max(6, height // 40), 3), 12, np.uint8)
    return np.hstack([pad(panels[0]), gap, pad(panels[1])])
