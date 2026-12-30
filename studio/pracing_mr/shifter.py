"""Скоростният лост (H): мястото му (shifter.ini, огледало на layer/include/pracing/shifter.h) и моделът му.

Моделът се прави от размерите: кутия с основа + лост с топка. Осите са като на волана: x надясно, y нагоре, z към
пилота, в метри; началото е средата на горната плоча. Лостът е отделен файл: слоят го накланя към включената предавка.
Размерите по подразбиране са на лост от AliExpress (6+R, квадратна черна кутия; потребителят го има): кутията и
основата са от чертежа на продавача, лостът, топката и кулисата - от снимка, с мащаба на кутията.
"""
from __future__ import annotations

import math
from dataclasses import dataclass, fields
from pathlib import Path

import numpy as np

from .ini import ini_lines, ini_text
from .wheel_mesh import Mesh, write_obj

SECTION = "shifter"
REVERSE = ("right", "left")     # долу вдясно (до 6-та) / горе вляво (до 1-ва)
GEAR_REVERSE = 7                # в ShmBlock.gear: 0 = никоя, 1..6, 7 = задна
GEAR_NONE = 8                   # няма избран или свързан лост: моделът стои прав
GEAR_NAMES = ("1st", "2nd", "3rd", "4th", "5th", "6th", "Reverse")


@dataclass
class ShifterPlace:
    x: float = 0.36             # метри спрямо волана: надясно, нагоре, към пилота
    y: float = -0.14
    z: float = 0.02
    yaw_deg: float = 0.0
    pitch_deg: float = 0.0
    scale: float = 1.0
    reverse: str = "right"
    travel_mm: float = 18.0     # при плочата: от средата до предавката
    gate_mm: float = 16.3       # между два канала


def format_place(p: ShifterPlace) -> str:
    return ini_text(SECTION, f"position {p.x:.5f} {p.y:.5f} {p.z:.5f}\nyaw {p.yaw_deg:.3f}\npitch {p.pitch_deg:.3f}\n"
                             f"scale {p.scale:.4f}\nreverse {p.reverse}\ntravel_mm {p.travel_mm:.1f}\n"
                             f"gate_mm {p.gate_mm:.1f}\n")


def parse_place(text: str) -> ShifterPlace:
    """Липсващите ключове остават по подразбиране; счупена стойност: ValueError (като в C++)."""
    p = ShifterPlace()
    for line in ini_lines(text, SECTION).splitlines():
        key, *rest = line.split()
        if key == "reverse":
            if not rest or rest[0] not in REVERSE:
                raise ValueError("reverse must be left or right")
            p.reverse = rest[0]
        elif key == "position":
            if len(rest) < 3:
                raise ValueError("position needs 3 values")
            p.x, p.y, p.z = (min(max(_number(v), -1.5), 1.5) for v in rest[:3])
        elif key in _LIMITS:
            lo, hi = _LIMITS[key]
            setattr(p, "yaw_deg" if key == "yaw" else "pitch_deg" if key == "pitch" else key,
                    min(max(_number(rest[0]), lo), hi))
    return p


_LIMITS = {"yaw": (-180.0, 180.0), "pitch": (-90.0, 90.0), "scale": (0.5, 2.0), "travel_mm": (0.0, 50.0),
           "gate_mm": (0.0, 40.0)}


def _number(text: str) -> float:
    v = float(text)
    if not math.isfinite(v):
        raise ValueError("not a number")
    return v


def load(path: str | Path) -> ShifterPlace | None:
    try:
        return parse_place(Path(path).read_text(encoding="ascii"))
    except (OSError, ValueError):
        return None


def save(p: ShifterPlace, path: str | Path) -> None:
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".tmp")
    tmp.write_bytes(format_place(p).encode("ascii"))
    tmp.replace(path)           # атомарно, както позата на волана


@dataclass
class ShifterSize:
    """Мерките в мм, както се мерят с линийка (без ореола)."""
    width: float = 89.0         # кутията отляво надясно
    depth: float = 89.0         # отпред назад
    height: float = 106.0       # от масата до горната плоча
    base: float = 130.0         # основата отпред назад (0 = без основа)
    lever: float = 142.0        # от горната плоча до върха на топката
    knob: float = 35.0          # дебелина на топката
    margin: float = 2.0         # ореол около всичко


SIZE_LIMITS = {"width": (30, 400), "depth": (30, 400), "height": (0, 400), "base": (0, 500), "lever": (30, 500),
               "knob": (10, 120), "margin": (0, 20)}


def size_from_dict(d) -> ShifterSize:
    """От studio.json: непознатото се пропуска, счупеното е по подразбиране, числата са в границите."""
    s = ShifterSize()
    for f in fields(ShifterSize):
        v = d.get(f.name) if isinstance(d, dict) else None
        if isinstance(v, (int, float)) and not isinstance(v, bool) and math.isfinite(v):
            lo, hi = SIZE_LIMITS[f.name]
            setattr(s, f.name, float(min(max(v, lo), hi)))
    return s


