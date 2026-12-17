"""Поза на волана в STAGE (огледало на layer/include/pracing/wheel_pose.h).

Слоят и студиото делят файла %LOCALAPPDATA%\\PRacing-MR\\wheel_pose.ini: който го промени последен, печели;
слоят го презарежда, щом се промени, а студиото го чете отново при показване.
"""
from __future__ import annotations

import math
from dataclasses import dataclass
from pathlib import Path

from .ini import ini_lines, ini_text

SECTION = "wheel_pose"


@dataclass
class WheelPlacement:
    x: float = 0.0
    y: float = 0.0
    z: float = 0.0
    yaw_deg: float = 0.0  # около +Y
    pitch_deg: float = 0.0  # около локалната X; + = горният край към пилота
    # 15.12: мащаб на целия модел (overlay-ът в играта; беше височина, 14.12); 1 = без, във файла само ако не е 1
    scale: float = 1.0

    def move(self, right: float = 0.0, up: float = 0.0, toward: float = 0.0) -> None:
        """Местене в рамката на волана (по yaw), в метри. Същото като MoveWheel в C++."""
        yaw = math.radians(self.yaw_deg)
        # Rotate(yaw, (1,0,0)) = (cos, 0, -sin); Rotate(yaw, (0,0,1)) = (sin, 0, cos)
        self.x += right * math.cos(yaw) + toward * math.sin(yaw)
        self.z += -right * math.sin(yaw) + toward * math.cos(yaw)
        self.y += up


def format_placement(p: WheelPlacement) -> str:
    extra = "" if abs(p.scale - 1.0) < 1e-6 else f"scale {p.scale:.4f}\n"
    return ini_text(SECTION, f"position {p.x:.5f} {p.y:.5f} {p.z:.5f}\nyaw {p.yaw_deg:.3f}\npitch {p.pitch_deg:.3f}\n"
                             + extra)


def parse_placement(text: str) -> WheelPlacement:
    values = {}
    for line in ini_lines(text, SECTION).splitlines():
        key, *rest = line.split()
        values[key] = [float(v) for v in rest]
    want = {"position": 3, "yaw": 1, "pitch": 1, "scale": 1}
    for key, n in want.items():
        if (key in values or key != "scale") and len(values.get(key, ())) != n:
            raise ValueError(f"wheel pose: {key} needs {n} value(s)")
    (x, y, z), (yaw,), (pitch,) = values["position"], values["yaw"], values["pitch"]
    p = WheelPlacement(x, y, z, yaw, pitch, values.get("scale", [1.0])[0])
    if not 0.5 <= p.scale <= 2.0:
        raise ValueError("model size out of range")
    return p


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
