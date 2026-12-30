"""Действия на слоя в играта: клавиши (bindings.ini, чете ги слоят) и бутони от волана/бутон бокса (чете ги Studio
и праща натиснатите действия в споделената памет, ShmBlock.actions). Огледало на layer/include/pracing/actions.h:
редът на ACTIONS е номерът на бита.
"""
from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

from .ini import ini_lines, ini_text

SECTION = "bindings"

# (име, описание, клавиш по подразбиране) — в реда на enum Action в actions.h
ACTIONS = [
    ("wheel_toggle", "Show / hide the wheel", "ctrl+alt+M"),
    # 14.12: overlay в играта вместо клавишите за местене на волана и „Place the wheel“ (по ръцете)
    ("overlay", "Open / close the in-game overlay", "ctrl+F12"),
    ("menu_up", "Overlay: up", "ctrl+Up"),
    ("menu_down", "Overlay: down", "ctrl+Down"),
    ("menu_left", "Overlay: left / less", "ctrl+Left"),
    ("menu_right", "Overlay: right / more", "ctrl+Right"),
    ("menu_select", "Overlay: press (Save, Load, Recenter, ...)", "ctrl+Enter"),
    # 16.12: махнати reload, hands_margin_less/more, hands_mode (в overlay-а са) и border (рамката е сама)
    ("hands_toggle", "Show / hide hands", "ctrl+alt+H"),
    ("pause", "Pause the whole layer (compare with / without)", "ctrl+alt+P"),
    ("recenter", "Recenter: wheel back to your seat", "ctrl+alt+Space"),
    ("perf_toggle", "Show / hide performance (fps, CPU, GPU)", "ctrl+alt+F"),   # 24.12
    # 26.12: скоростният лост; новите са само накрая (редът е номерът на бита)
    ("shifter_toggle", "Show / hide the shifter", "ctrl+alt+G"),
    ("buttonbox_toggle", "Show / hide the button box", "ctrl+alt+B"),      # 27.12
    ("legs_toggle", "Show / hide my legs and pedals", "ctrl+alt+L"),
    ("legs_compare", "Compare the car seat with yours", "ctrl+alt+C"),
]
NAMES = [a[0] for a in ACTIONS]
# 16.12: стрелките на overlay-а не се показват в Controls (потребителят: само шум); клавишите им остават
# по подразбиране (Ctrl+стрелки, Ctrl+Enter) и в bindings.ini
HIDDEN = {"menu_up", "menu_down", "menu_left", "menu_right", "menu_select"}
DEFAULTS = {a[0]: a[2] for a in ACTIONS}
assert len(ACTIONS) <= 32

KEY_NAMES = ([chr(c) for c in range(ord("A"), ord("Z") + 1)] + [str(d) for d in range(10)] +
             [f"F{i}" for i in range(1, 13)] +
             ["Left", "Right", "Up", "Down", "PageUp", "PageDown", "Home", "End", "Insert", "Delete", "Space", "Enter",
              "[", "]", ";", "'", "\\", ",", ".", "/", "-", "="])


def normalize_combo(text: str) -> str:
    """Проверява клавиша и го връща в каноничния вид (както го пише C++); ValueError, ако е непознат."""
    if text == "none":
        return text
    ctrl = alt = False
    rest = text
    while True:
        if rest.startswith("ctrl+"):
            ctrl, rest = True, rest[5:]
        elif rest.startswith("alt+"):
            alt, rest = True, rest[4:]
        else:
            break
    if len(rest) == 1 and rest.isalpha():
        rest = rest.upper()
    if rest not in KEY_NAMES:
        raise ValueError(f"unknown key {rest!r}")
    return ("ctrl+" if ctrl else "") + ("alt+" if alt else "") + rest


def format_bindings(keys: dict[str, str]) -> str:
    return ini_text(SECTION, "".join(f"{name} {keys.get(name, DEFAULTS[name])}\n" for name in NAMES))


def parse_bindings(text: str) -> dict[str, str]:
    parts = ini_lines(text, SECTION).split()
    if len(parts) % 2:
        raise ValueError("a key needs one value")
    keys = dict(DEFAULTS)
    for name, combo in zip(parts[0::2], parts[1::2]):
        combo = normalize_combo(combo)
        if name in keys:
            keys[name] = combo
    return keys


def load(path: str | Path) -> dict[str, str]:
    try:
        return parse_bindings(Path(path).read_text(encoding="ascii"))
    except (OSError, ValueError):
        return dict(DEFAULTS)


def save(keys: dict[str, str], path: str | Path) -> None:
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".tmp")
    tmp.write_bytes(format_bindings(keys).encode("ascii"))
    tmp.replace(path)


@dataclass
class ButtonBinding:
    """Бутон на игрово устройство (волан, бутон бокс): името (номерата в Windows се сменят) и номер от 1."""
    device: str
    device_id: int
    button: int

    def label(self) -> str:
        return f"{self.device} #{self.button}"


def actions_mask(buttons: dict[str, ButtonBinding], pressed: dict[int, int], devices) -> int:
    """Битове на действията, чиито бутони са натиснати. pressed: номер на устройство (winmm) -> dwButtons."""
    from .joystick import find_device
    mask = 0
    for i, name in enumerate(NAMES):
        b = buttons.get(name)
        if not b or not 1 <= b.button <= 32:
            continue
        dev = find_device(devices, b.device, b.device_id)
        if dev is not None and dev.name == b.device and (pressed.get(dev.id, 0) >> (b.button - 1)) & 1:
            mask |= 1 << i
    return mask
