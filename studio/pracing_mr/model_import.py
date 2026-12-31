"""Готов 3D модел на волана (OBJ, GLB, STL, PLY... от скан, онлайн услуга, CAD) -> моделът за слоя (wheel.obj).

10.12 (потребителят): Studio не прави модели, само внася готов. Настройките:
- размер: външният диаметър (най-малкият кръг около волана, гледан отпред); файлът може да е в м, мм, см или без единици;
- изглаждане: маха стъпалата и дребния шум от скана (мм);
- ореол: моделът е толкова по-голям навън (покрива разминаването с камерата); минус = навътре. 11.12 (потребителят):
  само по външния ръб; отворите между спиците (и вътрешният ръб на рима) имат своя настройка (inner_mm, 0 = не се
  пипат), иначе ореолът „изпилва“ спиците;
- дълбочина: само толкова от лицето назад (отрязва базата, бързата връзка);
- ориентация: сама (z по най-тънката посока, хъбът отзад) или както е във файла; обръщане и завъртане.

Пътят: върхове -> оси на волана (мм, оста на кръга в 0, лицето на z = 0) -> кубчета VOX мм (плътни) -> ореол ->
изглаждане -> триъгълници (marching cubes) -> по-малко триъгълници (wheel_mesh.simplify) -> метри, оста в 0.
"""
from __future__ import annotations

import math
import threading
from dataclasses import dataclass, replace
from pathlib import Path

import numpy as np

from . import wheel_color, wheel_mesh

EXTENSIONS = (".obj", ".glb", ".gltf", ".stl", ".ply", ".off")
VOX = 1.0               # мм на кубче
GAME_CELL_MM = 3.0      # опростяването; 10.12, скан на волан 330 мм: 67 хил. триъгълника, отклонение до 0.35 мм
                        # (при 1.5 мм: 245 хил. и 0.23 мм)
MAX_DEPTH_MM = 300.0    # по-дълбокото не е волан (база, стойка)
MAX_SAMPLES = 4_000_000
WHEEL_MM = (200.0, 420.0)  # 23.12: толкова е истински волан; така се познава в какви единици е файлът

_libs_lock = threading.Lock()


def load_libs() -> None:
    """26.12: trimesh, scipy и skimage. Първият път след пускане четенето им от диска е по-дълго от самия модел
    (измерено: 8.8 s студено, 1.4 s топло; моделът 3.5 s). Ключалката: две нишки не ги зареждат едновременно
    (кръговите import-и вътре дават наполовина заредени модули), втората изчаква."""
    with _libs_lock:
        import scipy.ndimage  # noqa: F401
        import scipy.spatial  # noqa: F401
        import skimage.measure  # noqa: F401
        import trimesh  # noqa: F401


def preload_libs() -> threading.Thread:
    """Отзад, докато човекът още избира файла. daemon: затварянето на Studio не я чака."""
    t = threading.Thread(target=_preload, name="model-libs", daemon=True)
    t.start()
    return t


def _preload() -> None:
    try:
        load_libs()
    except Exception:  # noqa: BLE001 - грешката се показва при самото зареждане на модел
        pass


@dataclass
class ImportOptions:
    size_mm: float = 330.0      # външният диаметър
    smooth_mm: float = 1.0      # 0 = без изглаждане
    margin_mm: float = 2.0      # ореол по външния ръб (минус = навътре)
    inner_mm: float = 0.0       # ореол в отворите между спиците (+ = отворите по-малки, минус = по-големи)
    depth_mm: float = 0.0       # 0 = целият модел (до MAX_DEPTH_MM)
    auto_orient: bool = True    # False: осите от файла (x надясно, y нагоре, +z към пилота)
    flip: bool = False          # отпред <-> отзад
    rotate_deg: float = 0.0     # около оста на волана, + = по часовниковата стрелка (както вижда пилотът)
    axis_x_mm: float = 0.0      # оста на въртене спрямо центъра на кръга (+ надясно)
    axis_y_mm: float = 0.0      # (+ нагоре)


@dataclass
class ImportResult:
    mesh: wheel_mesh.Mesh       # метри, оста на въртене в 0, лицето на z = 0 (без ореола)
    scale: float                # мм за единица от файла
    depth_mm: float             # цялата дълбочина на модела във файла (след мащаба)
    source: wheel_mesh.Mesh | None = None   # 11.12: файлът в същите оси (метри): сив под модела в изгледа
    size_mm: float | None = None    # 23.12: диаметърът, познат от файла (run_new); None = не личи
    colors: bool = False            # 31.12: файлът има цветове: рисуваният волан в играта е с тях

    def text(self) -> str:
        v = self.mesh.vertices
        size = (v.max(axis=0) - v.min(axis=0)) * 1000 if len(v) else np.zeros(3)
        return (f"{len(self.mesh.faces)} triangles, {size[0]:.0f} x {size[1]:.0f} x {size[2]:.0f} mm "
                f"(file: {self.scale:g} mm per unit, {self.depth_mm:.0f} mm deep)"
                + (", in colour" if self.colors else ""))


