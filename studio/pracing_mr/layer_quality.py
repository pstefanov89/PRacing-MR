"""Качество на нашия слой: MSAA (огледало на layer/include/pracing/layer_quality.h).

Файлът %LOCALAPPDATA%\\PRacing-MR\\layer.ini се чете от слоя при старта на играта. Слоят е винаги в пълната
резолюция на очите (v0.9.1: настройката за резолюция е махната).
"""
from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

from .ini import ini_lines, ini_text

SECTION = "layer"
MSAA = (1, 2, 4)
MAX_EDGE = 8  # edge (10.12): черна ивица в пиксели точно извън ключа; 17.12 със син ключ: edge 1 скрива ръба


def clamp_msaa(m: int) -> int:
    return 4 if m >= 4 else 2 if m >= 2 else 1


def clamp_edge(e: int) -> int:
    return max(0, min(MAX_EDGE, e))


@dataclass
class LayerQuality:
    msaa: int = 4
    edge: int = 0  # 10.12: с 3 розовото стана тъмнолилава линия, не изчезна
    key: tuple[int, int, int] = (128, 0, 128)  # 10.12: цветът на ключа, същият като Chroma key във VD
    hide_hands: bool = True  # 12.12: играта не вижда ръцете и жестовете от VD (layer game_hands.h)
    recenter_headset: bool = False  # 28.12: нулиране от очилата (Meta) = и нашият Recenter


def format_quality(q: LayerQuality) -> str:
    r, g, b = q.key
    return ini_text(SECTION, f"msaa {q.msaa}\nedge {q.edge}\nkey {r} {g} {b}\nhide_hands {1 if q.hide_hands else 0}\n"
                             f"recenter_headset {1 if q.recenter_headset else 0}\n")


def parse_quality(text: str) -> LayerQuality:
    parts = ini_lines(text, SECTION).split()
    q = LayerQuality()
    i = 0
    while i < len(parts):
        key = parts[i]
        n = 3 if key == "key" else 1  # key има три стойности (R G B), другите по една
        if i + n > len(parts) - 1:
            raise ValueError(f"{key}: missing value")
        values = parts[i + 1:i + 1 + n]
        i += 1 + n
        if key == "key":
            q.key = tuple(max(0, min(255, int(c))) for c in values)
            continue
        v = float(values[0])
        if key == "msaa":
            q.msaa = clamp_msaa(round(v))
        elif key == "edge":
            q.edge = clamp_edge(round(v))
        elif key == "hide_hands":
            q.hide_hands = v != 0
        elif key == "recenter_headset":
            q.recenter_headset = v != 0
    return q


def load(path: str | Path) -> LayerQuality | None:
    try:
        return parse_quality(Path(path).read_text(encoding="ascii"))
    except (OSError, ValueError):
        return None


def save(q: LayerQuality, path: str | Path) -> None:
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".tmp")
    tmp.write_bytes(format_quality(q).encode("ascii"))
    tmp.replace(path)
