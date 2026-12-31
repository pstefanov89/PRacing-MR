"""Четене на оста на волана през Windows joystick API (winmm, без допълнителни пакети).

winmm вижда всички HID игрови контролери (бази, педали, бутонни кутии), до 16 устройства, 6 оси по 16 бита.
Имената идват от регистъра (OEMName по VID/PID), защото winmm дава само общо име.
API-то се подава отвън, за да се тества без хардуер (виж tests/test_joystick.py).
"""
from __future__ import annotations

import ctypes
import sys
import threading
from ctypes import wintypes
from dataclasses import dataclass

AXES = ("X", "Y", "Z", "R", "U", "V")
JOY_RETURNALL = 0xFF
JOYERR_NOERROR = 0


class JOYINFOEX(ctypes.Structure):
    _fields_ = [("dwSize", wintypes.DWORD), ("dwFlags", wintypes.DWORD),
                ("dwXpos", wintypes.DWORD), ("dwYpos", wintypes.DWORD), ("dwZpos", wintypes.DWORD),
                ("dwRpos", wintypes.DWORD), ("dwUpos", wintypes.DWORD), ("dwVpos", wintypes.DWORD),
                ("dwButtons", wintypes.DWORD), ("dwButtonNumber", wintypes.DWORD), ("dwPOV", wintypes.DWORD),
                ("dwReserved1", wintypes.DWORD), ("dwReserved2", wintypes.DWORD)]


class JOYCAPSW(ctypes.Structure):
    _fields_ = [("wMid", wintypes.WORD), ("wPid", wintypes.WORD), ("szPname", wintypes.WCHAR * 32),
                ("wXmin", wintypes.UINT), ("wXmax", wintypes.UINT), ("wYmin", wintypes.UINT),
                ("wYmax", wintypes.UINT), ("wZmin", wintypes.UINT), ("wZmax", wintypes.UINT),
                ("wNumButtons", wintypes.UINT), ("wPeriodMin", wintypes.UINT), ("wPeriodMax", wintypes.UINT),
                ("wRmin", wintypes.UINT), ("wRmax", wintypes.UINT), ("wUmin", wintypes.UINT),
                ("wUmax", wintypes.UINT), ("wVmin", wintypes.UINT), ("wVmax", wintypes.UINT),
                ("wCaps", wintypes.UINT), ("wMaxAxes", wintypes.UINT), ("wNumAxes", wintypes.UINT),
                ("wMaxButtons", wintypes.UINT), ("szRegKey", wintypes.WCHAR * 32),
                ("szOEMVxD", wintypes.WCHAR * 260)]


@dataclass
class Device:
    id: int
    name: str
    vid: int
    pid: int
    num_axes: int
    ranges: dict  # ос -> (min, max)


class WinMM:
    """Тънка обвивка над winmm; тестовете подават фалшив обект със същите методи.

    29.12 (краш на Studio, записите от 21.12 и 29.12): паметта се разваля в dinput.dll, докато joyGetPosEx обновява
    списъка с устройствата си. Викаха го едновременно двигателят и прозорецът; сега винаги е едно по едно.
    30.12: и така падна, затова Studio не го ползва направо, а през отделен процес (joy_process)"""

    _one = threading.Lock()   # общ за всички обекти: списъкът на dinput е един за процеса

    def __init__(self):
        self._dll = ctypes.WinDLL("winmm")
        self._dll.joyGetPosEx.argtypes = [wintypes.UINT, ctypes.POINTER(JOYINFOEX)]
        self._dll.joyGetDevCapsW.argtypes = [ctypes.c_size_t, ctypes.POINTER(JOYCAPSW), wintypes.UINT]

    def num_devs(self) -> int:
        with self._one:
            return int(self._dll.joyGetNumDevs())

    def caps(self, joy_id: int) -> JOYCAPSW | None:
        c = JOYCAPSW()
        with self._one:
            r = self._dll.joyGetDevCapsW(joy_id, ctypes.byref(c), ctypes.sizeof(c))
        return c if r == JOYERR_NOERROR else None

    def pos(self, joy_id: int) -> JOYINFOEX | None:
        info = JOYINFOEX()
        info.dwSize = ctypes.sizeof(info)
        info.dwFlags = JOY_RETURNALL
        with self._one:
            r = self._dll.joyGetPosEx(joy_id, ctypes.byref(info))
        return info if r == JOYERR_NOERROR else None

    @staticmethod
    def oem_name(vid: int, pid: int) -> str | None:
        import winreg

        key = (r"System\CurrentControlSet\Control\MediaProperties\PrivateProperties\Joystick\OEM"
               rf"\VID_{vid:04X}&PID_{pid:04X}")
        for root in (winreg.HKEY_CURRENT_USER, winreg.HKEY_LOCAL_MACHINE):
            try:
                with winreg.OpenKey(root, key) as k:
                    return str(winreg.QueryValueEx(k, "OEMName")[0])
            except OSError:
                continue
        return None


