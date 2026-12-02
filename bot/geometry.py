"""Points, rectangles and path helpers in screen pixels."""

from __future__ import annotations

import math
import random
from dataclasses import dataclass
from typing import Iterable, Sequence


@dataclass(frozen=True)
class Point:
    x: int
    y: int

    def __add__(self, other: "Point") -> "Point":
        return Point(self.x + other.x, self.y + other.y)

    def __sub__(self, other: "Point") -> "Point":
        return Point(self.x - other.x, self.y - other.y)

    def distance_to(self, other: "Point") -> float:
        return math.hypot(self.x - other.x, self.y - other.y)

    @classmethod
    def of(cls, value: Sequence[int] | "Point") -> "Point":
        if isinstance(value, Point):
            return value
        x, y = value
        return cls(int(x), int(y))


@dataclass(frozen=True)
class Rect:
    x: int
    y: int
    w: int
    h: int

    @property
    def center(self) -> Point:
        return Point(self.x + self.w // 2, self.y + self.h // 2)

    @property
    def right(self) -> int:
        return self.x + self.w

    @property
    def bottom(self) -> int:
        return self.y + self.h

    def contains(self, p: Point) -> bool:
        return self.x <= p.x < self.right and self.y <= p.y < self.bottom

    def shrink(self, ratio: float) -> "Rect":
        """Rectangle with the same centre, scaled by ratio (0..1)."""
        w = max(1, int(self.w * ratio))
        h = max(1, int(self.h * ratio))
        c = self.center
        return Rect(c.x - w // 2, c.y - h // 2, w, h)

    def expand(self, px: int) -> "Rect":
        return Rect(self.x - px, self.y - px, self.w + 2 * px, self.h + 2 * px)

    def clip(self, width: int, height: int) -> "Rect":
        """Clip to an image of the given size. May return a zero-size rect."""
        x1, y1 = max(0, self.x), max(0, self.y)
        x2, y2 = min(width, self.right), min(height, self.bottom)
        return Rect(x1, y1, max(0, x2 - x1), max(0, y2 - y1))

    @classmethod
    def of(cls, value: Sequence[int] | "Rect") -> "Rect":
        if isinstance(value, Rect):
            return value
        x, y, w, h = value
        return cls(int(x), int(y), int(w), int(h))

    @classmethod
    def around(cls, p: Point, half_w: int, half_h: int | None = None) -> "Rect":
        half_h = half_w if half_h is None else half_h
        return cls(p.x - half_w, p.y - half_h, 2 * half_w, 2 * half_h)


def jitter(p: Point, radius: int, rng: random.Random, bounds: Rect | None = None) -> Point:
    """A random point within `radius` pixels of p, kept inside bounds if given."""
    if radius <= 0:
        return p
    q = Point(p.x + rng.randint(-radius, radius), p.y + rng.randint(-radius, radius))
    if bounds is not None and not bounds.contains(q):
        return p
    return q


def interpolate_path(points: Iterable[Point], step_px: int) -> list[Point]:
    """Insert points so no two neighbours are more than step_px apart.

    The original points are always kept, in order.
    """
    pts = list(points)
    if len(pts) < 2 or step_px <= 0:
        return pts
    out = [pts[0]]
    for a, b in zip(pts, pts[1:]):
        dist = a.distance_to(b)
        steps = max(1, math.ceil(dist / step_px))
        for i in range(1, steps + 1):
            t = i / steps
            out.append(Point(round(a.x + (b.x - a.x) * t), round(a.y + (b.y - a.y) * t)))
    return out
