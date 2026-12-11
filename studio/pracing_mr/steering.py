"""Ъгъл на волана: сурова стойност на оста -> градуси. Забавянето за синхрон с камерата е в слоя."""
from __future__ import annotations

from dataclasses import dataclass


@dataclass
class SteeringCalibration:
    """Сурова стойност (напр. 0..65535) -> градуси. Нулата е средата на обхвата (10.12: без ръчно центриране и
    обратна посока: потребителят не ги ползва, базата си ги настройва). lock_deg е lock-to-lock (напр. 900).
    Положителен ъгъл = въртене надясно, ако raw расте надясно."""
    raw_min: float
    raw_max: float
    lock_deg: float

    def __post_init__(self):
        if self.raw_max <= self.raw_min:
            raise ValueError("raw_max must be > raw_min")
        if self.lock_deg <= 0:
            raise ValueError("lock_deg must be > 0")

    def to_degrees(self, raw: float) -> float:
        center = (self.raw_min + self.raw_max) / 2.0
        deg = (raw - center) * self.lock_deg / (self.raw_max - self.raw_min)
        half = self.lock_deg / 2.0
        return max(-half, min(half, deg))
