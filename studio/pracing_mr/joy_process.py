"""Четенето на контролерите (winmm) в отделен процес.

30.12: Studio падаше с повредена памет (0xc0000374), най-често при пускане и спиране на игра. Записите сочат dinput.dll,
която winmm зарежда. Заключването от 29.12 (едно викане наведнъж) не помогна, затова Studio вече не я зарежда: чете я
помощният процес. Ако той падне, Studio го пуска пак, а дотогава воланът стои на последния си ъгъл.

Studio и помощникът говорят през споделена памет (Block): Studio казва кои устройства му трябват и кога да се обнови
списъкът, помощникът пише състоянието. Същите методи като joystick.WinMM, така че двигателят не вижда разлика.
"""
from __future__ import annotations

import ctypes
import mmap
import os
import subprocess
import sys
import threading
import time
from pathlib import Path

from .joystick import JOYCAPSW, JOYINFOEX, WinMM

ARG = "--controllers"
MAX_DEVICES = 16
U32 = ctypes.c_uint32


class Slot(ctypes.Structure):
    _fields_ = [("seq", U32), ("plugged", U32), ("caps", JOYCAPSW), ("info", JOYINFOEX)]


class Block(ctypes.Structure):
    _fields_ = [("refresh", U32), ("refreshed", U32), ("beat", U32), ("wanted", U32 * MAX_DEVICES),
                ("slots", Slot * MAX_DEVICES)]


class Reader:
    """Работата на помощника: step() чете поисканите устройства, при заявка обновява целия списък."""

    WANTED_S = 1.0   # устройство, което Studio не е питало толкова време, не се чете
    LOST_S = 0.5     # откачено: колко често се пробва пак (всеки опит кара Windows да търси устройства)

    def __init__(self, block: Block, api, clock=time.perf_counter):
        self.block, self.api, self.clock = block, api, clock
        self._seen = [0] * MAX_DEVICES
        self._until = [0.0] * MAX_DEVICES
        self._retry = [0.0] * MAX_DEVICES
        for s in block.slots:       # предишният помощник може да е паднал по средата на запис
            s.seq += s.seq & 1
        self.refresh()

    def _write(self, i: int, caps, info) -> None:
        s = self.block.slots[i]
        s.seq += 1
        if caps is not None:
            s.caps = caps
        if info is not None:
            s.info = info
        s.plugged = info is not None
        s.seq += 1
        self.block.beat += 1

    def refresh(self) -> None:
        ask = self.block.refresh
        for i in range(min(MAX_DEVICES, self.api.num_devs())):
            caps = self.api.caps(i)
            self._write(i, caps, self.api.pos(i) if caps is not None else None)
        self.block.refreshed = ask

    def step(self) -> None:
        now = self.clock()
        if self.block.refresh != self.block.refreshed:
            self.refresh()
        for i in range(MAX_DEVICES):
            if self.block.wanted[i] != self._seen[i]:
                self._seen[i] = self.block.wanted[i]
                self._until[i] = now + self.WANTED_S
            if now < self._until[i] and now >= self._retry[i]:
                info = self.api.pos(i)
                self._write(i, None, info)
                self._retry[i] = 0.0 if info is not None else now + self.LOST_S
        self.block.beat += 1


def _exit_with(parent_pid: int) -> None:
    """Помощникът не остава сам: иначе държи exe-то и обновяването не може да го смени."""
    k = ctypes.WinDLL("kernel32")
    k.OpenProcess.restype = ctypes.c_void_p
    k.WaitForSingleObject.argtypes = [ctypes.c_void_p, U32]
    h = k.OpenProcess(0x00100000, False, parent_pid)   # SYNCHRONIZE
    if h:
        k.WaitForSingleObject(h, 0xFFFFFFFF)
    os._exit(0)


def _full_speed() -> None:
    """Процес без прозорец: Windows 11 да не го забавя (EcoQoS) и да пази 1 мс сън."""
    ctypes.WinDLL("winmm").timeBeginPeriod(1)
    state = (U32 * 3)(1, 1 | 4, 0)      # версия; EXECUTION_SPEED | IGNORE_TIMER_RESOLUTION; изключени
    k = ctypes.WinDLL("kernel32")
    k.GetCurrentProcess.restype = ctypes.c_void_p
    k.SetProcessInformation.argtypes = [ctypes.c_void_p, ctypes.c_int, ctypes.c_void_p, U32]
    k.SetProcessInformation(k.GetCurrentProcess(), 4, ctypes.byref(state), ctypes.sizeof(state))


def main(args: list[str]) -> int:
    name, parent = args[0], int(args[1])
    threading.Thread(target=_exit_with, args=(parent,), daemon=True).start()
    _full_speed()
    mem = mmap.mmap(-1, ctypes.sizeof(Block), tagname=name)
    reader = Reader(Block.from_buffer(mem), WinMM())
    while True:
        reader.step()
        time.sleep(0.001)


