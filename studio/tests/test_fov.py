"""fov.ini: същият текст като FovCrop в C++ (golden файлът се чете и от test_layer.cpp)."""
from pathlib import Path

import pytest

from pracing_mr import fov

GOLDEN = Path(__file__).resolve().parents[2] / "tests_golden" / "fov.ini"


def test_golden_roundtrip():
    text = GOLDEN.read_bytes().decode("ascii")
    c = fov.parse_crop(text)
    # v0.9.2: нагоре/надолу поотделно (golden: 0.70 / 0.55); 27.11: навън/навътре поотделно (0.75 / 0.90; беше
    # едно „horizontal 0.75“, golden-ът е сменен с новия формат)
    assert (c.outer, c.inner, c.up, c.down) == (pytest.approx(0.75), pytest.approx(0.90), pytest.approx(0.70),
                                                pytest.approx(0.55)) and c.active
    # v0.8.2: + border (цвят на рамката), различен от подразбиращия се черен
    assert c.border == (40, 90, 200)
    assert fov.format_crop(c) == text


def test_clamp_unknown_and_default():
    # 17.12: старите horizontal/vertical вече не се четат тук (migrate.py ги превръща в outer/inner/up/down)
    c = fov.parse_crop("[fov]\nouter = 0.1\nup = 7\nhorizontal = 0.5\nfuture = 1\n")
    assert c.outer == fov.MIN_CROP and c.inner == 1.0 and c.up == c.down == 1.0
    assert not fov.FovCrop().active


@pytest.mark.parametrize("bad", ["", "[other]\nouter = 0.6\n", "[fov]\nouter = x\n",
                                 "[fov]\nouter\n", "outer = 0.6\n", "pracing-fov 1\nouter 0.6\n"])
def test_rejects_bad(bad):
    with pytest.raises(ValueError):
        fov.parse_crop(bad)


def test_save_load(tmp_path):
    p = tmp_path / "x" / "fov.ini"
    assert fov.load(p) is None
    fov.save(fov.FovCrop(0.8, 0.95, 0.9, 0.6), p)
    assert fov.load(p) == fov.FovCrop(0.8, 0.95, 0.9, 0.6)


def test_border_color_and_old_file():
    assert fov.parse_crop("[fov]\nouter = 0.8\n").border == (0, 0, 0)  # без border: черно
    assert fov.parse_crop("[fov]\nborder = 300 -1 7\n").border == (255, 0, 7)
    with pytest.raises(ValueError):
        fov.parse_crop("[fov]\nborder = 1 2\n")


def test_outer_inner_per_eye():
    """27.11: навън е вляво за лявото око и вдясно за дясното; навътре е към носа."""
    import math
    eye_l = (-0.942478, 0.698132, 0.767945, -0.959931)          # Quest 3, лявото око
    eye_r = (-0.698132, 0.942478, 0.767945, -0.959931)
    c = fov.FovCrop(outer=0.5, inner=1.0)
    left, right = fov.crop_eye(eye_l, c, 0), fov.crop_eye(eye_r, c, 1)
    assert math.tan(left[0]) == pytest.approx(0.5 * math.tan(eye_l[0])) and left[1] == pytest.approx(eye_l[1])
    assert math.tan(right[1]) == pytest.approx(0.5 * math.tan(eye_r[1])) and right[0] == pytest.approx(eye_r[0])
