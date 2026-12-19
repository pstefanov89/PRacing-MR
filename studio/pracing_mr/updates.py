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
# 19.12: бета програмата (About): и предварителните релийзи (таг v0.15.0-beta.1, "pre-release" в GitHub)
API_ALL = f"https://api.github.com/repos/{REPO}/releases?per_page=20"
TIMEOUT_S = 5.0


@dataclass
class Release:
    version: str
    url: str
    beta: bool = False   # предварителен: сваля се от страницата на релийза в GitHub (сайтът дава само стабилните)


def parse_version(text: str) -> tuple[int, ...] | None:
    """„v0.12.1“ / „0.12.1“ -> (0, 12, 1); нещо друго -> None."""
    t = text.strip().lstrip("vV")
    try:
        parts = tuple(int(p) for p in t.split("."))
    except ValueError:
        return None
    return parts if parts else None


def version_key(text: str) -> tuple | None:
    """За сравнение: „0.15.0-beta.2“ < „0.15.0“ (бетата е преди стабилната със същия номер); None = не е версия."""
    t = text.strip().lstrip("vV")
    base, _, pre = t.partition("-")
    nums = parse_version(base)
    if nums is None:
        return None
    nums = (nums + (0, 0, 0))[:3]
    if not pre:
        return nums + (1, 0)
    name, _, n = pre.partition(".")
    if name.lower() != "beta":
        return None
    try:
        return nums + (0, int(n or 0))
    except ValueError:
        return None


def newer(release: dict, current: str, beta: bool = False) -> Release | None:
    """Релийзът (отговорът на GitHub) е по-нов от текущата версия? Чернови - никога; предварителни - само в
    бета програмата."""
    if release.get("draft") or (release.get("prerelease") and not beta):
        return None
    tag = str(release.get("tag_name", ""))
    new, cur = version_key(tag), version_key(current)
    if new is None or cur is None or new <= cur:
        return None
    return Release(tag.lstrip("vV"), str(release.get("html_url", f"https://github.com/{REPO}/releases")),
                   bool(release.get("prerelease")))


def newest(releases, current: str, beta: bool = False) -> Release | None:
    """Най-новият по-нов от отговора (един релийз или списък)."""
    if isinstance(releases, dict):
        releases = [releases]
    found = [r for r in (newer(x, current, beta) for x in releases or [] if isinstance(x, dict)) if r]
    return max(found, key=lambda r: version_key(r.version), default=None)


def fetch_latest(timeout: float = TIMEOUT_S, beta: bool = False):
    req = urllib.request.Request(API_ALL if beta else API, headers={"Accept": "application/vnd.github+json",
                                                                    "User-Agent": "PRacingStudio"})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return json.loads(r.read().decode("utf-8"))


def check_now(current: str, fetch=None, beta: bool = False) -> tuple[str, Release | None]:
    """11.12: ръчната проверка (About) иска и „нямаш по-нова“, и „не стана“: ("new", релийз) / ("latest", None) /
    ("error", None)."""
    fetch = fetch or (lambda: fetch_latest(beta=beta))
    try:
        rel = newest(fetch(), current, beta)
    except Exception:  # noqa: BLE001 - без интернет, лимит на API...
        return "error", None
    return ("new", rel) if rel else ("latest", None)


def check_async(current: str, on_result, fetch=None, beta: bool = False) -> threading.Thread:
    """on_result(Release | None) от фоновата нишка (GUI-то само запомня, показва го таймерът)."""
    fetch = fetch or (lambda: fetch_latest(beta=beta))

    def run():
        try:
            on_result(newest(fetch(), current, beta))
        except Exception:  # noqa: BLE001 - без интернет, лимит на API, частно репо...: тихо
            on_result(None)
    t = threading.Thread(target=run, name="pracing-update-check", daemon=True)
    t.start()
    return t