def default_api():
    if sys.platform != "win32":
        return None
    from . import settings
    from .joy_process import ControllerProcess
    return ControllerProcess(log=settings.data_dir() / "studio.log")


def list_devices(api=None) -> list[Device]:
    """Свързаните устройства (празен списък извън Windows)."""
    api = api or default_api()
    if api is None:
        return []
    out = []
    for i in range(api.num_devs()):
        caps = api.caps(i)
        if caps is None or api.pos(i) is None:  # няма свързано устройство на този номер
            continue
        name = api.oem_name(caps.wMid, caps.wPid) or caps.szPname or f"Joystick {i + 1}"
        ranges = {"X": (caps.wXmin, caps.wXmax), "Y": (caps.wYmin, caps.wYmax), "Z": (caps.wZmin, caps.wZmax),
                  "R": (caps.wRmin, caps.wRmax), "U": (caps.wUmin, caps.wUmax), "V": (caps.wVmin, caps.wVmax)}
        out.append(Device(i, name, caps.wMid, caps.wPid, caps.wNumAxes, ranges))
    return out


def find_device(devices: list[Device], name: str, device_id: int) -> Device | None:
    """Първо по име (номерата се сменят при презакачане), после по номер.
    Fanatec се вижда като два „FANATEC Wheel“ (id 0 и 1), а оста мърда само на единия: при няколко с едно име
    печели запазеният номер (преди винаги първият -> воланът стоеше на 0°)."""
    same = [d for d in devices if name and d.name == name]
    for d in same:
        if d.id == device_id:
            return d
    if same:
        return same[0]
    for d in devices:
        if d.id == device_id:
            return d
    return None


def find_wheel(devices: list[Device], name: str, device_id: int) -> Device | None:
    """Кое устройство върти волана. 27.12, тест с Fanatec: Windows показва три „FANATEC Wheel“, първото е без оси.
    - избрано: само със същото име (номерът се сменя при презакачане). Преди се взимаше и чуждо устройство със същия
      номер: педалите ставаха волан, а включената после база вече не се търсеше;
    - без избрано: никое (Studio предлага first_wheel)."""
    if not name:
        return None
    same = [d for d in devices if d.name == name]
    turns = [d for d in same if d.num_axes > 0] or same      # всички без оси: каквото човекът е избрал
    return next((d for d in turns if d.id == device_id), turns[0] if turns else None)


def first_wheel(devices: list[Device]) -> Device | None:
    """За нов потребител: първото с оси (обикновено е базата); само бутон бокс (без оси) не е волан."""
    return next((d for d in devices if d.num_axes > 0), None)


class JoystickSource:
    """Сурова стойност на една ос; None, ако устройството е откачено."""

    def __init__(self, device: Device, axis: str = "X", api=None):
        if axis not in AXES:
            raise ValueError(f"axis must be one of {AXES}")
        self.device = device
        self.axis = axis
        self.api = api or default_api()
        self.range = device.ranges.get(axis, (0, 65535))

    def read_raw(self) -> float | None:
        info = self.api.pos(self.device.id) if self.api else None
        if info is None:
            return None
        return float(getattr(info, f"dw{self.axis}pos"))

    def read_all(self) -> dict | None:
        info = self.api.pos(self.device.id) if self.api else None
        if info is None:
            return None
        return {a: float(getattr(info, f"dw{a}pos")) for a in AXES}
