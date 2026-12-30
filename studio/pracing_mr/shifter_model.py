"""26.12 (потребителят): готов 3D модел на скоростния лост, както при волана: файл или от споделените.

Записаният и споделеният модел (shifter_model.obj) е един файл в метри: x надясно, y нагоре, z към пилота, а началото е
там, където лостът излиза от кутията. Затова се дели без нищо друго: под y = 0 е кутията, над нея лостът (най-високото
свързано парче; друго над плочата остава при кутията). Ореолът е личен: слага се при записа за слоя, не в общия файл.
"""
from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path

import numpy as np

from . import model_import, wheel_mesh
from .wheel_mesh import Mesh

UP = {"y": np.eye(3), "z": np.array([[1.0, 0, 0], [0, 0, 1], [0, -1, 0]]),       # коя ос на файла е нагоре
      "x": np.array([[0, -1.0, 0], [1, 0, 0], [0, 0, 1]]),
      "-y": np.diag([1.0, -1, -1]), "-z": np.array([[1.0, 0, 0], [0, 0, -1], [0, 1, 0]]),
      "-x": np.array([[0, 1.0, 0], [-1, 0, 0], [0, 0, 1]])}
VOX = model_import.VOX
ROD_MM = 25          # лостът продължава толкова в кутията: наклонен, не се отделя от нея
HEIGHT_MM = (80.0, 900.0)


@dataclass
class ImportOptions:
    height_mm: float = 248.0    # целият: от дъното до върха на топката
    box_mm: float = 106.0       # от дъното до мястото, откъдето излиза лостът
    up: str = "z"               # повечето програми за 3D печат: z нагоре
    turn_deg: float = 0.0       # около вертикалата, + = наляво
    smooth_mm: float = 0.5


@dataclass
class ShifterMeshes:
    whole: Mesh
    body: Mesh
    lever: Mesh


def place(V: np.ndarray, F: np.ndarray, o: ImportOptions) -> np.ndarray:
    """Върховете в мм: y нагоре, 0 = горе на кутията. Оста на лоста отива в x = z = 0 след делението (parts)."""
    P = np.asarray(V, float) @ UP[o.up].T
    a = np.radians(o.turn_deg)
    P = P @ np.array([[np.cos(a), 0, np.sin(a)], [0, 1, 0], [-np.sin(a), 0, np.cos(a)]]).T
    tall = np.ptp(P[:, 1])
    if not np.isfinite(P).all() or tall <= 0:
        raise ValueError("the model is flat or damaged")
    if not 0 <= o.box_mm < o.height_mm:
        raise ValueError("the box must be lower than the whole shifter")
    P = P * (o.height_mm / tall)
    P[:, 1] -= P[:, 1].min() + o.box_mm
    if np.ptp(P, axis=0).max() > 1000:
        raise ValueError("the model is over a metre: is it only the shifter, and is the right side up?")
    return P


