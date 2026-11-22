"""Visual hull чрез вокселно изрязване по силуети."""
from __future__ import annotations

import numpy as np

from .camera import Camera


def make_grid(center, half_extent, n):
    """Равномерна вокселна мрежа. Връща (points (n^3,3), step)."""
    c = np.asarray(center, float)
    axes = [np.linspace(c[i] - half_extent, c[i] + half_extent, n) for i in range(3)]
    gx, gy, gz = np.meshgrid(*axes, indexing="ij")
    pts = np.stack([gx.ravel(), gy.ravel(), gz.ravel()], axis=1)
    step = 2 * half_extent / (n - 1)
    return pts, step


def carve(points: np.ndarray, cameras, masks, min_views_fraction: float = 1.0):
    """Запазва вокселите, които попадат в силуета на поне дял `min_views_fraction`
    от кадрите, в които са видими (пред камерата и в кадъра).

    Воксел извън кадъра не се брои като "против" (камерата не го вижда).
    """
    keep = np.ones(len(points), dtype=bool)
    votes_in = np.zeros(len(points), dtype=int)
    votes_seen = np.zeros(len(points), dtype=int)
    for cam, mask in zip(cameras, masks):
        uv, z = cam.project(points)
        u = np.round(uv[:, 0]).astype(int)
        v = np.round(uv[:, 1]).astype(int)
        inside = (z > 0) & (u >= 0) & (u < cam.width) & (v >= 0) & (v < cam.height)
        hit = np.zeros(len(points), dtype=bool)
        hit[inside] = mask[v[inside], u[inside]] > 0
        votes_seen += inside
        votes_in += hit
    seen = votes_seen > 0
    frac = np.where(seen, votes_in / np.maximum(votes_seen, 1), 0.0)
    keep = seen & (frac >= min_views_fraction)
    return keep
