"""Static game facts: crops, animals, products and recipes (from data/*.yaml)."""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path

from .util import load_yaml, parse_duration


@dataclass(frozen=True)
class Crop:
    name: str
    time: float
    yield_: int = 2
    seed_cost: int = 1
    # Colour range of the ripe crop in OpenCV HSV, ((h, s, v), (h, s, v)), if known.
    ripe_hsv: tuple[tuple[int, int, int], tuple[int, int, int]] | None = None

    @property
    def net_per_field(self) -> int:
        return self.yield_ - self.seed_cost


@dataclass(frozen=True)
class Animal:
    name: str
    feed: str
    produces: str
    time: float


@dataclass(frozen=True)
class Product:
    name: str
    building: str
    time: float
    makes: int = 1
    ingredients: dict[str, int] = field(default_factory=dict)


class UnknownItem(KeyError):
    pass


def _hsv_range(name: str, raw):
    if raw is None:
        return None
    try:
        lo, hi = raw
        lo, hi = tuple(int(x) for x in lo), tuple(int(x) for x in hi)
    except (TypeError, ValueError) as e:
        raise ValueError(f"{name}: ripe_hsv must be [[h, s, v], [h, s, v]]") from e
    if len(lo) != 3 or len(hi) != 3 or any(a > b for a, b in zip(lo, hi)):
        raise ValueError(f"{name}: ripe_hsv must be [[h, s, v], [h, s, v]] with low <= high")
    return lo, hi


class GameData:
    def __init__(self, crops: dict[str, Crop], animals: dict[str, Animal],
                 products: dict[str, Product]):
        self.crops = crops
        self.animals = animals
        self.products = products
        self.animal_for_good = {a.produces: a for a in animals.values()}

    @classmethod
    def load(cls, data_dir: str | Path) -> "GameData":
        data_dir = Path(data_dir)
        crops_raw = load_yaml(data_dir / "crops.yaml").get("crops", {})
        prod_raw = load_yaml(data_dir / "products.yaml")
        return cls.from_dicts(crops_raw, prod_raw.get("animals", {}), prod_raw.get("products", {}))

    @classmethod
    def from_dicts(cls, crops: dict, animals: dict, products: dict) -> "GameData":
        c = {n: Crop(n, parse_duration(v["time"]), int(v.get("yield", 2)), int(v.get("seed_cost", 1)),
                     _hsv_range(n, v.get("ripe_hsv")))
             for n, v in (crops or {}).items()}
        a = {n: Animal(n, v["feed"], v["produces"], parse_duration(v["time"]))
             for n, v in (animals or {}).items()}
        p = {n: Product(n, v["building"], parse_duration(v["time"]), int(v.get("makes", 1)),
                        {k: int(q) for k, q in (v.get("ingredients") or {}).items()})
             for n, v in (products or {}).items()}
        data = cls(c, a, p)
        data.validate()
        return data

    def validate(self) -> None:
        for p in self.products.values():
            for ing in p.ingredients:
                if not self.is_known(ing):
                    raise UnknownItem(f"{p.name} needs unknown item {ing!r}")
            if p.makes < 1:
                raise ValueError(f"{p.name}: makes must be at least 1")
        for a in self.animals.values():
            if not self.is_known(a.feed):
                raise UnknownItem(f"{a.name} eats unknown item {a.feed!r}")
        for c in self.crops.values():
            if c.net_per_field < 1:
                raise ValueError(f"{c.name}: yield must be more than seed_cost")

    def is_known(self, item: str) -> bool:
        return item in self.crops or item in self.products or item in self.animal_for_good

    def time_for(self, item: str) -> float:
        if item in self.crops:
            return self.crops[item].time
        if item in self.products:
            return self.products[item].time
        if item in self.animal_for_good:
            return self.animal_for_good[item].time
        raise UnknownItem(item)

    def building_for(self, item: str) -> str:
        if item in self.crops:
            return "field"
        if item in self.products:
            return self.products[item].building
        if item in self.animal_for_good:
            return self.animal_for_good[item].name
        raise UnknownItem(item)
