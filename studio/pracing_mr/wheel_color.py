"""Цветовете на волана за рисувания волан в играта (31.12): <данни>/wheel_color/<crc32 на wheel.obj>.bin.

Моделът за слоя (wheel.obj) е изглаждан и с ореол, без цветове. Тук е самият файл на човека (GLB, OBJ, PLY... с цветове),
поставен точно върху него: по един цвят на триъгълник или на връх. Името е по съдържанието на wheel.obj: Save, Revert и
списъкът с модели само местят файлове и винаги намират своите цветове. Форматът се чете от layer/include/pracing/
wheel_picture.h.
"""
from __future__ import annotations

import struct
import zlib
from pathlib import Path

import numpy as np

MAGIC = b"PRWCOL1\n"
VERTEX = np.dtype([("p", "<f4", 3), ("c", "u1", 4)])
MAX_FACES = 300_000        # над толкова: опростява се (слоят приема до 400 хил.)
KEEP = 12                  # толкова файла; тези на моделите, които още ги има, не се трият
DEFAULT_GLOSS = 90


def folder() -> Path:
    from . import settings
    return settings.data_dir() / "wheel_color"


def path_for(obj: str | Path) -> Path:
    return folder() / f"{zlib.crc32(Path(obj).read_bytes()):08x}.bin"


def _srgb(c) -> np.ndarray:
    c = np.clip(np.asarray(c, float), 0, 1)
    return np.where(c <= 0.0031308, c * 12.92, 1.055 * np.maximum(c, 1e-9) ** (1 / 2.4) - 0.055)


def _part(m, linear: bool) -> tuple[np.ndarray, bool] | None:
    """(N триъгълника, 3 върха, r g b блясък) и дали са истински цветове; linear: факторите на GLB са линейни."""
    n, kind = len(m.faces), getattr(m.visual, "kind", None)
    out = np.empty((n, 3, 4), np.uint8)
    out[..., :3], out[..., 3] = 60, DEFAULT_GLOSS
    if kind in ("vertex", "face"):
        c = np.asarray(m.visual.vertex_colors if kind == "vertex" else m.visual.face_colors)[:, :3]
        out[..., :3] = c[m.faces] if kind == "vertex" else c[:, None]
        return out, True
    if kind != "texture":
        return out, False
    mat, uv = m.visual.material, m.visual.uv
    rough = getattr(mat, "roughnessFactor", None)
    if rough is not None:
        out[..., 3] = int(round(255 * (1 - min(max(float(rough), 0.0), 1.0))))
    factor = getattr(mat, "baseColorFactor", None) if hasattr(mat, "baseColorFactor") else getattr(mat, "diffuse", None)
    f = np.ones(3) if factor is None else np.asarray(factor, float)[:3] / (255.0 if np.asarray(factor).dtype.kind in "ui" else 1.0)
    img = getattr(mat, "baseColorTexture", None) if hasattr(mat, "baseColorTexture") else getattr(mat, "image", None)
    if img is None or uv is None or len(uv) != len(m.vertices):
        out[..., :3] = np.round(255 * (_srgb(f) if linear else np.clip(f, 0, 1)))
        return out, factor is not None
    px = np.asarray(img.convert("RGB"))
    # в средата на триъгълника към всеки връх: на шева между две картинки върхът хваща съседния цвят
    t = np.asarray(uv, float)[m.faces]
    t = t * 0.7 + t.mean(axis=1, keepdims=True) * 0.3
    x = np.floor((t[..., 0] % 1.0) * px.shape[1]).astype(int).clip(0, px.shape[1] - 1)
    y = np.floor((1 - t[..., 1] % 1.0) * px.shape[0]).astype(int).clip(0, px.shape[0] - 1)
    out[..., :3] = np.round(px[y, x] * (_srgb(f) if linear else 1.0)).clip(0, 255)
    return out, True


def from_file(path: str | Path) -> tuple[np.ndarray, np.ndarray] | None:
    """Триъгълниците (N, 3, 3) в единиците на файла и цветовете им (N, 3, 4); None = файлът няма цветове."""
    path = Path(path)
    own = read(path_for(path)) if path.suffix.lower() == ".obj" else None      # готов модел от Studio
    if own is not None:
        return own
    import trimesh
    scene = trimesh.load(str(path), process=False)
    parts = [scene] if isinstance(scene, trimesh.Trimesh) else [
        scene.geometry[scene.graph[n][1]].copy().apply_transform(scene.graph[n][0]) for n in scene.graph.nodes_geometry]
    tris, cols, real = [], [], False
    for m in parts:
        if not isinstance(m, trimesh.Trimesh) or not len(m.faces):
            continue
        c, has = _part(m, path.suffix.lower() in (".glb", ".gltf"))
        tris.append(np.asarray(m.vertices, float)[m.faces])
        cols.append(c)
        real |= has
    return (np.concatenate(tris), np.concatenate(cols)) if real else None


