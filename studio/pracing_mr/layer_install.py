"""PRacingXR: инжектиране (инсталиране) и махане на OpenXR слоя от Studio.

Инжектиране: DLL-ът и манифестът се копират от билда (build\\Release) в %LOCALAPPDATA%\\PRacing-MR\\PRacingXR
(играта зарежда копието, така новият билд не се бие с пусната игра) и манифестът се записва като implicit слой в
HKLM\\SOFTWARE\\Khronos\\OpenXR\\1\\ApiLayers\\Implicit (стойност 0 = включен). Записът в HKLM иска администратор:
Studio пуска себе си (python -m pracing_mr.layer_install) с UAC. Всички стари записи на слоя (други папки) се махат,
така се зарежда само едно копие. Махане: само записите в регистъра (файловете остават; ако играта е пусната, DLL-ът
е заключен).
"""
from __future__ import annotations

import argparse
import shutil
import subprocess
import sys
from dataclasses import dataclass
from pathlib import Path

LAYER = "XR_APILAYER_PRACINGLAB"
# Старото име (до 0.11.1): записите му също се смятат за наши и се махат при инжектиране/махане.
OLD_LAYERS = ("XR_APILAYER_PRACING_mr",)
DISPLAY = "PRacingXR"
IMPLICIT_KEY = r"SOFTWARE\Khronos\OpenXR\1\ApiLayers\Implicit"


class LayerInstallError(RuntimeError):
    pass


# Ключовете в регистъра (тестовете ги пренасочват към тестов ключ в HKCU). None = истинският.
KEYS: dict = {"HKLM": None, "HKCU": None}


def reg_key(hive_name: str):
    import winreg
    if KEYS.get(hive_name):
        return KEYS[hive_name]
    return (winreg.HKEY_LOCAL_MACHINE if hive_name == "HKLM" else winreg.HKEY_CURRENT_USER), IMPLICIT_KEY


def install_dir() -> Path:
    from .settings import data_dir
    return data_dir() / DISPLAY


def build_dir() -> Path:
    """Откъде се взима слоят: билдът (build/Release); в exe (Nuitka) - папката layer до него."""
    from .settings import FROZEN, app_dir
    return app_dir() / "layer" if FROZEN else app_dir() / "build" / "Release"


def _open(hive, key: str, write: bool):
    import winreg
    access = winreg.KEY_READ | (winreg.KEY_SET_VALUE if write else 0)
    if write:
        return winreg.CreateKeyEx(hive, key, 0, access)
    return winreg.OpenKey(hive, key, 0, access)


def registered(hive=None, key: str = IMPLICIT_KEY) -> list[tuple[str, int]]:
    """Записите на нашия слой: (път до манифеста, стойност; 0 = включен)."""
    import winreg
    if hive is None:
        hive, key = reg_key("HKLM")
    out = []
    try:
        with _open(hive, key, write=False) as k:
            i = 0
            while True:
                try:
                    name, value, _ = winreg.EnumValue(k, i)
                except OSError:
                    break
                if Path(name).name.lower() in {f"{n}.json".lower() for n in (LAYER, *OLD_LAYERS)}:
                    out.append((name, int(value)))
                i += 1
    except FileNotFoundError:
        pass
    return out


def register(manifest: str | Path | None, hive=None, key: str = IMPLICIT_KEY) -> None:
    """Маха всички наши записи и (ако manifest не е None) записва този. Иска права за писане в ключа."""
    import winreg
    if hive is None:
        hive, key = reg_key("HKLM")
    if manifest is not None:  # проверката е преди триенето: при грешка старият запис остава
        manifest = Path(manifest).resolve()
        if not (manifest.parent / f"{LAYER}.dll").exists():
            raise LayerInstallError(f"no {LAYER}.dll next to {manifest}")
    with _open(hive, key, write=True) as k:
        for name, _ in registered(hive, key):
            try:
                winreg.DeleteValue(k, name)
            except FileNotFoundError:   # вече го няма
                pass
        if manifest is not None:
            winreg.SetValueEx(k, str(manifest), 0, winreg.REG_DWORD, 0)