def load(path: str | Path) -> tuple[np.ndarray, np.ndarray]:
    """Върховете и триъгълниците (всички части на сцената заедно)."""
    load_libs()
    import trimesh
    if Path(path).suffix.lower() not in EXTENSIONS:
        raise ValueError(f"unknown format (use: {', '.join(EXTENSIONS)})")
    m = trimesh.load(str(path), force="mesh", process=False)
    if m is None or len(getattr(m, "faces", [])) == 0:
        raise ValueError("the file has no triangles")
    return np.asarray(m.vertices, float), np.asarray(m.faces, np.int64)


def orient(S: np.ndarray) -> np.ndarray:
    """Въртене (3x3, редовете = новите оси x, y, z) от точки по повърхността: z по най-тънката посока, назад (-z)
    е страната, в която стърчи хъбът (по-далеч от рима)."""
    c = S.mean(axis=0)
    _, _, vt = np.linalg.svd(S - c, full_matrices=False)
    ex, ez = vt[0], vt[2]
    z = (S - c) @ ez
    lo, hi = np.percentile(z, [1, 99])
    mid = np.median(z)
    if hi - mid > mid - lo:            # по-дългата страна от рима е хъбът: тя е отзад
        ez, ex = -ez, -ex              # въртене, не огледало
    return np.vstack([ex, np.cross(ez, ex), ez])


def _turn(opt: ImportOptions) -> np.ndarray:
    a = math.radians(-opt.rotate_deg)  # + = по часовниковата стрелка гледано отпред (+z към пилота)
    R = np.array([[math.cos(a), -math.sin(a), 0.0], [math.sin(a), math.cos(a), 0.0], [0.0, 0.0, 1.0]])
    if opt.flip:
        R = R @ np.diag([-1.0, 1.0, -1.0])   # половин оборот около y: лицето отзад, лявото вдясно
    return R


def _cross(a, b) -> float:
    return float(a[0] * b[1] - a[1] * b[0])


def convex_hull(pts: np.ndarray) -> np.ndarray:
    """Върховете на изпъкналата обвивка (2D): scipy (бързо); монотонна верига, ако scipy не може (на една права)."""
    pts = np.asarray(pts, float)
    try:
        with _libs_lock:              # само scipy.spatial: това върви и при пускане на Studio
            from scipy.spatial import ConvexHull
        return pts[ConvexHull(pts).vertices]
    except Exception:  # noqa: BLE001 - QhullError (плоско, малко точки): по бавния път
        pass
    p = np.unique(pts, axis=0)
    if len(p) < 3:
        return p
    p = p[np.lexsort((p[:, 1], p[:, 0]))]

    def half(seq):
        out = []
        for q in seq:
            while len(out) >= 2 and _cross(out[-1] - out[-2], q - out[-2]) <= 0:
                out.pop()
            out.append(q)
        return out[:-1]
    return np.array(half(p) + half(p[::-1]))


def enclosing_circle(pts: np.ndarray) -> tuple[tuple[float, float], float]:
    """Най-малкият кръг около точките (Welzl, итеративно, върху обвивката): ((cx, cy), r)."""
    p = convex_hull(pts)
    p = p[np.random.default_rng(0).permutation(len(p))]

    def circle2(a, b):
        c = (a + b) / 2
        return c, float(np.hypot(*(a - c)))

    def circle3(a, b, c):
        d = 2 * (a[0] * (b[1] - c[1]) + b[0] * (c[1] - a[1]) + c[0] * (a[1] - b[1]))
        if abs(d) < 1e-12:                    # на една права: кръгът на най-далечните две
            pairs = [(a, b), (a, c), (b, c)]
            return max((circle2(u, v) for u, v in pairs), key=lambda cr: cr[1])
        sa, sb, sc = a @ a, b @ b, c @ c
        ux = (sa * (b[1] - c[1]) + sb * (c[1] - a[1]) + sc * (a[1] - b[1])) / d
        uy = (sa * (c[0] - b[0]) + sb * (a[0] - c[0]) + sc * (b[0] - a[0])) / d
        cc = np.array([ux, uy])
        return cc, float(np.hypot(*(a - cc)))

    def inside(cr, q):
        return np.hypot(*(q - cr[0])) <= cr[1] * (1 + 1e-9) + 1e-12

    if len(p) == 0:
        return (0.0, 0.0), 0.0
    cr = (p[0], 0.0)
    for i in range(1, len(p)):
        if inside(cr, p[i]):
            continue
        cr = (p[i], 0.0)
        for j in range(i):
            if inside(cr, p[j]):
                continue
            cr = circle2(p[i], p[j])
            for k in range(j):
                if not inside(cr, p[k]):
                    cr = circle3(p[i], p[j], p[k])
    return (float(cr[0][0]), float(cr[0][1])), float(cr[1])


