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
COCKPIT_SIDE = (-90.0, 90.0)
COCKPIT_UP = (-60.0, 45.0)
HEAD_SIDE = (-35.0, 35.0)
HEAD_UP = (-30.0, 30.0)
DISTANCE = (0.4, 3.0)
WIDTH = (8.0, 45.0)
OPACITY = (0.0, 1.0)


@dataclass
class Perf:
    on: bool = False
    head: bool = False                                  # False = в кокпита
    cockpit: tuple[float, float] = (30.0, -15.0)        # градуси надясно и нагоре от седалката
    head_at: tuple[float, float] = (12.0, 10.0)         # градуси надясно и нагоре от погледа
    distance_m: float = 0.9
    width_deg: float = 16.0
    opacity: float = 0.8                                # на фона; текстът е плътен
    over: str = "30s"                                   # 1% low и изпуснатите: за колко време
    show: frozenset = field(default=MEDIUM)


def view_name(show) -> str:
    return next((name for name, items in VIEWS if items == frozenset(show)), "Custom")


def _clamp(v: float, limits: tuple[float, float]) -> float:
    return max(limits[0], min(limits[1], v))


def clamp(p: Perf) -> Perf:
    return Perf(p.on, p.head, (_clamp(p.cockpit[0], COCKPIT_SIDE), _clamp(p.cockpit[1], COCKPIT_UP)),
                (_clamp(p.head_at[0], HEAD_SIDE), _clamp(p.head_at[1], HEAD_UP)), _clamp(p.distance_m, DISTANCE),
                _clamp(p.width_deg, WIDTH), _clamp(p.opacity, OPACITY), p.over, frozenset(p.show) & FULL)


def format_perf(p: Perf) -> str:
    show = " ".join(n for n in NAMES if n in p.show) or "none"
    return ini_text(SECTION, f"on {int(p.on)}\nfixed_to {'head' if p.head else 'cockpit'}\n"
                             f"cockpit {p.cockpit[0]:.1f} {p.cockpit[1]:.1f}\nhead {p.head_at[0]:.1f} {p.head_at[1]:.1f}\n"
                             f"distance {p.distance_m:.2f}\nwidth {p.width_deg:.1f}\nopacity {p.opacity:.2f}\n"
                             f"over {p.over}\nshow {show}\n")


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
        elif key in ("cockpit", "head"):
            if len(v) < 2:
                raise ValueError(f"{key}: needs two numbers")
            at = (number(v[0]), number(v[1]))
            if key == "head":
                p.head_at = at
            else:
                p.cockpit = at
        elif key == "on":
            p.on = number(v[0]) != 0
        elif key == "distance":
            p.distance_m = number(v[0])
        elif key == "width":
            p.width_deg = number(v[0])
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
