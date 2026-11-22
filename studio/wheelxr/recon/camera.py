"""Пинхол камера и проекция. Поза camera-to-world (R, t), оси OpenCV:
x надясно, y надолу, z напред."""
from __future__ import annotations

from dataclasses import dataclass

import numpy as np


@dataclass
class Camera:
    fx: float
    fy: float
    cx: float
    cy: float
    width: int
    height: int
    R: np.ndarray  # 3x3 camera->world
    t: np.ndarray  # camera position in world

    def project(self, pts_world: np.ndarray):
        """(N,3) -> (N,2) пиксели и (N,) дълбочина."""
        pc = (np.asarray(pts_world) - self.t) @ self.R  # world->camera (R^T)
        z = pc[:, 2]
        with np.errstate(divide="ignore", invalid="ignore"):
            u = self.fx * pc[:, 0] / z + self.cx
            v = self.fy * pc[:, 1] / z + self.cy
        return np.stack([u, v], axis=1), z


def look_at(eye, target, up=(0.0, 0.0, 1.0)):
    """camera->world R, t за камера в `eye`, гледаща към `target`."""
    eye = np.asarray(eye, float)
    f = np.asarray(target, float) - eye
    f /= np.linalg.norm(f)
    up = np.asarray(up, float)
    r = np.cross(f, up)
    if np.linalg.norm(r) < 1e-9:
        up = np.array([0.0, 1.0, 0.0])
        r = np.cross(f, up)
    r /= np.linalg.norm(r)
    d = np.cross(f, r)  # "надолу" в камерата
    R = np.stack([r, d, f], axis=1)
    return R, eye
