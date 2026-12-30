"""Двигател на студиото: чете оста на волана, калибрира и пише ъгъла в споделената памет за слоя.

Работи в отделна нишка (~250 Hz), независимо от GUI. step() е чиста стъпка за тестовете.
Часовникът е time.perf_counter: на Windows това е QPC, същият брояч, който слоят ползва за забавянето.
"""
from __future__ import annotations

import sys
import threading
import time
from dataclasses import dataclass

from . import bindings, game_state, joystick, shifter, shm
from .settings import StudioSettings
from .steering import SteeringCalibration


@dataclass
class EngineState:
    source: str = "none"  # име на устройството или "none"
    connected: bool = False
    raw: float | None = None
    angle_deg: float = 0.0
    rate_hz: float = 0.0
    writes: int = 0
    actions: int = 0  # битове на действията, чиито бутони са натиснати (bindings)
    gear: int = 0  # 26.12: предавката на скоростния лост (shifter.gear_of)
    in_car: bool | None = None  # от телеметрията на играта (game_state); None = няма позната игра


class Engine:
    def __init__(self, settings: StudioSettings, block: "shm.SharedBlock | None" = None, api=None,
                 clock=time.perf_counter, rate_hz: float = 250.0, game=None):
        self.settings = settings
        self.block = block
        self.api = api
        self.clock = clock
        self.rate_hz = rate_hz
        self.state = EngineState()
        self._lock = threading.Lock()
        self._source = None
        self._devices = []
        self._thread: threading.Thread | None = None
        self._stop = threading.Event()
        self._rate_t = clock()
        self._rate_n = 0
        self._retry_t = clock()
        self.game = game if game is not None else game_state.GameState(clock=clock)
        self._game_t = None
        self.reconfigure()

    # --- настройка ---

    def reconfigure(self) -> None:
        """Избира източника според настройките (вика се след промяна в GUI)."""
        st = self.settings.steering
        with self._lock:
            self._devices = joystick.list_devices(self.api) if self.api is not None else []
            dev = joystick.find_wheel(self._devices, st.device_name, st.device_id)
            self._source = joystick.JoystickSource(dev, st.axis, self.api) if dev else None
            self.state.source = dev.name if dev else "none"

    def calibration(self) -> SteeringCalibration:
        st = self.settings.steering
        lo, hi = self._source.range if self._source else (0, 65535)
        return SteeringCalibration(lo, hi, st.lock_deg)

    # --- работа ---

    def read_raw(self, now: float) -> float | None:
        src = self._source
        if src is None:
            return None
        return src.read_raw()

    GAME_POLL_S = 0.25  # колко често се пита играта дали си в колата
    RETRY_S = 2.0  # търсене на базата или друг избран уред, ако го няма (включен след Studio или откачен)

    def something_missing(self) -> bool:
        """29.12 (потребителят: „рецентърът не рецентрира“): бутоните на волана (PE GT2) се появяват секунда след базата, а
        уредите се четяха само докато няма база: действията им не стигаха до играта до Refresh."""
        want = {b.device for b in self.settings.button_bindings().values()} | {self.settings.shifter.device_name}
        have = {d.name for d in self._devices if self.api is not None and self.api.pos(d.id) is not None}
        return self.api is not None and bool(want - have - {""})

    def step(self, now: float | None = None) -> EngineState:
        now = self.clock() if now is None else now
        if now - self._retry_t >= self.RETRY_S and (not self.state.connected or self.something_missing()):
            self._retry_t = now
            self.reconfigure()  # извън _lock: reconfigure го взема сам
        with self._lock:
            raw = self.read_raw(now)
            s = self.state
            s.raw = raw
            s.connected = raw is not None
            if raw is not None:
                s.angle_deg = self.calibration().to_degrees(raw)
            mask = ((1 << shm.OBJ_WHEEL) if self.settings.wheel_visible else 0) | \
                   ((1 << shm.OBJ_HANDS) if self.settings.hands_visible else 0) | \
                   ((1 << shm.OBJ_SHIFTER) if self.settings.shifter.visible else 0) | \
                   ((1 << shm.OBJ_BUTTONBOX) if self.settings.buttonbox.visible else 0) | \
                   ((1 << shm.OBJ_LEGS) if self.settings.legs_visible else 0)
            s.gear = self.read_gear()
            s.actions = self.read_actions()
            if self._game_t is None or now - self._game_t >= self.GAME_POLL_S:
                self._game_t = now
                s.in_car = self.game.in_car(now)
            # 10.12: позната игра -> слоят показва волана, ръцете и каската само в колата (не в менюто/зареждането)
            flags = 0 if s.in_car is None else shm.FLAG_GAME_KNOWN | (shm.FLAG_IN_CAR if s.in_car else 0)
            if self.block is not None:
                self.block.write(flags, int(now * 1e6), s.angle_deg, 0.0, mask, s.actions, s.gear)  # delay_ms: не се ползва от 10.12
                s.writes += 1
            self._rate_n += 1
            if now - self._rate_t >= 1.0:
                s.rate_hz = self._rate_n / (now - self._rate_t)
                self._rate_t, self._rate_n = now, 0
            return s

    def read_buttons(self) -> dict[int, int]:
        """dwButtons на всички свързани устройства (номер в winmm -> битове), за запис на бутон в GUI."""
        if self.api is None:
            return {}
        out = {}
        for d in self._devices:
            info = self.api.pos(d.id)
            out[d.id] = int(info.dwButtons) if info is not None else 0
        return out

    def read_actions(self) -> int:
        """Действията, чиито бутони (волан, бутон бокс) са натиснати сега."""
        bb = self.settings.button_bindings()
        if not bb or self.api is None:
            return 0
        pressed = {}
        for b in bb.values():
            dev = joystick.find_device(self._devices, b.device, b.device_id)
            if dev is not None and dev.id not in pressed:
                info = self.api.pos(dev.id)
                pressed[dev.id] = int(info.dwButtons) if info is not None else 0
        return bindings.actions_mask(bb, pressed, self._devices)

    def read_gear(self) -> int:
        """Включената предавка; 0 = никоя, GEAR_NONE = няма избран (свързан) лост."""
        c = self.settings.shifter
        if self.api is None or not c.device_name:
            return shifter.GEAR_NONE
        dev = joystick.find_device(self._devices, c.device_name, c.device_id)
        info = self.api.pos(dev.id) if dev is not None and dev.name == c.device_name else None
        return shifter.gear_of(int(info.dwButtons), c.gears) if info is not None else shifter.GEAR_NONE

    def start(self) -> None:
        if self._thread:
            return
        self._stop.clear()
        self._thread = threading.Thread(target=self._run, name="pracing-engine", daemon=True)
        self._thread.start()

    def stop(self) -> None:
        self._stop.set()
        if self._thread:
            self._thread.join(timeout=2)
            self._thread = None

    def _run(self) -> None:
        period = 1.0 / self.rate_hz
        winmm = None
        if sys.platform == "win32":
            import ctypes

            winmm = ctypes.WinDLL("winmm")
            winmm.timeBeginPeriod(1)  # 1 мс сън вместо 15.6 мс
        try:
            nxt = self.clock()
            while not self._stop.is_set():
                self.step()
                nxt += period
                delay = nxt - self.clock()
                if delay > 0:
                    time.sleep(delay)
                else:
                    nxt = self.clock()
        finally:
            if winmm:
                winmm.timeEndPeriod(1)
