"""19.12: доклад за бъг и анонимни данни (report.py, telemetry.py, sysinfo.py, report_dialog.py)."""
import datetime as dt
import hashlib
import hmac
import json
import os
import sys
import threading
import time
from http.server import BaseHTTPRequestHandler, HTTPServer

import pytest

from pracing_mr import report, settings, sysinfo, telemetry
from pracing_mr.settings import StudioSettings

LOG = """01:06:23.348 [pracing] instance for 'AcEvo' (engine ''), graphics: D3D12, hand tracking: enabled by layer
01:06:25.540 [pracing] system 'Meta Quest 3', max layers 16
01:06:25.725 [pracing] wheel mesh: C:\\Users\\Ivan Petrov\\AppData\\Local\\PRacing-MR\\wheel.obj, 62866 triangles
01:06:25.864 [pracing] ready: DXGI format 29, 3072x3264 per eye, antialiasing 1x
01:06:51.368 [pracing] our layer cost (last 900 frames): GPU 0.13 ms avg / 1.58 max (888 frames), CPU 0.78 ms avg
01:07:16.498 [pracing] our layer cost (last 900 frames): GPU 0.67 ms avg / 3.91 max (900 frames), CPU 0.85 ms avg
"""
PREV = "00:01:00.000 [pracing] instance for 'iRacingSim64DX11' (engine ''), graphics: D3D11, hand tracking: x\n"


@pytest.fixture
def user(monkeypatch):
    monkeypatch.setenv("USERPROFILE", r"C:\Users\Ivan Petrov")
    monkeypatch.setenv("USERNAME", "Ivan Petrov")


@pytest.fixture
def data(tmp_path, user):
    d = tmp_path / "PRacing-MR"
    d.mkdir()
    (d / "layer.log").write_text(LOG, encoding="utf-8")
    (d / "layer.prev.log").write_text(PREV, encoding="utf-8")
    (d / "layer.ini").write_text("[layer]\nmsaa = 2\nedge = 1\nkey = 0 0 180\nhide_hands = 1\n", encoding="utf-8")
    (d / "fov.ini").write_text("[fov]\nouter = 0.74\ninner = 0.76\nup = 0.76\ndown = 0.64\n", encoding="utf-8")
    (d / "hands.ini").write_text("[hands]\nmode = passthrough\n", encoding="utf-8")
    return d


def test_scrub_removes_the_user_name(user):
    t = sysinfo.scrub(r"C:\Users\Ivan Petrov\AppData x c:/users/ivan petrov/a.ini; user Ivan Petrov here; IvanPetrovX")
    assert "Ivan" not in t.replace("IvanPetrovX", "") and t.count("%USERPROFILE%") == 2
    assert "<user> here" in t and "IvanPetrovX" in t          # част от друга дума не се пипа


def test_layer_logs_give_games_headset_cost(data):
    info = sysinfo.from_layer_logs([data / "layer.log", data / "layer.prev.log", data / "missing.log"])
    assert info["games"] == {"AcEvo": "D3D12", "iRacingSim64DX11": "D3D11"}
    assert info["headset"] == "Meta Quest 3" and info["eye_resolution"] == "3072x3264"
    assert info["layer_gpu_ms"] == pytest.approx(0.4)


def test_vram_from_layer_logs_goes_to_the_summary(tmp_path):
    # 21.12: редът „vram:“ на слоя (vram.h FormatVram); от няколко сесии -> тази с най-много за играта
    a, b = tmp_path / "a.log", tmp_path / "b.log"
    a.write_text("x\nvram: gpu 12084 MB; peak in the car: all programs 11000 MB, game 9500 MB, PRacing 245 MB"
                 " (12 samples)\n", encoding="utf-8")
    b.write_text("vram: gpu 12084 MB; peak in the car: game 7000 MB, PRacing 60 MB (3 samples)\n", encoding="utf-8")
    info = sysinfo.from_layer_logs([a, b])
    assert (info["vram_gpu_mb"], info["vram_all_mb"], info["vram_game_mb"], info["vram_pracing_mb"]) == \
        (12084, 11000, 9500, 245)
    # без броячите на Windows: няма „всички програми“, нищо не се измисля
    assert sysinfo.parse_vram(b.read_text(encoding="utf-8")) == \
        {"vram_gpu_mb": 12084, "vram_game_mb": 7000, "vram_pracing_mb": 60}
    assert sysinfo.parse_vram("vram: the graphics card gives no memory data") == {}
    s = sysinfo.summary("0.21.0", [a])
    assert s["vram_all_mb"] == 11000 and s["vram_pracing_mb"] == 245