def fewer(tris: np.ndarray, cols: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    """Метри. Голям скан: по-малко триъгълници, всеки връх с цвета на най-близкия досегашен."""
    from scipy.spatial import cKDTree

    from . import wheel_mesh
    v, inv = np.unique(np.round(tris.reshape(-1, 3), 6), axis=0, return_inverse=True)
    faces, cell = inv.reshape(-1, 3), 0.0012
    tree, flat = cKDTree(tris.reshape(-1, 3)), cols.reshape(-1, 4)
    while True:
        nv, nf = wheel_mesh.simplify(v, faces, cell)
        if len(nf) <= MAX_FACES:
            out = nv[nf]
            return out, flat[tree.query(out.reshape(-1, 3))[1]].reshape(-1, 3, 4)
        cell *= 1.4


def save(source: str | Path, V: np.ndarray, placed_m: np.ndarray, obj: str | Path, depth_mm: float = 0.0) -> bool:
    """Цветовете на source към току-що записания модел obj. V -> placed_m: върховете на файла преди и след поставянето
    (въртене, мащаб и местене), същото се прилага тук. False = файлът няма цветове."""
    data = from_file(source)
    if data is None:
        return False
    tris, cols = data
    A, *_ = np.linalg.lstsq(np.c_[V, np.ones(len(V))], placed_m, rcond=None)
    tris = tris @ A[:3] + A[3]
    if depth_mm > 0:
        keep = tris[..., 2].max(axis=1) > -depth_mm / 1000.0
        tris, cols = tris[keep], cols[keep]
    if len(tris) > MAX_FACES:
        tris, cols = fewer(tris, cols)
    if not len(tris) or np.abs(tris).max() >= 1.0:
        return False
    write(tris, cols, path_for(obj))
    prune()
    return True


def write(tris: np.ndarray, cols: np.ndarray, path: Path) -> None:
    a = np.empty(3 * len(tris), VERTEX)
    a["p"], a["c"] = tris.reshape(-1, 3), cols.reshape(-1, 4)
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".tmp")
    tmp.write_bytes(MAGIC + struct.pack("<I", len(a)) + a.tobytes())
    tmp.replace(path)


def read(path: Path) -> tuple[np.ndarray, np.ndarray] | None:
    try:
        data = path.read_bytes()
    except OSError:
        return None
    if data[:8] != MAGIC or len(data) < 12 or len(data) != 12 + struct.unpack("<I", data[8:12])[0] * VERTEX.itemsize:
        return None
    a = np.frombuffer(data, VERTEX, offset=12)
    return a["p"].reshape(-1, 3, 3).astype(float), a["c"].reshape(-1, 3, 4).copy()


def for_model(obj: str | Path) -> tuple[np.ndarray, np.ndarray] | None:
    """Цветният модел към wheel.obj (триъгълници в метри, цветове); None = няма: рисува се самият модел в сиво."""
    try:
        return read(path_for(obj))
    except OSError:
        return None


def overlay_path() -> Path:
    from . import settings
    return settings.data_dir() / "overlay.ini"


def load_amount(path: Path | None = None) -> float:
    """Каква част от волана е рисувана (0 = само камерите, 1 = целият); общо с overlay-а в играта (overlay.ini)."""
    from .ini import ini_lines
    try:
        for line in ini_lines((path or overlay_path()).read_text(encoding="utf-8"), "overlay").splitlines():
            key, _, value = line.partition(" ")
            if key == "wheel_picture":
                v = float(value)
                return min(max(v, 0.0), 1.0) if v == v else 0.0
    except (OSError, ValueError):
        pass
    return 0.0


def save_amount(amount: float, path: Path | None = None) -> None:
    """Само този ред; останалото във файла е на overlay-а (мястото на панела и т.н.)."""
    path = path or overlay_path()
    try:
        lines = path.read_text(encoding="utf-8").splitlines()
    except (OSError, ValueError):
        lines = []
    if "[overlay]" not in [x.strip() for x in lines]:
        lines = ["[overlay]"]
    lines = [x for x in lines if x.partition("=")[0].strip() != "wheel_picture"]
    lines.insert([x.strip() for x in lines].index("[overlay]") + 1, f"wheel_picture = {min(max(amount, 0.0), 1.0):.2f}")
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(path.name + ".tmp")
    tmp.write_text("\n".join(lines) + "\n", encoding="utf-8", newline="\n")
    tmp.replace(path)


def prune() -> None:
    """Всеки преглед пише по един файл: остават последните KEEP и тези, чийто модел още го има."""
    from . import settings
    files = sorted(folder().glob("*.bin"), key=lambda p: p.stat().st_mtime, reverse=True)
    if len(files) <= KEEP:
        return
    data = settings.data_dir()
    used = {path_for(p) for p in [*data.glob("*.obj"), *data.glob("models/*/wheel.obj")]}
    for p in files[KEEP:]:
        if p not in used:
            p.unlink(missing_ok=True)
