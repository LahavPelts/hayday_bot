"""Works out which screen the game is showing, from config/screens.yaml."""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import numpy as np

from ..geometry import Rect
from ..util import load_yaml
from .templates import Match, Vision


@dataclass(frozen=True)
class Landmark:
    template: str
    region: Rect | None = None
    threshold: float | None = None

    @classmethod
    def parse(cls, raw: Any) -> "Landmark":
        if isinstance(raw, str):
            return cls(raw)
        region = Rect.of(raw["region"]) if raw.get("region") else None
        return cls(raw["template"], region, raw.get("threshold"))


@dataclass(frozen=True)
class ScreenRule:
    name: str
    all: tuple[Landmark, ...] = ()
    any: tuple[Landmark, ...] = ()
    interrupt: bool = False


@dataclass
class Screen:
    name: str
    is_interrupt: bool
    matches: list[Match] = field(default_factory=list)

    @property
    def is_unknown(self) -> bool:
        return self.name == UNKNOWN


UNKNOWN = "unknown"


class ScreenClassifier:
    def __init__(self, vision: Vision, rules: list[ScreenRule]):
        self.vision = vision
        self.rules = rules

    @classmethod
    def from_yaml(cls, vision: Vision, path: str | Path) -> "ScreenClassifier":
        raw = load_yaml(path)
        return cls(vision, cls.parse_rules(raw.get("screens", [])))

    @staticmethod
    def parse_rules(items: list[dict]) -> list[ScreenRule]:
        rules = []
        for item in items:
            all_ = tuple(Landmark.parse(x) for x in item.get("all", []) or [])
            any_ = tuple(Landmark.parse(x) for x in item.get("any", []) or [])
            if not all_ and not any_:
                raise ValueError(f"screen {item.get('name')!r} needs 'all' or 'any' landmarks")
            rules.append(ScreenRule(item["name"], all_, any_, bool(item.get("interrupt", False))))
        return rules

    def _find(self, frame: np.ndarray, lm: Landmark) -> Match | None:
        return self.vision.find(frame, lm.template, lm.threshold, lm.region)

    def _check(self, frame: np.ndarray, rule: ScreenRule) -> list[Match] | None:
        found: list[Match] = []
        for lm in rule.all:
            m = self._find(frame, lm)
            if m is None:
                return None
            found.append(m)
        if rule.any:
            for lm in rule.any:
                m = self._find(frame, lm)
                if m is not None:
                    found.append(m)
                    break
            else:
                return None
        return found

    def identify(self, frame: np.ndarray) -> Screen:
        for rule in self.rules:
            matches = self._check(frame, rule)
            if matches is not None:
                return Screen(rule.name, rule.interrupt, matches)
        return Screen(UNKNOWN, True)

    def templates(self) -> set[str]:
        return {lm.template for r in self.rules for lm in (*r.all, *r.any)}
