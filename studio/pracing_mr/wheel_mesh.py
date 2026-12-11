"""3D меш на волана за chroma key слоя: формат (OBJ в метри), четене/запис и опростяване.

Координати в метри: X надясно, Y нагоре, +Z към пилота; началото е оста на волана, лицето е при z = 0.
10.12: моделът идва само от готов файл (model_import); силуетът и екструдирането са махнати.
"""
from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

import numpy as np


@dataclass
class Mesh:
    vertices: np.ndarray  # (N, 3) float, метри
    faces: np.ndarray  # (M, 3) int, индекси от 0


def simplify(v: np.ndarray, f: np.ndarray, cell: float) -> tuple[np.ndarray, np.ndarray]:
    """09.12: по-малко триъгълници с остри ръбове: върховете в една клетка (cell, в единиците на v) стават един,
    сложен там, където най-добре пасва на равнините на триъгълниците около него (quadric error, Lindstrom 2000),
    а не в средата им (средното заобля ръбовете и прави бодли)."""
    v = np.asarray(v, float)
    f = np.asarray(f, np.int64)
    if len(f) == 0:
        return v, f
    q = np.floor(v / cell).astype(np.int64)
    q -= q.min(axis=0)
    d = q.max(axis=0) + 1
    _, inv = np.unique((q[:, 0] * d[1] + q[:, 1]) * d[2] + q[:, 2], return_inverse=True)   # 1D: много по-бързо
    inv = inv.reshape(-1)
    n = int(inv.max()) + 1
    t = v[f]
    nrm = np.cross(t[:, 1] - t[:, 0], t[:, 2] - t[:, 0])
    area = np.linalg.norm(nrm, axis=1)
    ok = area > 0
    nrm[ok] /= area[ok, None]
    p = np.column_stack([nrm, -(nrm * t[:, 0]).sum(axis=1)])            # равнината ax + by + cz + d = 0
    Qf = (area[:, None, None] * p[:, :, None] * p[:, None, :])[ok]       # тежест = площта
    Q = np.zeros((n, 4, 4))
    for k in range(3):
        np.add.at(Q, inv[f[ok, k]], Qf)
    cnt = np.bincount(inv, minlength=n)
    mean = np.zeros((n, 3))
    np.add.at(mean, inv, v)
    mean /= np.maximum(cnt, 1)[:, None]
    A, b = Q[:, :3, :3], -Q[:, :3, 3]
    lam = 1e-3 * np.trace(A, axis1=1, axis2=2)[:, None] / 3 + 1e-18      # към средата, ако е неопределено (равнина)
    x = np.linalg.solve(A + lam[:, :, None] * np.eye(3), (b + lam * mean)[:, :, None])[:, :, 0]
    far = np.abs(x - mean).max(axis=1) > cell                           # излетял (почти успоредни равнини)
    x[far] = mean[far]
    nf = inv[f]
    nf = nf[(nf[:, 0] != nf[:, 1]) & (nf[:, 1] != nf[:, 2]) & (nf[:, 0] != nf[:, 2])]
    sf = np.sort(nf, axis=1)
    if n < 2_000_000:                                                     # n^3 се събира в int64
        _, first = np.unique((sf[:, 0] * n + sf[:, 1]) * n + sf[:, 2], return_index=True)  # двойниците махнати
    else:
        _, first = np.unique(sf, axis=0, return_index=True)
    nf = nf[np.sort(first)]
    used = np.unique(nf)
    remap = np.full(n, -1, np.int64)
    remap[used] = np.arange(len(used))
    return x[used], remap[nf]


def write_obj(mesh: Mesh, path: str | Path) -> None:
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    lines = ["# PRacing MR wheel mesh (meters)"]
    lines += [f"v {x:.6f} {y:.6f} {z:.6f}" for x, y, z in mesh.vertices]
    lines += [f"f {a + 1} {b + 1} {c + 1}" for a, b, c in mesh.faces]
    path.write_text("\n".join(lines) + "\n", encoding="ascii")


def read_obj(path: str | Path) -> Mesh:
    verts, faces = [], []
    for line in Path(path).read_text(encoding="ascii").splitlines():
        parts = line.split()
        if not parts:
            continue
        if parts[0] == "v":
            verts.append([float(p) for p in parts[1:4]])
        elif parts[0] == "f":
            idx = [int(p.split("/")[0]) - 1 for p in parts[1:]]
            faces += [[idx[0], idx[i], idx[i + 1]] for i in range(1, len(idx) - 1)]
    return Mesh(np.array(verts), np.array(faces, dtype=np.int64))
