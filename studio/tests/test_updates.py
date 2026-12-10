"""Проверка за нова версия (10.12): само по-нов истински релийз; грешки и без интернет - тихо."""
import os

import pytest

from pracing_mr import updates


def test_parse_and_compare():
    assert updates.parse_version("v0.12.1") == (0, 12, 1) and updates.parse_version("1.2") == (1, 2)
    assert updates.parse_version("beta") is None
    rel = {"tag_name": "v0.13.0", "html_url": "https://example/r"}
    assert updates.newer(rel, "0.12.0") == updates.Release("0.13.0", "https://example/r")
    assert updates.newer(rel, "0.13.0") is None                     # същата
    assert updates.newer({"tag_name": "v0.9.9"}, "0.12.0") is None  # по-стара (0.9.9 < 0.12.0, не по текст)
    assert updates.newer({**rel, "prerelease": True}, "0.12.0") is None
    assert updates.newer({**rel, "draft": True}, "0.12.0") is None
    assert updates.newer({"tag_name": "nightly"}, "0.12.0") is None


def test_check_async_never_raises():
    got = []

    def boom():
        raise OSError("no internet")
    updates.check_async("0.12.0", got.append, fetch=boom).join(5)
    assert got == [None]
    updates.check_async("0.12.0", got.append, fetch=lambda: {"tag_name": "v1.0.0", "html_url": "u"}).join(5)
    assert got[-1] == updates.Release("1.0.0", "u")


def test_studio_shows_button_only_for_newer(tmp_path, monkeypatch):
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    pytest.importorskip("PySide6")
    from PySide6.QtWidgets import QApplication
    from pracing_mr import shm
    from pracing_mr.engine import Engine
    from pracing_mr.gui import MainWindow
    from pracing_mr.settings import StudioSettings
    from test_joystick import FakeApi
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path))
    app = QApplication.instance() or QApplication([])
    cfg = StudioSettings()
    for tag, shown in (("v0.0.1", False), ("v99.0.0", True)):
        win = MainWindow(cfg, Engine(cfg, block=shm.SharedBlock(), api=FakeApi()), settings_path=tmp_path / "s.json",
                         check_updates=True, update_fetch=lambda tag=tag: {"tag_name": tag, "html_url": "u"})
        win.update_thread.join(5)
        win.slow_tick()
        assert (not win.update_button.isHidden()) == shown
        if shown:
            assert "99.0.0" in win.update_button.text()
        win.close()
        app.processEvents()
