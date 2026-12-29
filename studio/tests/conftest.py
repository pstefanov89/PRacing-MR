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


@pytest.fixture(autouse=True, scope="session")
def close_qt_at_the_end():
    """27.12: test_model_library минаваше (25 passed), а процесът падаше след това (exit 139): останалите прозорци се
    триеха при затварянето на Python, след Qt. Самото Studio излиза чисто (15 от 15 пробвани затваряния)."""
    yield
    widgets = sys.modules.get("PySide6.QtWidgets")
    app = widgets.QApplication.instance() if widgets else None
    if app is None:
        return
    import gc
    from PySide6.QtCore import QCoreApplication, QEvent
    for w in widgets.QApplication.topLevelWidgets():
        w.close()
        w.deleteLater()
    QCoreApplication.sendPostedEvents(None, QEvent.DeferredDelete)
    app.processEvents()
    gc.collect()
