"""27.12 (потребителят): бутон боксът: мястото му (button_box.ini, огледало на layer/include/pracing/button_box.h) и
моделът му (button_box.obj): един неподвижен предмет в цвета на ключа.

Осите са като на волана: x надясно, y нагоре, z към пилота; началото е средата на модела, лицето е към +z.
PXN CB1: размерите 184 x 144 x 78.5 mm са от сайта на PXN, копчетата - от снимката му отпред с мащаба на кутията, колко
стърчат - от снимките отстрани (не са мерени). Ключетата заемат и двете си положения.
"""
from __future__ import annotations

import math
from dataclasses import dataclass, fields
from pathlib import Path

import numpy as np

from . import shifter, shifter_model as sm, wheel_mesh
from .ini import ini_lines, ini_text
from .shifter import _box, _join, _lathe
from .wheel_mesh import Mesh

SECTION = "button_box"
CB1, BOX = "cb1", "box"
WHOLE, PART = "button_box_model.obj", "button_box.obj"


@dataclass
class BoxPlace:
    x: float = -0.34            # метри спрямо волана: надясно, нагоре, към пилота
    y: float = -0.06
    z: float = 0.0
    yaw_deg: float = 0.0
    pitch_deg: float = 0.0
    scale: float = 1.0
    stretch: tuple = (1.0, 1.0, 1.0)    # 29.12: ширина, височина, дебелина спрямо файла: габаритите от overlay-а
    resizable: bool = False             # проста кутия: overlay-ът показва габаритите
    behind: bool = False                # нещата от играта пред бокса го закриват


def format_place(p: BoxPlace) -> str:
    return ini_text(SECTION, f"position {p.x:.5f} {p.y:.5f} {p.z:.5f}\nyaw {p.yaw_deg:.3f}\npitch {p.pitch_deg:.3f}\n"
                             f"scale {p.scale:.4f}\nstretch {p.stretch[0]:.4f} {p.stretch[1]:.4f} {p.stretch[2]:.4f}\n"
                             f"resizable {int(p.resizable)}\nbehind {int(p.behind)}\n")


def parse_place(text: str) -> BoxPlace:
    """Липсващите ключове остават по подразбиране; счупена стойност: ValueError (като в C++)."""
    p = BoxPlace()
    for line in ini_lines(text, SECTION).splitlines():
        key, *rest = line.split()
        if key == "position":
            if len(rest) < 3:
                raise ValueError("position needs 3 values")
            p.x, p.y, p.z = (min(max(shifter._number(v), -1.5), 1.5) for v in rest[:3])
        elif key == "stretch":
            if len(rest) < 3:
                raise ValueError("stretch needs 3 values")
            p.stretch = tuple(min(max(shifter._number(v), 0.1), 10.0) for v in rest[:3])
        elif key in ("resizable", "behind"):
            if rest[0] not in ("0", "1"):
                raise ValueError(f"{key} must be 0 or 1")
            setattr(p, key, rest[0] == "1")
        elif key in ("yaw", "pitch", "scale"):
            lo, hi = shifter._LIMITS[key]
            setattr(p, key if key == "scale" else key + "_deg", min(max(shifter._number(rest[0]), lo), hi))
    return p


def load(path: str | Path) -> BoxPlace | None:
    try:
        return parse_place(Path(path).read_text(encoding="ascii"))
    except (OSError, ValueError, IndexError):
        return None


def save(p: BoxPlace, path: str | Path) -> None:
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".tmp")
    tmp.write_bytes(format_place(p).encode("ascii"))
    tmp.replace(path)


@dataclass
class BoxSize:
    """Проста кутия, мерките в мм (с линийка, без ореола)."""
    width: float = 150.0        # отляво надясно
    height: float = 120.0       # отдолу нагоре по лицето
    depth: float = 45.0         # дебелина без копчетата
    controls: float = 15.0      # колко стърчат копчетата
    margin: float = 2.0         # ореол около всичко


SIZE_LIMITS = {"width": (30, 600), "height": (30, 600), "depth": (5, 300), "controls": (0, 100), "margin": (0, 20)}


