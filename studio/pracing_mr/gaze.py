"""Емулиран поглед за foveated (огледало на layer/include/pracing/gaze.h).

Quest 3 няма проследяване на очите; слоят подава на играта поглед = главата, наведена с `pitch` градуса
(отрицателно = надолу, към волана). Файлът %LOCALAPPDATA%\\PRacing-MR\\gaze.ini: наклонът важи веднага,
включването — от следващото пускане на играта (тя пита за очите при старта).
"""
from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

from .ini import ini_lines, ini_text

SECTION = "gaze"
MIN_PITCH, MAX_PITCH = -40.0, 20.0


def clamp_pitch(v: float) -> float:
    return min(MAX_PITCH, max(MIN_PITCH, v))


@dataclass
class Gaze:
    on: bool = False
    pitch_deg: float = -12.0


def format_gaze(g: Gaze) -> str:
    return ini_text(SECTION, f"on {1 if g.on else 0}\npitch {g.pitch_deg:.1f}\n")


def parse_gaze(text: str) -> Gaze:
    parts = ini_lines(text, SECTION).split()
    if len(parts) % 2:
        raise ValueError("a key needs one value")
    g = Gaze()
    for key, value in zip(parts[0::2], parts[1::2]):
        v = float(value)
        if key == "on":
            g.on = v != 0
        elif key == "pitch":
            g.pitch_deg = clamp_pitch(v)
    return g


def load(path: str | Path) -> Gaze | None:
    try:
        return parse_gaze(Path(path).read_text(encoding="ascii"))
    except (OSError, ValueError):
        return None


def save(g: Gaze, path: str | Path) -> None:
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".tmp")
    tmp.write_bytes(format_gaze(g).encode("ascii"))
    tmp.replace(path)