def copy_layer(src: Path | None = None, dst: Path | None = None) -> Path:
    """DLL + манифест (+ pdb, ако има) от билда в папката на PRacingXR. Връща пътя до манифеста."""
    src, dst = Path(src or build_dir()), Path(dst or install_dir())
    dll, js = src / f"{LAYER}.dll", src / f"{LAYER}.json"
    if not dll.exists() or not js.exists():
        raise LayerInstallError(f"no layer build in {src} (cmake --build build --config Release)")
    dst.mkdir(parents=True, exist_ok=True)
    try:
        for f in (dll, js, src / f"{LAYER}.pdb"):
            if f.exists():
                shutil.copy2(f, dst / f.name)
    except PermissionError as e:
        raise LayerInstallError("the DLL is in use: close the game and try again") from e
    return dst / js.name


def outdated(src: Path | None = None, dst: Path | None = None) -> bool:
    """12.12: инжектираното копие е различно от слоя до Studio (нова версия): играта би ползвала старото."""
    s = Path(src or build_dir()) / f"{LAYER}.dll"
    d = Path(dst or install_dir()) / f"{LAYER}.dll"
    try:
        if s.stat().st_size != d.stat().st_size:
            return True
        return s.read_bytes() != d.read_bytes()
    except OSError:  # няма слой до Studio или няма копие (не е инжектиран): нищо за обновяване
        return False


def refresh_copy(src: Path | None = None, dst: Path | None = None) -> bool:
    """Обновява старото копие (без администратор: регистърът вече сочи към него). True = обновено;
    LayerInstallError, ако играта още държи DLL-а."""
    if not outdated(src, dst):
        return False
    copy_layer(src, dst)
    return True


@dataclass
class Status:
    entries: list[tuple[str, int]]
    target: Path

    @property
    def installed(self) -> bool:
        return any(v == 0 and Path(p) == self.target for p, v in self.entries)

    def text(self) -> str:
        if self.installed and len(self.entries) == 1:
            return f"{DISPLAY}: injected ({self.target.parent})"
        if not self.entries:
            return f"{DISPLAY}: not injected (games don't load it)"
        others = ", ".join(f"{p}{'' if v == 0 else ' (disabled)'}" for p, v in self.entries)
        return f"{DISPLAY}: registered from another place: {others}"


def status() -> Status:
    """Записите в HKLM и HKCU (след „Оптимизирай“ нашият може да е в HKCU)."""
    entries = registered(*reg_key("HKLM"))
    entries += [e for e in registered(*reg_key("HKCU")) if e not in entries]
    return Status(entries, (install_dir() / f"{LAYER}.json").resolve())


def elevated_command(frozen: bool | None = None) -> tuple[str, list[str], Path]:
    """Какво се пуска като администратор: (програма, първите аргументи, работна папка)."""
    from . import settings
    if settings.FROZEN if frozen is None else frozen:
        # exe: самото то с --layer-install (gui.main го пренасочва към main() тук). 12.12: settings.exe_path, не
        # sys.executable (в Nuitka той е несъществуващ python.exe)
        exe = settings.exe_path()
        return str(exe), ["--layer-install"], exe.parent
    exe = sys.executable.replace("pythonw.exe", "python.exe")
    return exe, ["-m", "pracing_mr.layer_install"], settings.app_dir() / "studio"