@pytest.mark.skipif(sys.platform != "win32", reason="Windows registry")
def test_this_pc_is_described():
    # този компютър: истински регистър (не се знае какво има, само че е попълнено разумно)
    s = sysinfo.summary("0.16.0")
    assert s["studio"] == "0.16.0" and "build" in s["windows"] and s["ram_gb"] >= 2
    assert s.get("cpu") and s.get("gpu")
    assert os.environ.get("USERNAME", "zzz") not in json.dumps(s)


def test_report_payload_is_scrubbed_and_follows_the_boxes(data):
    r = report.Report("Wheel jumped\nin C:\\Users\\Ivan Petrov\\x", game="AC EVO", contact="me@x")
    body = report.payload(r, "0.16.0", data)
    assert set(body["files"]) == {"layer.log", "layer.prev.log", "layer.ini", "fov.ini", "hands.ini"}
    assert "Ivan" not in json.dumps(body["files"]) + body["description"]
    assert body["system"]["headset"] == "Meta Quest 3" and body["contact"] == "me@x"
    body = report.payload(report.Report("x", logs=False, settings=False, system=False), "0.16.0", data)
    assert body["files"] == {} and "system" not in body


def test_long_log_keeps_the_end(data, monkeypatch):
    monkeypatch.setattr(report, "MAX_FILE_CHARS", 100)
    (data / "layer.log").write_text("A" * 500 + "THE END", encoding="utf-8")
    text = report.payload(report.Report("x"), "0.16.0", data)["files"]["layer.log"]
    assert text.endswith("THE END") and text.startswith("[... beginning cut ...]") and len(text) < 140


KEY = "test-key-0123456789abcdef"


class _Handler(BaseHTTPRequestHandler):
    answers = {}
    got = []
    signed = []

    def do_POST(self):
        raw = self.rfile.read(int(self.headers["content-length"]))
        body = json.loads(raw)
        _Handler.got.append((self.path, body, self.headers.get("content-type")))
        # проверка на подписа по другия начин (не с report.sign): както сайтът го смята
        t = self.headers.get("x-pracing-time", "")
        want = hmac.new(KEY.encode(), t.encode() + b"." + raw, hashlib.sha256).hexdigest()
        _Handler.signed.append(self.headers.get("x-pracing-signature") == want and abs(time.time() - int(t)) < 5)
        status, answer = _Handler.answers.get(self.path, (404, {"ok": False, "error": "not found"}))
        raw = json.dumps(answer).encode()
        self.send_response(status)
        self.send_header("content-type", "application/json")
        self.send_header("content-length", str(len(raw)))
        self.end_headers()
        self.wfile.write(raw)

    def log_message(self, *a):
        pass


@pytest.fixture
def server(monkeypatch):
    srv = HTTPServer(("127.0.0.1", 0), _Handler)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    monkeypatch.setattr(report, "API", f"http://127.0.0.1:{srv.server_port}/api")
    monkeypatch.setenv(report.KEY_ENV, KEY)
    _Handler.got.clear()
    _Handler.signed.clear()
    yield _Handler
    srv.shutdown()


def test_send_over_http(server, data):
    server.answers["/api/report"] = (200, {"ok": True, "id": "2026-12-19-abc123", "issue": 7})
    res = report.send(report.payload(report.Report("It broke"), "0.16.0", data))
    assert res["id"] == "2026-12-19-abc123"
    path, body, ctype = server.got[0]
    assert path == "/api/report" and body["description"] == "It broke" and ctype == "application/json"
    assert server.signed == [True]
    # отказ от сайта: текстът му стига до човека
    server.answers["/api/report"] = (429, {"ok": False, "error": "too many requests, try again in a minute"})
    with pytest.raises(report.ReportError, match="too many requests"):
        report.send({"description": "x"})
    with pytest.raises(report.ReportError, match="describe"):
        report.send({"description": ""})


def test_signature_is_hmac_of_time_and_body():
    # известна стойност, сметната отделно (python -c "import hmac,hashlib; ...") - същата като в теста на сайта
    h = report.sign(b'{"a":1}', b"k", now=1766160000.7)
    assert h == {"x-pracing-time": "1766160000",
                 "x-pracing-signature": hmac.new(b"k", b'1766160000.{"a":1}', hashlib.sha256).hexdigest()}
    assert h["x-pracing-signature"] == "1e3074a606743e799a84acfc3e2bb96983a655ac7d4d98e89b5081042dd04eba"


