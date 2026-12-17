from pathlib import Path

import pytest

from pracing_mr import placement
from pracing_mr.placement import WheelPlacement

GOLDEN = Path(__file__).resolve().parents[2] / "tests_golden" / "wheel_pose.ini"


def test_golden_roundtrip_matches_cpp_format():
    # Същият файл се проверява и в layer/tests/test_layer.cpp (ParsePlacement/FormatPlacement)
    text = GOLDEN.read_text(encoding="ascii")
    p = placement.parse_placement(text)
    assert (p.x, p.y, p.z, p.yaw_deg, p.pitch_deg) == (0.125, 1.05, -0.4, 12.5, -3.0)
    assert placement.format_placement(p) == text


def test_move_mirrors_cpp():
    # Същият сценарий като в C++ теста: yaw 90, надясно = -Z, към пилота = +X
    p = WheelPlacement(-0.1, 0.95, 0.3, 90.0, 0.0)
    p.move(right=0.01, up=0.02, toward=0.03)
    assert p.x == pytest.approx(-0.07)
    assert p.y == pytest.approx(0.97)
    assert p.z == pytest.approx(0.29)


HEAD = "[wheel_pose]\nposition = 0 1 2\nyaw = 3\npitch = 4\n"


def test_model_scale_optional_like_cpp():
    # 15.12: мащабът на модела (беше височината, 14.12); пише се само ако не е 1
    p = WheelPlacement(0.1, 0.9, -0.5, 0.0, 0.0)
    assert "scale" not in placement.format_placement(p)
    p.scale = 0.95
    text = placement.format_placement(p)
    assert text.endswith("scale = 0.9500\n") and placement.parse_placement(text).scale == pytest.approx(0.95)
    assert placement.parse_placement(HEAD).scale == 1.0


def test_parse_rejects_garbage():
    for bad in ["", "garbage", HEAD.replace("[wheel_pose]", "[other]"), "[wheel_pose]\nposition = 0 0 0\n",
                HEAD + "scale = 9\n", HEAD + "scale = 1 1\n", HEAD.replace("= 0 1 2", "= 0 1"),
                "pracing-wheel-pose 1\n0 1 2 3 4\n"]:
        with pytest.raises(ValueError):
            placement.parse_placement(bad)


def test_save_load(tmp_path):
    path = tmp_path / "sub" / "wheel_pose.ini"
    assert placement.load(path) is None
    placement.save(WheelPlacement(1, 2, 3, 4, 5), path)
    assert placement.load(path) == WheelPlacement(1, 2, 3, 4, 5)
    assert not path.with_suffix(".tmp").exists()
