"""PRacingXR: копиране и запис в регистъра. Регистърът е тестов ключ в HKCU (истинският в HKLM не се пипа)."""
# 10.12: Studio е на английски: очакваните текстове в проверките са преведени (същите съобщения).
from pathlib import Path
import sys
import uuid

import pytest

pytestmark = pytest.mark.skipif(sys.platform != "win32", reason="Windows registry")

from pracing_mr import layer_install as li  # noqa: E402


@pytest.fixture
def key():
    import winreg
    name = rf"Software\PRacingTest\{uuid.uuid4().hex}\Implicit"
    yield winreg.HKEY_CURRENT_USER, name
    for k in (name, name.rsplit("\\", 1)[0]):
        try:
            winreg.DeleteKey(winreg.HKEY_CURRENT_USER, k)
        except OSError:
            pass


def fake_build(folder):
    folder.mkdir(parents=True)
    (folder / f"{li.LAYER}.dll").write_bytes(b"MZ fake")
    (folder / f"{li.LAYER}.json").write_text('{"file_format_version": "1.0.0"}', encoding="ascii")
    return folder


def test_register_replaces_old_entries_and_keeps_others(key, tmp_path):
    import winreg
    hive, name = key
    old = fake_build(tmp_path / "old") / f"{li.LAYER}.json"
    new = fake_build(tmp_path / "new") / f"{li.LAYER}.json"
    with winreg.CreateKeyEx(hive, name, 0, winreg.KEY_SET_VALUE) as k:  # чужд слой (VD) остава
        winreg.SetValueEx(k, r"C:\Program Files\Other\other.json", 0, winreg.REG_DWORD, 0)
    li.register(old, hive, name)
    with winreg.CreateKeyEx(hive, name, 0, winreg.KEY_SET_VALUE) as k:  # запис със старото име (до 0.11.1)
        winreg.SetValueEx(k, r"C:\dev\build\Release\XR_APILAYER_PRACING_mr.json", 0, winreg.REG_DWORD, 0)
    li.register(new, hive, name)
    assert li.registered(hive, name) == [(str(new.resolve()), 0)]
    li.register(None, hive, name)
    assert li.registered(hive, name) == []
    with winreg.OpenKey(hive, name) as k:
        assert winreg.QueryValueEx(k, r"C:\Program Files\Other\other.json")[0] == 0


def test_register_needs_dll_and_keeps_old_entry(key, tmp_path):
    hive, name = key
    good = fake_build(tmp_path / "good") / f"{li.LAYER}.json"
    li.register(good, hive, name)
    (tmp_path / f"{li.LAYER}.json").write_text("{}", encoding="ascii")
    with pytest.raises(li.LayerInstallError):
        li.register(tmp_path / f"{li.LAYER}.json", hive, name)
    assert li.registered(hive, name) == [(str(good.resolve()), 0)]  # неуспешен запис не трие работещия


def test_missing_key_is_empty():
    import winreg
    assert li.registered(winreg.HKEY_CURRENT_USER, r"Software\PRacingTest\nope\Implicit") == []


def test_inject_copies_then_elevates(tmp_path, monkeypatch):
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path / "appdata"))
    src = fake_build(tmp_path / "build")
    calls = []
    monkeypatch.setattr(li, "registered", lambda hive=None, key=li.IMPLICIT_KEY: [
        (str(li.install_dir() / f"{li.LAYER}.json"), 0)] if calls and calls[-1][0] == "register" else [])
    st = li.inject(src, elevate=lambda args: calls.append(args) or 0)
    assert calls == [["register", str(li.install_dir() / f"{li.LAYER}.json")]]
    assert (li.install_dir() / f"{li.LAYER}.dll").read_bytes() == b"MZ fake"
    assert st.installed and "injected" in st.text()
    st = li.remove(elevate=lambda args: calls.append(args) or 0)
    assert calls[-1] == ["unregister"] and not st.installed and "not injected" in st.text()


def test_old_copy_is_refreshed(tmp_path, monkeypatch):
    # 12.12: играта ползваше слоя от 11.12, защото след нов Studio не беше натиснато „Re-inject“
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path / "appdata"))
    src = fake_build(tmp_path / "build")
    assert not li.outdated(src) and not li.refresh_copy(src)          # не е инжектиран: нищо
    li.copy_layer(src)
    assert not li.outdated(src) and not li.refresh_copy(src)          # същото: не се пипа
    (src / f"{li.LAYER}.dll").write_bytes(b"MZ newer")                # нов Studio (друг размер)
    assert li.outdated(src) and li.refresh_copy(src)
    assert (li.install_dir() / f"{li.LAYER}.dll").read_bytes() == b"MZ newer"
    (src / f"{li.LAYER}.dll").write_bytes(b"MZ other")                # същият размер, друго съдържание
    assert li.outdated(src)
    monkeypatch.setattr(li.shutil, "copy2", lambda a, b: (_ for _ in ()).throw(PermissionError()))
    with pytest.raises(li.LayerInstallError, match="in use"):        # играта държи DLL-а
        li.refresh_copy(src)


def test_inject_errors(tmp_path, monkeypatch):
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path / "appdata"))
    with pytest.raises(li.LayerInstallError, match="no layer build"):
        li.inject(tmp_path / "empty", elevate=lambda args: 0)
    with pytest.raises(li.LayerInstallError, match="registry"):
        li.inject(fake_build(tmp_path / "b"), elevate=lambda args: 1)


def test_status_text_for_foreign_registration(tmp_path, monkeypatch):
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path))
    st = li.Status([(r"C:\dev\build\Release\XR_APILAYER_PRACINGLAB.json", 0)], li.install_dir() / "x.json")
    assert not st.installed and "another place" in st.text()


def test_cli_unregister_on_test_key(key, tmp_path, monkeypatch):
    hive, name = key
    li.register(fake_build(tmp_path / "b") / f"{li.LAYER}.json", hive, name)
    real = li.register
    monkeypatch.setattr(li, "register", lambda m: real(m, hive, name))
    assert li.main(["unregister"]) == 0
    assert li.registered(hive, name) == []


def test_cli_writes_error_log(tmp_path, monkeypatch):
    """Админ процесът е със скрит прозорец: грешката трябва да стигне до Studio през --log."""
    def boom(m):
        raise PermissionError("Access is denied")
    monkeypatch.setattr(li, "register", boom)
    log = tmp_path / "x.log"
    assert li.main(["--log", str(log), "unregister"]) == 1
    assert log.read_text(encoding="utf-8").splitlines()[-1] == "ERROR: PermissionError: Access is denied"


def test_elevated_command_in_the_exe_is_the_real_exe(monkeypatch, tmp_path):
    # 12.12: в Nuitka sys.executable е несъществуващ python.exe до exe-то -> UAC „Windows cannot find ...python.exe“
    from pracing_mr import layer_install, settings
    exe = tmp_path / "PRacingStudio.exe"
    monkeypatch.setattr(settings, "exe_path", lambda: exe)
    monkeypatch.setattr(sys, "executable", str(tmp_path / "python.exe"))
    prog, first, folder = layer_install.elevated_command(frozen=True)
    assert prog == str(exe) and first == ["--layer-install"] and folder == tmp_path


def test_exe_path_is_this_process():
    # без Nuitka процесът е python: пътят от Windows трябва да е съществуващ файл (sys.executable тук е верен)
    from pracing_mr import settings
    p = settings.exe_path()
    assert p.is_file()
    assert p.resolve() == Path(sys.executable).resolve()
