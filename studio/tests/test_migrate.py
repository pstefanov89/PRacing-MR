"""17.12: старите .txt с настройки -> .ini (migrate.py) и самият формат (ini.py, огледало на ini.h)."""
import os

import pytest

from pracing_mr import bindings, fov, hands, layer_quality, migrate, placement
from pracing_mr.ini import ini_lines, ini_text

# файловете, както бяха у потребителя на 17.12 (съкратено): махнати ключове soft, recenter_auto, стари клавиши
OLD = {
    "layer": "pracing-layer 1\nmsaa 1\nedge 1\nkey 0 0 180\nrecenter_auto 1\nhide_hands 1\nsoft 5\n",
    "bindings": "pracing-bindings 1\nwheel_toggle ctrl+alt+M\noverlay ctrl+F8\nreload ctrl+alt+R\n"
                "hands_margin_less ctrl+alt+[\nhands_mode ctrl+alt+V\nborder ctrl+alt+B\nrecenter ctrl+N\n",
    "wheel_pose": "pracing-wheel-pose 1\n0.05836 1.39159 -0.46987 4.917 -6.179 0.9700\n",
    "wheel_pose_saved": "pracing-wheel-pose 1\n0.05422 1.17387 -0.50107 4.918 -6.179\n",
    "seat": "pracing-seat 1\n0.07760 1.31953 -0.03228 4.050\n",
    "overlay": "pracing-overlay 1\nx 0.000\ny 0.000\ndistance 3.00\nsize 0.230\nopacity 0.85\n",
    "fov": "pracing-fov 1\nhorizontal 0.740\nup 0.760\ndown 0.640\nborder 0 0 0\n",
    "hands": "pracing-hands 1\nmargin_mm -0.0\nmode virtual\nfinger_mm -8.0\n",
    "fov_state": "pracing-fovstate 1\nruntime -0.9 0.7 0.7 -0.9\ngiven -0.8 0.6 0.6 -0.7\ngame -0.8 0.6 0.6 -0.7\n",
    "display_fov": "pracing-display 1\nleft -0.94 0.69 0.76 -0.95\nright -0.69 0.94 0.76 -0.95\nsize 3072 3264\n",
}


def test_ini_text_and_lines_roundtrip():
    text = ini_text("layer", "msaa 1\nkey 0 0 180\n")
    assert text == "[layer]\nmsaa = 1\nkey = 0 0 180\n"
    assert ini_lines(text, "layer") == "msaa 1\nkey 0 0 180\n"
    # коментари, празни редове, интервали, чужда секция, ключ без стойност (както в C++ теста)
    assert ini_lines("; c\n\n[x]\nmsaa = 4\n[layer]\n  msaa=2 \n# y\nedge =\n", "layer") == "msaa 2\n"


@pytest.mark.parametrize("bad", ["", "msaa = 1\n", "[layer]\nmsaa 1\n", "[layer\nmsaa = 1\n", "[layer]\n= 1\n"])
def test_ini_lines_rejects(bad):
    with pytest.raises(ValueError):
        ini_lines(bad, "layer")


def test_migrate_user_files(tmp_path):
    for name, text in OLD.items():
        (tmp_path / f"{name}.txt").write_text(text, encoding="ascii")
    (tmp_path / "license.txt").write_text("x", encoding="ascii")  # не е файл с настройки: не се пипа
    done = migrate.migrate(tmp_path)
    assert sorted(done) == sorted(OLD)
    assert not any((tmp_path / f"{n}.txt").exists() for n in OLD) and (tmp_path / "license.txt").exists()
    layer = (tmp_path / "layer.ini").read_text(encoding="utf-8")
    assert layer == "[layer]\nmsaa = 1\nedge = 1\nkey = 0 0 180\nhide_hands = 1\nrecenter_headset = 0\n"  # без soft и recenter_auto
    keys = (tmp_path / "bindings.ini").read_text(encoding="utf-8")
    assert "reload" not in keys and "border" not in keys and "hands_mode" not in keys and "margin" not in keys
    b = bindings.load(tmp_path / "bindings.ini")
    assert b["overlay"] == "ctrl+F8" and b["recenter"] == "ctrl+N" and b["pause"] == bindings.DEFAULTS["pause"]
    p = placement.load(tmp_path / "wheel_pose.ini")
    assert (p.x, p.y, p.yaw_deg, p.pitch_deg, p.scale) == (0.05836, 1.39159, 4.917, -6.179, 0.97)
    assert placement.load(tmp_path / "wheel_pose_saved.ini").scale == 1.0
    assert (tmp_path / "seat.ini").read_text(encoding="utf-8") == "[seat]\nposition = 0.07760 1.31953 -0.03228\nyaw = 4.050\n"
    c = fov.load(tmp_path / "fov.ini")
    assert (c.outer, c.inner, c.up, c.down) == (0.74, 0.74, 0.76, 0.64)  # horizontal = навън и навътре
    h = hands.load(tmp_path / "hands.ini")
    assert h.mode == "silhouette" and h.finger_mm == -8.0
    assert "distance = 3.00" in (tmp_path / "overlay.ini").read_text(encoding="utf-8")
    assert fov.load_display(tmp_path / "display_fov.ini").width == 3072
    assert migrate.migrate(tmp_path) == []  # втори път: нищо


def test_newer_ini_wins_and_broken_txt_stays(tmp_path):
    ini, txt = tmp_path / "layer.ini", tmp_path / "layer.txt"
    layer_quality.save(layer_quality.LayerQuality(msaa=2), ini)
    txt.write_text(OLD["layer"], encoding="ascii")
    os.utime(txt, (1, 1))  # .txt е по-стар: .ini остава, .txt се трие
    assert migrate.migrate(tmp_path) == [] and not txt.exists()
    assert layer_quality.load(ini).msaa == 2
    txt.write_text(OLD["layer"], encoding="ascii")  # по-нов .txt (стар слой е писал след нас): пренася се
    os.utime(ini, (1, 1))
    assert migrate.migrate(tmp_path) == ["layer"] and layer_quality.load(ini).msaa == 1
    (tmp_path / "gaze.txt").write_text("garbage\n", encoding="ascii")
    assert migrate.migrate(tmp_path) == [] and (tmp_path / "gaze.txt").exists()
