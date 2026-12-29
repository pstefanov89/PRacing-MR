"""Панелът с производителността в играта (24.12): perf.ini, огледало на layer/include/pracing/perf.h.

Файлът го пишат Studio и overlay-ът в играта; слоят го следи и сменя панела веднага.
"""
from __future__ import annotations

import math
from dataclasses import dataclass, field
from pathlib import Path

from .ini import ini_lines, ini_text

SECTION = "perf"

# (име във файла, етикет, група в Studio) - в реда на enum PerfItem
ITEMS = (
    ("fps", "Frames per second", "Frames"),
    ("low", "1% low", "Frames"),
    ("headset", "Headset refresh rate", "Frames"),
    ("limit", "What limits you", "Frames"),
    ("cpu_time", "CPU frame time", "CPU"),
    ("cpu_left", "CPU headroom", "CPU"),
    ("cpu_load", "CPU load", "CPU"),
    ("cpu_core", "Busiest CPU core", "CPU"),
    ("cpu_clock", "CPU clock", "CPU"),
    ("gpu_time", "GPU frame time", "GPU"),
    ("gpu_left", "GPU headroom", "GPU"),
    ("gpu_load", "GPU load", "GPU"),
    ("gpu_temp", "GPU temperature", "GPU"),
    ("gpu_power", "GPU power", "GPU"),
    ("gpu_clock", "GPU clock", "GPU"),
    ("encoder", "Video encoding load", "GPU"),
    ("vram", "Video memory", "GPU"),
    ("resolution", "Resolution per eye", "Frames"),
    ("api", "Direct3D version", "Frames"),
    ("dropped", "Dropped frames", "Frames"),
    ("graph", "Frame time graph", "Frames"),
)
NAMES = tuple(i[0] for i in ITEMS)
SMALL = frozenset({"fps", "limit"})
MEDIUM = SMALL | {"low", "headset", "cpu_time", "cpu_left", "gpu_time", "gpu_left", "graph"}
FULL = frozenset(NAMES)
VIEWS = (("Small", SMALL), ("Medium", MEDIUM), ("Full", FULL))

OVER = (("30s", "the last 30 s"), ("5min", "the last 5 min"), ("session", "the whole session"))   # 27.12
ASIDE = (-1.5, 1.5)          # метри
AHEAD = (0.0, 3.0)
MIN_DISTANCE = 0.25
ANGLE = (-90.0, 90.0)
ROLL = (-180.0, 180.0)
SIZE = (0.08, 1.5)
OPACITY = (0.0, 1.0)


@dataclass
class Place:
    """Метри от седалката или погледа (надясно, нагоре, напред) и градуси: завъртане надясно, наклон и въртене в
    равнината (по часовника) спрямо „с лице към човека“."""
    x: float
    y: float
    z: float
    turn: float = 0.0
    tilt: float = 0.0
    roll: float = 0.0


@dataclass
class Perf:
    on: bool = False
    head: bool = False                                  # False = в кокпита
    cockpit: Place = field(default_factory=lambda: Place(0.43, -0.23, 0.75))
    front: Place = field(default_factory=lambda: Place(0.18, 0.16, 0.87))
    size_m: float = 0.25                                # ширината на пълния панел
    opacity: float = 0.8                                # на фона; текстът е плътен
    over: str = "30s"                                   # 1% low и изпуснатите: за колко време
    show: frozenset = field(default=MEDIUM)


def view_name(show) -> str:
    return next((name for name, items in VIEWS if items == frozenset(show)), "Custom")


def _clamp(v: float, limits: tuple[float, float]) -> float:
    return max(limits[0], min(limits[1], v))


def _place(p: Place, front: bool) -> Place:
    x, y = _clamp(p.x, ASIDE), _clamp(p.y, ASIDE)
    z = _clamp(p.z, (MIN_DISTANCE if front else AHEAD[0], AHEAD[1]))
    if x * x + y * y + z * z < MIN_DISTANCE ** 2:
        z = MIN_DISTANCE
    return Place(x, y, z, _clamp(p.turn, ANGLE), _clamp(p.tilt, ANGLE), _clamp(p.roll, ROLL))


def clamp(p: Perf) -> Perf:
    return Perf(p.on, p.head, _place(p.cockpit, False), _place(p.front, True), _clamp(p.size_m, SIZE),
                _clamp(p.opacity, OPACITY), p.over, frozenset(p.show) & FULL)


def format_perf(p: Perf) -> str:
    show = " ".join(n for n in NAMES if n in p.show) or "none"
    c, h = p.cockpit, p.front
    return ini_text(SECTION, f"on {int(p.on)}\nfixed_to {'head' if p.head else 'cockpit'}\n"
                             f"cockpit {c.x:.3f} {c.y:.3f} {c.z:.3f}\ncockpit_angle {c.turn:.1f} {c.tilt:.1f} {c.roll:.1f}\n"
                             f"head {h.x:.3f} {h.y:.3f} {h.z:.3f}\nhead_angle {h.turn:.1f} {h.tilt:.1f} {h.roll:.1f}\n"
                             f"size {p.size_m:.3f}\nopacity {p.opacity:.2f}\nover {p.over}\nshow {show}\n")


def parse_perf(text: str) -> Perf:
    """ValueError при счупена стойност; непознати ключове и редове се пропускат (по-нова версия)."""
    p = Perf()

    def number(v: str) -> float:
        f = float(v)
        if not math.isfinite(f):
            raise ValueError(f"not a number: {v}")
        return f

    for line in ini_lines(text, SECTION).splitlines():
        key, *v = line.split()
        if key == "fixed_to":
            if v[0] not in ("head", "cockpit"):
                raise ValueError(f"fixed_to: {v[0]!r}")
            p.head = v[0] == "head"
        elif key == "over":
            if v[0] not in dict(OVER):
                raise ValueError(f"over: {v[0]!r}")
            p.over = v[0]
        elif key == "show":
            p.show = frozenset(v) & FULL
        elif key in ("cockpit", "head", "cockpit_angle", "head_angle"):
            if len(v) < 2:
                raise ValueError(f"{key}: needs numbers")
            at, place = [number(x) for x in v[:3]], p.front if key.startswith("head") else p.cockpit
            if key.endswith("_angle"):
                place.turn, place.tilt = at[:2]
                place.roll = at[2] if len(at) == 3 else 0.0     # третото е от 29.12
            elif len(at) == 3:      # две числа: ъглите от тестовите версии до 27.12, пропускат се
                place.x, place.y, place.z = at
        elif key == "on":
            p.on = number(v[0]) != 0
        elif key == "size":
            p.size_m = number(v[0])
        elif key == "opacity":
            p.opacity = number(v[0])
    return clamp(p)


def load(path: str | Path) -> Perf | None:
    try:
        return parse_perf(Path(path).read_text(encoding="ascii"))
    except (OSError, ValueError):
        return None


def save(p: Perf, path: str | Path) -> None:
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".tmp")
    tmp.write_bytes(format_perf(p).encode("ascii"))
    tmp.replace(path)
