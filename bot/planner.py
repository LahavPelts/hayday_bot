"""Working backwards from what is wanted to what has to be grown and made.

Example: 1 cheese needs 3 milk; 3 milk needs 3 cow feedings, so 3 cow feed;
cow feed comes 3 per batch from 2 soybean + 1 corn; and so on down to fields.
"""

from __future__ import annotations

import math
from dataclasses import dataclass, field

from .knowledge import GameData, UnknownItem


@dataclass
class Job:
    item: str
    where: str          # "field", an animal name, or a building name
    runs: int           # fields to plant, animals to feed, or batches to make
    produces: int       # units this job adds
    depth: int = 0      # how far down the recipe tree; deeper runs first

    def __str__(self) -> str:
        verb = {"field": "plant"}.get(self.where, "make")
        return f"{verb} {self.item} x{self.runs} at {self.where} (+{self.produces})"


@dataclass
class Plan:
    jobs: list[Job] = field(default_factory=list)
    uses_from_stock: dict[str, int] = field(default_factory=dict)
    total_time_hint: float = 0.0

    def runs_of(self, item: str) -> int:
        return sum(j.runs for j in self.jobs if j.item == item)

    def __str__(self) -> str:
        lines = [str(j) for j in self.jobs] or ["nothing to make"]
        if self.uses_from_stock:
            used = ", ".join(f"{k} x{v}" for k, v in sorted(self.uses_from_stock.items()))
            lines.append(f"uses from stock: {used}")
        return "\n".join(lines)


def plan_production(targets: dict[str, int], inventory: dict[str, int], data: GameData,
                    max_depth: int = 20) -> Plan:
    """Jobs needed to have every target in hand, using stock first.

    Jobs come back ordered so that ingredients are made before what needs them.
    """
    stock = dict(inventory)
    jobs: dict[str, Job] = {}
    used: dict[str, int] = {}

    def need(item: str, qty: int, depth: int) -> None:
        if qty <= 0:
            return
        if depth > max_depth:
            raise RecursionError(f"recipe chain for {item!r} is deeper than {max_depth}")
        if not data.is_known(item):
            raise UnknownItem(item)

        have = stock.get(item, 0)
        take = min(have, qty)
        if take:
            stock[item] = have - take
            used[item] = used.get(item, 0) + take
        short = qty - take
        if short <= 0:
            return

        if item in data.crops:
            crop = data.crops[item]
            runs = math.ceil(short / crop.net_per_field)
            produced = runs * crop.net_per_field
            _add(item, "field", runs, produced, depth)
        elif item in data.animal_for_good:
            animal = data.animal_for_good[item]
            runs = short
            produced = runs
            _add(item, animal.name, runs, produced, depth)
            need(animal.feed, runs, depth + 1)
        else:
            product = data.products[item]
            runs = math.ceil(short / product.makes)
            produced = runs * product.makes
            _add(item, product.building, runs, produced, depth)
            for ing, per_batch in product.ingredients.items():
                need(ing, per_batch * runs, depth + 1)

        extra = produced - short
        if extra:
            stock[item] = stock.get(item, 0) + extra

    def _add(item: str, where: str, runs: int, produced: int, depth: int) -> None:
        job = jobs.get(item)
        if job is None:
            jobs[item] = Job(item, where, runs, produced, depth)
        else:
            job.runs += runs
            job.produces += produced
            job.depth = max(job.depth, depth)

    for item, qty in targets.items():
        need(item, qty, 0)

    ordered = sorted(jobs.values(), key=lambda j: (-j.depth, j.item))
    hint = max((data.time_for(j.item) for j in ordered), default=0.0)
    return Plan(ordered, used, hint)
