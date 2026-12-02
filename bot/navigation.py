"""Moving the farm camera so a landmark sits where the layout expects it."""

from __future__ import annotations

import logging

from .actions import Actor
from .device import Device
from .geometry import Point
from .vision.templates import Vision

log = logging.getLogger(__name__)


class Navigator:
    def __init__(self, device: Device, actor: Actor, vision: Vision,
                 tolerance_px: int = 30, max_pans: int = 3, settle_s: float = 0.8):
        self.device = device
        self.actor = actor
        self.vision = vision
        self.tolerance_px = tolerance_px
        self.max_pans = max_pans
        self.settle_s = settle_s

    def locate(self, anchor: str) -> Point | None:
        m = self.vision.find(self.device.capture(), anchor)
        return m.center if m else None

    def center_anchor(self, anchor: str, home: Point, pan_from: Point) -> Point | None:
        """Pan until the anchor is near `home`. Returns where the anchor ends up,
        or None if it can't be seen at all."""
        found: Point | None = None
        for attempt in range(self.max_pans + 1):
            found = self.locate(anchor)
            if found is None:
                log.warning("landmark %r not visible", anchor)
                return None
            if found.distance_to(home) <= self.tolerance_px:
                return found
            if attempt == self.max_pans:
                break
            delta = home - found
            log.debug("panning camera by %s", delta)
            # A slow swipe moves the camera without a fling.
            self.actor.swipe(pan_from, pan_from + delta, duration_ms=900, pause=self.settle_s)
        log.info("landmark %r is %.0fpx from home after %d pans; using where it is",
                 anchor, found.distance_to(home), self.max_pans)
        return found