def command() -> list[str]:
    from . import settings
    if settings.FROZEN:
        return [str(settings.exe_path()), ARG]
    return [sys.executable, "-m", "pracing_mr.joy_process"]


class ControllerProcess:
    """Страната на Studio: пуска помощника, пази го жив и чете от паметта. Методите са като на WinMM."""

    REFRESH_WAIT_S = 3.0
    HUNG_S = 15.0
    CHECK_S = 0.1

    _count = 0

    def __init__(self, cmd: list[str] | None = None, log: Path | None = None, clock=time.perf_counter):
        ControllerProcess._count += 1
        self.name = f"PRacingMR.Controllers.{os.getpid()}.{ControllerProcess._count}"
        self._mem = mmap.mmap(-1, ctypes.sizeof(Block), tagname=self.name)
        self.block = Block.from_buffer(self._mem)
        self.cmd = cmd or command()
        self.log = log
        self.clock = clock
        self.restarts = 0
        self.proc: subprocess.Popen | None = None
        self._closed = False
        self._lock = threading.Lock()
        self._last: list[tuple] = [(0, JOYCAPSW(), JOYINFOEX())] * MAX_DEVICES
        self._check_t = self._beat_t = self._start_t = clock()
        self._beat = 0
        self._wait_s = 0.0
        self._names: dict = {}
        self._spawn()

    # --- процесът ---

    def _spawn(self) -> None:
        env = dict(os.environ)
        if self.cmd[0] == sys.executable:
            env["PYTHONPATH"] = os.pathsep.join(filter(None, [str(Path(__file__).parents[1]), env.get("PYTHONPATH")]))
        self._start_t = self._beat_t = self.clock()
        try:
            self.proc = subprocess.Popen([*self.cmd, self.name, str(os.getpid())], env=env,
                                         creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
                                         stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        except OSError as e:
            self.proc = None
            self._note(f"could not start: {e}")

    def _note(self, text: str) -> None:
        if self.log is None:
            return
        try:
            mode = "a" if self.log.exists() and self.log.stat().st_size < 100_000 else "w"
            with open(self.log, mode, encoding="utf-8") as f:
                f.write(f"{time.strftime('%Y-%m-%d %H:%M:%S')} controllers: {text}\n")
        except OSError:
            pass

    def _keep_alive(self) -> None:
        now = self.clock()
        if now - self._check_t < self.CHECK_S or not self._lock.acquire(blocking=False):
            return
        try:
            self._check_t = now
            if self._closed:
                return
            if self.block.beat != self._beat:
                self._beat, self._beat_t = self.block.beat, now
            code = self.proc.poll() if self.proc else -1
            if code is None and now - self._beat_t > self.HUNG_S:
                self.proc.kill()
                code = self.proc.wait(2)
                self._note("not answering")
            if code is None or now - self._start_t < self._wait_s:
                return
            # пада веднага след пускане: все по-рядко, до 10 s; иначе се пуска на момента
            self._wait_s = min(10.0, max(0.5, self._wait_s * 2)) if now - self._start_t < 5 else 0.0
            self.restarts += 1
            self._note(f"stopped (code 0x{code & 0xFFFFFFFF:08x}), started again")
            self._spawn()
        finally:
            self._lock.release()

    def close(self) -> None:
        with self._lock:
            self._closed = True
            if self.proc and self.proc.poll() is None:
                self.proc.kill()
                self.proc.wait(2)

    # --- като WinMM ---

    def _slot(self, i: int) -> tuple:
        s = self.block.slots[i]
        for _ in range(50):
            seq = s.seq
            if seq & 1:
                continue
            got = (s.plugged, JOYCAPSW.from_buffer_copy(s.caps), JOYINFOEX.from_buffer_copy(s.info))
            if s.seq == seq:
                self._last[i] = got
                break
        return self._last[i]

    def num_devs(self) -> int:
        """Вика се само при ново търсене на устройства: чака помощника да обнови списъка."""
        self.block.refresh = ask = (self.block.refresh + 1) & 0xFFFFFFFF
        end = self.clock() + self.REFRESH_WAIT_S
        while not self._closed and self.block.refreshed < ask and self.clock() < end:
            self._keep_alive()
            time.sleep(0.002)
        return MAX_DEVICES

    def caps(self, joy_id: int) -> JOYCAPSW | None:
        plugged, caps, _ = self._slot(joy_id)
        return caps if plugged else None

    def pos(self, joy_id: int) -> JOYINFOEX | None:
        self._keep_alive()
        self.block.wanted[joy_id] = (self.block.wanted[joy_id] + 1) & 0xFFFFFFFF
        plugged, _, info = self._slot(joy_id)
        return info if plugged else None

    oem_name = staticmethod(WinMM.oem_name)


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
