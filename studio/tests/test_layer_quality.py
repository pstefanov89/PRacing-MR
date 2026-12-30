"""layer.ini: същият текст като LayerQuality в C++ (golden файлът се чете и от test_layer.cpp)."""
from pathlib import Path

import pytest

from pracing_mr import layer_quality as lq

GOLDEN = Path(__file__).resolve().parents[2] / "tests_golden" / "layer.ini"


def test_golden_roundtrip():
    # v0.9.1: без scale (резолюцията е махната)
    text = GOLDEN.read_bytes().decode("ascii")
    q = lq.parse_quality(text)
    assert q.msaa == 2 and q.edge == 3 and q.key == (128, 0, 128)  # 10.12: golden с edge и key
    assert not q.hide_hands  # 12.12: и hide_hands 0
    # 17.12: recenter_auto е махнат (не се ползваше от 11.12): стар ред се пропуска
    old = lq.parse_quality("[layer]\nmsaa = 2\nrecenter_auto = 0\n")
    assert old.hide_hands and not hasattr(old, "recenter_auto")
    # 28.12: опцията се върна като recenter_headset, изключена; старият ред (включен по подразбиране) не я пуска
    assert not lq.parse_quality("[layer]\nrecenter_auto = 1\n").recenter_headset
    assert lq.parse_quality(GOLDEN.read_text(encoding="ascii")).recenter_headset
    assert lq.format_quality(q) == text


@pytest.mark.parametrize("raw,expected", [(0, 1), (1, 1), (3, 2), (2, 2), (8, 4), (4, 4)])
def test_msaa_snaps_to_supported(raw, expected):
    assert lq.parse_quality(f"[layer]\nmsaa = {raw}\n").msaa == expected


def test_old_scale_line_and_unknown_keys_ignored():
    assert lq.parse_quality("[layer]\nscale = 0.70\nmsaa = 2\nfoo = 1\n") == lq.LayerQuality(2)
    assert lq.parse_quality("[layer]\n") == lq.LayerQuality()


@pytest.mark.parametrize("bad", ["", "[other]\nmsaa = 1\n", "[layer]\nmsaa = x\n",
                                 "[layer]\nmsaa\n"])
def test_rejects_bad(bad):
    with pytest.raises(ValueError):
        lq.parse_quality(bad)


def test_key_color_three_values_clamped():
    q = lq.parse_quality("[layer]\nkey = 0 300 -5\nmsaa = 1\n")
    assert q.key == (0, 255, 0) and q.msaa == 1
    with pytest.raises(ValueError):
        lq.parse_quality("[layer]\nkey = 1 2\n")


@pytest.mark.parametrize("raw,expected", [(-1, 0), (0, 0), (2.6, 3), (20, 8)])
def test_edge_is_clamped(raw, expected):
    assert lq.parse_quality(f"[layer]\nedge = {raw}\n").edge == expected


def test_save_load(tmp_path):
    p = tmp_path / "layer.ini"
    assert lq.load(p) is None
    lq.save(lq.LayerQuality(2), p)
    assert lq.load(p) == lq.LayerQuality(2)
