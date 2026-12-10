"""Емулиран поглед (gaze.py, огледало на gaze.h): файлът, който слоят чете."""
import pytest

from pracing_mr import gaze


def test_format_matches_layer():
    # FormatGaze в gaze.h: "pracing-gaze 1\non %d\npitch %.1f\n"
    assert gaze.format_gaze(gaze.Gaze(True, -15)) == "pracing-gaze 1\non 1\npitch -15.0\n"
    assert gaze.parse_gaze(gaze.format_gaze(gaze.Gaze(True, 7.5))) == gaze.Gaze(True, 7.5)


def test_default_off_and_clamped(tmp_path):
    assert gaze.load(tmp_path / "missing.txt") is None and not gaze.Gaze().on
    assert gaze.parse_gaze("pracing-gaze 1\non 1\npitch -90\n").pitch_deg == gaze.MIN_PITCH
    assert gaze.parse_gaze("pracing-gaze 1\npitch 99\n").pitch_deg == gaze.MAX_PITCH
    with pytest.raises(ValueError):
        gaze.parse_gaze("pracing-fov 1\non 1\n")
    p = tmp_path / "gaze.txt"
    gaze.save(gaze.Gaze(True, 5), p)
    assert gaze.load(p) == gaze.Gaze(True, 5.0)
