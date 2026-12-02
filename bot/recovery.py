"""Dealing with pop-ups, unknown screens, network errors and frozen games."""

from __future__ import annotations

import logging
from dataclasses import dataclass, field
from enum import Enum
from pathlib import Path
from typing import Any, Callable

import numpy as np

from .actions import Actor
from .config import RecoverySettings
from .device import Device
from .state import GameState
from .util import load_yaml
from .vision.classifier import Screen
from .vision.templates import Vision

log = logging.getLogger(__name__)


class Outcome(Enum):
    HANDLED = "handled"          # a known pop-up was dealt with
    TRIED = "tried"              # unknown screen, tried back/close
    RESTARTED = "restarted"      # the game was restarted
    STOP = "stop"                # the bot must stop (e.g. forced update)


@dataclass(frozen=True)
class PopupRule:
    name: str
    detect: str
    action: dict[str, Any] = field(default_factory=dict)


class StopBot(RuntimeError):
    """Raised when the bot must stop and wait for a person."""


class RecoveryManager:
    GENERIC_CLOSE = ("buttons/close_red", "buttons/close_x")

    def __init__(self, device: Device, actor: Actor, vision: Vision,
                 rules: list[PopupRule], forbidden: list[PopupRule] | None = None,
                 settings: RecoverySettings | None = None,
                 sleeper: Callable[[float], None] | None = None,
                 state: GameState | None = None):
        self.device = device
        self.actor = actor
        self.vision = vision
        self.rules = rules
        self.forbidden = forbidden or []
        self.settings = settings or RecoverySettings()
        self.sleep = sleeper or actor.sleep
        self.state = state
        self.unknown_streak = 0
        self.network_failures = 0
        self.last_rule: str | None = None

    @classmethod
    def from_yaml(cls, path: str | Path, **kwargs) -> "RecoveryManager":
        raw = load_yaml(path)

        def parse(items):
            return [PopupRule(i["name"], i["detect"], dict(i.get("action", {}))) for i in items or []]

        return cls(rules=parse(raw.get("popups")), forbidden=parse(raw.get("forbidden")), **kwargs)

    # -------------------------------------------------------------------

    def handle(self, frame: np.ndarray, screen: Screen | None = None) -> Outcome:
        """Deal with whatever is blocking the farm. Call when a screen is an interrupt."""
        for rule in [*self.forbidden, *self.rules]:
            match = self.vision.find(frame, rule.detect)
            if match is not None:
                log.info("pop-up: %s", rule.name)
                self.unknown_streak = 0
                self.last_rule = rule.name
                return self._apply(rule, frame, match)
        self.last_rule = None
        return self._handle_unknown(frame, screen)

    def note_normal_screen(self) -> None:
        """Call when a normal screen is seen, so failure counters reset."""
        self.unknown_streak = 0
        self.network_failures = 0

    def restart_game(self) -> Outcome:
        log.warning("restarting the game")
        self.device.stop_game()
        self.sleep(2)
        self.device.start_game()
        self.sleep(self.settings.restart_wait)
        self.unknown_streak = 0
        return Outcome.RESTARTED

    # -------------------------------------------------------------------

    def _apply(self, rule: PopupRule, frame: np.ndarray, match) -> Outcome:
        action = rule.action
        if action.get("flag") and self.state is not None:
            self.state.set_flag(str(action["flag"]))
        if action.get("stop"):
            raise StopBot(f"{rule.name}: needs a person (see the screenshot in the failures folder)")
        if action.get("restart"):
            return self.restart_game()
        if action.get("tap_detected"):
            self.actor.tap(match)
        taps = [action["tap"]] if action.get("tap") else list(action.get("tap_any") or [])
        if taps:
            target = self.vision.find_any(frame, taps)
            if target is not None:
                self.actor.tap(target)
            else:
                log.info("%s: none of %s visible, pressing back", rule.name, taps)
                self.actor.back()
        if action.get("back"):
            self.actor.back()
        if action.get("backoff"):
            delay = min(self.settings.backoff_max,
                        self.settings.backoff_base * (2 ** self.network_failures))
            self.network_failures += 1
            log.info("%s: waiting %.0fs before the next try", rule.name, delay)
            self.sleep(delay)
        if action.get("wait"):
            self.sleep(float(action["wait"]))
        return Outcome.HANDLED

    def _handle_unknown(self, frame: np.ndarray, screen: Screen | None) -> Outcome:
        self.unknown_streak += 1
        log.info("unknown screen (attempt %d of %d)", self.unknown_streak,
                 self.settings.max_unknown_attempts)
        if not self.device.is_game_running():
            log.warning("the game is not running")
            return self.restart_game()
        if self.unknown_streak > self.settings.max_unknown_attempts:
            return self.restart_game()
        for name in self.GENERIC_CLOSE:
            match = self.vision.find(frame, name)
            if match is not None:
                self.actor.tap(match)
                return Outcome.TRIED
        # Note: back on the plain farm view opens "exit game?". That screen should be
        # recognised as a pop-up and closed with its red X on the next loop.
        self.actor.back()
        return Outcome.TRIED
