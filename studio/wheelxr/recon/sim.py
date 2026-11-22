"""Синтетичен волан и симулирани маски за тестване на реконструкцията."""
from __future__ import annotations

import numpy as np

from .camera import Camera, look_at


class SyntheticWheel:
    """Волан: тор (рим) + хъб (цилиндър) + 3 спици. Нормалата на диска е `normal`.
    Размери в метри. Подразбиране ~ GT Neo: диаметър 0.30 м."""

    def __init__(self, center=(0.0, 0.0, 0.0), normal=(0.0, 1.0, 0.0),
                 outer_radius=0.15, rim_thickness=0.03, hub_radius=0.04,
                 hub_depth=0.04, spoke_width=0.03, spoke_depth=0.02):
        self.c = np.asarray(center, float)
        n = np.asarray(normal, float)
        self.n = n / np.linalg.norm(n)
        # ортонормален базис в равнината на волана
        a = np.array([1.0, 0.0, 0.0]) if abs(self.n[0]) < 0.9 else np.array([0.0, 1.0, 0.0])
        self.u = np.cross(self.n, a)
        self.u /= np.linalg.norm(self.u)
        self.v = np.cross(self.n, self.u)
        self.R = outer_radius
        self.tube = rim_thickness / 2
        self.hub_r = hub_radius
        self.hub_h = hub_depth / 2
        self.sw = spoke_width / 2
        self.sh = spoke_depth / 2

    def contains(self, p: np.ndarray) -> np.ndarray:
        d = np.asarray(p, float) - self.c
        x = d @ self.u
        y = d @ self.v
        h = d @ self.n
        r = np.hypot(x, y)
        rim = (r - (self.R - self.tube)) ** 2 + h**2 <= self.tube**2
        hub = (r <= self.hub_r) & (np.abs(h) <= self.hub_h)
        spokes = np.zeros(len(d), dtype=bool)
        for ang in (np.pi / 2, np.pi / 2 + 2 * np.pi / 3, np.pi / 2 + 4 * np.pi / 3):
            ca, sa = np.cos(ang), np.sin(ang)
            along = x * ca + y * sa
            across = -x * sa + y * ca
            spokes |= (along >= 0) & (along <= self.R - self.tube) & (np.abs(across) <= self.sw) & (np.abs(h) <= self.sh)
        return rim | hub | spokes


def orbit_cameras(target, radius, n, width=320, height=240, fov_deg=70.0, elev_deg=(10, 50), seed=0):
    """Камери по сфера около целта, всички гледат към нея."""
    rng = np.random.default_rng(seed)
    f = 0.5 * width / np.tan(np.radians(fov_deg) / 2)
    cams = []
    for i in range(n):
        az = 2 * np.pi * i / n
        el = np.radians(rng.uniform(*elev_deg))
        eye = np.asarray(target) + radius * np.array(
            [np.cos(el) * np.cos(az), np.cos(el) * np.sin(az), np.sin(el)])
        R, t = look_at(eye, target)
        cams.append(Camera(f, f, width / 2, height / 2, width, height, R, t))
    return cams


def render_mask(wheel: SyntheticWheel, cam: Camera, samples_per_axis=None, grid_n=90, half=0.2, noise_px=0.0, seed=0):
    """Маска на волана от камера: проектира плътна точкова проба на обема."""
    c = wheel.c
    axes = np.linspace(-half, half, grid_n)
    gx, gy, gz = np.meshgrid(axes, axes, axes, indexing="ij")
    pts = np.stack([gx.ravel(), gy.ravel(), gz.ravel()], axis=1) + c
    inside = pts[wheel.contains(pts)]
    uv, z = cam.project(inside)
    ok = z > 0
    uv = uv[ok]
    if noise_px:
        rng = np.random.default_rng(seed)
        uv = uv + rng.normal(0, noise_px, uv.shape)
    mask = np.zeros((cam.height, cam.width), dtype=np.uint8)
    u = np.round(uv[:, 0]).astype(int)
    v = np.round(uv[:, 1]).astype(int)
    sel = (u >= 0) & (u < cam.width) & (v >= 0) & (v < cam.height)
    mask[v[sel], u[sel]] = 255
    # запълва дупките между проекциите на точките
    try:
        import cv2
        mask = cv2.morphologyEx(mask, cv2.MORPH_CLOSE, np.ones((5, 5), np.uint8))
    except ImportError:  # без OpenCV: просто разширяване
        m = mask > 0
        pad = np.pad(m, 2)
        out = np.zeros_like(m)
        for dy in range(5):
            for dx in range(5):
                out |= pad[dy:dy + m.shape[0], dx:dx + m.shape[1]]
        mask = (out * 255).astype(np.uint8)
    return mask
