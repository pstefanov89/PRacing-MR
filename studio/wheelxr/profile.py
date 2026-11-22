"""Профил на сцената: обекти (волан, шифтър, ...), поза, видимост.

Позите са в STAGE пространство (метри, кватернион x,y,z,w).
"""
from __future__ import annotations

import json
import math
from dataclasses import dataclass, field, asdict
from pathlib import Path

SCHEMA_VERSION = 1
MAX_OBJECTS = 64  # ограничение от битовата маска на видимостта (u64)


class ProfileError(ValueError):
    pass


@dataclass
class Pose:
    position: tuple = (0.0, 0.0, 0.0)
    rotation: tuple = (0.0, 0.0, 0.0, 1.0)  # x, y, z, w

    def validate(self):
        if len(self.position) != 3 or not all(math.isfinite(v) for v in self.position):
            raise ProfileError("position must be 3 finite numbers")
        if len(self.rotation) != 4 or not all(math.isfinite(v) for v in self.rotation):
            raise ProfileError("rotation must be 4 finite numbers")
        n = math.sqrt(sum(v * v for v in self.rotation))
        if abs(n - 1.0) > 1e-3:
            raise ProfileError(f"rotation quaternion not normalized (norm={n:.4f})")


@dataclass
class SceneObject:
    id: str
    model: str                      # път до меш или име от библиотеката
    pose: Pose = field(default_factory=Pose)
    visible: bool = True
    edge_margin_mm: float = 4.0     # запас около ръба
    opacity: float = 1.0
    rotates_with_wheel: bool = False
    # ос на въртене (в локални координати на обекта), ако rotates_with_wheel
    axis: tuple = (0.0, 0.0, 1.0)

    def validate(self):
        if not self.id:
            raise ProfileError("object id is empty")
        self.pose.validate()
        if not 0.0 <= self.opacity <= 1.0:
            raise ProfileError("opacity must be in [0, 1]")
        if self.edge_margin_mm < 0:
            raise ProfileError("edge_margin_mm must be >= 0")
        if self.rotates_with_wheel and math.isclose(math.sqrt(sum(a * a for a in self.axis)), 0.0):
            raise ProfileError("axis must be non-zero")


@dataclass
class Profile:
    name: str = "default"
    objects: list = field(default_factory=list)
    schema_version: int = SCHEMA_VERSION

    def validate(self):
        if self.schema_version != SCHEMA_VERSION:
            raise ProfileError(f"unsupported schema_version {self.schema_version}")
        if len(self.objects) > MAX_OBJECTS:
            raise ProfileError(f"too many objects (max {MAX_OBJECTS})")
        ids = [o.id for o in self.objects]
        if len(set(ids)) != len(ids):
            raise ProfileError("duplicate object ids")
        for o in self.objects:
            o.validate()

    def get(self, object_id: str) -> SceneObject:
        for o in self.objects:
            if o.id == object_id:
                return o
        raise KeyError(object_id)

    def set_visible(self, object_id: str, visible: bool):
        self.get(object_id).visible = visible

    def toggle(self, object_id: str) -> bool:
        o = self.get(object_id)
        o.visible = not o.visible
        return o.visible

    def visible_mask(self) -> int:
        """Битова маска по индекс на обекта (bit i = objects[i].visible)."""
        mask = 0
        for i, o in enumerate(self.objects):
            if o.visible:
                mask |= 1 << i
        return mask

    def to_dict(self) -> dict:
        return asdict(self)

    @classmethod
    def from_dict(cls, d: dict) -> "Profile":
        try:
            objs = []
            for o in d.get("objects", []):
                pose = Pose(tuple(o["pose"]["position"]), tuple(o["pose"]["rotation"])) if "pose" in o else Pose()
                objs.append(SceneObject(
                    id=o["id"], model=o["model"], pose=pose,
                    visible=o.get("visible", True),
                    edge_margin_mm=o.get("edge_margin_mm", 4.0),
                    opacity=o.get("opacity", 1.0),
                    rotates_with_wheel=o.get("rotates_with_wheel", False),
                    axis=tuple(o.get("axis", (0.0, 0.0, 1.0))),
                ))
            p = cls(name=d.get("name", "default"), objects=objs,
                    schema_version=d.get("schema_version", SCHEMA_VERSION))
        except (KeyError, TypeError) as e:
            raise ProfileError(f"malformed profile: {e!r}") from e
        p.validate()
        return p

    def save(self, path) -> None:
        self.validate()
        Path(path).write_text(json.dumps(self.to_dict(), indent=2), encoding="utf-8")

    @classmethod
    def load(cls, path) -> "Profile":
        try:
            d = json.loads(Path(path).read_text(encoding="utf-8"))
        except json.JSONDecodeError as e:
            raise ProfileError(f"invalid JSON: {e}") from e
        return cls.from_dict(d)