def test_without_the_key_nothing_is_sent(server, data, monkeypatch):
    monkeypatch.delenv(report.KEY_ENV)
    monkeypatch.setattr(report, "signing_key", lambda: b"")   # и без _build_key.py
    with pytest.raises(report.ReportError, match="built without the key"):
        report.send({"description": "x"})
    cfg = StudioSettings(telemetry=True, install_id=telemetry.new_install_id())
    assert telemetry.send_if_due(cfg, "0.16.0", save=lambda: None, today=dt.date(2026, 12, 19), data_dir=data) is None
    assert server.got == []


def test_no_connection(monkeypatch):
    monkeypatch.setenv(report.KEY_ENV, KEY)
    monkeypatch.setattr(report, "API", "http://127.0.0.1:9/api")   # затворен порт
    with pytest.raises(report.ReportError, match="no connection"):
        report.post_json(f"{report.API}/report", {"description": "x"}, timeout=2)


def test_telemetry_only_with_consent_once_a_day(server, data):
    server.answers["/api/telemetry"] = (200, {"ok": True})
    cfg = StudioSettings()
    day = dt.date(2026, 12, 19)
    assert telemetry.send_if_due(cfg, "0.16.0", save=lambda: None, today=day, data_dir=data) is None  # не е питан
    cfg.telemetry, cfg.install_id = False, telemetry.new_install_id()
    assert telemetry.send_if_due(cfg, "0.16.0", save=lambda: None, today=day, data_dir=data) is None  # каза „не“
    cfg.telemetry = True
    saved = []
    telemetry.send_if_due(cfg, "0.16.0", save=lambda: saved.append(1), today=day, data_dir=data).join(10)
    assert cfg.telemetry_sent == "2026-12-19" and saved == [1]
    assert telemetry.send_if_due(cfg, "0.16.0", save=lambda: None, today=day, data_dir=data) is None  # днес вече
    _, body, _ = server.got[-1]
    assert body["install_id"] == cfg.install_id and body["games"] == ["AcEvo", "iRacingSim64DX11"]
    assert body["settings"]["msaa"] == 2 and body["settings"]["fov_crop"] is True
    assert body["settings"]["hands_mode"] == "passthrough"
    assert "Ivan" not in json.dumps(body) and "contact" not in body and "files" not in body


def test_consent_is_saved(tmp_path):
    cfg = StudioSettings(telemetry=True, install_id="abc", telemetry_sent="2026-12-19")
    cfg.save(tmp_path / "s.json")
    back = StudioSettings.load(tmp_path / "s.json")
    assert (back.telemetry, back.install_id, back.telemetry_sent) == (True, "abc", "2026-12-19")
    assert StudioSettings.from_dict({"telemetry": "yes"}).telemetry is None    # само истинско да/не


# --- 24.12: базата и новото питане ---

def _with_vram(data):
    log = data / "layer.log"
    log.write_text(log.read_text(encoding="utf-8")
                   + "vram: gpu 12288 MB; peak in the car: all programs 9000 MB, game 6000 MB, PRacing 90 MB\n",
                   encoding="utf-8")


def test_new_data_only_after_yes_for_it(data):
    from pracing_mr import joystick
    from test_joystick import FakeApi
    _with_vram(data)
    devices = joystick.list_devices(FakeApi())
    cfg = StudioSettings.from_dict({"telemetry": True, "install_id": "a" * 36,        # съгласен със стария списък
                                    "steering": {"device_name": devices[0].name, "device_id": 0}})
    old = telemetry.payload(cfg, "0.21.0", data, devices)["system"]
    assert not [k for k in old if k.startswith(("vram_", "wheel_"))] and "headset" in old
    cfg.telemetry_level = telemetry.CONSENT
    new = telemetry.payload(cfg, "0.21.0", data, devices)
    assert new["system"]["wheel_base"] == devices[0].name and new["system"]["wheel_base_id"] == "3670:0905"
    assert new["system"]["vram_game_mb"] == 6000
    assert "lock" not in json.dumps(new)                      # потребителят: само базата, без lock-to-lock
    # изключена база: името от настройките, без номер на друго устройство; без избрана база - нищо
    cfg.steering.device_name = "Moza R9"
    assert telemetry.wheel_base(cfg.steering, devices) == {"wheel_base": "Moza R9"}
    cfg.steering.device_name = ""
    assert telemetry.wheel_base(cfg.steering, devices) == {}


