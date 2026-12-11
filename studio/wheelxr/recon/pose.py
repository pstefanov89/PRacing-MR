"""Оценка на позата на диск (волан) от облак точки (visual hull)."""
from __future__ import annotations

import numpy as np


def estimate_wheel_pose(points: np.ndarray):
    """Връща (център, нормала, радиус) на диск-подобен обект.

    Център = средно на точките; нормала = ос с най-малка дисперсия (PCA);
    радиус = 98-ми перцентил на разстоянието в равнината.
    Нормалата има неопределен знак; насочваме я към +z компонента >= 0,
    ако е възможно (потребителят може да я обърне при доправяне).
    """
    pts = np.asarray(points, float)
    if len(pts) < 10:
        raise ValueError("not enough points")
    c = pts.mean(axis=0)
    q = pts - c
    cov = q.T @ q / len(q)
    w, V = np.linalg.eigh(cov)
    n = V[:, 0]
    if n[np.argmax(np.abs(n))] < 0:
        n = -n
    in_plane = q - np.outer(q @ n, n)
    radius = float(np.percentile(np.linalg.norm(in_plane, axis=1), 98))
    return c, n, radius
