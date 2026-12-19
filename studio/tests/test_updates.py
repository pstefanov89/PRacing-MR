"""Проверка за нова версия (10.12): само по-нов истински релийз; грешки и без интернет - тихо."""
import hashlib
import io
import os
from pathlib import Path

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


# --- 19.12: самообновяване ---

DATA = bytes(range(256)) * 4000   # ~1 MB "инсталатор"


def _release_json(version="0.15.0", data=DATA, digest=True, url=None):
    name = f"PRacingStudio-{version}-setup.exe"
    asset = {"name": name, "size": len(data),
             "browser_download_url": url or f"{updates.DOWNLOAD_PREFIX}v{version}/{name}"}
    if digest:
        asset["digest"] = "sha256:" + hashlib.sha256(data).hexdigest()
    return {"tag_name": f"v{version}", "html_url": "https://gh/r", "assets": [
        {"name": f"PRacingStudio-{version}-portable.zip", "size": 5, "browser_download_url": "x"}, asset]}


class _Resp(io.BytesIO):
    def __enter__(self):
        return self

    def __exit__(self, *a):
        self.close()


def test_release_finds_its_installer():
    rel = updates.newer(_release_json(), "0.14.1")
    assert rel.installer_url.endswith("/v0.15.0/PRacingStudio-0.15.0-setup.exe") and rel.installer_size == len(DATA)
    assert rel.installer_sha256 == hashlib.sha256(DATA).hexdigest()
    # файл от другаде (не от релийзите на репото) не се взима: само страницата
    assert updates.newer(_release_json(url="https://evil.example/setup.exe"), "0.14.1").installer_url == ""
    assert updates.newer({"tag_name": "v0.15.0"}, "0.14.1").installer_url == ""   # релийз без файлове


def test_download_checks_size_and_sha(tmp_path):
    rel = updates.newer(_release_json(), "0.14.1")
    seen = []
    path = updates.download(rel, tmp_path, on_progress=lambda d, t: seen.append((d, t)),
                            opener=lambda req, timeout: _Resp(DATA), chunk=100_000)
    assert path.read_bytes() == DATA and path.name == "PRacingStudio-0.15.0-setup.exe"
    assert seen[-1] == (len(DATA), len(DATA)) and len(seen) == 11
    for bad in (DATA[:-1], DATA + b"x", DATA[:-1] + b"\x00"):    # къс, дълъг, повреден
        with pytest.raises(updates.UpdateError):
            updates.download(rel, tmp_path / "b", opener=lambda req, timeout, bad=bad: _Resp(bad))
        assert list((tmp_path / "b").iterdir()) == []             # нищо половинчато не остава
    with pytest.raises(updates.UpdateError, match="cancelled"):
        updates.download(rel, tmp_path / "c", cancelled=lambda: True, opener=lambda req, timeout: _Resp(DATA))
    # без digest от GitHub: само размерът
    rel2 = updates.newer(_release_json(digest=False), "0.14.1")
    assert updates.download(rel2, tmp_path / "d", opener=lambda req, timeout: _Resp(DATA)).exists()


def test_run_installer_is_silent_and_restarts():
    calls = []
    assert updates.run_installer(Path("C:/t/setup.exe"), shell_execute=lambda *a: calls.append(a) or 42)
    _, verb, path, params, _, _ = calls[0]
    assert verb == "open" and path.endswith("setup.exe")
    assert "/SILENT" in params and updates.RESTART_PARAM in params
    assert not updates.run_installer(Path("x"), shell_execute=lambda *a: 5)   # отказан UAC (<= 32)


def _window(tmp_path, monkeypatch):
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
    win = MainWindow(cfg, Engine(cfg, block=shm.SharedBlock(), api=FakeApi()), settings_path=tmp_path / "s.json",
                     check_updates=False)
    return app, win


def _wait(app, win, state):
    import time
    t0 = time.time()
    while win._self_update is not None and time.time() - t0 < 10:
        app.processEvents()
        time.sleep(0.02)
    assert state["finished"]


def test_studio_updates_itself(tmp_path, monkeypatch):
    app, win = _window(tmp_path, monkeypatch)
    rel = updates.newer(_release_json(), "0.14.1")
    win._update = rel
    win._can_self_update = lambda: True
    win._download = lambda r, d, on_progress, cancelled: updates.download(
        r, tmp_path / "dl", on_progress, cancelled, opener=lambda req, timeout: _Resp(DATA), chunk=50_000)
    started = []
    win._run_installer = lambda p: started.append(p) or True
    closed = []
    win.closeEvent = lambda e: closed.append(True) or e.accept()
    win.show()
    win.on_update_clicked()
    _wait(app, win, win._self_update[1])
    assert started and started[0].read_bytes() == DATA and closed       # пуснат инсталатор, Studio се затваря
    app.processEvents()


def test_studio_self_update_failure_keeps_studio(tmp_path, monkeypatch):
    app, win = _window(tmp_path, monkeypatch)
    win._update = updates.newer(_release_json(), "0.14.1")
    win._can_self_update = lambda: True
    win._download = lambda r, d, on_progress, cancelled: updates.download(
        r, tmp_path / "dl", on_progress, cancelled, opener=lambda req, timeout: _Resp(DATA[:-5]))
    win._run_installer = lambda p: pytest.fail("must not run")
    win.on_update_clicked()
    _wait(app, win, win._self_update[1])
    assert "could not be downloaded" in win.update_result.text()
    assert "incomplete" in win.update_result.text()
    # отказан UAC: Studio остава, казва защо
    win._download = lambda r, d, on_progress, cancelled: updates.download(
        r, tmp_path / "dl2", on_progress, cancelled, opener=lambda req, timeout: _Resp(DATA))
    win._run_installer = lambda p: False
    win.on_update_clicked()
    _wait(app, win, win._self_update[1])
    assert "did not start" in win.update_result.text()
    win.close()
    app.processEvents()


def test_portable_opens_the_page(tmp_path, monkeypatch):
    app, win = _window(tmp_path, monkeypatch)
    from pracing_mr import gui
    opened = []
    monkeypatch.setattr(gui.QDesktopServices, "openUrl", lambda u: opened.append(u.toString()))
    win._update = updates.newer(_release_json(), "0.14.1")
    win._can_self_update = lambda: False                                   # портабъл / от кода
    win.on_update_clicked()
    assert opened == [updates.SITE] and win._self_update is None
    win.close()
    app.processEvents()


def test_cancel_mid_download_says_nothing(tmp_path, monkeypatch):
    app, win = _window(tmp_path, monkeypatch)
    win._update = updates.newer(_release_json(), "0.14.1")
    win._can_self_update = lambda: True

    def slow(r, d, on_progress, cancelled):
        import time
        while not cancelled():
            time.sleep(0.01)
        raise updates.UpdateError("cancelled")
    win._download = slow
    win._run_installer = lambda p: pytest.fail("must not run")
    state = win.start_self_update(win._update)
    win._self_update[0].canceled.emit()                            # каквото прави бутонът Cancel
    _wait(app, win, state)
    assert win.update_result.text() == "" and win._self_update is None
    win.close()
    app.processEvents()
