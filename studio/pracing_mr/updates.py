"""Проверка за нова версия (10.12): последният релийз в GitHub срещу __version__.

Проверява във фонова нишка при старта; без интернет или при грешка - тихо нищо (Studio не чака и не пада).
19.12 (потребителят): инсталираното Studio се обновява само - бутонът сваля инсталатора от релийза (с напредък,
проверка на размера и SHA-256 от GitHub), пуска го тихо и Studio се затваря; инсталаторът го пуска отново.
Портабъл и от кода: бутонът отваря страницата за сваляне.
20.12 (потребителят): преди обновяването Studio показва какво е ново: редовете от CHANGELOG.md, с които
започва текстът на релийза в GitHub (release.yml ги слага там), за всички пропуснати версии.
"""
from __future__ import annotations

import hashlib
import re
import json
import sys
import threading
import urllib.request
from dataclasses import dataclass
from pathlib import Path

REPO = "pstefanov89/PRacing-MR"
# 11.12 (потребителят): свалянето е от сайта (той препраща към релийза в GitHub); GitHub само проверява за версия
SITE = "https://pracinglab.com/en/pracing-mr/"  # 20.12: страницата на PRacing MR (EN, както Studio)
# 19.12: бета програмата (About): и предварителните релийзи (таг v0.15.0-beta.1, "pre-release" в GitHub).
# 20.12: списъкът и без бета програмата (newer() маха предварителните): бележките на всички пропуснати версии
API_ALL = f"https://api.github.com/repos/{REPO}/releases?per_page=50"  # 24.12: 50, има и тестови версии на отворените PR-и
TIMEOUT_S = 5.0
# само оттук (релийзите на нашето репо; GitHub пренасочва към своя сървър за файлове)
DOWNLOAD_PREFIX = f"https://github.com/{REPO}/releases/download/"
# packaging/studio.iss: с него инсталаторът пуска Studio след тихото обновяване
RESTART_PARAM = "/PRACINGRESTART=1"
MAX_NOTES = 60   # редове на версия в прозореца (превърта се). 27.12: беше 12, билд върху два други PR-а има 14; 29.12: 30 не стигнаха (31)


class UpdateError(Exception):
    pass


@dataclass
class Release:
    version: str
    url: str
    beta: bool = False   # предварителен: сваля се от страницата на релийза в GitHub (сайтът дава само стабилните)
    installer_url: str = ""     # PRacingStudio-<версия>-setup.exe от релийза ("" = няма: само страницата)
    installer_size: int = 0
    installer_sha256: str = ""  # от GitHub ("digest"); "" = не е дадено, проверява се само размерът
    # какво е ново: ((версия, (ред, ...)), ...) от най-новата надолу; само версиите с бележки
    notes: tuple = ()


def release_notes(body) -> tuple[str, ...]:
    """Редовете „- ...“ в началото на текста на релийза (от CHANGELOG.md), до първото заглавие. Автоматичните
    бележки на GitHub („## What's Changed“, списък с PR-и) са за програмисти: от тях нищо."""
    out = []
    for line in str(body or "").splitlines():
        s = line.strip()
        if s.startswith("#"):
            break
        if s[:2] in ("- ", "* ") and s[2:].strip():
            out.append(re.sub(r"\*\*|`", "", s[2:].strip()))
    return tuple(out[:MAX_NOTES])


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
    if m := re.fullmatch(r"pr\.(\d+)\.(\d+)", pre):   # 24.12: тестова версия на PR: преди бетите и стабилната
        return nums + (-1, int(m[2]))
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
    version = tag.lstrip("vV")
    lines = release_notes(release.get("body"))
    return Release(version, str(release.get("html_url", f"https://github.com/{REPO}/releases")),
                   bool(release.get("prerelease")), *installer_asset(release, version),
                   notes=((version, lines),) if lines else ())


def installer_asset(release: dict, version: str) -> tuple[str, int, str]:
    """Инсталаторът сред файловете на релийза: (адрес, размер, sha256) или ("", 0, "")."""
    want = f"PRacingStudio-{version}-setup.exe"
    for a in release.get("assets") or []:
        if not isinstance(a, dict) or a.get("name") != want:
            continue
        url = str(a.get("browser_download_url", ""))
        size = a.get("size")
        if not url.startswith(DOWNLOAD_PREFIX) or not isinstance(size, int) or size <= 0:
            return "", 0, ""
        digest = str(a.get("digest") or "")
        sha = digest[7:].lower() if digest.lower().startswith("sha256:") else ""
        return url, size, sha
    return "", 0, ""


def newest(releases, current: str, beta: bool = False) -> Release | None:
    """Най-новият по-нов от отговора (един релийз или списък), с бележките на всички по-нови от текущата."""
    if isinstance(releases, dict):
        releases = [releases]
    found = [r for r in (newer(x, current, beta) for x in releases or [] if isinstance(x, dict)) if r]
    if not found:
        return None
    found.sort(key=lambda r: version_key(r.version), reverse=True)
    best = found[0]
    best.notes = tuple(n for r in found for n in r.notes)
    return best


@dataclass
class TestBuild:
    """24.12: тестова версия на отворен PR (таг test-pr-<номер>, release.yml). Само от списъка в About."""
    __test__ = False   # не е тест на pytest
    number: int
    title: str
    built: str         # „2026-12-24 21:55“ (UTC), от GitHub
    release: Release


