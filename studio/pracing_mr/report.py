"""19.12: доклад за бъг от Studio -> pracinglab.com/api/report -> частно репо (issue + файловете).

Човекът пише какво стана; по желание се прикачват логовете на слоя, настройките (.ini) и данни за компютъра.
Всичко минава през sysinfo.scrub (без потребителското име и пътищата с него), преди да се покаже или прати.
"""
from __future__ import annotations

import json
import urllib.error
import urllib.request
from dataclasses import dataclass
from pathlib import Path

from . import settings, sysinfo

API = "https://pracinglab.com/api"
TIMEOUT_S = 30.0
MAX_FILE_CHARS = 1_400_000    # сайтът приема до 1.5 млн. знака на файл: от дългия лог - краят
LOG_FILES = ("layer.log", "layer.prev.log")
SETTINGS_FILES = ("layer.ini", "fov.ini", "display_fov.ini", "hands.ini", "gaze.ini", "overlay.ini", "bindings.ini",
                  "seat.ini", "wheel_pose.ini")


class ReportError(Exception):
    pass


@dataclass
class Report:
    description: str
    game: str = ""
    contact: str = ""
    logs: bool = True
    settings: bool = True
    system: bool = True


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
    if r.system:
        out["system"] = {k: str(v) for k, v in sysinfo.summary(version, [d / n for n in LOG_FILES]).items()}
    return out


def post_json(url: str, body: dict, timeout: float = TIMEOUT_S) -> dict:
    """POST като JSON; отговорът на сайта е {"ok": ..., "error": ...}. Грешки -> ReportError с кратък текст."""
    data = json.dumps(body).encode("utf-8")
    req = urllib.request.Request(url, data=data, method="POST",
                                 headers={"content-type": "application/json", "user-agent": "PRacingStudio"})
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


def send(body: dict, post=post_json) -> dict:
    if not body.get("description"):
        raise ReportError("please describe the problem")
    res = post(f"{API}/report", body)
    if not res.get("ok"):
        raise ReportError(res.get("error") or "the site did not accept the report")
    return res
