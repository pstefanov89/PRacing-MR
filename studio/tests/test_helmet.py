"""Каската: файлът helmet.rgba (общ golden с C++), вградената картина, PNG и отворът като прозорец."""
import math
from pathlib import Path

import numpy as np
import pytest

from pracing_mr import helmet

GOLDEN = Path(__file__).resolve().parents[2] / "tests_golden" / "helmet_v1.bin"


def golden_image():
    a = np.zeros((2, 4, 4), np.uint8)
    a[..., 0], a[..., 1], a[..., 2] = 10, 20, 30
    a[0, :, 3] = [255, 0, 0, 255]
    a[1, :, 3] = [255, 0, 128, 255]
    return a


def test_golden_file(tmp_path):
    # Същите байтове чете и test_layer.cpp (HelmetAlphaAt по посоки)
    helmet.write_rgba(tmp_path / "h.rgba", golden_image(), 1.5, 0.75)
    assert (tmp_path / "h.rgba").read_bytes() == GOLDEN.read_bytes()
    rgba, sx, sy = helmet.read_rgba(GOLDEN)
    assert rgba.shape == (2, 4, 4) and (sx, sy) == (1.5, 0.75)


def test_golden_opening_window():
    # прозрачните пиксели са колони 1-2 (тангенти -0.75..0.75) и двата реда (0.75..-0.75)
    w = helmet.opening_window(golden_image(), 1.5, 0.75, margin=0)
    assert w == pytest.approx((0.75, 0.75, 0.75, 0.75))


def test_builtin_opening_matches_degrees():
    s = helmet.HelmetSettings(mode="builtin", width_deg=40, up_deg=25, down_deg=30)
    rgba = helmet.builtin(s, size=512)
    c = rgba.shape[0] // 2
    assert rgba[c, c, 3] == 0  # напред: прозрачно
    assert rgba[0, 0, 3] == 255 and rgba[-1, c, 3] == 255  # ъгъл и долу: плътно
    l, r, u, d = helmet.opening_window(rgba, helmet.DEFAULT_SPAN, helmet.DEFAULT_SPAN, margin=0)
    # меко ръбче (6 %) извън точния отвор: прозорецът е малко по-широк, никога по-тесен
    for got, deg in ((l, 40), (r, 40), (u, 25), (d, 30)):
        exact = math.tan(math.radians(deg))
        assert exact <= got <= exact * 1.08, (got, exact)


def test_from_png_keeps_aspect(tmp_path):
    from PIL import Image
    im = Image.new("RGBA", (200, 100), (0, 0, 0, 255))
    for x in range(80, 120):
        for y in range(30, 70):
            im.putpixel((x, y), (0, 0, 0, 0))
    im.save(tmp_path / "h.png")
    rgba, sx, sy = helmet.from_png(tmp_path / "h.png", span_x=2.0)
    assert rgba.shape == (100, 200, 4) and sx == 2.0 and sy == pytest.approx(1.0)
    w = helmet.opening_window(rgba, sx, sy, margin=0)
    assert w == pytest.approx((0.4, 0.4, 0.4, 0.4))


def test_no_opening_or_opening_off_center():
    solid = np.full((8, 8, 4), 255, np.uint8)
    assert helmet.opening_window(solid, 1, 1) is None
    off = solid.copy()
    off[0:2, 6:8, 3] = 0  # отвор само горе вдясно: не съдържа посоката напред
    assert helmet.opening_window(off, 1, 1, margin=0) is None


def test_bad_files(tmp_path):
    p = tmp_path / "x.rgba"
    p.write_bytes(b"nope")
    with pytest.raises(Exception):
        helmet.read_rgba(p)
    with pytest.raises(ValueError):
        helmet.write_rgba(p, np.zeros((2, 2, 3), np.uint8), 1, 1)



@pytest.mark.parametrize("surface", ["color", "carbon", "foam", "matte"])
def test_builtin_surfaces(surface):
    s = helmet.HelmetSettings(mode="builtin", color=(100, 60, 40), surface=surface)
    rgba = helmet.builtin(s, size=256)
    solid = rgba[rgba[..., 3] == 255][:, :3].astype(int)
    assert len(solid) > 1000
    if surface == "color":
        assert solid.std(axis=0).max() < 25  # само затъмняване навън
    else:
        assert solid.std(axis=0).max() > 3  # има шарка
    assert solid[:, 0].mean() > solid[:, 2].mean()  # в нюанса на цвета (червеникаво)


def test_texture_from_jpg(tmp_path):
    from PIL import Image
    Image.new("RGB", (64, 64), (10, 200, 30)).save(tmp_path / "t.jpg")
    s = helmet.HelmetSettings(mode="builtin", surface="file", texture=str(tmp_path / "t.jpg"))
    rgba = helmet.builtin(s, size=256)
    corner = rgba[0, 0]
    assert corner[3] == 255 and corner[1] > corner[0] and corner[1] > corner[2]  # зелената текстура, затъмнена
    with pytest.raises(ValueError):
        helmet.builtin(helmet.HelmetSettings(mode="builtin", surface="file", texture=""), size=64)
