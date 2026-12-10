"""Проверка за нова версия (10.12): последният релийз в GitHub срещу __version__.

Само проверява и казва (един ред в Studio, бутон към страницата на релийза); нищо не се сваля само. Във фонова
нишка при старта; без интернет или при грешка - тихо нищо (Studio не чака и не пада).
"""
from __future__ import annotations

import json
import threading
import urllib.request
from dataclasses import dataclass

REPO = "pstefanov89/PRacing-MR"
# 11.12 (потребителят): свалянето е от сайта (той препраща към релийза в GitHub); GitHub само проверява за версия
SITE = "https://www.pracinglab.com/"
API = f"https://api.github.com/repos/{REPO}/releases/latest"
TIMEOUT_S = 5.0


@dataclass
class Release:
    version: str
    url: str


def parse_version(text: str) -> tuple[int, ...] | None:
    """„v0.12.1“ / „0.12.1“ -> (0, 12, 1); нещо друго -> None."""
    t = text.strip().lstrip("vV")
    try:
        parts = tuple(int(p) for p in t.split("."))
    except ValueError:
        return None
    return parts if parts else None


def newer(release: dict, current: str) -> Release | None:
    """Релийзът (отговорът на GitHub) е по-нов от текущата версия? Чернови и предварителни се пропускат."""
    if release.get("draft") or release.get("prerelease"):
        return None
    tag = str(release.get("tag_name", ""))
    new, cur = parse_version(tag), parse_version(current)
    if new is None or cur is None or new <= cur:
        return None
    return Release(tag.lstrip("vV"), str(release.get("html_url", f"https://github.com/{REPO}/releases")))


def fetch_latest(timeout: float = TIMEOUT_S) -> dict:
    req = urllib.request.Request(API, headers={"Accept": "application/vnd.github+json",
                                               "User-Agent": "PRacingStudio"})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return json.loads(r.read().decode("utf-8"))


def check_now(current: str, fetch=fetch_latest) -> tuple[str, Release | None]:
    """11.12: ръчната проверка (About) иска и „нямаш по-нова“, и „не стана“: ("new", релийз) / ("latest", None) /
    ("error", None)."""
    try:
        rel = newer(fetch(), current)
    except Exception:  # noqa: BLE001 - без интернет, лимит на API...
        return "error", None
    return ("new", rel) if rel else ("latest", None)


def check_async(current: str, on_result, fetch=fetch_latest) -> threading.Thread:
    """on_result(Release | None) от фоновата нишка (GUI-то само запомня, показва го таймерът)."""
    def run():
        try:
            on_result(newer(fetch(), current))
        except Exception:  # noqa: BLE001 - без интернет, лимит на API, частно репо...: тихо
            on_result(None)
    t = threading.Thread(target=run, name="pracing-update-check", daemon=True)
    t.start()
    return t
