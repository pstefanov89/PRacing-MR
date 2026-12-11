"""Общо за тестовете: регистърът на OpenXR слоевете е тестов ключ в HKCU (истинските HKLM/HKCU не се пипат)."""
import sys
import uuid

import pytest


@pytest.fixture(autouse=True)
def test_layer_keys(monkeypatch):
    if sys.platform != "win32":
        yield None
        return
    import winreg
    from pracing_mr import layer_install as li
    base = rf"Software\PRacingTest\{uuid.uuid4().hex}"
    keys = {h: (winreg.HKEY_CURRENT_USER, rf"{base}\{h}\Implicit") for h in ("HKLM", "HKCU")}
    monkeypatch.setattr(li, "KEYS", keys)
    yield keys
    for h in ("HKLM", "HKCU"):
        for k in (rf"{base}\{h}\Implicit", rf"{base}\{h}"):
            try:
                winreg.DeleteKey(winreg.HKEY_CURRENT_USER, k)
            except OSError:
                pass
    try:
        winreg.DeleteKey(winreg.HKEY_CURRENT_USER, base)
    except OSError:
        pass
