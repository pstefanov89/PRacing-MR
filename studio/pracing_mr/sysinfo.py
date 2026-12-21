"""19.12: какъв е компютърът и какво прави слоят - за доклада за бъг и за телеметрията (с разрешение).

Всичко е от регистъра на Windows и от лога на слоя: без външни програми, бързо, без нищо лично (име, пътища).
"""
from __future__ import annotations

import os
import platform
import re
import sys
from pathlib import Path

GPU_CLASS = r"SYSTEM\CurrentControlSet\Control\Class\{4d36e968-e325-11ce-bfc1-08002be10318}"


def _reg(path: str, name: str, root=None) -> str:
    if sys.platform != "win32":
        return ""
    import winreg
    try:
        with winreg.OpenKey(root or winreg.HKEY_LOCAL_MACHINE, path) as k:
            v, _ = winreg.QueryValueEx(k, name)
            return str(v).strip()
    except OSError:
        return ""


def gpus() -> list[str]:
    """Видеокартите (име, драйвер), без виртуалните (Virtual Desktop, Parsec и т.н. имат свои „адаптери“)."""
    if sys.platform != "win32":
        return []
    import winreg
    out = []
    try:
        with winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, GPU_CLASS) as cls:
            for i in range(32):
                try:
                    sub = winreg.EnumKey(cls, i)
                except OSError:
                    break
                if not sub.isdigit():
                    continue
                name = _reg(f"{GPU_CLASS}\\{sub}", "DriverDesc")
                if not name or re.search(r"virtual|basic display|parsec|remote|indirect", name, re.I):
                    continue
                ver = _reg(f"{GPU_CLASS}\\{sub}", "DriverVersion")
                item = f"{name} (driver {ver})" if ver else name
                if item not in out:
                    out.append(item)
    except OSError:
        pass
    return out


def ram_gb() -> int:
    if sys.platform != "win32":
        return 0
    import ctypes

    class MEMORYSTATUSEX(ctypes.Structure):
        _fields_ = [("dwLength", ctypes.c_ulong), ("dwMemoryLoad", ctypes.c_ulong),
                    ("ullTotalPhys", ctypes.c_ulonglong), ("ullAvailPhys", ctypes.c_ulonglong),
                    ("ullTotalPageFile", ctypes.c_ulonglong), ("ullAvailPageFile", ctypes.c_ulonglong),
                    ("ullTotalVirtual", ctypes.c_ulonglong), ("ullAvailVirtual", ctypes.c_ulonglong),
                    ("ullAvailExtendedVirtual", ctypes.c_ulonglong)]
    m = MEMORYSTATUSEX()
    m.dwLength = ctypes.sizeof(m)
    if not ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(m)):
        return 0
    return round(m.ullTotalPhys / 2**30)


def openxr_runtime() -> str:
    """Името на файла на активния OpenXR runtime (напр. virtualdesktop-openxr.json), без пътя."""
    path = _reg(r"SOFTWARE\Khronos\OpenXR\1", "ActiveRuntime")
    return Path(path).name if path else ""


def windows() -> str:
    build = _reg(r"SOFTWARE\Microsoft\Windows NT\CurrentVersion", "CurrentBuild")
    name = _reg(r"SOFTWARE\Microsoft\Windows NT\CurrentVersion", "ProductName")
    if build and int(build or 0) >= 22000:
        name = name.replace("Windows 10", "Windows 11")   # регистърът и на 11 пише „Windows 10“
    return f"{name} (build {build})" if name else platform.platform()


def cpu() -> str:
    return _reg(r"HARDWARE\DESCRIPTION\System\CentralProcessor\0", "ProcessorNameString") or platform.processor()


# --- от лога на слоя ---

_INSTANCE = re.compile(r"instance for '([^']{1,80})' \(engine '[^']*'\), graphics: (\w+)")
_SYSTEM = re.compile(r"system '([^']{1,80})'")
_COST = re.compile(r"our layer cost .*?GPU ([\d.]+) ms avg")
_RES = re.compile(r"ready: DXGI format \d+, (\d+)x(\d+) per eye")
# 21.12: видео паметта (слоят: vram.h FormatVram): картата, всички програми, играта, нашият слой
_VRAM = re.compile(r"vram: gpu (\d+) MB; peak in the car: (?:all programs (\d+) MB, )?game (\d+) MB, PRacing (\d+) MB")


def parse_vram(line: str) -> dict:
    """Ред „vram:“ -> числа в MB (без „всички програми“, ако броячите на Windows не са работили)."""
    m = _VRAM.search(line)
    if not m:
        return {}
    out = {"vram_gpu_mb": int(m.group(1)), "vram_game_mb": int(m.group(3)), "vram_pracing_mb": int(m.group(4))}
    if m.group(2) is not None:
        out["vram_all_mb"] = int(m.group(2))
    return out


def from_layer_logs(paths) -> dict:
    """Игрите (име -> графика), очилата, резолюцията, средното време на слоя ни на GPU и видео паметта
    (най-много в една сесия) от последните логове."""
    games: dict[str, str] = {}
    headset, res, costs = "", "", []
    vram: dict = {}
    for p in paths:
        try:
            text = Path(p).read_text(encoding="utf-8", errors="replace")
        except OSError:
            continue
        for m in _INSTANCE.finditer(text):
            games[m.group(1)] = m.group(2)
        if m := _SYSTEM.search(text):
            headset = m.group(1)
        if m := _RES.search(text):
            res = f"{m.group(1)}x{m.group(2)}"
        costs += [float(c) for c in _COST.findall(text)]
        for line in text.splitlines():
            v = parse_vram(line)
            if v.get("vram_game_mb", 0) >= vram.get("vram_game_mb", -1):
                vram = v
    out = {"games": games, "headset": headset, "eye_resolution": res}
    if costs:
        out["layer_gpu_ms"] = round(sum(costs) / len(costs), 2)
    out.update(vram)
    return out


def summary(version: str, log_paths=()) -> dict:
    """Кратко, за таблицата в доклада и за телеметрията (само текст и числа)."""
    logs = from_layer_logs(log_paths)
    out = {"studio": version, "windows": windows(), "cpu": cpu(), "ram_gb": ram_gb(),
           "gpu": "; ".join(gpus()), "openxr_runtime": openxr_runtime(), "headset": logs["headset"],
           "eye_resolution": logs["eye_resolution"]}
    for key in ("layer_gpu_ms", "vram_gpu_mb", "vram_all_mb", "vram_game_mb", "vram_pracing_mb"):
        if key in logs:
            out[key] = logs[key]
    return {k: v for k, v in out.items() if v not in ("", 0)}


# --- изчистване на лични неща ---

def scrub(text: str) -> str:
    """Пътищата с потребителското име (C:\\Users\\Ivan\\...) -> %USERPROFILE%; самото име -> <user>."""
    home = os.environ.get("USERPROFILE") or str(Path.home())
    user = os.environ.get("USERNAME") or Path(home).name
    for h in {home, home.replace("\\", "/"), home.replace("\\", "\\\\")}:
        if h:
            text = re.sub(re.escape(h), "%USERPROFILE%", text, flags=re.I)
    if user and len(user) >= 3:
        text = re.sub(rf"(?<![A-Za-z0-9]){re.escape(user)}(?![A-Za-z0-9])", "<user>", text, flags=re.I)
    return text
