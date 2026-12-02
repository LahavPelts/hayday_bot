"""Small steps several tasks share."""

from __future__ import annotations

import logging
from typing import Iterable

import numpy as np

from ..geometry import Rect
from ..vision.templates import Match
from .base import BotContext

log = logging.getLogger(__name__)

CLOSE_BUTTONS = ("buttons/close_red", "buttons/close_red_2", "buttons/close_x")


def close_popup(ctx: BotContext, frame: np.ndarray | None = None,
                buttons: Iterable[str] = CLOSE_BUTTONS) -> bool:
    """Tap a close button if one is showing, else press back. True if a button was tapped."""
    frame = ctx.device.capture() if frame is None else frame
    m = ctx.vision.find_any(frame, list(buttons))
    if m is not None:
        ctx.actor.tap(m)
        return True
    ctx.actor.back()
    return False


def wait_for(ctx: BotContext, names: Iterable[str], timeout: float = 4.0, poll: float = 0.5,
             region: Rect | None = None) -> tuple[np.ndarray, Match | None]:
    """Capture until one of the templates shows up, checking every `poll` seconds
    for about `timeout` seconds.

    Returns the last frame and the match (None if nothing appeared).
    """
    names = list(names)
    tries = max(1, int(round(timeout / poll))) + 1 if poll > 0 else 1
    frame = None
    for i in range(tries):
        frame = ctx.device.capture()
        m = ctx.vision.find_any(frame, names, region=region)
        if m is not None:
            return frame, m
        if i < tries - 1:
            ctx.actor.pause(poll)
    return frame, None
