"""Редът на OpenXR слоевете: дали PRacingXR е на правилното място и къде да отиде.

Loader-ът зарежда implicit слоевете от HKLM, после от HKCU, всеки ключ по реда на записите (проверено 27.11 с
истинския loader: VD, NextLevelFPS, PRACINGLAB от HKLM, после OFXRBridge от HKCU). Първият е най-близо до играта.

Правилата:
- слой, който пипа картината на играта (генератор на кадри, мащабиране, foveated, компенсация на движението),
  трябва да е НАД нас (по-близо до играта): ние рисуваме волана върху готовия кадър;
- слой, който дава разширение, което ползваме (XR_EXT_hand_tracking), трябва да е ПОД нас.
Записът се мести само за нашия слой: в края на HKLM или (ако такъв слой е в HKCU) в края на HKCU.
"""
from __future__ import annotations

import json
from dataclasses import dataclass, field
from pathlib import Path

from . import layer_install as li

# имена (главни букви), по които се познават слоевете, които пипат картината
IMAGE_MARKERS = ("OFXR", "FRAMEBRIDGE", "TOOLKIT", "QUAD_VIEWS", "FOVEATED", "FRAMEGEN", "FRAME_GEN", "FSR", "DLSS",
                 "UPSCAL", "MOTION_COMPENSATION", "XRNECKSAFER")
NEEDED_EXTENSIONS = {"XR_EXT_hand_tracking"}


@dataclass
class Layer:
    name: str
    manifest: str
    hive: str                                   # "HKLM" | "HKCU"
    extensions: tuple[str, ...] = field(default_factory=tuple)

    @property
    def ours(self) -> bool:
        return self.name in (li.LAYER, *li.OLD_LAYERS)

    @property
    def above_us(self) -> bool:
        """Трябва да е над нас (пипа картината)."""
        return not self.ours and any(m in self.name.upper() for m in IMAGE_MARKERS)

    @property
    def below_us(self) -> bool:
        """Трябва да е под нас (дава разширение, което ползваме)."""
        return not self.ours and bool(NEEDED_EXTENSIONS & set(self.extensions))


def read_manifest(path: str) -> tuple[str, tuple[str, ...]]:
    """(името на слоя, разширенията му); без четим манифест: името на файла."""
    try:
        d = json.loads(Path(path).read_text(encoding="utf-8-sig")).get("api_layer", {})
        exts = tuple(e.get("name", "") for e in d.get("instance_extensions", []) if isinstance(e, dict))
        return str(d.get("name") or Path(path).stem), exts
    except (OSError, ValueError, AttributeError):
        return Path(path).stem, ()


def _values(hive, key) -> list[tuple[str, int]]:
    import winreg
    out = []
    try:
        with winreg.OpenKey(hive, key, 0, winreg.KEY_READ) as k:
            i = 0
            while True:
                try:
                    name, value, _ = winreg.EnumValue(k, i)
                except OSError:
                    break
                out.append((name, int(value) if isinstance(value, int) else 1))
                i += 1
    except FileNotFoundError:
        pass
    return out


def chain() -> list[Layer]:
    """Включените implicit слоеве в реда на loader-а (първият е най-близо до играта)."""
    out = []
    for h in ("HKLM", "HKCU"):
        for path, value in _values(*li.reg_key(h)):
            if value != 0:
                continue
            name, exts = read_manifest(path)
            out.append(Layer(name, path, h, exts))
    return out


def needs_optimization(layers: list[Layer]) -> bool:
    ours = [i for i, l in enumerate(layers) if l.ours]
    if not ours:
        return False                            # не е инжектиран: това е друг бутон
    if len(ours) > 1:
        return True
    i = ours[0]
    return any(l.above_us for l in layers[i + 1:]) or any(l.below_us for l in layers[:i])


def best_hive(layers: list[Layer]) -> str:
    """Къде да е нашият запис (в края на ключа)."""
    return "HKCU" if any(l.above_us and l.hive == "HKCU" for l in layers) else "HKLM"
