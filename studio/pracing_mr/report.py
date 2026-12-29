"""19.12: доклад за бъг от Studio -> pracinglab.com/api/report -> частно репо (issue + файловете).

Човекът пише какво стана; по желание се прикачват логовете на слоя, настройките (.ini) и данни за компютъра.
Всичко минава през sysinfo.scrub (без потребителското име и пътищата с него), преди да се покаже или прати.
19.12: всяка заявка е подписана (HMAC-SHA256 с ключ, вграден в билда от релийза; в репото го няма): сайтът
отказва неподписаните и старите над 10 минути, така боклукът не стига до частното репо.
"""
from __future__ import annotations

import hashlib
import hmac
import json
import os
import time
import urllib.error
import urllib.request
from dataclasses import dataclass
from pathlib import Path

from . import settings, sysinfo

API = "https://pracinglab.com/api"
TIMEOUT_S = 30.0
UPLOAD_CHUNK = 64 * 1024   # 20.12: на толкова се качва, за лентата с напредъка
MAX_FILE_CHARS = 1_400_000    # сайтът приема до 1.5 млн. знака на файл: от дългия лог - краят
LOG_FILES = ("layer.log", "layer.prev.log")
# 20.12: сайтът приема до толкова файла (pracinglab-site, worker/api.js MAX_FILES); при 10 пълният доклад (11) падаше
SITE_MAX_FILES = 20
SETTINGS_FILES = ("layer.ini", "fov.ini", "display_fov.ini", "hands.ini", "gaze.ini", "overlay.ini", "bindings.ini",
                  "seat.ini", "wheel_pose.ini", "perf.ini", "shifter.ini", "button_box.ini", "legs.ini")


KEY_ENV = "PRACING_REPORT_KEY"   # билдът го пише в _build_key.py; при пускане от кода - тази променлива
NO_KEY = "this copy of Studio cannot send reports (built without the key): use the release from GitHub"


class ReportError(Exception):
    pass


def signing_key() -> bytes:
    key = os.environ.get(KEY_ENV, "")
    if not key:
        try:
            from . import _build_key   # type: ignore[attr-defined]  # само в билда от релийза
            key = _build_key.KEY
        except ImportError:
            key = ""
    return key.strip().encode("utf-8")


def can_send() -> bool:
    return bool(signing_key())


def sign(data: bytes, key: bytes, now: float | None = None) -> dict:
    """Заглавките за сайта: време (s) и HMAC-SHA256(key, "<време>." + тялото), hex. Същото в worker/api.js."""
    t = str(int(time.time() if now is None else now))
    mac = hmac.new(key, t.encode("ascii") + b"." + data, hashlib.sha256).hexdigest()
    return {"x-pracing-time": t, "x-pracing-signature": mac}


@dataclass
class Report:
    description: str
    game: str = ""
    contact: str = ""
    logs: bool = True
    settings: bool = True
    system: bool = True
    # 20.12 (потребителят): анонимният номер на компютъра (същият като за анонимните данни): кои доклади са от един
    # компютър; без име. "" = не се праща
    install_id: str = ""


def _read(path: Path) -> str | None:
    try:
        text = path.read_text(encoding="utf-8", errors="replace")
    except OSError:
        return None
    if len(text) > MAX_FILE_CHARS:
        text = "[... beginning cut ...]\n" + text[-MAX_FILE_CHARS:]
    return sysinfo.scrub(text)


def payload(r: Report, version: str, data_dir: Path | None = None) -> dict:
    """Точно това, което се праща (и се показва с „Show what will be sent“)."""
    d = Path(data_dir) if data_dir else settings.data_dir()
    files = {}
    names = (LOG_FILES if r.logs else ()) + (SETTINGS_FILES if r.settings else ())
    for name in names:
        text = _read(d / name)
        if text is not None:
            files[name] = text
    out = {"version": version, "description": sysinfo.scrub(r.description.strip()), "game": r.game.strip(),
           "contact": r.contact.strip(), "files": files}
    if r.install_id:
        out["install_id"] = r.install_id
    if r.system:
        out["system"] = {k: str(v) for k, v in sysinfo.summary(version, [d / n for n in LOG_FILES]).items()}
    return out


def _chunks(data: bytes, on_progress, size: int = UPLOAD_CHUNK):
    """Тялото на части; след всяка изпратена: on_progress(изпратено, общо)."""
    for i in range(0, len(data), size):
        yield data[i:i + size]
        on_progress(min(i + size, len(data)), len(data))


def post_json(url: str, body: dict, timeout: float = TIMEOUT_S, on_progress=None) -> dict:
    """POST като JSON; отговорът на сайта е {"ok": ..., "error": ...}. Грешки -> ReportError с кратък текст.
    on_progress(изпратено, общо) докато се качва (20.12: лентата в прозореца за доклада)."""
    key = signing_key()
    if not key:
        raise ReportError(NO_KEY)
    data = json.dumps(body).encode("utf-8")
    headers = {"content-type": "application/json", "user-agent": "PRacingStudio", "content-length": str(len(data)),
               **sign(data, key)}
    req = urllib.request.Request(url, data=data if on_progress is None else _chunks(data, on_progress),
                                 method="POST", headers=headers)
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            return json.loads(r.read().decode("utf-8"))
    except urllib.error.HTTPError as e:
        try:
            msg = json.loads(e.read().decode("utf-8")).get("error") or e.reason
        except (ValueError, OSError):
            msg = e.reason
        raise ReportError(str(msg)) from e
    except (urllib.error.URLError, TimeoutError, OSError) as e:
        raise ReportError("no connection to pracinglab.com") from e
    except ValueError as e:
        raise ReportError("unexpected answer from the site") from e


def send(body: dict, post=post_json, on_progress=None) -> dict:
    if not body.get("description"):
        raise ReportError("please describe the problem")
    res = post(f"{API}/report", body) if on_progress is None else post(f"{API}/report", body, on_progress=on_progress)
    if not res.get("ok"):
        raise ReportError(res.get("error") or "the site did not accept the report")
    return res
