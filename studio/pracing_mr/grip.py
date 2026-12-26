"""21.12: „Follow my hands“ (огледало на layer/include/pracing/grip_align.h, grip.ini).

Слоят учи как държиш волана след ръчно нагласяне и после го връща на ръцете, когато очилата преместят картата си.
Studio само показва докъде е и включва/изключва; научената хватка се пише от слоя и Studio я пази непроменена.

    [grip]
    enabled = 1
    left = -0.17000 0.01000 0.03000     (дланта в рамката на волана, м; само ако е научено)
    right = 0.17000 0.01000 0.03000
"""
from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

from .ini import ini_lines, ini_text


@dataclass
class GripMemory:
    enabled: bool = True
    left: tuple[float, float, float] | None = None
    right: tuple[float, float, float] | None = None

    @property
    def learned(self) -> bool:
        return self.left is not None and self.right is not None


def format_grip(g: GripMemory) -> str:
    lines = f"enabled {1 if g.enabled else 0}\n"
    if g.learned:
        lines += "left %.5f %.5f %.5f\nright %.5f %.5f %.5f\n" % (*g.left, *g.right)
    return ini_text("grip", lines)


def parse_grip(text: str) -> GripMemory:
    """ValueError при счупен файл (като ParseGrip в слоя)."""
    g = GripMemory()
    left = right = None
    for line in ini_lines(text, "grip").splitlines():
        key, _, value = line.partition(" ")
        if key == "enabled":
            g.enabled = int(value) != 0
        elif key in ("left", "right"):
            v = tuple(float(x) for x in value.split())
            if len(v) != 3:
                raise ValueError(f"bad {key}: {value!r}")
            if key == "left":
                left = v
            else:
                right = v
    if left is not None and right is not None:
        g.left, g.right = left, right
    return g


def load(path: Path) -> GripMemory:
    """Няма файл или е счупен: по подразбиране (включено, не е научено)."""
    try:
        return parse_grip(path.read_text(encoding="utf-8"))
    except (OSError, ValueError, UnicodeDecodeError):
        return GripMemory()


def save(g: GripMemory, path: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(format_grip(g), encoding="ascii", newline="\n")


def status(g: GripMemory) -> str:
    """Един ред за Studio (Wheel -> Position)."""
    if not g.enabled:
        return "Off: the wheel stays where you put it."
    if g.learned:
        return ("Your grip is learned. If the wheel is off after you take the headset off, hold it and turn a "
                "little: it moves to your hands.")
    return ("Adjust the wheel in the game overlay and Save. Then drive a minute with both hands on the wheel: "
            "it learns how you hold it and keeps the wheel on your hands.")
