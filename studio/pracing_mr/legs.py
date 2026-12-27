"""27.12: the opening to the room for your legs and pedals: legs.ini, a mirror of layer/include/pracing/legs.h.

The overlay and Studio write the same file; the layer and Studio both notice a change by themselves.
"""
from __future__ import annotations

import math
from dataclasses import dataclass
from pathlib import Path

from .ini import ini_lines, ini_text

SECTION = "legs"


@dataclass
class LegsOpening:
    x: float = 0.0              # the middle of the dashboard edge from the wheel, metres: right, up, towards you
    y: float = -0.20
    z: float = -0.10
    yaw_deg: float = 0.0
    pitch_deg: float = 0.0
    scale: float = 1.0
    width: float = 0.56
    sides: float = 0.22         # how far below the edge the door sills are
    back: float = 0.85          # from the edge towards you


LIMITS = {"x": (-1.5, 1.5), "y": (-1.5, 1.5), "z": (-1.5, 1.5), "yaw_deg": (-180, 180), "pitch_deg": (-90, 90),
          "scale": (0.5, 2.0), "width": (0.20, 1.20), "sides": (0.05, 0.60), "back": (0.25, 1.20)}
_KEYS = {"position": ("x", "y", "z"), "yaw": ("yaw_deg",), "pitch": ("pitch_deg",), "scale": ("scale",),
         "width": ("width",), "sides": ("sides",), "back": ("back",)}


def format_legs(s: LegsOpening) -> str:
    return ini_text(SECTION, f"position {s.x:.5f} {s.y:.5f} {s.z:.5f}\nyaw {s.yaw_deg:.3f}\npitch {s.pitch_deg:.3f}\n"
                             f"scale {s.scale:.4f}\nwidth {s.width:.4f}\nsides {s.sides:.4f}\nback {s.back:.4f}\n")


def parse_legs(text: str) -> LegsOpening:
    """Missing keys are the defaults, unknown ones are skipped; a broken value: ValueError (as in C++)."""
    s = LegsOpening()
    for line in ini_lines(text, SECTION).splitlines():
        key, *rest = line.split()
        names = _KEYS.get(key, ())
        if len(rest) < len(names):
            raise ValueError(f"{key} needs {len(names)} values")
        for name, value in zip(names, rest):
            v = float(value)
            if not math.isfinite(v):
                raise ValueError(f"{key} is not a number")
            lo, hi = LIMITS[name]
            setattr(s, name, min(max(v, lo), hi))
    return s


def load(path: str | Path) -> LegsOpening | None:
    try:
        return parse_legs(Path(path).read_text(encoding="ascii"))
    except (OSError, ValueError):
        return None


def save(s: LegsOpening, path: str | Path) -> None:
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(path.name + ".tmp")
    tmp.write_text(format_legs(s), encoding="ascii", newline="\n")
    tmp.replace(path)
