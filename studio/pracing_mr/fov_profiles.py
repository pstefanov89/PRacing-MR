"""Полето на играта: настройките (FovSettings) и профилите: вградени (препоръчан за Quest 3 и др.) + свои.

Свои се пазят в %LOCALAPPDATA%\\PRacing-MR\\fov_profiles.json; вградените не се трият.
Препоръчаният за Quest 3: удобството на очите е над спестените пиксели -> хоризонтално не се реже, само отгоре и
отдолу. Ако се реже хоризонтално: повече навън, навътре (стерео припокриването) малко или нищо.
10.12: каската е махната от Studio (профилът „Каска“ също); старите записи с нея се четат само с полето.
"""
from __future__ import annotations

import json
from dataclasses import asdict, dataclass, fields
from pathlib import Path


@dataclass
class FovSettings:
    """Всяка страна е половина от полето: 50 = цялата половина, 40 = отрязани 10 % от цялото поле."""
    crop_out: float = 50          # навън (към ухото)
    crop_in: float = 50           # навътре (към носа)
    crop_top: float = 50
    crop_bottom: float = 50
    color: tuple[int, int, int] = (0, 0, 0)  # рамката: където играта не рисува
    crop_h: int = 0               # остаряло (до 27.11: хоризонтално общо, %): чете се като навън = навътре = половината

    def __post_init__(self):
        self.color = tuple(int(c) for c in self.color)[:3]
        if self.crop_h:
            self.crop_out = self.crop_in = self.crop_h / 2   # 75 -> 37.5 и 37.5
            self.crop_h = 0


def from_dict(d: dict | None) -> FovSettings:
    names = {f.name for f in fields(FovSettings)}
    try:
        return FovSettings(**{k: v for k, v in (d or {}).items() if k in names})
    except (TypeError, ValueError):
        return FovSettings()


RECOMMENDED = "Quest 3 (recommended)"

BUILTIN: dict[str, FovSettings] = {
    RECOMMENDED: FovSettings(crop_out=50, crop_in=50, crop_top=40, crop_bottom=35),
    "Full view (no cut)": FovSettings(),
    "Max saving (slower PC)": FovSettings(crop_out=40, crop_in=48, crop_top=36, crop_bottom=30),
}


def profiles_path() -> Path:
    from .settings import data_dir
    return data_dir() / "fov_profiles.json"


class Profiles:
    def __init__(self, path: Path | None = None):
        self.path = Path(path) if path else profiles_path()
        self.custom: dict[str, FovSettings] = {}
        if self.path.exists():
            try:
                raw = json.loads(self.path.read_text(encoding="utf-8"))
                self.custom = {k: from_dict(v) for k, v in raw.items() if k not in BUILTIN}
            except (OSError, ValueError, TypeError, AttributeError):
                self.custom = {}

    def names(self) -> list[str]:
        return list(BUILTIN) + sorted(self.custom)

    def get(self, name: str) -> FovSettings:
        return from_dict(asdict(BUILTIN.get(name) or self.custom[name]))   # копие: промените не пипат профила

    def save(self, name: str, s: FovSettings) -> None:
        name = name.strip()
        if not name or name in BUILTIN:
            raise ValueError("a built-in profile has this name" if name else "empty name")
        self.custom[name] = from_dict(asdict(s))
        self._write()

    def delete(self, name: str) -> None:
        if name in BUILTIN:
            raise ValueError("built-in profiles can't be deleted")
        self.custom.pop(name, None)
        self._write()

    def _write(self) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.path.write_text(json.dumps({k: asdict(v) for k, v in self.custom.items()}, ensure_ascii=False, indent=1),
                             encoding="utf-8")

    def match(self, s: FovSettings) -> str | None:
        """Кой профил съвпада с текущите настройки (за показване в списъка)."""
        d = asdict(from_dict(asdict(s)))
        for n in self.names():
            if asdict(self.get(n)) == d:
                return n
        return None
