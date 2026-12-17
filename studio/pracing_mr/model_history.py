"""Нов модел на волана като предложение: „Приложи“ го прави истински, „Назад“ го отказва или връща предишния.

Истинските файлове (wheel.obj, wheel_pose.ini) ги чете слоят в играта. Скан и „Генерирай модела“ пишат предложение
(wheel_new.obj, wheel_new_pose.ini; позата само при скан). Приложи: истинските отиват в wheel_prev.*, предложението
става истинско. Назад: ако има предложение, то се маха; иначе истинските и предишните си разменят местата (второ
натискане връща обратно). Местенето на позата (клавиши, раздел Позиция) пише направо в истинския файл, както досега.
"""
from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path


@dataclass
class ModelFiles:
    obj: Path
    pose: Path

    @property
    def new_obj(self) -> Path:
        return self.obj.with_name(self.obj.stem + "_new" + self.obj.suffix)

    @property
    def new_pose(self) -> Path:
        return self.pose.with_name(self.pose.stem.replace("wheel", "wheel_new", 1) + self.pose.suffix)

    @property
    def prev_obj(self) -> Path:
        return self.obj.with_name(self.obj.stem + "_prev" + self.obj.suffix)

    @property
    def prev_pose(self) -> Path:
        return self.pose.with_name(self.pose.stem.replace("wheel", "wheel_prev", 1) + self.pose.suffix)

    # --- състояние ---

    def has_new(self) -> bool:
        return self.new_obj.exists()

    def has_prev(self) -> bool:
        return self.prev_obj.exists()

    def preview_obj(self) -> Path:
        """Какво да се покаже за проверка: предложението, ако има, иначе истинският модел."""
        return self.new_obj if self.has_new() else self.obj

    def preview_pose(self) -> Path:
        return self.new_pose if self.has_new() and self.new_pose.exists() else self.pose

    # --- действия ---

    def apply(self) -> bool:
        """Предложението става истинско; истинското отива в prev. False, ако няма предложение."""
        if not self.has_new():
            return False
        _move(self.obj, self.prev_obj)
        if self.new_pose.exists():
            _copy(self.pose, self.prev_pose)
            _move(self.new_pose, self.pose)
        else:  # „Генерирай“: само мешът е нов, позата остава; prev пази позата за „Назад“
            _copy(self.pose, self.prev_pose)
        _move(self.new_obj, self.obj)
        return True

    def back(self) -> str:
        """'discarded' (махнато предложение), 'restored' (размяна с предишния) или '' (нищо за връщане)."""
        if self.has_new():
            self.new_obj.unlink()
            self.new_pose.unlink(missing_ok=True)
            return "discarded"
        if self.has_prev():
            _swap(self.obj, self.prev_obj)
            _swap(self.pose, self.prev_pose)
            return "restored"
        return ""


def _move(src: Path, dst: Path) -> None:
    if src.exists():
        os.replace(src, dst)
    else:
        dst.unlink(missing_ok=True)


def _copy(src: Path, dst: Path) -> None:
    if src.exists():
        dst.write_bytes(src.read_bytes())
    else:
        dst.unlink(missing_ok=True)


def _swap(a: Path, b: Path) -> None:
    tmp = a.with_name(a.name + ".swap")
    _move(a, tmp)
    _move(b, a)
    _move(tmp, b)


def default_files() -> ModelFiles:
    from . import settings
    return ModelFiles(settings.wheel_obj_path(), settings.wheel_pose_path())
