"""Running a production building (feed mill, bakery, dairy...).

Each visit:
1. Pans to the building's landmark and taps the building. If goods are
   finished, the tap collects one; the task keeps tapping (up to a limit) until
   the production menu opens.
2. Drags product icons from the menu onto the building to queue them, first
   choice first. Templates: products/<product>.
3. If a pop-up appears after a drag (not enough ingredients, queue full), it
   closes it and stops queueing. The bot never confirms a purchase.
"""

from __future__ import annotations

import logging

from ..geometry import Rect
from ..layout import Building
from .base import BotContext, Task, TaskResult
from .helpers import CLOSE_BUTTONS, close_popup

log = logging.getLogger(__name__)


class RunBuilding(Task):
    default_interval = 300.0

    def __init__(self, building: str, max_collect_taps: int = 8, menu_radius: int = 360,
                 retry_s: float = 300.0, ready_buffer_s: float = 5.0):
        self.building = building
        self.max_collect_taps = max_collect_taps
        self.menu_radius = menu_radius
        self.retry_s = retry_s
        self.ready_buffer_s = ready_buffer_s

    @property
    def key(self) -> str:
        return f"building:{self.building}"

    def _find_product(self, ctx: BotContext, frame, b: Building, region: Rect, start: int = 0):
        for name in b.make[start:]:
            m = ctx.vision.find(frame, f"products/{name}", region=region)
            if m is not None:
                return name, m
        return None, None

    def run(self, ctx: BotContext) -> TaskResult:
        b = ctx.layout.buildings.get(self.building)
        if b is None:
            return TaskResult.failed(f"no building {self.building!r} in config/farm_layout.yaml")
        anchor = ctx.navigator.center_anchor(b.anchor, b.anchor_home, b.pan_from)
        if anchor is None:
            return TaskResult.failed(f"cannot see landmark {b.anchor!r}", self.retry_s)
        here = anchor + b.point
        region = Rect.around(here, self.menu_radius)

        collected = 0
        menu = None
        frame = None
        for _ in range(self.max_collect_taps + 1):
            ctx.actor.tap(here)
            frame = ctx.device.capture()
            name, menu = self._find_product(ctx, frame, b, region)
            if menu is not None:
                break
            if ctx.vision.find_any(frame, CLOSE_BUTTONS) is not None:
                close_popup(ctx, frame)
                break
            collected += 1
        if menu is None:
            ctx.actor.tap(b.dismiss_point(anchor))
            return TaskResult.failed("the production menu did not open", self.retry_s)
        if collected:
            ctx.state.count(f"collect:{self.building}", collected)

        queued: list[str] = []
        first = 0
        while len(queued) < b.queue and first < len(b.make):
            name, icon = self._find_product(ctx, frame, b, region, first)
            if icon is None:
                break
            ctx.actor.drag([icon.center, here])
            frame = ctx.device.capture()
            if ctx.vision.find_any(frame, CLOSE_BUTTONS) is not None:
                # Not enough ingredients, or no free slot. Don't buy anything:
                # close it and try the next product instead.
                log.info("%s: could not queue %s", self.building, name)
                close_popup(ctx, frame)
                first = b.make.index(name) + 1
                ctx.actor.tap(here)
                frame = ctx.device.capture()
                continue
            queued.append(name)
            ctx.state.count(f"make:{name}")

        ctx.actor.tap(b.dismiss_point(anchor))
        if queued:
            wait = min(ctx.data.products[n].time for n in queued if n in ctx.data.products) \
                if any(n in ctx.data.products for n in queued) else self.default_interval
            return TaskResult.done(f"queued {', '.join(queued)} at {self.building}", wait + self.ready_buffer_s)
        if collected:
            return TaskResult.done(f"collected {collected} from {self.building}; nothing queued", self.retry_s)
        return TaskResult.nothing(f"nothing could be queued at {self.building}", self.retry_s)
