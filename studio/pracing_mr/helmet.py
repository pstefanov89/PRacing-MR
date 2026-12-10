"""Каска: картина, закачена към главата (огледало на layer/include/pracing/helmet.h).

Отворът е прозрачен (през него се вижда играта), останалото е плътно. Картината покрива ъглите
-span_x..span_x по хоризонтала и -span_y..span_y по вертикала в тангенти спрямо напред. Studio я пише в
%LOCALAPPDATA%\\PRacing-MR\\helmet.rgba: вградена (генерирана по размера на отвора) или от PNG с прозрачност.
Отворът се смята и като прозорец за намаленото поле (fov.FovCrop.window): играта рисува само него -> пести GPU.
10.12: каската е махната от Studio (за сега); модулът остава за формата и за тестовете на слоя, който още я рисува,
ако helmet.rgba го има.
"""
from __future__ import annotations

import math
import struct
from dataclasses import dataclass
from pathlib import Path

import numpy as np

MAGIC = 0x4D485250  # 'PRHM'
VERSION = 1
HEADER = struct.Struct("<IIIIff")
DEFAULT_SPAN = math.tan(math.radians(62))  # картината стига до ~62 градуса във всяка посока (Quest 3: ~54)
MAX_SIDE = 4096


@dataclass
class HelmetSettings:
    mode: str = "off"            # "off" (рамка в цвят) или "builtin" (каска; старото "image" се чете като каска)
    width_deg: float = 45.0      # вградена: отворът до толкова градуса наляво и надясно (Quest 3: ~40 към носа)
    up_deg: float = 30.0         # нагоре
    down_deg: float = 35.0       # надолу
    color: tuple[int, int, int] = (22, 22, 26)  # един цвят: рамката, вградената каска, извън картината
    surface: str = "color"       # повърхност на каската: color, carbon, foam, matte, file
    texture: str = ""            # PNG/JPG за surface "file" (повтаря се по каската)
    image: str = ""              # остаряло (v0.9.3: каска от картинка): чете се като texture


def write_rgba(path: str | Path, rgba: np.ndarray, span_x: float, span_y: float) -> None:
    rgba = np.ascontiguousarray(rgba, dtype=np.uint8)
    h, w, c = rgba.shape
    if c != 4 or not (0 < w <= MAX_SIDE and 0 < h <= MAX_SIDE):
        raise ValueError("RGBA image up to 4096x4096 expected")
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".tmp")
    tmp.write_bytes(HEADER.pack(MAGIC, VERSION, w, h, span_x, span_y) + rgba.tobytes())
    tmp.replace(path)  # атомарно: слоят никога не чете половин файл


def read_rgba(path: str | Path) -> tuple[np.ndarray, float, float]:
    data = Path(path).read_bytes()
    magic, version, w, h, sx, sy = HEADER.unpack_from(data)
    if magic != MAGIC or version != VERSION or len(data) != HEADER.size + w * h * 4:
        raise ValueError("not a PRHM v1 file")
    return np.frombuffer(data, np.uint8, offset=HEADER.size).reshape(h, w, 4), sx, sy


SURFACES = [("color", "Плътен цвят"), ("carbon", "Карбон"), ("foam", "Тапицерия"), ("matte", "Мат"),
            ("file", "Текстура от файл (PNG/JPG)")]
TILE = 256  # пиксела на едно повторение на текстурата в картината на каската (1024)


