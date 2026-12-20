"""grip.ini (Follow my hands): същият текст като GripMemory в C++ (golden файлът се чете и от test_layer.cpp)."""
from pathlib import Path

import pytest

from pracing_mr import grip

GOLDEN = Path(__file__).resolve().parents[2] / "tests_golden" / "grip.ini"


def test_golden_roundtrip():
    text = GOLDEN.read_bytes().decode("ascii")
    g = grip.parse_grip(text)
    assert g.enabled and g.learned
    assert g.left == pytest.approx((-0.17, 0.01, 0.03)) and g.right == pytest.approx((0.17, 0.0125, 0.03))
    assert grip.format_grip(g) == text


def test_defaults_and_half_learned():
    assert grip.parse_grip("[grip]\n") == grip.GripMemory()               # включено, не е научено
    g = grip.parse_grip("[grip]\nenabled = 0\nleft = 1 2 3\n")
    assert not g.enabled and not g.learned                                # без дясната: не е научено
    assert grip.format_grip(g) == "[grip]\nenabled = 0\n"


@pytest.mark.parametrize("bad", ["", "[grip]\nleft = 1 x 3\n", "[grip]\nleft = 1 2\n", "[other]\nenabled = 1\n"])
def test_bad_files_fall_back_to_defaults(tmp_path, bad):
    path = tmp_path / "grip.ini"
    path.write_text(bad, encoding="ascii")
    assert grip.load(path) == grip.GripMemory()


def test_toggle_keeps_the_learned_grip(tmp_path):
    path = tmp_path / "grip.ini"
    path.write_bytes(GOLDEN.read_bytes())
    g = grip.load(path)
    g.enabled = False
    grip.save(g, path)
    back = grip.load(path)
    assert not back.enabled and back.left == pytest.approx((-0.17, 0.01, 0.03))
    assert "Off" in grip.status(back)
    back.enabled = True
    assert "learned" in grip.status(back) and "Save" in grip.status(grip.GripMemory())