class Finder:
    """29.12: кое устройство и кои бутони са лостът. Човекът включва предавките една по една и задържа; брои се един
    нов бутон, задържан HOLD_S. Редът на бутоните няма значение (на лоста на потребителя са на обратно).
    device >= 0: само на този лост; предавката може вече да е включена."""
    HOLD_S = 0.5

    def __init__(self, buttons: dict[int, int], gears=range(1, 8), device: int = -1):
        self._base, self._seen = dict(buttons), None
        self.todo, self.device = list(gears), device
        self.found: dict[int, int] = {}         # предавка -> бутон
        if device >= 0:
            self._base[device] = 0

    @property
    def gear(self) -> int:
        """Коя се чака; 0 = готово."""
        return self.todo[0] if self.todo else 0

    def skip(self) -> None:
        """Няма такава предавка (лост с 4 или 5)."""
        if self.todo:
            self.found[self.todo.pop(0)] = 0
            self._seen = None

    def feed(self, now: float, buttons: dict[int, int]) -> bool:
        """True = намери бутона на чаканата предавка."""
        for d, bits in buttons.items():
            self._base[d] = self._base.get(d, 0) & bits     # пуснатото вече може да се брои
        new = [(d, b + 1) for d, bits in buttons.items() for b in range(32)
               if (bits & ~self._base[d]) >> b & 1 and (self.device < 0 or d == self.device)
               and b + 1 not in self.found.values()]
        seen = new[0] if len(new) == 1 and self.todo else None
        if seen is None or self._seen is None or self._seen[0] != seen:
            self._seen = (seen, now) if seen else None
            return False
        if now - self._seen[1] < self.HOLD_S:
            return False
        self._seen = None
        self.device = seen[0]
        self.found[self.todo.pop(0)] = seen[1]
        return True


def gears_from(value) -> list[int]:
    """От studio.json: седем бутона 0..32; счупеното е по подразбиране."""
    ok = isinstance(value, list) and len(value) == 7 and all(type(b) is int and 0 <= b <= 32 for b in value)
    return list(value) if ok else [1, 2, 3, 4, 5, 6, 7]


def with_found(gears: list[int], found: dict[int, int]) -> list[int]:
    """Новите бутони; друга предавка, която е имала същия бутон, остава без."""
    new = {b for b in found.values() if b}
    return [found[g] if g in found else 0 if b in new else b for g, b in enumerate(gears, 1)]


def _box(lo, hi) -> tuple[np.ndarray, np.ndarray]:
    v = np.array([[(lo, hi)[i >> a & 1][a] for a in range(3)] for i in range(8)], float)
    f = np.array([[0, 2, 3], [0, 3, 1], [4, 5, 7], [4, 7, 6], [0, 1, 5], [0, 5, 4], [2, 6, 7], [2, 7, 3],
                  [0, 4, 6], [0, 6, 2], [1, 3, 7], [1, 7, 5]])
    return v, f


def _lathe(profile, segments: int = 40) -> tuple[np.ndarray, np.ndarray]:
    """Въртене на (радиус, височина) около y, затворено отгоре и отдолу."""
    a = np.arange(segments) * 2 * math.pi / segments
    rings = [np.column_stack([r * np.sin(a), np.full(segments, y), r * np.cos(a)]) for r, y in profile]
    v = np.vstack([*rings, [[0, profile[0][1], 0]], [[0, profile[-1][1], 0]]])
    n, k = segments, len(profile)
    f = []
    for i in range(k - 1):
        for j in range(n):
            p, q = i * n + j, i * n + (j + 1) % n
            f += [[p, q, q + n], [p, q + n, p + n]]
    for j in range(n):
        f += [[k * n, (j + 1) % n, j], [k * n + 1, (k - 1) * n + j, (k - 1) * n + (j + 1) % n]]
    return v, np.array(f)


def _join(parts) -> Mesh:
    v, f, n = [], [], 0
    for pv, pf in parts:
        v.append(pv)
        f.append(pf + n)
        n += len(pv)
    return Mesh(np.vstack(v) / 1000.0, np.vstack(f))


def body_mesh(s: ShifterSize) -> Mesh:
    m, w, d = s.margin, s.width / 2 + s.margin, s.depth / 2 + s.margin
    parts = [_box((-w, -s.height - m, -d), (w, m, d))]
    if s.base > 0:
        b = s.base / 2 + m
        parts.append(_box((-w, -s.height - m, -b), (w, -s.height + 3 + m, b)))
    return _join(parts)


# формата на топката и шийката: (дял от радиуса на топката, мм под върха); снета от снимката
_KNOB = ((0.46, 81), (0.46, 76), (0.58, 75), (0.80, 64), (0.97, 52), (1.0, 45), (1.0, 14), (0.94, 7), (0.74, 1.7),
         (0.40, 0))


def lever_mesh(s: ShifterSize) -> Mesh:
    m, r = s.margin, s.knob / 2
    k = min(1.0, (s.lever - 5) / 87)      # къс лост: по-къса топка
    rod = 4.2 + m
    profile = [(rod, -25.0), (rod, s.lever - 90 * k), (6.8 + m, s.lever - 89 * k)]
    profile += [(max(rod, r * q + m), s.lever - y * k) for q, y in _KNOB]
    profile[-1] = (r * _KNOB[-1][0], s.lever + m)
    return _join([_lathe(profile)])


def both_meshes(s: ShifterSize) -> Mesh:
    """За изгледа в Studio."""
    a, b = body_mesh(s), lever_mesh(s)
    return Mesh(np.vstack([a.vertices, b.vertices]), np.vstack([a.faces, b.faces + len(a.vertices)]))


def write_models(s: ShifterSize, folder: str | Path) -> None:
    folder = Path(folder)
    for name, mesh in (("shifter.obj", body_mesh(s)), ("shifter_lever.obj", lever_mesh(s))):
        tmp = folder / (name + ".tmp")
        write_obj(mesh, tmp)
        tmp.replace(folder / name)


def gear_of(buttons: int, gears) -> int:
    """Предавката от бутоните на лоста (dwButtons); gears: бутонът на 1-ва..6-та и задна, 0 = няма."""
    for g, b in enumerate(gears_from(gears), 1):
        if b and buttons >> (b - 1) & 1:
            return g
    return 0


def gear_text(gear: int) -> str:
    return "no shifter" if gear == GEAR_NONE else "neutral" if gear == 0 else "reverse" if gear == GEAR_REVERSE else str(gear)
