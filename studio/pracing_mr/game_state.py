"""В колата ли е играчът: от телеметрията на играта (споделената ѝ памет). 10.12: воланът, ръцете и каската се
показват чак в колата, не на входния екран/менюто/зареждането.

in_car(): True (в колата), False (играта е там, но не си в колата), None (няма позната игра: слоят решава сам,
т.е. рисува както досега). Коя игра върви, се вижда от лога на слоя (тя го държи отворен; „instance for '...'“):
паметта на iRacing остава и след играта, а по време на зареждане казва „несвързан“ (10.12: воланът се виждаше на
зареждането), затова пусната позната игра без данни = „не си в колата“. Паметите се четат само за четене:
- iRacing: Local\\IRSDKMemMapFileName (irsdk), статус „свързан“ и променливата IsOnTrack;
- Automobilista 2: $pcars2$ (Project CARS 2 shared memory, трябва да е включена в настройките на играта), mGameState;
- Assetto Corsa: Local\\acpmf_graphics, status (LIVE/PAUSE = в колата). Паметта може да остане след играта: ако
  packetId не се мени над STALE_S и статусът е LIVE, се смята за „няма игра“.
Разборът е в чисти функции (parse_*) над read(offset, n) -> bytes, за тестовете.
"""
from __future__ import annotations

import struct
import sys
import time
from typing import Callable

Reader = Callable[[int, int], bytes]

# --- iRacing (irsdk_defines.h) ---
IRSDK_NAME = "Local\\IRSDKMemMapFileName"
IRSDK_CONNECTED = 1
IRSDK_HEADER = struct.Struct("<10i2i")      # ver, status, tickRate, sessionInfo*3, numVars, varHeaderOffset,
IRSDK_VARBUF = struct.Struct("<2i2i")       # numBuf, bufLen, pad[2]; varBuf: tickCount, bufOffset, pad[2]
IRSDK_VARBUF_AT = IRSDK_HEADER.size         # 48
IRSDK_MAX_BUFS = 4
IRSDK_VAR = struct.Struct("<3i?3x32s64s32s")  # type, offset, count, countAsTime, name, desc, unit (144 байта)
IRSDK_BOOL = 1


def parse_irsdk(read: Reader) -> bool | None:
    ver, status, _tick, _siu, _sil, _sio, num_vars, var_off, num_buf, _buf_len, _, _ = IRSDK_HEADER.unpack(
        read(0, IRSDK_HEADER.size))
    if not status & IRSDK_CONNECTED or not 1 <= num_buf <= IRSDK_MAX_BUFS or num_vars <= 0:
        return None
    bufs = [IRSDK_VARBUF.unpack(read(IRSDK_VARBUF_AT + i * IRSDK_VARBUF.size, IRSDK_VARBUF.size))
            for i in range(num_buf)]
    _tick, buf_off, _, _ = max(bufs, key=lambda b: b[0])  # най-новият буфер
    for i in range(num_vars):
        vtype, off, _count, _cat, name, _d, _u = IRSDK_VAR.unpack(read(var_off + i * IRSDK_VAR.size, IRSDK_VAR.size))
        if name.split(b"\0", 1)[0] == b"IsOnTrack":
            if vtype != IRSDK_BOOL:
                return None
            return read(buf_off + off, 1) != b"\0"
    return None


# --- Automobilista 2 (SharedMemory.h на Project CARS 2) ---
PCARS2_NAME = "$pcars2$"
PCARS2_EXITED = 0
PCARS2_IN_CAR = (2, 3, 4)  # INGAME_PLAYING, INGAME_PAUSED, INGAME_INMENU_TIME_TICKING


def parse_pcars2(read: Reader) -> bool | None:
    _ver, _build, game_state = struct.unpack("<3I", read(0, 12))
    if game_state == PCARS2_EXITED or game_state > 7:
        return None
    return game_state in PCARS2_IN_CAR


# --- Assetto Corsa (SPageFileGraphic) ---
AC_NAME = "Local\\acpmf_graphics"
AC_LIVE, AC_PAUSE = 2, 3
STALE_S = 3.0


class AcState:
    """AC пише packetId при всеки кадър; спрял packetId при LIVE = паметта е останала след играта."""

    def __init__(self):
        self._packet = None
        self._changed_t = 0.0

    def parse(self, read: Reader, now: float) -> bool | None:
        packet, status = struct.unpack("<2i", read(0, 8))
        if packet != self._packet:
            self._packet, self._changed_t = packet, now
        if status == AC_PAUSE:
            return True
        if status == AC_LIVE:
            return True if now - self._changed_t <= STALE_S else None
        return False if now - self._changed_t <= STALE_S else None