def _voxels(P: np.ndarray, F: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    """Плътни кубчета (както при волана) и мм на кубче [0, 0, 0]."""
    from scipy import ndimage
    lo = np.floor(P.min(0)) - 3 * VOX
    n = np.ceil((P.max(0) + 3 * VOX - lo) / VOX).astype(int) + 1
    pts = np.vstack([model_import.surface_points(P, F, 4 / (VOX / 2) ** 2), P])
    idx = np.clip(np.round((pts - lo) / VOX).astype(int), 0, n - 1)
    occ = np.zeros(n, bool)
    occ[tuple(idx.T)] = True
    return ndimage.binary_fill_holes(ndimage.binary_closing(occ, iterations=1)), lo


def _split(occ: np.ndarray, lo: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    """Кутията и лостът."""
    from scipy import ndimage
    cut = int(round((0 - lo[1]) / VOX)) + 1          # първият ред над плочата
    above = occ.copy()
    above[:, :cut] = False
    lab, n = ndimage.label(above, np.ones((3, 3, 3)))
    if not n:
        raise ValueError("nothing is above the box: check its height")
    top = np.max(np.nonzero(above.any(axis=(0, 2)))[0])
    ids = np.unique(lab[:, top])
    lever = lab == ids[ids > 0][0]
    body = occ & ~lever
    first = np.min(np.nonzero(lever.any(axis=(0, 2)))[0])
    lever[:, max(0, first - int(ROD_MM / VOX)):first] |= lever[:, first][:, None, :]
    return body, lever


def _mesh(occ: np.ndarray, lo: np.ndarray, margin_mm: float, smooth_mm: float) -> Mesh:
    from scipy import ndimage
    from skimage import measure
    pad = int(np.ceil((margin_mm + 3 * smooth_mm) / VOX)) + 2
    occ = np.pad(occ, pad)
    if margin_mm > 0:
        occ = ndimage.distance_transform_edt(~occ) <= margin_mm / VOX
    field = occ.astype(np.float32)
    if smooth_mm > 0:
        field = ndimage.gaussian_filter(field, smooth_mm / VOX)
    if field.max() <= 0.5:
        raise ValueError("a part is too thin to show")
    v, f, _, _ = measure.marching_cubes(field, 0.5)
    v, f = wheel_mesh.simplify((v * VOX + lo - pad * VOX) / 1000.0, f[:, ::-1].astype(np.int64),
                               model_import.GAME_CELL_MM / 1000.0)
    return Mesh(v, f)


def _axis(lever: np.ndarray, lo: np.ndarray) -> tuple[float, float]:
    """x, z на оста: средата на лоста малко над кутията (топката може да е наклонена или крива)."""
    cut = int(round((0 - lo[1]) / VOX)) + 1
    x, _y, z = np.nonzero(lever[:, cut + 2:cut + 17])
    if not len(x):
        x, _y, z = np.nonzero(lever)
    return tuple(float((c.min() + c.max()) / 2 * VOX + o) for c, o in ((x, lo[0]), (z, lo[2])))


def _public(P: np.ndarray, F: np.ndarray) -> Mesh:
    """За общия файл: самата повърхност, опростена. Не е минала през кубчетата: иначе всяко споделяне надебелява."""
    cell = 1.5
    v, f = wheel_mesh.simplify(P / 1000.0, F, cell / 1000.0)
    while len(f) > 100_000:
        cell *= 1.4
        v, f = wheel_mesh.simplify(P / 1000.0, F, cell / 1000.0)
    return Mesh(v, f)


def parts(P: np.ndarray, F: np.ndarray, margin_mm: float, smooth_mm: float = 0.5, center: bool = True) -> ShifterMeshes:
    model_import.load_libs()
    F = np.asarray(F, np.int64)
    occ, lo = _voxels(P, F)
    body, lever = _split(occ, lo)
    if center:
        x, z = _axis(lever, lo)
        P, lo = P - [x, 0, z], lo - [x, 0, z]
    empty = Mesh(np.zeros((0, 3)), np.zeros((0, 3), np.int64))
    return ShifterMeshes(_public(P, F), _mesh(body, lo, margin_mm, smooth_mm) if body.any() else empty,
                         _mesh(lever, lo, margin_mm, smooth_mm))


def import_file(path: str | Path, o: ImportOptions, margin_mm: float) -> ShifterMeshes:
    V, F = model_import.load(path)
    return parts(place(V, F, o), F, margin_mm, o.smooth_mm)


def from_ready(path: str | Path, margin_mm: float) -> ShifterMeshes:
    """Наш файл (shifter_model.obj или споделен): осите и мярката са готови."""
    m = wheel_mesh.read_obj(path)
    got = parts(m.vertices * 1000.0, m.faces, margin_mm, center=False)
    got.whole = m
    return got


def height_mm(mesh: Mesh) -> float:
    return round(float(np.ptp(mesh.vertices[:, 1])) * 1000, 1)


def write(m: ShifterMeshes, folder: str | Path) -> None:
    folder = Path(folder)
    for name, mesh in (("shifter_model.obj", m.whole), ("shifter.obj", m.body), ("shifter_lever.obj", m.lever)):
        tmp = folder / (name + ".tmp")
        wheel_mesh.write_obj(mesh, tmp)
        os.replace(tmp, folder / name)
