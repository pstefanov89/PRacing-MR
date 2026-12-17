"""Качество на нашия слой: MSAA (огледало на layer/include/pracing/layer_quality.h).

Файлът %LOCALAPPDATA%\\PRacing-MR\\layer.txt се чете от слоя при старта на играта. Слоят е винаги в пълната
резолюция на очите (v0.9.1: настройката за резолюция е махната; стар ред `scale` се пренебрегва).
"""
from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

HEADER = "pracing-layer"
VERSION = 1
MSAA = (1, 2, 4)
MAX_SOFT = 8  # soft (17.12): мек ръб на ключа в пиксели (компресията на VD размазва цвета на 2-4 px)
MAX_EDGE = 8  # edge (10.12): черна ивица в пиксели точно извън ключа (розовият ръб става тъмна линия)


def clamp_msaa(m: int) -> int:
    return 4 if m >= 4 else 2 if m >= 2 else 1


def clamp_edge(e: int) -> int:
    return max(0, min(MAX_EDGE, e))


@dataclass
class LayerQuality:
    msaa: int = 4
    edge: int = 0  # 10.12: с 3 розовото стана тъмнолилава линия, не изчезна
    key: tuple[int, int, int] = (128, 0, 128)  # 10.12: цветът на ключа, същият като Chroma key във VD
    recenter_auto: bool = True  # 10.12; 11.12 слоят вече не го ползва
    hide_hands: bool = True  # 12.12: играта не вижда ръцете и жестовете от VD (layer game_hands.h)
    soft: int = 0  # 17.12: мек ръб на ключа, пиксели


def format_quality(q: LayerQuality) -> str:
    r, g, b = q.key
    return (f"{HEADER} {VERSION}\nmsaa {q.msaa}\nedge {q.edge}\nkey {r} {g} {b}\n"
            f"recenter_auto {1 if q.recenter_auto else 0}\nhide_hands {1 if q.hide_hands else 0}\nsoft {q.soft}\n")


def parse_quality(text: str) -> LayerQuality:
    parts = text.split()
    if len(parts) < 2 or parts[0] != HEADER or parts[1] != str(VERSION):
        raise ValueError("not a pracing-layer v1 file")
    q = LayerQuality()
    i = 2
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
        elif key == "recenter_auto":
            q.recenter_auto = v != 0
        elif key == "hide_hands":
            q.hide_hands = v != 0
        elif key == "soft":
            q.soft = max(0, min(MAX_SOFT, round(v)))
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
