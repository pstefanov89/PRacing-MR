"""Споделен блок между Python приложението и C++ OpenXR слоя.

Оформлението е огледално на layer/include/wheelxr/shm_layout.h.
Little-endian, 40 байта:
  u32 magic 'WXR1' | u32 version | u32 seq | u32 flags |
  u64 timestamp_us | f32 angle_deg | f32 delay_ms | u64 visible_mask
seq е seqlock: нечетно = записът е в ход, четецът повтаря.
"""
from __future__ import annotations

import mmap
import struct

MAGIC = 0x31525857  # 'WXR1' little-endian
VERSION = 1
FORMAT = "<IIIIQffQ"
SIZE = struct.calcsize(FORMAT)
assert SIZE == 40

FLAG_IN_CAR = 1 << 0


def pack(seq: int, flags: int, timestamp_us: int, angle_deg: float,
         delay_ms: float, visible_mask: int) -> bytes:
    return struct.pack(FORMAT, MAGIC, VERSION, seq, flags,
                       timestamp_us, angle_deg, delay_ms, visible_mask)


def unpack(data: bytes) -> dict:
    if len(data) < SIZE:
        raise ValueError("buffer too small")
    magic, version, seq, flags, ts, angle, delay, mask = struct.unpack(FORMAT, data[:SIZE])
    if magic != MAGIC:
        raise ValueError("bad magic")
    if version != VERSION:
        raise ValueError(f"unsupported version {version}")
    return dict(seq=seq, flags=flags, timestamp_us=ts, angle_deg=angle,
                delay_ms=delay, visible_mask=mask)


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
              delay_ms: float, visible_mask: int) -> None:
        self._seq += 1  # нечетно: започва запис
        self._mm[:SIZE] = pack(self._seq, flags, timestamp_us, angle_deg, delay_ms, visible_mask)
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