def size_from_dict(d) -> BoxSize:
    """От studio.json: непознатото се пропуска, счупеното е по подразбиране, числата са в границите."""
    s = BoxSize()
    for f in fields(BoxSize):
        v = d.get(f.name) if isinstance(d, dict) else None
        if isinstance(v, (int, float)) and not isinstance(v, bool) and math.isfinite(v):
            lo, hi = SIZE_LIMITS[f.name]
            setattr(s, f.name, float(min(max(v, lo), hi)))
    return s


def in_the_game(s: BoxSize, p: BoxPlace, roll_deg: float) -> BoxSize:
    """Мерките, които се виждат: кутията от файла, разтеглена от overlay-а. Там дебелината е една, с копчетата."""
    w, h, d = (k * p.scale for k in p.stretch)
    if roll_deg in (90, -90):
        w, h = h, w                 # осите на overlay-а са на монтираната кутия
    m, thick = 2 * s.margin, s.depth + s.controls
    k = max(thick * d + m * (d - 1), 1.0) / thick
    got = {"width": s.width * w + m * (w - 1), "height": s.height * h + m * (h - 1), "depth": s.depth * k,
           "controls": s.controls * k}
    return BoxSize(margin=s.margin, **{key: round(min(max(v, SIZE_LIMITS[key][0]), SIZE_LIMITS[key][1]), 1)
                                       for key, v in got.items()})


def _plate(w: float, h: float, r: float, z0: float, z1: float, cx: float = 0, cy: float = 0):
    """Правоъгълник със заоблени ъгли, от z0 до z1. Лицето е от пръстени с къси страни: картинката в Studio подрежда
    цели триъгълници по дълбочина и дългите закриваха копчетата."""
    r = min(r, w / 2, h / 2)
    corners = [(cx + sx * (w / 2 - r) + r * math.cos(a), cy + sy * (h / 2 - r) + r * math.sin(a))
               for q, (sx, sy) in enumerate(((1, 1), (-1, 1), (-1, -1), (1, -1)))
               for a in np.radians(np.linspace(q * 90, q * 90 + 90, 7))]
    p = []
    for a, b in zip(corners, corners[1:] + corners[:1]):
        k = max(1, math.ceil(math.dist(a, b) / 14))
        p += [(a[0] + (b[0] - a[0]) * i / k, a[1] + (b[1] - a[1]) * i / k) for i in range(k)]
    n, rings = len(p), max(1, round(min(w, h) / 24))
    scales = [(z0, i / rings) for i in range(1, rings + 1)] + [(z1, i / rings) for i in range(rings, 0, -1)]
    v = [[cx + (x - cx) * s, cy + (y - cy) * s, z] for z, s in scales for x, y in p] + [[cx, cy, z0], [cx, cy, z1]]
    f, last = [], (len(scales) - 1) * n
    for i in range(n):
        j = (i + 1) % n
        for o in range(0, last, n):
            f += [[o + i, o + j, o + j + n], [o + i, o + j + n, o + i + n]]
        f += [[last + n, j, i], [last + n + 1, last + i, last + j]]
    return np.array(v, float), np.array(f)


def _round(cx: float, cy: float, profile):
    """Кръгло копче: (радиус, височина над лицето) по оста z."""
    v, f = _lathe(profile, 28)
    return np.column_stack([v[:, 0] + cx, v[:, 1] * 0 - v[:, 2] + cy, v[:, 1]]), f


# PXN CB1, мм; (0, 0) е средата на лицето
_W, _H, _DEPTH, _STICK = 144.0, 184.0, 47.0, 31.5       # 47 + 31.5 = 78.5
_BUTTON_X, _BUTTON_Y = (-50.6, -22.5), (25.8, -0.5, -26.5, -52.4)
_TOGGLE_X, _TOGGLE_Y = (-48.6, -16.0, 16.2, 48.4), -80.8


