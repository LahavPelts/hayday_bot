"""Working a calibrated block: fields or an animal pen.

How it reads the game: tapping a field or an animal opens a small menu that
shows what it needs. A ripe field shows the sickle and an empty one the seeds;
an animal with goods ready shows the collect tool and a hungry one its feed.
The task taps the block's points one by one until a menu shows one of its
tools, drags that tool across every point, then looks for the next tool (seed
after sickle, feed after collecting). Dragging only affects things in the right
state, so passing over the others is harmless.
"""

from __future__ import annotations

import logging

from ..geometry import Point, Rect
from ..layout import DragBlock
from .base import BotContext, Task, TaskResult

log = logging.getLogger(__name__)

PAST = {"harvest": "harvested", "plant": "planted", "collect": "collected from", "feed": "fed"}


class TendBlock(Task):
    """Base for blocks in config/farm_layout.yaml worked with drag tools."""

    default_interval = 120.0
    section = ""        # "field_blocks" or "animal_pens"
    prefix = ""         # key prefix

    def __init__(self, block_name: str, probe_limit: int = 3, menu_radius: int = 220,
                 ready_buffer_s: float = 5.0, retry_s: float = 60.0):
        self.block_name = block_name
        self.probe_limit = probe_limit
        self.menu_radius = menu_radius
        self.ready_buffer_s = ready_buffer_s
        self.retry_s = retry_s

    @property
    def key(self) -> str:
        return f"{self.prefix}:{self.block_name}"

    def lookup(self, ctx: BotContext) -> DragBlock | None:
        return getattr(ctx.layout, self.section).get(self.block_name)

    def run(self, ctx: BotContext) -> TaskResult:
        block = self.lookup(ctx)
        if block is None:
            return TaskResult.failed(f"no {self.section} entry {self.block_name!r} in config/farm_layout.yaml")

        anchor = ctx.navigator.center_anchor(block.anchor, block.anchor_home, block.pan_from)
        if anchor is None:
            return TaskResult.failed(f"cannot see landmark {block.anchor!r}", self.retry_s)
        points = block.points_at(anchor)
        dismiss = block.dismiss_point(anchor)

        used: list[str] = []
        remaining = list(block.tools)
        while remaining:
            tool, match = self._probe(ctx, points, dismiss, tuple(remaining))
            if tool is None:
                break
            ctx.actor.drag([match.center, *points])
            label = block.labels[block.tools.index(tool)]
            ctx.state.count(f"{label}:{block.subject}")
            used.append(label)
            remaining = remaining[remaining.index(tool) + 1:]

        cycle = block.time if block.time is not None else self.default_interval
        words = " and ".join(PAST.get(u, u) for u in used)
        if used and used[-1] == block.labels[-1]:
            ctx.state.set_ready_in(self.key, cycle)
            return TaskResult.done(f"{words} {block.subject}", cycle + self.ready_buffer_s)
        if used:
            # e.g. harvested but no seed in the menu (out of seeds, or on another page)
            return TaskResult.done(f"{words} {block.subject}, but no {block.labels[-1]} tool showed",
                                   self.retry_s)
        remaining_s = ctx.state.seconds_until_ready(self.key)
        wait = remaining_s + self.ready_buffer_s if remaining_s else self.retry_s
        return TaskResult.nothing(f"{block.subject} not ready", wait)

    def _probe(self, ctx: BotContext, points: list[Point], dismiss: Point, tools: tuple[str, ...]):
        """Tap points one by one until one shows one of `tools` in its menu."""
        for p in points[:self.probe_limit]:
            ctx.actor.tap(p)
            frame = ctx.device.capture()
            region = Rect.around(p, self.menu_radius)
            for tool in tools:
                m = ctx.vision.find(frame, tool, region=region)
                if m is not None:
                    return tool, m
            # Not ready (timer) or some other menu: close it and try the next point.
            ctx.actor.tap(dismiss)
        return None, None


class TendFields(TendBlock):
    """Harvest and replant a calibrated block of fields."""
    section = "field_blocks"
    prefix = "fields"


class TendAnimals(TendBlock):
    """Collect goods from and feed a calibrated pen of animals."""
    section = "animal_pens"
    prefix = "animals"
    default_interval = 300.0