def _release_of(raw: dict, version: str, beta: bool) -> Release:
    lines = release_notes(raw.get("body"))
    return Release(version, str(raw.get("html_url", f"https://github.com/{REPO}/releases")), beta,
                   *installer_asset(raw, version), notes=((version, lines),) if lines else ())


def test_builds(releases) -> list[TestBuild]:
    """Тестовите версии с инсталатор, от най-новия PR надолу. Всичко друго (стабилни, бети, счупени) се пропуска."""
    out = []
    for raw in releases or []:
        if not isinstance(raw, dict) or raw.get("draft") or not raw.get("prerelease"):
            continue
        tag = re.fullmatch(r"test-pr-(\d+)", str(raw.get("tag_name", "")))
        if not tag:
            continue
        for a in raw.get("assets") or []:
            name = re.fullmatch(rf"PRacingStudio-(\d+\.\d+\.\d+-pr\.{tag[1]}\.\d+)-setup\.exe",
                                str(a.get("name", "")) if isinstance(a, dict) else "")
            if not name:
                continue
            rel = _release_of(raw, name[1], True)
            if rel.installer_url:
                title = re.sub(r"^Test build #\d+:\s*", "", str(raw.get("name") or "")) or f"Pull request #{tag[1]}"
                built = str(a.get("created_at") or raw.get("published_at") or "")[:16].replace("T", " ")
                out.append(TestBuild(int(tag[1]), title, built, rel))
            break
    return sorted(out, key=lambda b: b.number, reverse=True)


test_builds.__test__ = False


def official(releases) -> Release | None:
    """Най-новата стабилна версия, независимо коя е пусната сега (връщане от тестова версия)."""
    found = [r for r in releases or [] if isinstance(r, dict) and not r.get("draft") and not r.get("prerelease")
             and parse_version(str(r.get("tag_name", "")))]
    if not found:
        return None
    best = max(found, key=lambda r: version_key(str(r["tag_name"])))
    return _release_of(best, str(best["tag_name"]).lstrip("vV"), False)


def test_number(version: str) -> int | None:
    """„0.20.0-pr.21.143“ -> 21 (това Studio е тестова версия); иначе None."""
    m = re.fullmatch(r"\d+\.\d+\.\d+-pr\.(\d+)\.\d+", version)
    return int(m[1]) if m else None


test_number.__test__ = False


def fetch_latest(timeout: float = TIMEOUT_S, beta: bool = False):
    req = urllib.request.Request(API_ALL, headers={"Accept": "application/vnd.github+json",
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


def can_self_update() -> bool:
    """Само инсталираното (Inno Setup оставя unins000.exe до exe-то); портабъл и от кода - не."""
    from . import settings
    return settings.FROZEN and (settings.app_dir() / "unins000.exe").exists()


def download(rel: Release, dest_dir: Path, on_progress=None, cancelled=None, opener=None,
             chunk: int = 256 * 1024) -> Path:
    """Сваля инсталатора в dest_dir; on_progress(свалено, общо); cancelled() -> True спира. Грешен размер или
    SHA-256: UpdateError и файлът се трие."""
    if not rel.installer_url.startswith(DOWNLOAD_PREFIX) or rel.installer_size <= 0:
        raise UpdateError("no installer in this release")
    dest_dir = Path(dest_dir)
    dest_dir.mkdir(parents=True, exist_ok=True)
    final = dest_dir / f"PRacingStudio-{rel.version}-setup.exe"
    part = final.with_name(final.name + ".part")
    req = urllib.request.Request(rel.installer_url, headers={"User-Agent": "PRacingStudio"})
    sha, done = hashlib.sha256(), 0
    try:
        with (opener or urllib.request.urlopen)(req, timeout=30) as r, open(part, "wb") as f:
            while True:
                if cancelled and cancelled():
                    raise UpdateError("cancelled")
                block = r.read(chunk)
                if not block:
                    break
                done += len(block)
                if done > rel.installer_size:
                    raise UpdateError("the download is bigger than the release says")
                sha.update(block)
                f.write(block)
                if on_progress:
                    on_progress(done, rel.installer_size)
        if done != rel.installer_size:
            raise UpdateError("the download is incomplete")
        if rel.installer_sha256 and sha.hexdigest() != rel.installer_sha256:
            raise UpdateError("the download is damaged (SHA-256 does not match)")
        part.replace(final)
        return final
    except BaseException:
        part.unlink(missing_ok=True)
        raise


def run_installer(path: Path, shell_execute=None) -> bool:
    """Пуска инсталатора тихо (прозорецът му с напредъка се вижда; иска UAC). False = не тръгна (отказан UAC)."""
    params = f"/SILENT /SUPPRESSMSGBOXES /NORESTART /CLOSEAPPLICATIONS /NORESTARTAPPLICATIONS {RESTART_PARAM}"
    if shell_execute is None:
        if sys.platform != "win32":
            return False
        import ctypes
        shell_execute = ctypes.windll.shell32.ShellExecuteW
    # ShellExecute, не CreateProcess: инсталаторът иска администратор (CreateProcess връща грешка 740)
    return int(shell_execute(None, "open", str(path), params, None, 1)) > 32