def place(V: np.ndarray, F: np.ndarray, opt: ImportOptions) -> tuple[np.ndarray, float, float]:
    """Върховете в осите на волана (мм): центърът на кръга отпред в 0, лицето на z = 0. И мащабът, дълбочината."""
    import trimesh
    m = trimesh.Trimesh(V, F, process=False)
    if not m.area > 0:
        raise ValueError("the model has no surface")
    S, _ = trimesh.sample.sample_surface(m, 40000, seed=0)   # по площта: гъстотата на меша не тежи
    R = orient(S) if opt.auto_orient else np.eye(3)
    R = _turn(opt) @ R
    P = (V - (S.mean(axis=0) if opt.auto_orient else 0.0)) @ R.T
    (cx, cy), r = enclosing_circle(P[:, :2])
    if r <= 0:
        raise ValueError("the model is flat")
    s = opt.size_mm / (2 * r)
    P = (P - [cx, cy, 0.0]) * s
    P[:, 2] -= P[:, 2].max()
    return P, s, float(-P[:, 2].min())


def guess_size(V: np.ndarray, F: np.ndarray, opt: ImportOptions) -> float | None:
    """Външният диаметър от самия файл (мм), ако е в мм, см или м: само едното дава размер на волан. Скан без
    мерки и инчове: None (човекът го въвежда)."""
    raw = opt.size_mm / place(V, F, opt)[1]
    fits = [raw * k for k in (1.0, 10.0, 1000.0) if WHEEL_MM[0] <= raw * k <= WHEEL_MM[1]]
    return round(fits[0], 1) if fits else None


def surface_points(P: np.ndarray, F: np.ndarray, per_mm2: float) -> np.ndarray:
    """Точки по повърхността, равномерно: всеки триъгълник получава своя дял по площ (trimesh тегли триъгълник за
    всяка точка поотделно: 0.85 s за 2.2 млн. точки). 26.12"""
    t = P[F].astype(np.float32)
    a, e1, e2 = t[:, 0], t[:, 1] - t[:, 0], t[:, 2] - t[:, 0]
    area = np.linalg.norm(np.cross(e1, e2).astype(np.float64), axis=1) / 2
    total = float(area.sum())
    count = int(min(MAX_SAMPLES, max(20000, per_mm2 * total)))
    ends = np.floor(np.cumsum(area) * (count / total)).astype(np.int64)
    k = np.repeat(np.arange(len(F)), np.diff(ends, prepend=0))
    u, w = np.random.default_rng(1).random((2, len(k)), dtype=np.float32)
    out = u + w > 1                              # другата половина на успоредника: обратно в триъгълника
    u[out], w[out] = 1 - u[out], 1 - w[out]
    return a[k] + u[:, None] * e1[k] + w[:, None] * e2[k]


def solid(P: np.ndarray, F: np.ndarray, depth_mm: float) -> tuple[np.ndarray, np.ndarray]:
    """Повърхността -> плътни кубчета VOX мм (кухият скан става плътен). Връща ги и мм на кубче [0, 0, 0]."""
    from scipy import ndimage
    full = min(float(-P[:, 2].min()), MAX_DEPTH_MM)
    lo = np.array([P[:, 0].min(), P[:, 1].min(), -full]) - 2 * VOX
    hi = np.array([P[:, 0].max(), P[:, 1].max(), 0.0]) + 2 * VOX
    n = np.ceil((hi - lo) / VOX).astype(int) + 1
    # точки по повърхността (~4 на кубче по ръба); trimesh.voxelized дели дългите триъгълници до милиони
    pts = np.vstack([surface_points(P, F, 4 / (VOX / 2) ** 2), P])
    idx = np.round((pts - lo) / VOX).astype(int)
    ok = np.all((idx >= 0) & (idx < n), axis=1)
    occ = np.zeros(n, bool)
    occ[tuple(idx[ok].T)] = True
    occ = ndimage.binary_closing(occ, iterations=1)
    occ = ndimage.binary_fill_holes(occ)
    if 0 < depth_mm < full:                      # отрязано отзад след запълването (иначе гърбът остава отворен)
        occ[:, :, : max(0, int(math.floor((-depth_mm - lo[2]) / VOX)))] = False
    return occ, lo