# --- Windows: отваряне на чужда споделена памет само за четене ---
class _View:
    def __init__(self, name: str):
        import ctypes
        from ctypes import wintypes
        self._ct = ctypes
        k32 = ctypes.WinDLL("kernel32", use_last_error=True)
        k32.OpenFileMappingW.restype = wintypes.HANDLE
        k32.OpenFileMappingW.argtypes = [wintypes.DWORD, wintypes.BOOL, wintypes.LPCWSTR]
        k32.MapViewOfFile.restype = ctypes.c_void_p
        k32.MapViewOfFile.argtypes = [wintypes.HANDLE, wintypes.DWORD, wintypes.DWORD, wintypes.DWORD, ctypes.c_size_t]
        k32.UnmapViewOfFile.argtypes = [ctypes.c_void_p]
        k32.CloseHandle.argtypes = [wintypes.HANDLE]

        class MBI(ctypes.Structure):
            _fields_ = [("BaseAddress", ctypes.c_void_p), ("AllocationBase", ctypes.c_void_p),
                        ("AllocationProtect", wintypes.DWORD), ("PartitionId", wintypes.WORD),
                        ("RegionSize", ctypes.c_size_t), ("State", wintypes.DWORD), ("Protect", wintypes.DWORD),
                        ("Type", wintypes.DWORD)]
        k32.VirtualQuery.argtypes = [ctypes.c_void_p, ctypes.POINTER(MBI), ctypes.c_size_t]
        self._k32 = k32
        self.handle = k32.OpenFileMappingW(4, False, name)  # FILE_MAP_READ
        self.ptr = k32.MapViewOfFile(self.handle, 4, 0, 0, 0) if self.handle else None
        self.size = 0
        if self.ptr:
            mbi = MBI()
            if k32.VirtualQuery(self.ptr, ctypes.byref(mbi), ctypes.sizeof(mbi)):
                self.size = mbi.RegionSize

    def ok(self) -> bool:
        return bool(self.ptr) and self.size > 0

    def read(self, offset: int, n: int) -> bytes:
        if offset < 0 or offset + n > self.size:
            raise ValueError("out of the mapping")
        return self._ct.string_at(self.ptr + offset, n)

    def close(self) -> None:
        if self.ptr:
            self._k32.UnmapViewOfFile(self.ptr)
        if self.handle:
            self._k32.CloseHandle(self.handle)
        self.ptr = self.handle = None


def game_of_app(app: str) -> str | None:
    """Името на приложението от лога на слоя -> коя телеметрия се чете."""
    a = app.lower()
    if "iracingsim" in a:
        return IRSDK_NAME
    if "assetto corsa" in a or a.startswith("acs"):
        return AC_NAME
    if "ams2" in a or "automobilista" in a:
        return PCARS2_NAME
    return None


def running_app() -> str | None:
    """Пуснатата игра със слоя: последното „instance for '...'“ в лога, ако слоят го държи отворен."""
    from . import settings
    if not settings.game_running():
        return None
    try:
        text = settings.layer_log_path().read_text(encoding="utf-8", errors="replace")
    except OSError:
        return None
    i = text.rfind("instance for '")
    if i < 0:
        return None
    j = text.find("'", i + 14)
    return text[i + 14:j] if j > 0 else None


class GameState:
    """Пуснатата игра (от лога на слоя) -> нейната телеметрия; паметта се отваря при нужда (нов опит през RETRY_S)."""
    RETRY_S = 2.0
    APP_S = 2.0  # колко често се гледа коя игра върви

    def __init__(self, opener=None, clock=time.perf_counter, app=running_app):
        self._open = opener or (_View if sys.platform == "win32" else None)
        self._app = app
        self._app_t = None
        self._game = None
        self.clock = clock
        self._views: dict[str, object] = {}
        self._next_try: dict[str, float] = {}
        self._ac = AcState()

    def _view(self, name: str, now: float):
        v = self._views.get(name)
        if v is not None:
            return v
        if self._open is None or now < self._next_try.get(name, 0.0):
            return None
        self._next_try[name] = now + self.RETRY_S
        v = self._open(name)
        if not v.ok():
            v.close()
            return None
        self._views[name] = v
        return v

    def _drop(self, name: str) -> None:
        v = self._views.pop(name, None)
        if v is not None:
            v.close()

    def in_car(self, now: float | None = None) -> bool | None:
        now = self.clock() if now is None else now
        if self._app_t is None or now - self._app_t >= self.APP_S:
            self._app_t = now
            app = self._app()
            self._game = game_of_app(app) if app else None
        name = self._game
        if name is None:
            return None  # няма пусната игра или Studio не я познава: слоят рисува по visible_mask
        v = self._view(name, now)
        if v is None:
            return False  # играта е пусната, телеметрията още я няма (зареждане)
        parse = {IRSDK_NAME: parse_irsdk, PCARS2_NAME: parse_pcars2,
                 AC_NAME: lambda r: self._ac.parse(r, now)}[name]
        try:
            state = parse(v.read)
        except (ValueError, struct.error):
            self._drop(name)
            return False
        return bool(state)  # None (несвързан, стари данни) при пусната игра = не си в колата

    def close(self) -> None:
        for name in list(self._views):
            self._drop(name)
