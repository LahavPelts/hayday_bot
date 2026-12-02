"""Harvesting and replanting a block of fields.

How it reads the game: tapping a field opens a small menu that shows what state
the field is in. A sickle means it is ripe, seed icons mean it is empty, and a
timer means it is still growing. The task taps a field, looks for the sickle or
the seed, and drags that tool across every field in the block. Dragging only
affects fields in the right state, so passing over growing fields is harmless.
"""

from __future__ import annotations

import logging

from ..geometry import Point, Rect
from .base import BotContext, Task, TaskResult

log = logging.getLogger(__name__)

SICKLE = "tools/sickle"


class TendFields(Task):
    default_interval = 120.0

    def __init__(self, block_name: str, probe_limit: int = 3, menu_radius: int = 220,
                 ripe_buffer_s: float = 5.0, retry_s: float = 60.0):
        self.block_name = block_name
        self.probe_limit = probe_limit
        self.menu_radius = menu_radius
        self.ripe_buffer_s = ripe_buffer_s
        self.retry_s = retry_s

    @property
    def key(self) -> str:
        return f"fields:{self.block_name}"

    def run(self, ctx: BotContext) -> TaskResult:
        block = ctx.layout.field_blocks.get(self.block_name)
        if block is None:
            return TaskResult.failed(f"no field block {self.block_name!r} in config/farm_layout.yaml")
        seed = f"seeds/{block.crop}"

        anchor = ctx.navigator.center_anchor(block.anchor, block.anchor_home, block.pan_from)
        if anchor is None:
            return TaskResult.failed(f"cannot see landmark {block.anchor!r}", self.retry_s)
        fields = block.field_points(anchor)
        dismiss = block.dismiss_point(anchor)

        harvested = planted = False
        tool, match = self._probe(ctx, fields, dismiss, (SICKLE, seed))
        if tool == SICKLE:
            ctx.actor.drag([match.center, *fields])
            harvested = True
            ctx.state.count(f"harvest:{block.crop}")
            tool, match = self._probe(ctx, fields, dismiss, (seed,))
        if tool == seed:
            ctx.actor.drag([match.center, *fields])
            planted = True
            ctx.state.count(f"plant:{block.crop}")

        grow = ctx.data.crops[block.crop].time if block.crop in ctx.data.crops else self.default_interval
        if planted:
            ctx.state.set_ready_in(self.key, grow)
            what = "harvested and replanted" if harvested else "planted"
            return TaskResult.done(f"{what} {block.crop}", grow + self.ripe_buffer_s)
        if harvested:
            # Harvested but the seed menu didn't show our crop: out of seeds, or the
            # crop is on another page of the seed menu.
            return TaskResult.done(f"harvested {block.crop} but could not replant", self.retry_s)

        remaining = ctx.state.seconds_until_ready(self.key)
        wait = remaining + self.ripe_buffer_s if remaining else self.retry_s
        return TaskResult.nothing("fields still growing", wait)

    def _probe(self, ctx: BotContext, fields: list[Point], dismiss: Point,
               tools: tuple[str, ...]):
        """Tap fields one by one until one shows one of `tools` in its menu."""
        for field_point in fields[:self.probe_limit]:
            ctx.actor.tap(field_point)
            frame = ctx.device.capture()
            region = Rect.around(field_point, self.menu_radius)
            for tool in tools:
                m = ctx.vision.find(frame, tool, region=region)
                if m is not None:
                    return tool, m
            # Growing field (timer) or some other menu: close it and try the next field.
            ctx.actor.tap(dismiss)
        return None, None
