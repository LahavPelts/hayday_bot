"""Where things are on the farm (config/farm_layout.yaml)."""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path

from .geometry import Point
from .util import load_yaml


@dataclass(frozen=True)
class FieldBlock:
    name: str
    crop: str
    anchor: str                 # template name of a fixed landmark near the fields
    anchor_home: Point          # where the anchor's centre should sit on screen
    pan_from: Point             # empty ground to start camera pans from
    dismiss: Point              # offset from the anchor of empty ground that closes menus
    fields: tuple[Point, ...]   # offsets from the anchor, in drag order

    def field_points(self, anchor_at: Point) -> list[Point]:
        return [anchor_at + off for off in self.fields]

    def dismiss_point(self, anchor_at: Point) -> Point:
        return anchor_at + self.dismiss


@dataclass
class FarmLayout:
    field_blocks: dict[str, FieldBlock] = field(default_factory=dict)

    @classmethod
    def load(cls, path: str | Path) -> "FarmLayout":
        path = Path(path)
        raw = load_yaml(path) if path.exists() else {}
        return cls.from_dict(raw)

    @classmethod
    def from_dict(cls, raw: dict) -> "FarmLayout":
        blocks = {}
        for name, b in (raw.get("field_blocks") or {}).items():
            if not b.get("fields"):
                raise ValueError(f"field block {name!r} has no fields")
            blocks[name] = FieldBlock(
                name=name,
                crop=b["crop"],
                anchor=b["anchor"],
                anchor_home=Point.of(b["anchor_home"]),
                pan_from=Point.of(b.get("pan_from", [100, 600])),
                dismiss=Point.of(b.get("dismiss", [-250, 150])),
                fields=tuple(Point.of(f) for f in b["fields"]),
            )
        return cls(blocks)
