"""Намалено поле на играта (огледало на FovCrop в layer/include/pracing/fov_crop.h).

Слоят казва на играта, че полето (тангентите) е horizontal / vertical пъти по-малко и резолюцията също: играта
рендира по-малко (пести GPU), а слоят рисува черна рамка около картината ѝ. Замества FOV Tangent във Virtual
Desktop, който при цветен ключ показва камерата в ивицата извън полето („by design“). Във VD тангентите -> 100%.

Файлът %LOCALAPPDATA%\\PRacing-MR\\fov.txt се чете от слоя при старта на играта (резолюцията се избира тогава).
"""
from __future__ import annotations

import math

from dataclasses import dataclass
from pathlib import Path

HEADER = "pracing-fov"
VERSION = 1
MIN_CROP = 0.2  # до 20% от тангента (и под 50%, по желание)


@dataclass
class FovCrop:
    # 27.11 (потребителят): хоризонталът е на две, като вертикала: навън (към ухото) и навътре (към носа, там се
    # застъпват двете очи). Старият файл с „horizontal“ се чете като еднакво и двете.
    outer: float = 1.0
    inner: float = 1.0
    up: float = 1.0    # нагоре и надолу поотделно (несиметрично, като каската)
    down: float = 1.0
    border: tuple[int, int, int] = (0, 0, 0)  # цвят на рамката (слоят го сменя на живо)
    # прозорец (отворът на каската): тангенти наляво, надясно, нагоре, надолу; всички > 0 = включен
    window: tuple[float, float, float, float] = (0.0, 0.0, 0.0, 0.0)

    @property
    def window_active(self) -> bool:
        return all(w > 0 for w in self.window)

    @property
    def active(self) -> bool:
        return self.outer < 0.999 or self.inner < 0.999 or self.up < 0.999 or self.down < 0.999 or self.window_active


def format_crop(c: FovCrop) -> str:
    r, g, b = c.border
    wl, wr, wu, wd = c.window
    # 3 знака: процентите в Studio са с един знак (37.5 % от половината = 0.750; 28.11)
    return (f"{HEADER} {VERSION}\nouter {c.outer:.3f}\ninner {c.inner:.3f}\nup {c.up:.3f}\ndown {c.down:.3f}\n"
            f"border {r} {g} {b}\nwindow {wl:.3f} {wr:.3f} {wu:.3f} {wd:.3f}\n")


def parse_crop(text: str) -> FovCrop:
    """Ред по ред, като в C++ (border има три стойности)."""
    lines = text.splitlines()
    head = lines[0].split() if lines else []
    if len(head) < 2 or head[0] != HEADER or head[1] != str(VERSION):
        raise ValueError("not a pracing-fov v1 file")
    c = FovCrop()
    for line in lines[1:]:
        parts = line.split()
        if not parts:
            continue
        key, values = parts[0], parts[1:]
        if key == "border":
            if len(values) < 3:
                raise ValueError("border needs 3 values")
            c.border = tuple(min(max(int(v), 0), 255) for v in values[:3])
            continue
        if key == "window":
            if len(values) < 4:
                raise ValueError("window needs 4 values")
            c.window = tuple(min(max(float(v), 0.0), 20.0) for v in values[:4])
            continue
        if not values:
            raise ValueError(f"missing value for {key}")
        v = min(max(float(values[0]), MIN_CROP), 1.0)
        if key == "horizontal":  # стар файл (до 27.11): еднакво навън и навътре
            c.outer = c.inner = v
        elif key == "outer":
            c.outer = v
        elif key == "inner":
            c.inner = v
        elif key == "vertical":  # стар файл (до v0.9.2): еднакво нагоре и надолу
            c.up = c.down = v
        elif key == "up":
            c.up = v
        elif key == "down":
            c.down = v
    return c


def load(path: str | Path) -> FovCrop | None:
    try:
        return parse_crop(Path(path).read_text(encoding="ascii"))
    except (OSError, ValueError):
        return None


def save(c: FovCrop, path: str | Path) -> None:
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".tmp")
    tmp.write_bytes(format_crop(c).encode("ascii"))
    tmp.replace(path)


# --- Резолюцията, която ще рисува играта (същата математика като слоя: fov_crop.h CropFov / CropRatio / CropSize) ---

@dataclass
class DisplayFov:
    """display_fov.txt, пише го слоят: полето на очите (радиани: ляво, дясно, горе, долу) и пълната резолюция."""
    eyes: tuple  # ((l, r, u, d), (l, r, u, d))
    width: int = 0
    height: int = 0


def parse_display(text: str) -> DisplayFov:
    parts = text.split()
    if len(parts) < 12 or parts[0] != "pracing-display" or parts[1] != "1" or parts[2] != "left" or parts[7] != "right":
        raise ValueError("not a pracing-display v1 file")
    eyes = (tuple(float(v) for v in parts[3:7]), tuple(float(v) for v in parts[8:12]))
    w = h = 0
    if len(parts) >= 15 and parts[12] == "size":
        w, h = int(parts[13]), int(parts[14])
    return DisplayFov(eyes, w, h)


def load_display(path: str | Path) -> DisplayFov | None:
    try:
        return parse_display(Path(path).read_text(encoding="ascii"))
    except (OSError, ValueError):
        return None


def _scale(angle: float, k: float) -> float:
    return math.atan(math.tan(angle) * k)


def crop_eye(eye, c: FovCrop, index: int = 0):
    """Изрязаното поле на едно око (радиани), като CropFov в C++. index 0 = лявото (навън е вляво), 1 = дясното."""
    l, r, u, d = eye
    kl, kr = (c.outer, c.inner) if index == 0 else (c.inner, c.outer)
    out = (_scale(l, kl), _scale(r, kr), _scale(u, c.up), _scale(d, c.down))
    if c.window_active:
        wl, wr, wu, wd = c.window
        w = (max(out[0], -math.atan(wl)), min(out[1], math.atan(wr)), min(out[2], math.atan(wu)),
             max(out[3], -math.atan(wd)))
        if w[0] < w[1] and w[3] < w[2]:
            out = w
    return out


def crop_ratio(eye, cropped) -> tuple[float, float]:
    def span(a, b):
        return math.tan(b) - math.tan(a)
    wx, wy = span(eye[0], eye[1]), span(eye[3], eye[2])
    return (span(cropped[0], cropped[1]) / wx if wx > 1e-6 else 1.0,
            span(cropped[3], cropped[2]) / wy if wy > 1e-6 else 1.0)


def crop_size(size: int, k: float) -> int:
    return max(16, math.floor(size * k + 0.5))  # като std::lround при положителни


def game_resolution(display: DisplayFov, c: FovCrop) -> tuple[int, int] | None:
    """Колко пиксела на око ще рисува играта (лявото око, като реда в layer.log); None без пълната резолюция."""
    if not display.width or not display.height:
        return None
    if not c.active:
        return display.width, display.height
    rx, ry = crop_ratio(display.eyes[0], crop_eye(display.eyes[0], c))
    return crop_size(display.width, rx), crop_size(display.height, ry)