def surface_rgb(s: HelmetSettings, size: int) -> np.ndarray:
    """Повърхността на каската (size x size x 3, 0..255, float). Вградените са в нюанса на цвета (s.color)."""
    color = np.array(s.color, np.float32)
    y, x = np.mgrid[0:size, 0:size].astype(np.float32)
    if s.surface == "carbon":
        # тъкан 2x2 кепър: редуващи се снопове, всеки с лек отблясък по дължината си
        p = 12.0
        cell = (np.floor(x / p) + np.floor(y / p)) % 2
        along = np.where(cell == 0, (x % p) / p, (y % p) / p)
        f = 0.75 + 0.35 * np.sin(along * math.pi) * np.where(cell == 0, 1.0, 0.8)
        return color[None, None, :] * f[..., None] + 6.0
    if s.surface in ("foam", "matte"):
        rng = np.random.default_rng(7)  # еднакво при всяко генериране
        n = rng.random((size // 8 + 2, size // 8 + 2)).astype(np.float32)
        n = np.kron(n, np.ones((8, 8), np.float32))[:size, :size]  # едро зърно
        if s.surface == "foam":
            # тапицерия: шевове на ромбове + меко зърно
            d = 64.0
            seam = np.minimum(np.abs(((x + y) % d) - d / 2), np.abs(((x - y) % d) - d / 2))
            f = 0.8 + 0.25 * np.clip(seam / 10, 0, 1) + 0.12 * (n - 0.5)
        else:
            f = 0.95 + 0.1 * (n - 0.5)
        return color[None, None, :] * f[..., None]
    if s.surface == "file":
        from PIL import Image
        path = s.texture or s.image
        if not path or not Path(path).exists():
            raise ValueError("избери текстура (PNG или JPG)")
        im = Image.open(path).convert("RGB").resize((TILE, TILE), Image.BILINEAR)
        tile = np.asarray(im, np.float32)
        reps = size // TILE + 1
        return np.tile(tile, (reps, reps, 1))[:size, :size]
    return np.broadcast_to(color, (size, size, 3)).astype(np.float32)


def builtin(s: HelmetSettings, size: int = 1024, span: float = DEFAULT_SPAN) -> np.ndarray:
    """Вътрешност на каска: повърхността (цвят/текстура), по-тъмна навън, с отвор (заоблен правоъгълник) и мек ръб."""
    t = (np.arange(size) + 0.5) / size * 2 - 1  # -1..1
    tx = t[None, :] * span                    # тангенти
    ty = -t[:, None] * span
    wl = math.tan(math.radians(s.width_deg))
    up, dn = math.tan(math.radians(s.up_deg)), math.tan(math.radians(s.down_deg))
    nx = np.abs(tx) / wl
    ny = np.where(ty >= 0, ty / up, -ty / dn)
    d = (nx ** 4 + ny ** 4) ** 0.25           # супер-елипса: 1 = ръбът на отвора
    soft = 0.06
    alpha = np.clip((d - 1) / soft, 0, 1)
    shade = 1.0 - 0.45 * np.clip((d - 1) / 1.5, 0, 1)  # по-тъмно навън
    rgb = surface_rgb(s, size) * shade[..., None]
    rgba = np.zeros((size, size, 4), np.uint8)
    rgba[..., :3] = np.clip(rgb, 0, 255).astype(np.uint8)
    rgba[..., 3] = (alpha * 255).astype(np.uint8)
    return rgba


def from_png(path: str | Path, span_x: float = DEFAULT_SPAN) -> tuple[np.ndarray, float, float]:
    """PNG с прозрачност; широчината покрива -span_x..span_x, височината е по пропорцията."""
    from PIL import Image
    im = Image.open(path).convert("RGBA")
    if max(im.size) > MAX_SIDE:
        im.thumbnail((MAX_SIDE, MAX_SIDE))
    rgba = np.asarray(im, np.uint8)
    h, w = rgba.shape[:2]
    return rgba, span_x, span_x * h / w


def opening_window(rgba: np.ndarray, span_x: float, span_y: float, threshold: int = 250,
                   margin: float = 0.02) -> tuple[float, float, float, float] | None:
    """Отворът като прозорец в тангенти (ляво, дясно, горе, долу): обхватът на пикселите, които не са плътни
    (alpha < threshold), плюс малък запас. None, ако няма отвор."""
    see = rgba[..., 3] < threshold
    if not see.any():
        return None
    h, w = see.shape
    cols = np.nonzero(see.any(axis=0))[0]
    rows = np.nonzero(see.any(axis=1))[0]
    to_tx = lambda x: (x / w * 2 - 1) * span_x  # noqa: E731 (ръб на пиксел -> тангент)
    to_ty = lambda y: (1 - y / h * 2) * span_y  # noqa: E731
    left = -to_tx(cols[0]) + margin
    right = to_tx(cols[-1] + 1) + margin
    up = to_ty(rows[0]) + margin
    down = -to_ty(rows[-1] + 1) + margin
    if min(left, right, up, down) <= 0:
        return None  # отворът не съдържа посоката напред: без пестене
    return left, right, up, down
