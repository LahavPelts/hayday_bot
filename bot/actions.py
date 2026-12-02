"""Taps, swipes and drags with small natural variation and pacing."""

from __future__ import annotations

import logging
import random
import time
from typing import Callable, Sequence, Union

from .config import ActionSettings
from .device import KEYCODE_BACK, Device
from .geometry import Point, Rect, interpolate_path, jitter
from .vision.templates import Match

log = logging.getLogger(__name__)

Target = Union[Point, Rect, Match]


def _to_point(target: Target) -> Point:
    if isinstance(target, Match):
        return target.center
    if isinstance(target, Rect):
        return target.center
    return target


class Actor:
    def __init__(self, device: Device, settings: ActionSettings | None = None,
                 drag_step_px: int = 40, rng: random.Random | None = None,
                 sleeper: Callable[[float], None] = time.sleep):
        self.device = device
        self.settings = settings or ActionSettings()
        self.drag_step_px = drag_step_px
        self.rng = rng or random.Random()
        self.sleep = sleeper

    def pause(self, seconds: float | None = None) -> None:
        if seconds is None:
            lo, hi = self.settings.delay_after_action
            seconds = self.rng.uniform(lo, hi)
        if seconds > 0:
            self.sleep(seconds)

    def _aim(self, target: Target) -> Point:
        """Pick a point near the target's centre that stays inside its bounds."""
        radius = self.settings.tap_jitter_px
        if isinstance(target, (Match, Rect)):
            rect = target.rect if isinstance(target, Match) else target
            inner = rect.shrink(0.6)
            radius = min(radius, inner.w // 2, inner.h // 2)
            return jitter(rect.center, radius, self.rng, bounds=inner)
        return jitter(target, radius, self.rng)

    def tap(self, target: Target, pause: float | None = None) -> Point:
        p = self._aim(target)
        log.debug("tap %s", p)
        self.device.tap(p)
        self.pause(pause)
        return p

    def swipe(self, start: Target, end: Target, duration_ms: int = 600,
              pause: float | None = None) -> None:
        self.device.swipe(_to_point(start), _to_point(end), duration_ms)
        self.pause(pause)

    def drag(self, points: Sequence[Target], pause: float | None = None) -> list[Point]:
        """Hold at the first point and drag through the rest (seeds, sickle, feed)."""
        pts = [_to_point(p) for p in points]
        if len(pts) < 2:
            raise ValueError("drag needs at least two points")
        path = interpolate_path(pts, self.drag_step_px)
        log.debug("drag through %d points", len(path))
        self.device.drag_path(path)
        self.pause(pause)
        return path

    def back(self, pause: float | None = None) -> None:
        self.device.key(KEYCODE_BACK)
        self.pause(pause)
