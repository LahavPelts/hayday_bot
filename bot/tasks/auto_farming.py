"""Harvesting and replanting crops found on screen, with no calibration.

Each run looks at the farm and:

1. Finds ripe crops (by colour, or by a crops/ripe/<crop> template), taps the
   middle of the biggest patch, and if the sickle appears, drags it across
   every ripe patch. If the "silo full" pop-up appears, it closes it and sets
   the silo_full flag, which wakes the shop task and pauses harvesting.
2. Finds empty fields (by the striped soil template), taps one, and drags the
   seed of the chosen crop across all of them.

If a tap doesn't bring up the expected menu, the spot is skipped for a while,
so a yellow decoration that looks like wheat is only tried once.

Your fields and the roadside shop must be on screen. Park the camera over them
before starting the bot.
"""

from __future__ import annotations

import logging
import time
from dataclasses import dataclass

import cv2
import numpy as np

from ..geometry import Point, Rect
from ..vision.detect import (boxes_mask, clean_mask, estimate_shift, grass_point, hsv_mask,
                             interior_point, keep_large, sweep_path)
from .base import BotContext, Task, TaskResult
from .helpers import close_popup

log = logging.getLogger(__name__)

SICKLE = "tools/sickle"
FIELD_EMPTY = "farm/field_empty"
SILO_FULL = "popups/silo_full"


@dataclass
class AutoFarmConfig:
    crop: str = "wheat"
    search_region: Rect = Rect(100, 70, 1000, 540)
    min_area: int = 1500
    # Patches smaller than this share of the biggest are left out of the sweep,
    # so the finger doesn't wander across the farm to a stray yellow flower.
    min_share: float = 0.25
    row_spacing: int = 18
    menu_radius: int = 320
    retry: float = 30.0
    ripe_buffer: float = 5.0
    ignore_for: float = 600.0
    min_shift: int = 4

    @classmethod
    def from_dict(cls, raw: dict | None) -> "AutoFarmConfig":
        raw = raw or {}
        d = cls()
        return cls(
            crop=str(raw.get("crop", d.crop)),
            search_region=Rect.of(raw["search_region"]) if raw.get("search_region") else d.search_region,
            min_area=int(raw.get("min_area", d.min_area)),
            min_share=float(raw.get("min_share", d.min_share)),
            row_spacing=int(raw.get("row_spacing", d.row_spacing)),
            menu_radius=int(raw.get("menu_radius", d.menu_radius)),
            retry=float(raw.get("retry", d.retry)),
            ripe_buffer=float(raw.get("ripe_buffer", d.ripe_buffer)),
            ignore_for=float(raw.get("ignore_for", d.ignore_for)),
        )


def significant(mask: np.ndarray, min_share: float) -> np.ndarray:
    """Keep only patches at least min_share the size of the biggest one."""
    n, labels, stats, _ = cv2.connectedComponentsWithStats((mask > 0).astype(np.uint8), connectivity=8)
    if n <= 1:
        return mask
    sizes = stats[1:, cv2.CC_STAT_AREA]
    keep = np.zeros(n, bool)
    keep[1:] = sizes >= sizes.max() * min_share
    return (keep[labels] * 255).astype(np.uint8)