@pytest.mark.parametrize("answer", ["yes", "no", "close"])
def test_who_already_shares_is_asked_for_the_new_data(tmp_path, monkeypatch, answer):
    cfg = StudioSettings.from_dict({"telemetry": True, "install_id": "a" * 36})
    app, win = _window(tmp_path, monkeypatch, cfg)
    dlg = win.ask_consent()
    assert dlg is not None and "wheel base" in dlg.findChildren(type(dlg.title))[1].text()
    assert "wheel_base" in win.telemetry_preview_body()["system"]           # прегледът показва и новото
    {"yes": dlg.yes_button.click, "no": dlg.no_button.click, "close": dlg.reject}[answer]()
    assert win.cfg.telemetry is True                                        # „не“ е само за новото
    assert ("wheel_base" in telemetry.payload(win.cfg, "1", tmp_path, win.devices)["system"]) == (answer == "yes")
    assert (win.ask_consent() is not None) == (answer == "close")           # без отговор: пита пак
    if answer != "close":
        back = StudioSettings.load(tmp_path / "s.json")
        assert back.telemetry_asked == telemetry.CONSENT and not telemetry.ask_again(back)
    win.close()
    app.processEvents()


# --- Studio ---

def _window(tmp_path, monkeypatch, cfg=None):
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    pytest.importorskip("PySide6")
    from PySide6.QtWidgets import QApplication
    from pracing_mr import shm
    from pracing_mr.engine import Engine
    from pracing_mr.gui import MainWindow
    from test_joystick import FakeApi
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path))
    app = QApplication.instance() or QApplication([])
    cfg = cfg or StudioSettings()
    win = MainWindow(cfg, Engine(cfg, block=shm.SharedBlock(), api=FakeApi()), settings_path=tmp_path / "s.json",
                     check_updates=False)
    return app, win


def test_consent_window_asks_until_answered(tmp_path, monkeypatch):
    from PySide6.QtWidgets import QDialog
    # 20.12: прозорец вместо лентата горе (не се забелязваше); затворен без отговор - пита пак
    app, win = _window(tmp_path, monkeypatch)
    assert not win.telemetry_check.isChecked()
    dlg = win.ask_consent()
    assert dlg is not None and dlg.isVisible() and dlg.isModal()
    assert [b.text() for b in (dlg.no_button, dlg.yes_button)] == ["No", "Yes"]
    assert not dlg.no_button.isDefault() and not dlg.yes_button.isDefault()      # без избран отговор (GDPR)
    assert not dlg.no_button.autoDefault() and not dlg.yes_button.autoDefault()
    dlg.what.linkActivated.emit("#what")                                   # „какво се праща“: над въпроса
    preview = next(w for w in dlg.findChildren(QDialog) if w is not dlg)
    assert "a random number" in preview.text.toPlainText()
    preview.close()
    dlg.reject()                                                           # X / Esc: без отговор
    assert StudioSettings.load(tmp_path / "s.json").telemetry is None
    assert win.ask_consent() is not None                                   # пита пак
    win.consent_dialog.yes_button.click()
    back = StudioSettings.load(tmp_path / "s.json")
    assert back.telemetry is True and len(back.install_id) == 36 and win.telemetry_check.isChecked()
    assert not win.consent_dialog.isVisible()
    win.telemetry_check.setChecked(False)                                  # About: изключено по всяко време
    assert StudioSettings.load(tmp_path / "s.json").telemetry is False
    win.close()
    app2, win2 = _window(tmp_path, monkeypatch, StudioSettings.load(tmp_path / "s.json"))
    assert win2.ask_consent() is None                                      # отговорено („не“): не пита пак
    win2.close()
    app.processEvents()


def test_consent_window_no_is_an_answer(tmp_path, monkeypatch):
    app, win = _window(tmp_path, monkeypatch)
    win.ask_consent().no_button.click()
    back = StudioSettings.load(tmp_path / "s.json")
    assert back.telemetry is False and back.install_id == ""               # „не“: и номер не се прави
    assert win.ask_consent() is None
    win.close()
    app.processEvents()


def _wait_report(app, dlg):
    t0 = time.time()
    while dlg._job is not None and time.time() - t0 < 10:
        app.processEvents()
        time.sleep(0.02)


