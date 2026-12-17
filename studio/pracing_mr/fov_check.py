"""Дали полето на играта вече е отрязано от друга програма (тогава в Studio не се реже още веднъж).

Слоят пише fov_state.ini (fov_crop.h FormatFovState): лявото око, три пъти, ъгли в радиани (ляво, дясно, горе, долу):
  runtime = какво дава runtime-ът: по-малко от пълното поле на очилата = Virtual Desktop (FOV Tangent);
  given   = какво дадохме ние на играта (нашето рязане от fov.ini);
  game    = какво реално рисува играта: по-малко от given = слой над нас (напр. OpenXR Toolkit) или самата игра.
"""
from __future__ import annotations

import math
from pathlib import Path

from . import settings
from .ini import ini_lines

# Пълното поле на Quest 3 през VDXR (лявото око; display_fov.ini, 27.11): 54° навън, 40° навътре, 44° горе, 55° долу
QUEST3_LEFT = (-0.942478, 0.698132, 0.767945, -0.959931)
TOL = 0.97          # по-малко от 97 % от тангентите = отрязано


def state_path() -> Path:
    return settings.data_dir() / "fov_state.ini"


def parse_state(text: str) -> dict | None:
    try:
        p = ini_lines(text, "fov_state").split()
        if len(p) < 15 or (p[0], p[5], p[10]) != ("runtime", "given", "game"):
            return None
        return {k: tuple(float(v) for v in p[i + 1:i + 5]) for k, i in (("runtime", 0), ("given", 5), ("game", 10))}
    except ValueError:
        return None


def load_state(path: Path | None = None) -> dict | None:
    try:
        return parse_state(Path(path or state_path()).read_text(encoding="ascii"))
    except OSError:
        return None


def narrower(a, b, tol: float = TOL) -> bool:
    """Полето a е видимо по-тясно от b (поне една страна под tol от тангента)."""
    return any(abs(math.tan(x)) < tol * abs(math.tan(y)) for x, y in zip(a, b))


def toolkit_cuts() -> list[str]:
    """Игрите, за които OpenXR Toolkit реже полето ("AcEvo: горе 98 %, долу 97 %"); само ако слоят му е включен."""
    import sys
    if sys.platform != "win32":
        return []
    from . import layer_order
    try:
        if not any("TOOLKIT" in l.name.upper() for l in layer_order.chain()):
            return []
        import winreg
        out = []
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, r"Software\OpenXR_Toolkit") as root:
            i = 0
            while True:
                try:
                    app = winreg.EnumKey(root, i)
                except OSError:
                    break
                i += 1
                parts = []
                with winreg.OpenKey(root, app) as k:
                    for key, label in (("fov_up", "top"), ("fov_down", "bottom"), ("fov_ll", "left"), ("fov_rr", "right")):
                        try:
                            v = int(winreg.QueryValueEx(k, key)[0])
                        except OSError:
                            continue
                        if v < 100:
                            parts.append(f"{label} {v} %")
                if parts:
                    out.append(f"{app}: " + ", ".join(parts))
        return out
    except OSError:
        return []


def who_cut(state: dict | None, full=QUEST3_LEFT, toolkit: list[str] | None = None) -> list[str]:
    """Кой друг е рязал полето (празно = никой, тогава режи тук)."""
    if not state:
        return []
    out = []
    if full is not None and narrower(state["runtime"], full):
        out.append("Virtual Desktop (FOV Tangent)")
    if narrower(state["game"], state["given"]):
        tk = toolkit_cuts() if toolkit is None else toolkit
        out.append(f"OpenXR Toolkit ({'; '.join(tk)})" if tk else "another program or a game setting")
    return out


def message(state: dict | None, **kw) -> str:
    who = who_cut(state, **kw)
    if not who:
        return ""
    return ("The field of view is already cut by " + " and ".join(who) + ". Cut it in one place only: set it to "
            "100 % there or don't cut here.")
