"""Where things are on the farm (config/farm_layout.yaml).

Every entry is placed relative to a landmark: a template of something near it
that never moves. The bot finds the landmark, pans the camera until it sits at
`anchor_home`, then works out the positions from the saved offsets.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path

from .geometry import Point
from .util import load_yaml, parse_duration


@dataclass(frozen=True)
class Placed:
    name: str
    anchor: str                 # template name of a fixed landmark near it
    anchor_home: Point          # where the landmark's centre should sit on screen
    pan_from: Point             # empty ground to start camera pans from
    dismiss: Point              # offset from the landmark of empty ground that closes menus

    def at(self, anchor_at: Point, offset: Point) -> Point:
        return anchor_at + offset

    def dismiss_point(self, anchor_at: Point) -> Point:
        return anchor_at + self.dismiss


@dataclass(frozen=True)
class DragBlock(Placed):
    """Things worked by tapping one, then dragging a tool over all of them."""
    points: tuple[Point, ...] = ()      # offsets from the landmark, in drag order
    tools: tuple[str, ...] = ()         # menu templates to look for, in the order they're used
    labels: tuple[str, ...] = ()        # what each tool does, for stats and messages
    subject: str = ""                   # e.g. the crop or animal
    time: float | None = None           # seconds from the last tool to being ready again

    def points_at(self, anchor_at: Point) -> list[Point]:
        return [anchor_at + p for p in self.points]


@dataclass(frozen=True)
class FieldBlock(DragBlock):
    crop: str = "wheat"

    @property
    def fields(self) -> tuple[Point, ...]:
        return self.points

    def field_points(self, anchor_at: Point) -> list[Point]:
        return self.points_at(anchor_at)


@dataclass(frozen=True)
class AnimalPen(DragBlock):
    animal: str = "chicken"


@dataclass(frozen=True)
class Building(Placed):
    point: Point = Point(0, 0)          # offset from the landmark to tap the building
    make: tuple[str, ...] = ()          # products to keep queued, in order of preference
    queue: int = 2                      # how many to add each visit


def _placed(name: str, raw: dict) -> dict:
    return dict(
        name=name,
        anchor=raw["anchor"],
        anchor_home=Point.of(raw["anchor_home"]),
        pan_from=Point.of(raw.get("pan_from", [100, 600])),
        dismiss=Point.of(raw.get("dismiss", [-250, 150])),
    )


@dataclass
class FarmLayout:
    field_blocks: dict[str, FieldBlock] = field(default_factory=dict)
    animal_pens: dict[str, AnimalPen] = field(default_factory=dict)
    buildings: dict[str, Building] = field(default_factory=dict)

    @classmethod
    def load(cls, path: str | Path, data=None) -> "FarmLayout":
        path = Path(path)
        raw = load_yaml(path) if path.exists() else {}
        return cls.from_dict(raw, data)

    @classmethod
    def from_dict(cls, raw: dict, data=None) -> "FarmLayout":
        """`data` (a GameData) fills in grow times and animal feeds."""
        crops = getattr(data, "crops", {}) or {}
        animals = getattr(data, "animals", {}) or {}
        fields = {}
        for name, b in (raw.get("field_blocks") or {}).items():
            if not b.get("fields"):
                raise ValueError(f"field block {name!r} has no fields")
            crop = b["crop"]
            fields[name] = FieldBlock(
                **_placed(name, b),
                points=tuple(Point.of(p) for p in b["fields"]),
                tools=("tools/sickle", f"seeds/{crop}"),
                labels=("harvest", "plant"),
                subject=crop,
                time=crops[crop].time if crop in crops else None,
                crop=crop,
            )
        pens = {}
        for name, b in (raw.get("animal_pens") or {}).items():
            if not b.get("animals"):
                raise ValueError(f"animal pen {name!r} has no animals")
            animal = b.get("animal", name)
            info = animals.get(animal)
            feed = info.feed if info is not None else f"{animal}_feed"
            tools = tuple(b.get("tools") or ("tools/basket", f"feed/{feed}"))
            if len(tools) != 2:
                raise ValueError(f"animal pen {name!r}: tools must be [collect tool, feed]")
            time = parse_duration(b["time"]) if b.get("time") else (info.time if info is not None else None)
            pens[name] = AnimalPen(
                **_placed(name, b),
                points=tuple(Point.of(p) for p in b["animals"]),
                tools=tools,
                labels=("collect", "feed"),
                subject=name,
                time=time,
                animal=animal,
            )
        buildings = {}
        for name, b in (raw.get("buildings") or {}).items():
            if not b.get("make"):
                raise ValueError(f"building {name!r} has nothing to make")
            buildings[name] = Building(
                **_placed(name, b),
                point=Point.of(b.get("point", [0, 0])),
                make=tuple(b["make"]),
                queue=int(b.get("queue", 2)),
            )
        return cls(fields, pens, buildings)
