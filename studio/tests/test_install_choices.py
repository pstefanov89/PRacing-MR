"""20.12: страницата Privacy на инсталатора -> Studio (install_choices.py) и проверката за обновления при старт.

Файловете по-долу са байт по байт това, което написа инсталаторът (packaging/studio.iss, WriteInstallChoices) при
пробата на 20.12 с тестово копие (без админ, в отделна папка): нова инсталация с отметка; имало съгласие и махната
отметка; нова без пипане (празно = не е решавано).
"""
import os

import pytest

from pracing_mr import install_choices
from pracing_mr.settings import StudioSettings

TICKED = "[privacy]\r\nid = 20261220004123\r\ntelemetry = 1\r\nupdate_check = 1\r\n"
UNTICKED = "[privacy]\r\nid = 20261220004550\r\ntelemetry = 0\r\nupdate_check = 0\r\n"
UNTOUCHED = "[privacy]\r\nid = 20261220004605\r\ntelemetry = \r\nupdate_check = 1\r\n"


def _file(tmp_path, text):
    p = tmp_path / install_choices.FILE
    p.write_bytes(text.encode("ascii"))
    return p


def test_ticked_gives_consent_and_an_install_id(tmp_path):
    cfg = StudioSettings()
    assert install_choices.apply(cfg, _file(tmp_path, TICKED))
    assert cfg.telemetry is True and len(cfg.install_id) == 36 and cfg.update_check is True
    assert cfg.install_choices == "20261220004123"
    # същият файл пак (Studio е пуснат втори път): нищо не се пипа, смените в About остават
    cfg.telemetry = False
    assert not install_choices.apply(cfg, _file(tmp_path, TICKED))
    assert cfg.telemetry is False


def test_unticked_takes_consent_back_and_turns_the_check_off(tmp_path):
    cfg = StudioSettings(telemetry=True, install_id="x" * 36)
    assert install_choices.apply(cfg, _file(tmp_path, UNTICKED))
    assert cfg.telemetry is False and cfg.update_check is False and cfg.install_id == "x" * 36


def test_untouched_leaves_the_question_to_studio(tmp_path):
    cfg = StudioSettings()
    assert install_choices.apply(cfg, _file(tmp_path, UNTOUCHED))
    assert cfg.telemetry is None and cfg.install_id == "" and cfg.update_check is True


@pytest.mark.parametrize("text", ["", "[other]\nid = 1\n", "[privacy]\ntelemetry = 1\n", "garbage without equals"])
def test_missing_or_broken_file_changes_nothing(tmp_path, text):
    cfg = StudioSettings()
    assert not install_choices.apply(cfg, _file(tmp_path, text))
    assert not install_choices.apply(cfg, tmp_path / "missing.ini")
    assert cfg == StudioSettings()


def test_settings_keep_the_new_fields(tmp_path):
    StudioSettings(update_check=False, install_choices="20261220004123").save(tmp_path / "s.json")
    back = StudioSettings.load(tmp_path / "s.json")
    assert back.update_check is False and back.install_choices == "20261220004123"
    assert StudioSettings.from_dict({}).update_check is True           # стари настройки: проверката си е включена
    assert StudioSettings.from_dict({"update_check": "no"}).update_check is True


def _window(tmp_path, monkeypatch, cfg, **kw):
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    pytest.importorskip("PySide6")
    from PySide6.QtWidgets import QApplication
    from pracing_mr import shm
    from pracing_mr.engine import Engine
    from pracing_mr.gui import MainWindow
    from test_joystick import FakeApi
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path))
    app = QApplication.instance() or QApplication([])
    win = MainWindow(cfg, Engine(cfg, block=shm.SharedBlock(), api=FakeApi()), settings_path=tmp_path / "s.json", **kw)
    return app, win


def test_studio_applies_the_installer_choice_once_and_saves_it(tmp_path, monkeypatch):
    app, win = _window(tmp_path, monkeypatch, StudioSettings(), check_updates=False,
                       install_choices_path=_file(tmp_path, TICKED))
    assert win.ask_consent() is None and win.telemetry_check.isChecked()    # каза „да“ в инсталатора: не пита
    saved = StudioSettings.load(tmp_path / "s.json")
    assert saved.telemetry is True and saved.install_choices == "20261220004123"
    win.close()
    app.processEvents()


def test_update_check_at_start_follows_the_setting(tmp_path, monkeypatch):
    asked = []

    def fetch(*a, **k):
        asked.append(1)
        return []
    app, win = _window(tmp_path, monkeypatch, StudioSettings(update_check=False, telemetry=False),
                       check_updates=True, update_fetch=fetch)
    assert not hasattr(win, "update_thread") and not win.update_check_box.isChecked()
    win.update_check_box.setChecked(True)                                   # About
    assert StudioSettings.load(tmp_path / "s.json").update_check is True
    win.close()
    app2, win2 = _window(tmp_path, monkeypatch, StudioSettings.load(tmp_path / "s.json"),
                         check_updates=True, update_fetch=fetch)
    win2.update_thread.join(10)
    assert asked == [1]
    win2.close()
    app.processEvents()


def test_new_data_needs_a_fresh_tick(tmp_path):
    """24.12: отметнатото отпреди не е съгласие за новите данни (базата, видео паметта): Studio пита."""
    from pracing_mr import telemetry
    fresh = StudioSettings()
    install_choices.apply(fresh, _file(tmp_path, TICKED))
    assert fresh.telemetry_level == telemetry.CONSENT and not telemetry.ask_again(fresh)
    before = StudioSettings(telemetry=True, install_id="x" * 36)
    install_choices.apply(before, _file(tmp_path, TICKED))
    assert before.telemetry is True and telemetry.ask_again(before)
