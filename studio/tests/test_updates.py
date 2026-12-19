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


def test_beta_versions_compare():
    # 19.12: бетата е преди стабилната със същия номер, след предишната стабилна
    k = updates.version_key
    assert k("0.14.1") < k("0.15.0-beta.1") < k("0.15.0-beta.2") < k("0.15.0") < k("0.15.1-beta.1")
    assert k("v0.15.0-beta.10") > k("0.15.0-beta.9")             # по число, не по текст
    assert k("0.15") == k("0.15.0")
    assert k("0.15.0-rc.1") is None and k("0.15.0-beta.x") is None


def test_beta_program_sees_prereleases():
    stable = {"tag_name": "v0.14.1", "html_url": "https://site/r/0.14.1"}
    beta = {"tag_name": "v0.15.0-beta.1", "html_url": "https://gh/r/b1", "prerelease": True}
    draft = {"tag_name": "v0.16.0", "draft": True}
    rels = [beta, stable, draft]                                  # както ги дава /releases: най-новите първи
    assert updates.newest(rels, "0.14.0") == updates.Release("0.14.1", "https://site/r/0.14.1")
    assert updates.newest(rels, "0.14.0", beta=True) == updates.Release("0.15.0-beta.1", "https://gh/r/b1", True)
    # стабилната 0.15.0 идва и за бетата: тя е по-нова от 0.15.0-beta.1
    final = {"tag_name": "v0.15.0", "html_url": "u"}
    assert updates.newest([final, beta], "0.15.0-beta.1", beta=True) == updates.Release("0.15.0", "u")
    # излязъл от програмата на бета версия: чака следващата стабилна, не се връща назад
    assert updates.newest(rels, "0.15.0-beta.1") is None
    assert updates.newest(stable, "0.14.0") is not None           # /releases/latest дава един релийз, не списък
    assert updates.check_now("0.14.0", fetch=lambda: rels, beta=True)[1].beta


def test_studio_beta_toggle(tmp_path, monkeypatch):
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
    path = tmp_path / "s.json"
    win = MainWindow(cfg, Engine(cfg, block=shm.SharedBlock(), api=FakeApi()), settings_path=path,
                     check_updates=False)
    rels = [{"tag_name": "v99.0.0-beta.1", "html_url": "https://gh/b", "prerelease": True}]
    assert not win.beta_check.isChecked()
    assert win.on_check_updates(fetch=lambda: rels) == "latest"   # без програмата бетата не се вижда
    win.beta_check.blockSignals(True)                             # иначе toggled проверява по интернет
    win.beta_check.setChecked(True)
    win.beta_check.blockSignals(False)
    win.on_beta_toggled(True, fetch=lambda: rels)
    assert StudioSettings.load(path).beta                         # записано веднага
    assert not win.update_button.isHidden() and "99.0.0-beta.1" in win.update_button.text()
    assert win.update_url(win._update) == "https://gh/b"          # бетата - от GitHub, не от сайта
    win.on_beta_toggled(False, fetch=lambda: rels)
    assert not StudioSettings.load(path).beta and win.update_button.isHidden()
    win.close()
    app.processEvents()
