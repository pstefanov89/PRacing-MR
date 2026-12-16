"""Настройки на ръцете (огледало на HandStyle в layer/include/pracing/hand_mesh.h).

Файлът %LOCALAPPDATA%\\PRacing-MR\\hands.txt се пише от студиото и от overlay-а в играта; слоят го презарежда
сам. Запасът е колко мм по-дебел е мешът от ставите, които дава проследяването:
покрива закъснението, но ако е голям, пролуките между пръстите изчезват.

Режим: "passthrough" = мешът е в цвета на ключа и VD показва истинските ръце от камерата; "silhouette" = като
ръцете на Quest: прозрачна вътрешност (opacity) и плътен светъл външен ръб.
"""
from __future__ import annotations

import math
from dataclasses import dataclass
from pathlib import Path

HEADER = "pracing-hands"
VERSION = 1
MAX_MARGIN_MM = 30.0
MIN_MARGIN_MM = -10.0       # 04.12: и в минус (по-тънки ръце), като в слоя (kMinHandMarginM)
MIN_OPACITY = 0.1
# над 0.7 силуетът е просто бял (така излезе в очилата при 1.0), ръбът не личи
MAX_OPACITY = 0.7
MAX_HOLD_MS = 2000
MIN_FINGER_MM, MAX_FINGER_MM = -20.0, 10.0  # 16.12: kMinFingerM/kMaxFingerM в слоя
MODES = ("passthrough", "silhouette")
LEGACY_MODES = {"virtual": "silhouette"}  # осветените ръце от v0.4 са махнати


@dataclass
class HandStyle:
    margin_mm: float = 4.0
    mode: str = "passthrough"
    color: tuple[int, int, int] = (210, 214, 222)
    opacity: float = 0.3  # във вътрешността на ръката; към силуета слоят я прави плътна
    hold_ms: int = 300    # ръката остава на мястото си толкова, след като очилата я изгубят (ръкавици: мига)
    finger_mm: float = 0.0  # 16.12: върховете на пръстите по-къси (<0) или по-дълги; изрезката стърчеше


def format_style(s: HandStyle) -> str:
    r, g, b = s.color
    return (f"{HEADER} {VERSION}\nmargin_mm {s.margin_mm:.1f}\nmode {s.mode}\ncolor {r} {g} {b}\n"
            f"opacity {s.opacity:.2f}\nhold_ms {s.hold_ms}\nfinger_mm {s.finger_mm + 0.0:.1f}\n")


def parse_style(text: str) -> HandStyle:
    """Ред по ред; непознатите ключове се пропускат, липсваща или счупена стойност е грешка (като в C++)."""
    lines = text.splitlines()
    head = lines[0].split() if lines else []
    if len(head) < 2 or head[0] != HEADER or head[1] != str(VERSION):
        raise ValueError("not a pracing-hands v1 file")
    s = HandStyle()
    for line in lines[1:]:
        parts = line.split()
        if not parts:
            continue
        key, values = parts[0], parts[1:]
        if not values:
            raise ValueError(f"missing value for {key}")
        if key == "mode":
            mode = LEGACY_MODES.get(values[0], values[0])
            if mode not in MODES:
                raise ValueError(f"unknown mode {values[0]}")
            s.mode = mode
        elif key == "color":
            if len(values) < 3:
                raise ValueError("color needs 3 values")
            s.color = tuple(min(max(int(v), 0), 255) for v in values[:3])
        else:
            v = float(values[0])
            if key == "margin_mm":
                s.margin_mm = min(max(v, MIN_MARGIN_MM), MAX_MARGIN_MM)
            elif key == "opacity":
                s.opacity = min(max(v, MIN_OPACITY), MAX_OPACITY)
            elif key == "finger_mm":
                s.finger_mm = min(max(v, MIN_FINGER_MM), MAX_FINGER_MM)
            elif key == "hold_ms":
                s.hold_ms = min(max(math.floor(v + 0.5), 0), MAX_HOLD_MS)
    return s


def load(path: str | Path) -> HandStyle | None:
    try:
        return parse_style(Path(path).read_text(encoding="ascii"))
    except (OSError, ValueError):
        return None


def save(s: HandStyle, path: str | Path) -> None:
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".tmp")
    tmp.write_bytes(format_style(s).encode("ascii"))
    tmp.replace(path)  # атомарно, както позата