def test_report_dialog(tmp_path, monkeypatch, data):
    from pracing_mr.report_dialog import ReportDialog
    app, win = _window(tmp_path, monkeypatch)
    sent = []
    # 20.12: прозорецът подава on_progress (лентата); тук не се ползва
    dlg = ReportDialog(win, "0.16.0", data_dir=data,
                       send=lambda b, on_progress=None: sent.append(b) or {"ok": True, "id": "R1"})
    dlg.on_send()
    assert "describe the problem" in dlg.status.text() and not sent       # празно: не се праща
    dlg.description.setPlainText("Wheel is 20 m away")
    dlg.game.setText("AC EVO")
    dlg.settings.setChecked(False)
    prev = dlg.on_preview()
    assert "Wheel is 20 m away" in prev.text.toPlainText() and "layer.ini" not in prev.text.toPlainText()
    prev.close()
    dlg.on_send()
    _wait_report(app, dlg)
    assert "Sent, thank you! Report R1." in dlg.status.text() and dlg.send_button.isHidden()
    assert dlg.progress.isHidden()                                       # свършило: лентата я няма
    assert sent[0]["game"] == "AC EVO" and "layer.log" in sent[0]["files"] and "layer.ini" not in sent[0]["files"]

    def fail(b, on_progress=None):
        raise report.ReportError("no connection to pracinglab.com")
    dlg2 = ReportDialog(win, "0.16.0", data_dir=data, send=fail)
    dlg2.description.setPlainText("x")
    dlg2.on_send()
    _wait_report(app, dlg2)
    assert "Not sent: no connection" in dlg2.status.text() and dlg2.send_button.isEnabled()
    for d in (dlg, dlg2):
        d.close()
    win.close()
    app.processEvents()


def test_a_full_report_fits_the_site_limit(tmp_path):
    # 20.12: доклад с трите отметки пращаше 11 файла, сайтът приемаше 10 („too many files“)
    for name in report.LOG_FILES + report.SETTINGS_FILES:
        (tmp_path / name).write_text(f"{name}\n", encoding="utf-8")
    body = report.payload(report.Report("x"), "0.19.0", data_dir=tmp_path)
    assert len(body["files"]) == len(report.LOG_FILES + report.SETTINGS_FILES) <= report.SITE_MAX_FILES


def test_upload_progress_over_http(server, data):
    # 20.12: качването на части; сайтът получава същото тяло (подписът минава), напредъкът стига до края
    server.answers["/api/report"] = (200, {"ok": True, "id": "R2"})
    body = {"description": "big", "files": {"layer.log": "x" * 300_000}}
    seen = []
    assert report.send(body, on_progress=lambda d, t: seen.append((d, t)))["id"] == "R2"
    total = len(json.dumps(body).encode("utf-8"))
    assert server.got[-1][1] == body and server.signed[-1] is True
    assert len(seen) == -(-total // report.UPLOAD_CHUNK) > 1
    assert [d for d, _ in seen] == sorted(d for d, _ in seen) and seen[-1] == (total, total)
    assert all(t == total for _, t in seen)


def test_report_dialog_progress_states(tmp_path, monkeypatch, data):
    from pracing_mr.report_dialog import ReportDialog
    app, win = _window(tmp_path, monkeypatch)
    dlg = ReportDialog(win, "0.16.0", data_dir=data)
    dlg.progress.show()
    dlg.show_progress({"sent": 1_500_000, "total": 3_000_000, "files": 11})
    assert dlg.status.text() == "Sending: 1.5 of 3.0 MB" and dlg.progress.value() == 500
    dlg.show_progress({"sent": 3_000_000, "total": 3_000_000, "files": 11})
    assert dlg.status.text() == "Saving the report (11 files)..." and dlg.progress.maximum() == 0   # без проценти
    dlg.show_progress({"sent": 10, "total": 10, "files": 1})
    assert dlg.status.text() == "Saving the report (1 file)..."
    dlg.show_progress({"sent": 0, "total": 0, "files": 3})      # още не е почнало: „Sending...“ остава
    assert dlg.status.text() == "Saving the report (1 file)..."
    dlg.close()
    win.close()
    app.processEvents()


def test_report_carries_the_anonymous_pc_number(tmp_path, monkeypatch, data):
    # 20.12: докладите от един компютър се различават по анонимния номер (без име); нов номер, ако го няма
    app, win = _window(tmp_path, monkeypatch)
    win.cfg.install_id = ""
    dlg = win.on_report_problem()
    iid = win.cfg.install_id
    assert iid and StudioSettings.load(tmp_path / "s.json").install_id == iid     # записан: следващият доклад - същият
    dlg.description.setPlainText("x")
    dlg.data_dir = data
    assert dlg.body()["install_id"] == iid
    dlg.close()
    dlg2 = win.on_report_problem()
    assert dlg2.install_id == iid
    dlg2.close()
    assert "install_id" not in report.payload(report.Report("x"), "0.19.0", data)  # без номер: полето го няма
    win.close()
    app.processEvents()
