"""20.12: изборът от страницата Privacy на инсталатора (packaging/studio.iss) -> настройките на Studio.

Инсталаторът пише install_choices.ini до exe-то (само когато човекът е видял страницата, не при тихото обновяване):

    [privacy]
    id = 20261220153000
    telemetry = 1        ; 1 = съгласен, 0 = махнато съгласие, празно = не е решавано (Studio пита както досега)
    update_check = 1

Studio го прилага веднъж (помни id-то): после смените в About важат, а файлът остава (Program Files е само за четене).
"""
from __future__ import annotations

from pathlib import Path

from . import ini

FILE = "install_choices.ini"


def apply(cfg, path: Path) -> bool:
    """True, ако има нов избор и е приложен в cfg (записът е на извикващия)."""
    try:
        lines = ini.ini_lines(Path(path).read_text(encoding="utf-8", errors="replace"), "privacy")
    except (OSError, ValueError):
        return False
    vals = {}
    for line in lines.splitlines():
        key, _, value = line.partition(" ")
        vals[key] = value.strip()
    ident = vals.get("id", "")
    if not ident or ident == cfg.install_choices:
        return False
    cfg.install_choices = ident
    tele = vals.get("telemetry", "")
    if tele in ("0", "1"):
        if tele == "1" and cfg.telemetry is not True:
            # отметнал го е сега, със сегашния списък на страницата; ако е било отметнато отпреди, Studio пита за новото
            from .telemetry import CONSENT
            cfg.telemetry_level = cfg.telemetry_asked = CONSENT
        cfg.telemetry = tele == "1"
        if cfg.telemetry and not cfg.install_id:
            from .telemetry import new_install_id
            cfg.install_id = new_install_id()
    upd = vals.get("update_check", "")
    if upd in ("0", "1"):
        cfg.update_check = upd == "1"
    return True
