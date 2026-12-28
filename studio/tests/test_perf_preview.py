"""27.12: прегледът на панела в Studio: картината от слоя и мястото му в погледа."""
import math
import re
from pathlib import Path

import pytest

pytest.importorskip("PySide6")
from PySide6.QtWidgets import QApplication  # noqa: E402

from pracing_mr import layer_install, perf, perf_preview  # noqa: E402

DLL = layer_install.build_dir() / f"{layer_install.LAYER}.dll"
needs_layer = pytest.mark.skipif(not DLL.exists(), reason="layer not built")
ROOT = Path(__file__).resolve().parents[2]


def test_same_size_as_the_layer():
    h = (ROOT / "layer" / "src" / "perf_draw.h").read_text(encoding="utf-8")
    assert re.search(r"kPerfImageWidth = (\d+), kPerfImageMaxHeight = (\d+)", h).groups() == (
        str(perf_preview.FULL_W), str(perf_preview.MAX_H))


@needs_layer
def test_panel_follows_the_settings():
    full = perf_preview.draw_panel(perf.Perf(show=perf.FULL, opacity=0.5))
    small = perf_preview.draw_panel(perf.Perf(show=perf.SMALL, opacity=1.0))
    assert full.shape[1] == perf_preview.FULL_W and small.shape[1] < full.shape[1] / 2 > 0
    assert small.shape[0] < full.shape[0] / 3
    assert full[3, 3, 3] == 128 and small[3, 3, 3] == 255                       # фонът; буквите са плътни
    assert full[..., 3].max() == 255
    img = perf_preview.over_back(full)
    assert (img.width(), img.height()) == (full.shape[1], full.shape[0])
    DLL.rename(DLL.with_suffix(".tmp"))                                         # не е останал зареден: може да се смени
    DLL.with_suffix(".tmp").rename(DLL)


def test_corners_like_the_layer():
    # същите места като в test_layer.cpp (PerfLocalPose)
    p = perf.Perf(cockpit=perf.Place(0, 0, 1), size_m=0.4)
    assert perf_preview.corners(p, 0.5)[0] == pytest.approx((-0.2, 0.1, -1))
    for at in (perf.Place(0.4, -0.3, 0.7), perf.Place(-0.5, 0.4, 0.6), perf.Place(1.0, 0.0, 0.0)):
        p.cockpit = at
        c = perf_preview.corners(p, 0.5)
        far = [math.dist((0, 0, 0), x) for x in c]
        assert far == pytest.approx([far[0]] * 4)                               # гледа точно към окото: ъглите са наравно
    p.cockpit = perf.Place(0, 0, 1, turn=30)                                    # по часовниковата стрелка отгоре, като волана: дясната страна е по-близо
    c = perf_preview.corners(p, 0.5)
    assert c[1][2] > c[0][2]
    p.cockpit = perf.Place(0, 0, 1, tilt=30)                                    # наклонен: горният край е по-близо
    c = perf_preview.corners(p, 0.5)
    assert c[0][2] > c[3][2]


@needs_layer
def test_place_in_the_picture():
    QApplication.instance() or QApplication([])
    w = perf_preview.PerfPreview()
    w.resize(500, 700)
    p = perf.Perf(cockpit=perf.Place(0.43, -0.23, 0.75))
    w.set_perf(p)
    box, view = w.quad().boundingRect(), w.view_rect()
    assert box.center().x() > view.center().x() and box.center().y() > view.center().y()   # вдясно и долу
    p.cockpit = perf.Place(1.0, 0.0, 0.0)                                       # точно встрани: извън погледа напред
    w.set_perf(p)
    assert w.quad() is None and not w.grab().isNull()
    p.head = True                                                               # пред погледа е отделно
    w.set_perf(p)
    assert w.quad() is not None


@needs_layer
def test_views_keep_their_real_sizes():
    # 27.12 (потребителят): Medium изглеждаше по-голям от Full. Еднаква ширина в играта = еднаква и тук
    QApplication.instance() or QApplication([])
    w = perf_preview.PerfPreview()
    for size in ((380, 560), (500, 700), (900, 1200)):
        w.resize(*size)
        r, px = {}, {}
        for name, show in perf.VIEWS:
            w.set_perf(perf.Perf(show=show))
            r[name], px[name] = w.panel_rect(), w.image
        assert r["Medium"].width() == pytest.approx(r["Full"].width())
        assert r["Small"].height() < r["Medium"].height() < r["Full"].height()
        assert len({round(r[n].width() / px[n].width(), 6) for n in r}) == 1     # буквите са еднакво големи
        assert r["Full"].top() >= 0 and r["Full"].bottom() <= w.view_rect().top() - 40


def test_no_layer_is_not_an_error(monkeypatch, tmp_path):
    QApplication.instance() or QApplication([])
    monkeypatch.setattr(layer_install, "build_dir", lambda: tmp_path)
    w = perf_preview.PerfPreview()
    w.set_perf(perf.Perf())
    assert w.image is None and not w.grab().isNull()


def test_rotated_panel_turns_clockwise():
    # 29.12: въртене в равнината, + = по часовника: горният ляв ъгъл отива горе вдясно (същото като PerfLocalPose)
    from pracing_mr import perf, perf_preview
    p = perf.Perf(cockpit=perf.Place(0, 0, 1, roll=90))
    x, y, z = perf_preview.corners(p, 1.0)[0]
    assert x > 0.1 and y > 0.1 and abs(z + 1) < 1e-6
