"""Действия на слоя в играта: клавиши (bindings.txt, чете ги слоят) и бутони от волана/бутон бокса (чете ги Studio
и праща натиснатите действия в споделената памет, ShmBlock.actions). Огледало на layer/include/pracing/actions.h:
редът на ACTIONS е номерът на бита.
"""
from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

HEADER = "pracing-bindings"
VERSION = 1

# (име, описание, клавиш по подразбиране) — в реда на enum Action в actions.h
ACTIONS = [
    ("wheel_toggle", "Show / hide the wheel", "ctrl+alt+M"),
    ("wheel_place", "Place the wheel (hands on it at 9 and 3)", "ctrl+alt+C"),
    ("move_left", "Wheel left", "ctrl+alt+Left"),
    ("move_right", "Wheel right", "ctrl+alt+Right"),
    ("move_up", "Wheel up", "ctrl+alt+Up"),
    ("move_down", "Wheel down", "ctrl+alt+Down"),
    ("move_toward", "Wheel closer", "ctrl+alt+PageUp"),
    ("move_away", "Wheel farther", "ctrl+alt+PageDown"),
    ("tilt_up", "Tilt up", "ctrl+alt+Home"),
    ("tilt_down", "Tilt down", "ctrl+alt+End"),
    ("yaw_left", "Turn left", "ctrl+alt+Insert"),
    ("yaw_right", "Turn right", "ctrl+alt+Delete"),
    ("reload", "Reload the model", "ctrl+alt+R"),
    ("hands_toggle", "Show / hide hands", "ctrl+alt+H"),
    ("hands_margin_less", "Hand margin −", "ctrl+alt+["),
    ("hands_margin_more", "Hand margin +", "ctrl+alt+]"),
    ("hands_mode", "Hands: real / silhouette", "ctrl+alt+V"),
    ("pause", "Pause the whole layer", "ctrl+alt+P"),
    ("border", "Black border on / off", "ctrl+alt+B"),
    # 10.12: накрая (номерът на бита на старите не се мени); воланът при седалката, като рецентрирането в играта
    ("recenter", "Recenter: wheel back to your seat", "ctrl+alt+Space"),
]
NAMES = [a[0] for a in ACTIONS]
DEFAULTS = {a[0]: a[2] for a in ACTIONS}
assert len(ACTIONS) <= 32

KEY_NAMES = ([chr(c) for c in range(ord("A"), ord("Z") + 1)] + [str(d) for d in range(10)] +
             [f"F{i}" for i in range(1, 13)] +
             ["Left", "Right", "Up", "Down", "PageUp", "PageDown", "Home", "End", "Insert", "Delete", "Space",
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
    lines = [f"{HEADER} {VERSION}"]
    lines += [f"{name} {keys.get(name, DEFAULTS[name])}" for name in NAMES]
    return "\n".join(lines) + "\n"


def parse_bindings(text: str) -> dict[str, str]:
    parts = text.split()
    if len(parts) < 2 or parts[0] != HEADER or parts[1] != str(VERSION) or len(parts) % 2:
        raise ValueError("not a pracing-bindings v1 file")
    keys = dict(DEFAULTS)
    for name, combo in zip(parts[2::2], parts[3::2]):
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
        if dev is not None and (pressed.get(dev.id, 0) >> (b.button - 1)) & 1:
            mask |= 1 << i
    return mask
