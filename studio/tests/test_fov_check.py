"""Полето вече е отрязано от друга програма: VD (runtime-ът дава по-малко) или слой над нас / играта."""
# 10.12: Studio е на английски: очакваните текстове в проверките са преведени (същите съобщения).
import math

from pracing_mr import fov_check as fc

# същият текст като в test_layer.cpp (FormatFovState)
LAYER_TEXT = ("pracing-fovstate 1\nruntime -0.900000 0.700000 0.750000 -0.950000\ngiven -0.800000 0.600000 0.700000 "
              "-0.900000\ngame -0.800000 0.600000 0.700000 -0.900000\n")


def state(runtime, given=None, game=None):
    given = given or runtime
    return {"runtime": runtime, "given": given, "game": game or given}


def scaled(f, k):
    return tuple(math.atan(math.tan(a) * k) for a in f)


def test_parse_matches_layer_format():
    s = fc.parse_state(LAYER_TEXT)
    assert s["runtime"] == (-0.9, 0.7, 0.75, -0.95) and s["game"] == s["given"]
    assert fc.parse_state("pracing-display 1\nleft 1 2 3 4") is None


def test_nobody_else_cut_only_ours():
    full = fc.QUEST3_LEFT
    assert fc.message(state(full, scaled(full, 0.75)), toolkit=[]) == ""        # само нашето рязане: тук се пипа
    assert fc.message(None) == ""                                               # играта още не е пускана


def test_virtual_desktop_fov_tangent():
    full = fc.QUEST3_LEFT
    msg = fc.message(state(scaled(full, 0.9)), toolkit=[])
    assert "Virtual Desktop" in msg and "100 %" in msg


def test_layer_above_us_named_when_toolkit():
    full = fc.QUEST3_LEFT
    s = state(full, full, scaled(full, 0.9))
    assert "OpenXR Toolkit (AcEvo: горе 98 %, долу 97 %)" in fc.message(s, toolkit=["AcEvo: горе 98 %, долу 97 %"])
    assert "another program" in fc.message(s, toolkit=[])
    assert fc.message(state(full, full, scaled(full, 0.99)), toolkit=[]) == ""   # 1 %: закръгляне, не рязане