class FarmCrops(Task):
    default_interval = 60.0

    def __init__(self, config: AutoFarmConfig | None = None, clock=time.monotonic):
        self.cfg = config or AutoFarmConfig()
        self.clock = clock
        self.ignored: list[tuple[Point, float]] = []

    @property
    def key(self) -> str:
        return f"crops:auto:{self.cfg.crop}"

    @property
    def seed(self) -> str:
        return f"seeds/{self.cfg.crop}"

    # --- finding things ----------------------------------------------------

    def _finish(self, mask: np.ndarray, open_px: int) -> np.ndarray:
        mask = keep_large(clean_mask(mask, open_px, 9), self.cfg.min_area)
        now = self.clock()
        for p, until in self.ignored:
            if until > now and 0 <= p.y < mask.shape[0] and 0 <= p.x < mask.shape[1] and mask[p.y, p.x]:
                cv2.floodFill(mask, None, (p.x, p.y), 0)
        return mask

    def ripe_mask(self, ctx: BotContext, frame: np.ndarray) -> np.ndarray:
        crop = ctx.data.crops.get(self.cfg.crop)
        region = self.cfg.search_region
        if crop is not None and crop.ripe_hsv:
            mask = hsv_mask(frame, crop.ripe_hsv[0], crop.ripe_hsv[1], region)
            return self._finish(mask, 3)
        template = f"crops/ripe/{self.cfg.crop}"
        if not ctx.vision.has(template):
            return np.zeros(frame.shape[:2], np.uint8)
        matches = ctx.vision.find_all(frame, template, region=region, max_results=400)
        return self._finish(boxes_mask(frame.shape, [m.rect for m in matches]), 1)

    def empty_mask(self, ctx: BotContext, frame: np.ndarray) -> np.ndarray:
        matches = ctx.vision.find_all(frame, FIELD_EMPTY, region=self.cfg.search_region, max_results=400)
        return self._finish(boxes_mask(frame.shape, [m.rect for m in matches]), 1)

    # --- acting ---------------------------------------------------------------

    def _dismiss(self, ctx: BotContext, frame: np.ndarray, exclude: np.ndarray, tapped: Point) -> None:
        spot = grass_point(frame, self.cfg.search_region, exclude, [(tapped, self.cfg.menu_radius)])
        if spot is not None:
            ctx.actor.tap(spot)
        else:
            ctx.actor.back()

    def _use_tool(self, ctx: BotContext, frame: np.ndarray, mask: np.ndarray, tool: str) -> bool:
        """Tap the patch, find `tool` in the menu, drag it across the patches."""
        target = interior_point(mask)
        if target is None:
            return False
        ctx.actor.tap(target)
        after = ctx.device.capture()
        found = ctx.vision.find(after, tool, region=Rect.around(target, self.cfg.menu_radius))
        if found is None:
            log.info("no %s after tapping %s; skipping that spot for %.0fs", tool, target, self.cfg.ignore_for)
            self.ignored.append((target, self.clock() + self.cfg.ignore_for))
            self._dismiss(ctx, after, mask, target)
            return False
        path = sweep_path(significant(mask, self.cfg.min_share), self.cfg.row_spacing)
        shift = estimate_shift(frame, after)
        if abs(shift.x) >= self.cfg.min_shift or abs(shift.y) >= self.cfg.min_shift:
            log.info("camera moved by %s; shifting the path", shift)
            path = [p + shift for p in path]
        ctx.actor.drag([found.center, *path])
        return True

    # --- the task ---------------------------------------------------------------

    def run(self, ctx: BotContext) -> TaskResult:
        now = self.clock()
        self.ignored = [(p, until) for p, until in self.ignored if until > now]
        crop = self.cfg.crop
        frame = ctx.device.capture()
        harvested = planted = silo_full = False

        if ctx.state.has_flag("silo_full"):
            silo_full = True
        else:
            ripe = self.ripe_mask(ctx, frame)
            if ripe.any() and self._use_tool(ctx, frame, ripe, SICKLE):
                after = ctx.device.capture()
                if ctx.vision.find(after, SILO_FULL) is not None:
                    log.info("silo is full; pausing harvests until the shop task has sold something")
                    close_popup(ctx, after)
                    ctx.state.set_flag("silo_full")
                    silo_full = True
                else:
                    harvested = True
                    ctx.state.count(f"harvest:{crop}")
                frame = ctx.device.capture()

        empty = self.empty_mask(ctx, frame)
        if empty.any() and self._use_tool(ctx, frame, empty, self.seed):
            planted = True
            ctx.state.count(f"plant:{crop}")

        grow = ctx.data.crops[crop].time if crop in ctx.data.crops else self.default_interval
        if planted:
            ctx.state.set_ready_in(self.key, grow)
            what = "harvested and replanted" if harvested else "planted"
            return TaskResult.done(f"{what} {crop}", grow + self.cfg.ripe_buffer)
        if harvested:
            return TaskResult.done(f"harvested {crop}; no {crop} seed found to replant", 10.0)
        if silo_full:
            return TaskResult.nothing("silo is full; waiting for the shop task", self.cfg.retry)
        remaining = ctx.state.seconds_until_ready(self.key)
        wait = remaining + self.cfg.ripe_buffer if remaining else self.cfg.retry
        return TaskResult.nothing("nothing ripe or empty on screen", wait)