def _cb1(m: float) -> list:
    def knob(x, y, r, h):
        return _round(x, y, [(r + m, -5), (r + m, h + m)])
    parts = [_plate(_W + 2 * m, _H + 2 * m, 10 + m, -_DEPTH - m, m)]
    parts += [knob(x, 66.2, 11, 17) for x in (-52.1, -19.6)]                               # ABS, TC
    parts += [_plate(18 + 2 * m, 41 + 2 * m, 2 + m, -5, 22 + m, 10.9, 64.8)]               # ключето с капак
    parts += [knob(43.9, 67.5, 16.1, 17)]                                                  # ENGINE START
    parts += [knob(x, y, 10.2, 9) for x in _BUTTON_X for y in _BUTTON_Y]
    parts += [knob(x, -14.2, 6.3, 8) for x in (22.4, 50.6)]                                # ESC, ENTER
    parts += [_round(36.5, -48.3, [(13.5 + m, -5), (13.5 + m, 3 + m), (7.5 + m, 11 + m), (7.5 + m, _STICK + m)])]
    for x in _TOGGLE_X:
        parts += [knob(x, _TOGGLE_Y, 7, 3), _plate(7 + 2 * m, 16 + 2 * m, 3 + m, -5, 16 + m, x, _TOGGLE_Y)]
    middle = (_STICK - _DEPTH) / 2                                                         # началото е средата
    return [(v - [0, 0, middle], f) for v, f in parts]


def _simple(s: BoxSize) -> list:
    m, total = s.margin, s.depth + s.controls
    back, face = -total / 2, -total / 2 + s.depth
    r = min(6.0, s.width / 4, s.height / 4)
    parts = [_plate(s.width + 2 * m, s.height + 2 * m, r + m, back - m, face + m)]
    if s.controls > 0:          # копчетата са по-навътре от ръба
        inset = 2 * min(8.0, s.width / 6, s.height / 6)
        parts.append(_plate(s.width - inset + 2 * m, s.height - inset + 2 * m, r + m, face - 1, face + s.controls + m))
    return parts


def ready_mesh(model: str, s: BoxSize, margin: float) -> Mesh:
    """CB1 или кутията по размери, изправени."""
    return _join(_cb1(margin) if model == CB1 else _simple(BoxSize(s.width, s.height, s.depth, s.controls, margin)))


def rolled(mesh: Mesh, roll_deg: float) -> Mesh:
    """Монтиран настрани или обратно: завъртян в равнината на лицето (+ = наляво, обратно на часовника)."""
    c, s = round(math.cos(math.radians(roll_deg))), round(math.sin(math.radians(roll_deg)))
    return Mesh(mesh.vertices @ np.array([[c, -s, 0], [s, c, 0], [0, 0, 1]], float).T, mesh.faces)


# --- готов 3D модел: файл или споделен (както при волана и лоста) ---

@dataclass
class ImportOptions:
    height_mm: float = 184.0    # отдолу нагоре по лицето
    up: str = "y"               # легнал по гръб, както се печата: горният край е към y, лицето към z
    turn_deg: float = 0.0       # около вертикалата, + = наляво


@dataclass
class BoxMeshes:
    whole: Mesh                 # общият файл: изправен, без ореола
    part: Mesh                  # за слоя


def _solid(P: np.ndarray, F: np.ndarray, margin_mm: float) -> Mesh:
    occ, lo = sm._voxels(P, F)
    return sm._mesh(occ, lo, margin_mm, 0.5)


def import_file(path: str | Path, o: ImportOptions, margin_mm: float, roll_deg: float = 0) -> BoxMeshes:
    sm.model_import.load_libs()
    V, F = sm.model_import.load(path)
    F = np.asarray(F, np.int64)
    P = sm.place(V, F, sm.ImportOptions(height_mm=o.height_mm, box_mm=0.0, up=o.up, turn_deg=o.turn_deg))
    P = P - (P.min(0) + P.max(0)) / 2
    return BoxMeshes(sm._public(P, F), rolled(_solid(P, F, margin_mm), roll_deg))


def from_ready(path: str | Path, margin_mm: float, roll_deg: float = 0) -> BoxMeshes:
    """Наш файл (button_box_model.obj или споделен): осите и мярката са готови."""
    sm.model_import.load_libs()
    m = wheel_mesh.read_obj(path)
    return BoxMeshes(m, rolled(_solid(m.vertices * 1000.0, m.faces, margin_mm), roll_deg))


def write_obj(mesh: Mesh, path: Path) -> None:
    tmp = path.with_name(path.name + ".tmp")
    wheel_mesh.write_obj(mesh, tmp)
    tmp.replace(path)


def write(m: BoxMeshes, folder: str | Path) -> None:
    write_obj(m.whole, Path(folder) / WHOLE)
    write_obj(m.part, Path(folder) / PART)
