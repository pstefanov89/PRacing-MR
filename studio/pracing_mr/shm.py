"""Споделен блок между Python приложението и C++ OpenXR слоя.

Оформлението е огледално на layer/include/pracing/shm_layout.h.
Little-endian, 48 байта (версия 2):
  u32 magic 'PRM1' | u32 version | u32 seq | u32 flags |
  u64 timestamp_us | f32 angle_deg | f32 delay_ms | u64 visible_mask | u32 actions | u32 gear
  (gear: 26.12, беше резерв = 0: предавката на скоростния лост: 0 = никоя, 1..6, 7 = задна)
  (delay_ms: от 10.12 винаги 0, слоят не го ползва; остава, за да не се сменя форматът)
actions: битове на действията (bindings.ACTIONS), чиито бутони (волан/бутон бокс) са натиснати в момента.
Версия 1 (40 байта, без actions) не се чете: Studio и слоят трябва да са от една версия.
seq е seqlock: нечетно = записът е в ход, четецът повтаря.
"""
from __future__ import annotations

import mmap
import struct

MAGIC = 0x314D5250  # 'PRM1' little-endian
VERSION = 2
FORMAT = "<IIIIQffQII"
SIZE = struct.calcsize(FORMAT)
assert SIZE == 48

FLAG_IN_CAR = 1 << 0      # играчът е в колата (телеметрията на играта, game_state)
FLAG_GAME_KNOWN = 1 << 1  # Studio чете позната игра: без FLAG_IN_CAR слоят не рисува волана, ръцете и каската

# Име на споделената памет (Windows named mapping). Огледало на kShmName в shm_layout.h.
SHM_NAME = "PRacingMR.Shared.v1"
# Индекси на обекти във visible_mask. Огледало на kObj* в shm_layout.h.
OBJ_WHEEL = 0
OBJ_HANDS = 1
OBJ_SHIFTER = 2  # 26.12
OBJ_BUTTONBOX = 3  # 27.12
OBJ_LEGS = 4  # 27.12


def pack(seq: int, flags: int, timestamp_us: int, angle_deg: float,
         delay_ms: float, visible_mask: int, actions: int = 0, gear: int = 0) -> bytes:
    return struct.pack(FORMAT, MAGIC, VERSION, seq, flags,
                       timestamp_us, angle_deg, delay_ms, visible_mask, actions, gear)


def unpack(data: bytes) -> dict:
    if len(data) < SIZE:
        raise ValueError("buffer too small")
    magic, version, seq, flags, ts, angle, delay, mask, actions, gear = struct.unpack(FORMAT, data[:SIZE])
    if magic != MAGIC:
        raise ValueError("bad magic")
    if version != VERSION:
        raise ValueError(f"unsupported version {version}")
    return dict(seq=seq, flags=flags, timestamp_us=ts, angle_deg=angle,
                delay_ms=delay, visible_mask=mask, actions=actions, gear=gear)


class SharedBlock:
    """Писател/четец върху mmap. tagname=None -> анонимна памет (за тестове)."""

    def __init__(self, tagname: str | None = None):
        if tagname is None:
            self._mm = mmap.mmap(-1, SIZE)
        else:
            self._mm = mmap.mmap(-1, SIZE, tagname=tagname)  # Windows named mapping
        self._seq = 0
        self._mm[:SIZE] = pack(0, 0, 0, 0.0, 0.0, 0)

    def write(self, flags: int, timestamp_us: int, angle_deg: float,
              delay_ms: float, visible_mask: int, actions: int = 0, gear: int = 0) -> None:
        self._seq += 1  # нечетно: започва запис
        self._mm[:SIZE] = pack(self._seq, flags, timestamp_us, angle_deg, delay_ms, visible_mask, actions, gear)
        self._seq += 1  # четно: стабилно
        self._mm[8:12] = struct.pack("<I", self._seq)

    def read(self) -> dict:
        for _ in range(100):
            d = unpack(bytes(self._mm[:SIZE]))
            if d["seq"] % 2 == 0:
                return d
        raise RuntimeError("could not get a stable read")

    def close(self):
        self._mm.close()
