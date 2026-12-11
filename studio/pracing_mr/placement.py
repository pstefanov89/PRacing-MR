"""Поза на волана в STAGE (огледало на layer/include/pracing/wheel_pose.h).

Слоят и студиото делят файла %LOCALAPPDATA%\\PRacing-MR\\wheel_pose.txt: който го промени последен, печели;
слоят го презарежда, щом се промени, а студиото го чете отново при показване.
"""
from __future__ import annotations

import math
from dataclasses import dataclass
from pathlib import Path

HEADER = "pracing-wheel-pose"
VERSION = 1


@dataclass
class WheelPlacement:
    x: float = 0.0
    y: float = 0.0
    z: float = 0.0
    yaw_deg: float = 0.0  # около +Y
    pitch_deg: float = 0.0  # около локалната X; + = горният край към пилота

    def move(self, right: float = 0.0, up: float = 0.0, toward: float = 0.0) -> None:
        """Местене в рамката на волана (по yaw), в метри. Същото като MoveWheel в C++."""
        yaw = math.radians(self.yaw_deg)
        # Rotate(yaw, (1,0,0)) = (cos, 0, -sin); Rotate(yaw, (0,0,1)) = (sin, 0, cos)
        self.x += right * math.cos(yaw) + toward * math.sin(yaw)
        self.z += -right * math.sin(yaw) + toward * math.cos(yaw)
        self.y += up


def format_placement(p: WheelPlacement) -> str:
    return f"{HEADER} {VERSION}\n{p.x:.5f} {p.y:.5f} {p.z:.5f} {p.yaw_deg:.3f} {p.pitch_deg:.3f}\n"


def parse_placement(text: str) -> WheelPlacement:
    parts = text.split()
    if len(parts) != 7 or parts[0] != HEADER or parts[1] != str(VERSION):
        raise ValueError("not a pracing-wheel-pose v1 file")
    return WheelPlacement(*(float(v) for v in parts[2:]))


def load(path: str | Path) -> WheelPlacement | None:
    try:
        return parse_placement(Path(path).read_text(encoding="ascii"))
    except (OSError, ValueError):
        return None


def save(p: WheelPlacement, path: str | Path) -> None:
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".tmp")
    tmp.write_bytes(format_placement(p).encode("ascii"))
    tmp.replace(path)  # атомарно: слоят никога не чете половин файл
