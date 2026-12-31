"""hands.ini: същият текст като HandStyle в C++ (golden файлът се чете и от test_layer.cpp)."""
from pathlib import Path

import pytest

from pracing_mr import hands, migrate

GOLDEN = Path(__file__).resolve().parents[2] / "tests_golden" / "hands.ini"


def test_golden_roundtrip():
    text = GOLDEN.read_bytes().decode("ascii")
    s = hands.parse_style(text)
    assert s.margin_mm == pytest.approx(6.5)
    # v0.4: golden-ът получи mode/color/opacity, различни от подразбиращите се. v0.5.1: осветените ръце
    # ("virtual") са махнати -> silhouette; плътността е до 0.7 (при 1.0 силуетът беше бял) -> 0.55.
    assert (s.mode, s.color, s.opacity) == ("silhouette", (40, 42, 48), pytest.approx(0.55))
    assert s.hold_ms == 450  # v0.9.8: задържане при изгубена ръка (ръкавици)
    assert s.finger_mm == pytest.approx(-4.5)  # 16.12: дължина на пръстите
    assert s.gloves is True  # 24.12: ръкавици (експериментално)
    assert s.arms is True and s.arm_margin_mm == pytest.approx(12.5)  # 30.12: целите ръце (експериментално)
    assert hands.format_style(s) == text


def test_clamp_and_unknown_keys():
    s = hands.parse_style("[hands]\nmargin_mm = 99\nfuture_key = 3\n")
    assert s.margin_mm == hands.MAX_MARGIN_MM
    # 04.12: запасът може и в минус (потребителят: „да свия, ако е нужно“); досега -2 ставаше 0
    assert hands.parse_style("[hands]\nmargin_mm = -2\n").margin_mm == -2.0
    assert hands.parse_style("[hands]\nmargin_mm = -99\n").margin_mm == hands.MIN_MARGIN_MM
    assert hands.parse_style("[hands]\n") == hands.HandStyle()
    s = hands.parse_style("[hands]\ncolor = 300 -5 7\nopacity = 0\n")
    assert s.color == (255, 0, 7) and s.opacity == hands.MIN_OPACITY


def test_v03_file_stays_passthrough():
    s = hands.parse_style("[hands]\nmargin_mm = 5.0\n")
    assert s.mode == "passthrough" and s.margin_mm == 5.0


@pytest.mark.parametrize("bad", ["", "garbage", "[other]\nmargin_mm = 1\n", "[hands]\nmargin_mm\n",
                                 "[hands]\nmargin_mm = x\n", "[hands]\nmode = glove\n",
                                 "[hands]\ncolor = 1 2\n"])
def test_rejects_bad(bad):
    with pytest.raises(ValueError):
        hands.parse_style(bad)


def test_save_load(tmp_path):
    p = tmp_path / "sub" / "hands.ini"
    assert hands.load(p) is None
    hands.save(hands.HandStyle(margin_mm=7.5), p)
    # v0.4: файлът винаги пише и режима, цвета и прозрачността (подразбиращите се тук; v0.4.1: плътност 0.50,
    # защото плътните виртуални ръце не харесаха в очилата; v0.5: 0.30 за силуета като на Quest)
    assert p.read_text(encoding="ascii") == ("[hands]\nmargin_mm = 7.5\nmode = passthrough\n"
                                             "color = 210 214 222\nopacity = 0.30\nhold_ms = 300\nfinger_mm = 0.0\n"  # v0.9.8: + hold_ms; 16.12: + finger_mm
                                             "gloves = 0\n"  # 24.12: + gloves, изключено
                                             "arms = 0\narm_margin_mm = 5.0\n")  # 30.12: + целите ръце, изключени
    assert hands.load(p).margin_mm == 7.5
    assert not (tmp_path / "sub" / "hands.tmp").exists()


def test_legacy_virtual_mode_and_opacity_cap():
    # осветените ръце (v0.4) са махнати: старият файл става силует; 1.0 (у потребителя) се свива до 0.7.
    # 17.12: virtual е само в стари .txt: migrate.py го прави silhouette; в .ini е грешка
    s = hands.parse_style(migrate.convert_legacy("pracing-hands 1\nmode virtual\nopacity 1.00\n"))
    assert s.mode == "silhouette" and s.opacity == hands.MAX_OPACITY
    with pytest.raises(ValueError):
        hands.parse_style("[hands]\nmode = virtual\n")


def test_finger_length_clamped_and_old_file_is_zero():
    # 16.12: файл отпреди finger_mm -> 0 (както в C++); извън -20..+10 мм се свива
    assert hands.parse_style("[hands]\nmargin_mm = 4.0\n").finger_mm == 0.0
    assert hands.parse_style("[hands]\nfinger_mm = -99\n").finger_mm == hands.MIN_FINGER_MM
    assert hands.parse_style("[hands]\nfinger_mm = 99\n").finger_mm == hands.MAX_FINGER_MM
    assert "finger_mm = 0.0\n" in hands.format_style(hands.HandStyle(finger_mm=-0.0))


def test_gloves_off_by_default_and_in_old_files():
    # 24.12: експериментално, само ако човекът го включи; файл отпреди това = изключено
    assert hands.HandStyle().gloves is False
    assert hands.parse_style("[hands]\nmargin_mm = 4.0\n").gloves is False
    assert hands.parse_style("[hands]\ngloves = 1\n").gloves is True


def test_arms_off_by_default_and_margin_clamped():
    # 30.12: експериментално; файл отпреди това = изключено, 5 мм (както в C++)
    old = hands.parse_style("[hands]\nmargin_mm = 4.0\n")
    assert (hands.HandStyle().arms, old.arms, old.arm_margin_mm) == (False, False, 5.0)
    assert hands.parse_style("[hands]\narms = 1\n").arms is True
    assert hands.parse_style("[hands]\narm_margin_mm = -99\n").arm_margin_mm == hands.MIN_ARM_MARGIN_MM
    assert hands.parse_style("[hands]\narm_margin_mm = 99\n").arm_margin_mm == hands.MAX_ARM_MARGIN_MM
    assert "arm_margin_mm = 0.0\n" in hands.format_style(hands.HandStyle(arm_margin_mm=-0.0))
