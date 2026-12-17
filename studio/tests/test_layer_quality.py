"""layer.txt: същият текст като LayerQuality в C++ (golden файлът се чете и от test_layer.cpp)."""
from pathlib import Path

import pytest

from pracing_mr import layer_quality as lq

GOLDEN = Path(__file__).resolve().parents[2] / "tests_golden" / "layer_v1.txt"


def test_golden_roundtrip():
    # v0.9.1: без scale (резолюцията е махната)
    text = GOLDEN.read_bytes().decode("ascii")
    q = lq.parse_quality(text)
    assert q.msaa == 2 and q.edge == 3 and q.key == (128, 0, 128)  # 10.12: golden с edge и key
    assert not q.recenter_auto  # 10.12: golden с recenter_auto 0 (не по подразбиране: личи, че се чете)
    assert not q.hide_hands  # 12.12: и hide_hands 0
    assert q.soft == 5  # 17.12: мек ръб на ключа
    assert lq.parse_quality("pracing-layer 1\nsoft 99\n").soft == lq.MAX_SOFT
    assert lq.parse_quality("pracing-layer 1\n").soft == 0  # стар файл: без мек ръб
    old = lq.parse_quality("pracing-layer 1\nmsaa 2\n")
    assert old.recenter_auto and old.hide_hands  # стар файл: включено
    assert lq.format_quality(q) == text


@pytest.mark.parametrize("raw,expected", [(0, 1), (1, 1), (3, 2), (2, 2), (8, 4), (4, 4)])
def test_msaa_snaps_to_supported(raw, expected):
    assert lq.parse_quality(f"pracing-layer 1\nmsaa {raw}\n").msaa == expected


def test_old_scale_line_and_unknown_keys_ignored():
    assert lq.parse_quality("pracing-layer 1\nscale 0.70\nmsaa 2\nfoo 1\n") == lq.LayerQuality(2)
    assert lq.parse_quality("pracing-layer 1\n") == lq.LayerQuality()


@pytest.mark.parametrize("bad", ["", "pracing-layer 2\nmsaa 1\n", "pracing-layer 1\nmsaa x\n",
                                 "pracing-layer 1\nmsaa\n"])
def test_rejects_bad(bad):
    with pytest.raises(ValueError):
        lq.parse_quality(bad)


def test_key_color_three_values_clamped():
    q = lq.parse_quality("pracing-layer 1\nkey 0 300 -5\nmsaa 1\n")
    assert q.key == (0, 255, 0) and q.msaa == 1
    with pytest.raises(ValueError):
        lq.parse_quality("pracing-layer 1\nkey 1 2\n")


@pytest.mark.parametrize("raw,expected", [(-1, 0), (0, 0), (2.6, 3), (20, 8)])
def test_edge_is_clamped(raw, expected):
    assert lq.parse_quality(f"pracing-layer 1\nedge {raw}\n").edge == expected


def test_save_load(tmp_path):
    p = tmp_path / "layer.txt"
    assert lq.load(p) is None
    lq.save(lq.LayerQuality(2), p)
    assert lq.load(p) == lq.LayerQuality(2)
