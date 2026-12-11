"""Ъгъл на волана: калибриране на оста, забавяне за синхрон с камерата,
оценка на закъснението."""
from __future__ import annotations

from bisect import bisect_right
from dataclasses import dataclass

import numpy as np


@dataclass
class SteeringCalibration:
    """Превръща сурова стойност на оста (напр. 0..65535) в градуси.

    center_raw -> 0 градуса. lock_deg е lock-to-lock (напр. 900).
    Положителен ъгъл = въртене надясно, ако raw расте надясно.
    """
    raw_min: float
    raw_max: float
    lock_deg: float
    center_raw: float | None = None

    def __post_init__(self):
        if self.raw_max <= self.raw_min:
            raise ValueError("raw_max must be > raw_min")
        if self.lock_deg <= 0:
            raise ValueError("lock_deg must be > 0")
        if self.center_raw is None:
            self.center_raw = (self.raw_min + self.raw_max) / 2.0

    @classmethod
    def from_samples(cls, samples, lock_deg: float, center_raw: float | None = None):
        """Калибриране от упор до упор: взима min/max от записаните стойности."""
        s = np.asarray(list(samples), dtype=float)
        if s.size < 2:
            raise ValueError("need at least 2 samples")
        return cls(float(s.min()), float(s.max()), lock_deg, center_raw)

    def to_degrees(self, raw: float) -> float:
        deg_per_raw = self.lock_deg / (self.raw_max - self.raw_min)
        deg = (raw - self.center_raw) * deg_per_raw
        half = self.lock_deg / 2.0
        return max(-half, min(half, deg))


class DelayLine:
    """История на ъгъла (време, стойност). angle_at(t) интерполира линейно.

    Рисуваме меша с ъгъла отпреди `delay` секунди, за да съвпадне със
    закъснелия кадър на камерата.
    """

    def __init__(self, max_age_s: float = 0.5):
        self.max_age_s = max_age_s
        self._t: list = []
        self._v: list = []

    def push(self, t: float, value: float) -> None:
        if self._t and t <= self._t[-1]:
            raise ValueError("timestamps must be strictly increasing")
        self._t.append(t)
        self._v.append(value)
        cutoff = t - self.max_age_s
        # пази поне един елемент преди cutoff за интерполация
        i = bisect_right(self._t, cutoff) - 1
        if i > 0:
            del self._t[:i]
            del self._v[:i]

    def angle_at(self, t: float) -> float:
        if not self._t:
            raise LookupError("empty delay line")
        if t <= self._t[0]:
            return self._v[0]
        if t >= self._t[-1]:
            return self._v[-1]
        i = bisect_right(self._t, t)
        t0, t1 = self._t[i - 1], self._t[i]
        v0, v1 = self._v[i - 1], self._v[i]
        a = (t - t0) / (t1 - t0)
        return v0 + a * (v1 - v0)

    def delayed(self, now: float, delay_s: float) -> float:
        return self.angle_at(now - delay_s)

    def __len__(self):
        return len(self._t)


def estimate_lag(reference, observed, dt: float, max_lag_s: float = 0.3) -> float:
    """Оценява с колко секунди `observed` изостава от `reference`.

    Кръстосана корелация с подпикселно уточняване (парабола).
    Положителен резултат = observed е закъсняло.
    """
    ref = np.asarray(reference, dtype=float)
    obs = np.asarray(observed, dtype=float)
    if ref.shape != obs.shape or ref.size < 8:
        raise ValueError("series must have equal length >= 8")
    ref = ref - ref.mean()
    obs = obs - obs.mean()
    max_k = int(round(max_lag_s / dt))
    ks = list(range(-max_k, max_k + 1))
    scores = []
    for k in ks:
        if k >= 0:
            a, b = ref[: ref.size - k], obs[k:]
        else:
            a, b = ref[-k:], obs[: obs.size + k]
        n = min(a.size, b.size)
        a, b = a[:n], b[:n]
        denom = np.linalg.norm(a) * np.linalg.norm(b)
        scores.append(float(np.dot(a, b) / denom) if denom > 0 else 0.0)
    i = int(np.argmax(scores))
    shift = float(ks[i])
    if 0 < i < len(scores) - 1:
        y0, y1, y2 = scores[i - 1], scores[i], scores[i + 1]
        denom = y0 - 2 * y1 + y2
        if abs(denom) > 1e-12:
            shift += 0.5 * (y0 - y2) / denom
    return shift * dt
