"""17.12: файловете с настройки са .ini (ini.py) вместо .txt. При старта Studio превръща старите .txt в .ini и ги
трие; непознатите и махнатите ключове (soft, recenter_auto, старите клавиши) не минават. Studio тръгва преди новия
слой (то го копира за играта), така че слоят чете само .ini.

Стар формат: първи ред „pracing-<вид> 1“, после „ключ стойности“ на ред; позата и седалката са само числа.
"""
from __future__ import annotations

from pathlib import Path

from . import bindings, fov, gaze, hands, layer_quality, placement
from .ini import ini_text

# име на файла (без разширение) -> (parse, format), за да останат само познатите ключове; другите се пренасят както са
_CLEAN = {
    "bindings": (bindings.parse_bindings, bindings.format_bindings),
    "fov": (fov.parse_crop, fov.format_crop),
    "gaze": (gaze.parse_gaze, gaze.format_gaze),
    "hands": (hands.parse_style, hands.format_style),
    "layer": (layer_quality.parse_quality, layer_quality.format_quality),
    "wheel_pose": (placement.parse_placement, placement.format_placement),
    "wheel_pose_saved": (placement.parse_placement, placement.format_placement),
    "wheel_prev_pose": (placement.parse_placement, placement.format_placement),
}
FILES = ("bindings", "display_fov", "fov", "fov_state", "gaze", "hands", "layer", "overlay", "seat", "wheel_pose",
         "wheel_pose_saved", "wheel_prev_pose")


def convert_legacy(text: str) -> str | None:
    """Стар .txt -> .ini текст; None, ако не е наш файл от версия 1."""
    lines = [line.strip() for line in text.splitlines() if line.strip()]
    head = lines[0].split() if lines else []
    if len(head) != 2 or not head[0].startswith("pracing-") or head[1] != "1":
        return None
    kind, body = head[0][len("pracing-"):], lines[1:]
    if kind in ("wheel-pose", "seat"):
        nums = " ".join(body).split()
        if kind == "seat" and len(nums) == 4:
            return ini_text("seat", f"position {' '.join(nums[:3])}\nyaw {nums[3]}\n")
        if kind == "wheel-pose" and len(nums) in (5, 6):
            scale = f"scale {nums[5]}\n" if len(nums) == 6 else ""
            return ini_text("wheel_pose", f"position {' '.join(nums[:3])}\nyaw {nums[3]}\npitch {nums[4]}\n{scale}")
        return None
    out = []
    for line in body:
        key, _, value = line.partition(" ")
        if kind == "fov" and key == "horizontal":      # до 27.11
            out += [f"outer {value}", f"inner {value}"]
        elif kind == "fov" and key == "vertical":      # до v0.9.2
            out += [f"up {value}", f"down {value}"]
        elif kind == "hands" and key == "mode" and value.strip() == "virtual":  # v0.4
            out.append("mode silhouette")
        else:
            out.append(line)
    section = {"fovstate": "fov_state"}.get(kind, kind)
    return ini_text(section, "\n".join(out))


def migrate(data_dir: Path) -> list[str]:
    """Всеки стар <име>.txt -> <име>.ini; .txt се трие. Връща имената на пренесените файлове.
    Ако .ini вече е по-нов (записан след .txt), .txt просто се трие. Счупен .txt остава както е."""
    done = []
    for name in FILES:
        src, dst = data_dir / f"{name}.txt", data_dir / f"{name}.ini"
        try:
            if not src.is_file():
                continue
            if dst.is_file() and dst.stat().st_mtime >= src.stat().st_mtime:
                src.unlink()
                continue
            text = convert_legacy(src.read_text(encoding="utf-8", errors="replace"))
            if text is None:
                continue
            if name in _CLEAN:
                parse, fmt = _CLEAN[name]
                try:
                    text = fmt(parse(text))
                except ValueError:
                    pass  # пренася се както е; слоят ще го прочете (или ще ползва подразбиращото се)
            tmp = dst.with_suffix(".tmp")
            tmp.write_bytes(text.encode("utf-8"))
            tmp.replace(dst)
            src.unlink()
            done.append(name)
        except OSError:
            continue
    return done