def run_elevated(args: list[str]) -> int:
    """python -m pracing_mr.layer_install <args> като администратор (UAC); чака и връща кода.

    Прозорецът е скрит, затова грешката на админ процеса се пише във файл (--log) и се вдига тук."""
    import ctypes
    import tempfile
    from ctypes import wintypes

    class SEI(ctypes.Structure):
        _fields_ = [("cbSize", wintypes.DWORD), ("fMask", ctypes.c_ulong), ("hwnd", wintypes.HWND),
                    ("lpVerb", wintypes.LPCWSTR), ("lpFile", wintypes.LPCWSTR), ("lpParameters", wintypes.LPCWSTR),
                    ("lpDirectory", wintypes.LPCWSTR), ("nShow", ctypes.c_int), ("hInstApp", wintypes.HINSTANCE),
                    ("lpIDList", ctypes.c_void_p), ("lpClass", wintypes.LPCWSTR), ("hkeyClass", wintypes.HKEY),
                    ("dwHotKey", wintypes.DWORD), ("hIcon", wintypes.HANDLE), ("hProcess", wintypes.HANDLE)]

    shell32 = ctypes.WinDLL("shell32", use_last_error=True)
    kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
    kernel32.WaitForSingleObject.argtypes = [wintypes.HANDLE, wintypes.DWORD]
    kernel32.GetExitCodeProcess.argtypes = [wintypes.HANDLE, ctypes.POINTER(wintypes.DWORD)]
    kernel32.CloseHandle.argtypes = [wintypes.HANDLE]

    log = Path(tempfile.gettempdir()) / f"pracingxr_install_{__import__('os').getpid()}.log"
    log.unlink(missing_ok=True)
    exe, first, folder = elevated_command()
    params = subprocess.list2cmdline([*first, "--log", str(log), *args])
    sei = SEI(cbSize=ctypes.sizeof(SEI), fMask=0x40, lpVerb="runas", lpFile=exe, lpParameters=params,
              lpDirectory=str(folder), nShow=0)  # 0x40 = SEE_MASK_NOCLOSEPROCESS; скрит прозорец
    if not shell32.ShellExecuteExW(ctypes.byref(sei)):
        err = ctypes.get_last_error()
        if err == 1223:  # ERROR_CANCELLED: отказ в UAC
            raise LayerInstallError("declined in the Windows prompt (UAC)")
        raise LayerInstallError(f"ShellExecuteEx failed ({err})")
    kernel32.WaitForSingleObject(sei.hProcess, 60000)
    code = wintypes.DWORD()
    kernel32.GetExitCodeProcess(sei.hProcess, ctypes.byref(code))
    kernel32.CloseHandle(sei.hProcess)
    if code.value != 0:
        detail = log.read_text(encoding="utf-8", errors="replace").strip() if log.exists() else ""
        log.unlink(missing_ok=True)
        if code.value == 259:  # STILL_ACTIVE
            detail = detail or "the admin process did not finish in 60 s"
        raise LayerInstallError(detail.splitlines()[-1] if detail else
                                f"the admin process returned {code.value} without a log ({exe})")
    log.unlink(missing_ok=True)
    return 0


def place(manifest: Path, elevate=run_elevated) -> Status:
    """Записва слоя на най-доброто място спрямо другите слоеве (layer_order): в края на HKLM (UAC) или на HKCU
    (без администратор); записът в другия ключ се маха."""
    from . import layer_order
    if layer_order.best_hive(layer_order.chain()) == "HKCU":
        register(manifest, *reg_key("HKCU"))
        if registered(*reg_key("HKLM")) and elevate(["unregister"]) != 0:
            raise LayerInstallError("removing from the registry failed")
    else:
        if elevate(["register", str(manifest)]) != 0:
            raise LayerInstallError("writing to the registry failed")
        register(None, *reg_key("HKCU"))
    return status()


def inject(src: Path | None = None, elevate=run_elevated) -> Status:
    return place(copy_layer(src), elevate)


def optimize(elevate=run_elevated) -> Status:
    """„Оптимизирай“: същият манифест, записан наново на правилното място."""
    target = (install_dir() / f"{LAYER}.json").resolve()
    st = status()
    manifest = target if target.exists() else (Path(st.entries[0][0]) if st.entries else None)
    if manifest is None:
        raise LayerInstallError(f"{DISPLAY} is not injected")
    return place(manifest, elevate)


def remove(elevate=run_elevated) -> Status:
    if elevate(["unregister"]) != 0:
        raise LayerInstallError("removing from the registry failed")
    register(None, *reg_key("HKCU"))
    return status()


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=f"{DISPLAY}: register/unregister the OpenXR layer (needs admin)")
    ap.add_argument("--log", help="write errors here (the elevated window is hidden)")
    sub = ap.add_subparsers(dest="cmd", required=True)
    r = sub.add_parser("register")
    r.add_argument("manifest")
    sub.add_parser("unregister")
    a = ap.parse_args(argv)
    try:
        register(a.manifest if a.cmd == "register" else None)
    except Exception as e:  # noqa: BLE001 - всичко отива в лога, иначе Studio вижда само кода
        msg = f"ERROR: {type(e).__name__}: {e}"
        print(msg, file=sys.stderr)
        if a.log:
            import traceback
            Path(a.log).write_text(traceback.format_exc() + msg + "\n", encoding="utf-8")
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
