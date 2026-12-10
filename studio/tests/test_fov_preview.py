"""Картинката на очилата: оставеното е кокпитът, отрязаното е в цвета на рамката, извън лещата е тъмно."""
import numpy as np

from pracing_mr import fov, fov_preview as fp


def test_cut_is_border_color_kept_is_scene():
    full = fp.render(None, fov.FovCrop(), (255, 0, 0), height=300)
    cut = fp.render(None, fov.FovCrop(outer=0.5, inner=1.0, up=0.6, down=1.0), (255, 0, 0), height=300)
    assert full.shape == cut.shape and full.shape[0] == 300
    h, w = full.shape[:2]
    # лявото око, малко вляво от центъра на лещата (навън): при 50 % навън е червено
    lx, ly = w // 4 - w // 9, h // 2
    assert cut[ly, lx][0] > 200 and cut[ly, lx][1] < 40 and cut[ly, lx][2] < 40
    # центърът на окото остава кокпитът (не червено)
    assert tuple(cut[h // 2 + 30, w // 4]) == tuple(full[h // 2 + 30, w // 4])
    # дясното око: навън е вдясно -> огледално червено
    rx = w - (w // 4 - w // 9)
    assert cut[ly, rx][0] > 200 and cut[ly, rx][1] < 40
    # горе е рязано (60 %), долу не
    # горе при 60 %: границата е на ~48 px (тангент 0.966 -> 0.58 при 125 px/тангент), 30 px е отрязано
    assert cut[h // 10, w // 4][0] > 200 and tuple(cut[h - h // 5, w // 4]) == tuple(full[h - h // 5, w // 4])


def test_outside_lens_is_dark_and_screenshot_used():
    img = fp.render(None, fov.FovCrop(), (0, 0, 0), height=300)
    assert img[2, 2].max() < 60                                  # ъгълът е извън лещата
    shot = np.full((100, 200, 3), (0, 200, 0), np.uint8)       # „скрийншот“: зелено (BGR)
    g = fp.render(None, fov.FovCrop(), (0, 0, 0), background=shot, height=300)
    c = g[150, g.shape[1] // 4]
    assert c[1] > 150 and c[0] < 40 and c[2] < 40