def halo(occ: np.ndarray, outer_mm: float, inner_mm: float) -> np.ndarray:
    """Ореолът поотделно: по външния ръб (гледано отпред) и в отворите (между спиците, вътрешният ръб на рима).
    Отпред = по z (ос 2). Растежът е 3D, но само в колоните (x, y) от своята област; свиването е по (x, y)."""
    from scipy import ndimage
    sil = occ.any(axis=2)
    filled = ndimage.binary_fill_holes(sil)
    regions = ((~filled, outer_mm), (filled & ~sil, inner_mm))      # навън; отворите
    grow = max(outer_mm, inner_mm, 0.0)
    near = ndimage.distance_transform_edt(~occ) if grow > 0 else None
    out = occ.copy()
    for region, mm in regions:
        if mm > 0:
            out |= (near <= mm / VOX) & region[:, :, None]
        elif mm < 0 and region.any():
            cut = ndimage.distance_transform_edt(~region) <= -mm / VOX   # (x, y) до -mm от областта
            out &= ~cut[:, :, None]
    if not out.any():                            # нищо не остава: без свиване
        return occ
    return out


def surface(occ: np.ndarray, lo: np.ndarray, margin_mm: float, smooth_mm: float,
            inner_mm: float = 0.0) -> tuple[np.ndarray, np.ndarray]:
    """Кубчетата -> триъгълници (мм) с ореола и изглаждането."""
    from scipy import ndimage
    from skimage import measure
    pad = int(math.ceil((max(margin_mm, inner_mm, 0.0) + 3 * smooth_mm) / VOX)) + 2
    occ = np.pad(occ, pad)
    lo = lo - pad * VOX
    if margin_mm or inner_mm:
        occ = halo(occ, margin_mm, inner_mm)
    field = occ.astype(np.float32)
    if smooth_mm > 0:
        field = ndimage.gaussian_filter(field, smooth_mm / VOX)
    if field.max() <= 0.5:
        raise ValueError("nothing left after smoothing (use less smoothing)")
    verts, faces, _, _ = measure.marching_cubes(field, 0.5)
    return verts * VOX + lo, faces[:, ::-1].astype(np.int64)    # навън (както в слоя)


def build(V: np.ndarray, F: np.ndarray, opt: ImportOptions) -> ImportResult:
    if opt.size_mm <= 0:
        raise ValueError("the size must be above 0")
    P, scale, depth = place(V, F, opt)
    occ, lo = solid(P, F, opt.depth_mm)
    v, f = surface(occ, lo, opt.margin_mm, opt.smooth_mm, opt.inner_mm)
    v = v - [opt.axis_x_mm, opt.axis_y_mm, 0.0]
    v, f = wheel_mesh.simplify(v / 1000.0, f, GAME_CELL_MM / 1000.0)
    src = wheel_mesh.Mesh((P - [opt.axis_x_mm, opt.axis_y_mm, 0.0]) / 1000.0, np.asarray(F, np.int64))
    return ImportResult(wheel_mesh.Mesh(v, f), scale, depth, src)


def settings_for_existing(vertices_m: np.ndarray) -> dict:
    """11.12 (потребителят): готов модел на волана (wheel.obj от слоя: метри, оста в 0, лицето към пилота) като
    изходен файл. Настройките, с които той излиза същият: диаметърът му, без ореол и изглаждане, осите на файла,
    а оста там, където е (place() центрира по кръга, отместването я връща)."""
    v = np.asarray(vertices_m, float) * 1000.0
    (cx, cy), r = enclosing_circle(v[:, :2])
    return dict(size_mm=round(2 * r, 1), smooth_mm=0.0, margin_mm=0.0, inner_mm=0.0, depth_mm=0.0,
                auto_orient=False, flip=False, rotate_deg=0.0, axis_x_mm=round(-cx, 1), axis_y_mm=round(-cy, 1))


class Importer:
    """Помни последния зареден файл: друга настройка не го чете пак (голям скан е секунди)."""

    def __init__(self):
        self._key = None
        self._data = None

    def load(self, path: str | Path) -> tuple[np.ndarray, np.ndarray]:
        p = Path(path)
        key = (str(p.resolve()), p.stat().st_mtime_ns)
        if key != self._key:
            self._data = load(p)
            self._key = key
        return self._data

    def run(self, path: str | Path, opt: ImportOptions, out: str | Path) -> ImportResult:
        V, F = self.load(path)
        res = build(V, F, opt)
        wheel_mesh.write_obj(res.mesh, out)
        try:
            res.colors = wheel_color.save(path, V, res.source.vertices, out, opt.depth_mm)
        except Exception:  # noqa: BLE001 - без цветове моделът пак става; рисуваният волан е сив
            res.colors = False
        return res

    def run_new(self, path: str | Path, opt: ImportOptions, out: str | Path) -> ImportResult:
        """Файл, който се зарежда за пръв път: с диаметъра от него, ако личи."""
        size = guess_size(*self.load(path), opt)
        res = self.run(path, replace(opt, size_mm=size) if size else opt, out)
        res.size_mm = size
        return res
