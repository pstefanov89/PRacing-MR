"""Инсталаторът (packaging/studio.iss) и Studio да си пасват (12.12)."""
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
ISS = ROOT / "packaging" / "studio.iss"


def iss_value(key: str) -> str:
    for line in ISS.read_text(encoding="utf-8-sig").splitlines():
        if line.startswith(key + "="):
            return line.split("=", 1)[1].strip()
    raise KeyError(key)


def test_iss_has_bom_for_the_bulgarian_messages():
    # без BOM Inno Setup чете файла като ANSI и българските съобщения на деинсталатора излизат счупени
    assert ISS.read_bytes().startswith(b"\xef\xbb\xbf")


def test_app_mutex_matches_studio():
    from pracing_mr import gui
    assert iss_value("AppMutex") == gui.APP_MUTEX


def test_files_the_installer_needs_exist():
    base = ISS.parent
    assert (base / iss_value("LicenseFile")).resolve() == (ROOT / "LICENSE").resolve()
    assert (ROOT / "LICENSE").read_text(encoding="utf-8").lstrip().startswith("GNU GENERAL PUBLIC LICENSE")
    for key in ("WizardImageFile", "WizardSmallImageFile"):
        for f in iss_value(key).split(","):
            assert (base / f).is_file(), f


def test_installs_in_program_files_as_admin():
    assert iss_value("PrivilegesRequired") == "admin"
    assert iss_value("DefaultDirName").startswith("{autopf}")


@pytest.mark.skipif(sys.platform != "win32", reason="Windows mutex")
def test_studio_holds_the_mutex():
    import ctypes
    from pracing_mr import gui
    gui._hold_app_mutex()
    h = ctypes.windll.kernel32.OpenMutexW(0x00100000, False, gui.APP_MUTEX)  # SYNCHRONIZE
    assert h, "the installer would not see a running Studio"
    ctypes.windll.kernel32.CloseHandle(h)
