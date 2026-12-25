"""The main loop: look, recover if needed, run the next due task, repeat."""

from __future__ import annotations

import logging
import time
from collections import deque
from dataclasses import dataclass, field
from pathlib import Path
from typing import Callable

import numpy as np

from .actions import Actor
from .alerts import Alerter
from .config import Settings
from .device import AdbDevice, Device, DryRunDevice, ScaledDevice, aspect_difference
from .knowledge import GameData
from .layout import FarmLayout
from .logging_setup import save_failure
from .navigation import Navigator
from .recovery import Outcome, RecoveryManager, StopBot
from .scheduler import Scheduler
from .state import GameState
from .status import Control, StatusWriter
from .tasks import (AutoFarmConfig, BotContext, FarmCrops, RunBuilding, SellConfig, SellInShop, Task,
                    TaskResult, TaskStatus, TendAnimals, TendFields)
from .util import load_yaml
from .vision.classifier import ScreenClassifier
from .vision.templates import TemplateLibrary, Vision

log = logging.getLogger(__name__)

# Templates the loop cannot work without.
REQUIRED_TEMPLATES = ("hud/shop_button", "buttons/close_red")
FARMING_MODES = ("auto", "calibrated", "off")


@dataclass
class Bot:
    ctx: BotContext
    classifier: ScreenClassifier
    recovery: RecoveryManager
    scheduler: Scheduler
    settings: Settings
    sleeper: Callable[[float], None] = time.sleep
    status: StatusWriter | None = None
    control: Control | None = None
    alerter: Alerter | None = None
    clock: Callable[[], float] = time.time
    failures: dict[str, int] = field(default_factory=dict)
    disabled: set[str] = field(default_factory=set)
    tasks: dict[str, Task] = field(default_factory=dict)
    events: deque = field(default_factory=lambda: deque(maxlen=50))
    steps: int = 0
    current: str | None = None
    state_label: str = "starting"
    _flags_seen: dict[str, float] = field(default_factory=dict)

    @property
    def failure_dir(self) -> Path:
        return self.settings.bot.log_dir / "failures"

    def add(self, task: Task, delay: float = 0.0) -> None:
        self.tasks[task.key] = task
        self.scheduler.schedule(task, delay)

    def note(self, text: str) -> None:
        self.events.append({"time": self.clock(), "text": text})

    def alert(self, text: str, key: str | None = None) -> None:
        if self.alerter is not None:
            self.alerter.send(f"Hay Day bot: {text}", key)

    # --- one pass of the loop -------------------------------------------------

    def step(self) -> str:
        """One pass of the loop. Returns a short label of what happened."""
        self.steps += 1
        if self.control is not None and self.control.paused:
            if self.state_label != "paused":
                self.note("paused")
            self.state_label = "paused"
            self._write_status(None, "paused")
            self.sleeper(1.0)
            return "paused"
        if self.state_label == "paused":
            self.note("resumed")
        self.state_label = "running"

        frame = self.ctx.device.capture()
        label = self._step(frame)
        self._wake_flagged()
        self._write_status(frame, label)
        return label

    def _step(self, frame: np.ndarray) -> str:
        screen = self.classifier.identify(frame)
        self.ctx.state.last_screen = screen.name

        if screen.is_interrupt:
            outcome = self.recovery.handle(frame, screen)
            what = self.recovery.last_rule or f"unknown screen ({screen.name})"
            if outcome in (Outcome.TRIED, Outcome.RESTARTED):
                save_failure(frame, self.failure_dir, f"screen_{screen.name}")
            if outcome is Outcome.RESTARTED:
                self.note("restarted the game")
            else:
                self.note(f"closed {what}")
            return f"recovery:{outcome.value}"
        self.recovery.note_normal_screen()

        task = self.scheduler.next_due()
        if task is None:
            wait = self.scheduler.seconds_until_next()
            wait = self.settings.bot.idle_sleep_max if wait is None else min(
                max(wait, 0.5), self.settings.bot.idle_sleep_max)
            self.sleeper(wait)
            return "idle"

        if task.key in self.disabled:
            return f"disabled:{task.key}"

        if task.needs_screen and screen.name != task.needs_screen:
            log.info("%s needs the %s screen, closing %s first", task.key, task.needs_screen, screen.name)
            self.ctx.actor.back()
            self.scheduler.schedule(task, 0)
            return f"wrong_screen:{task.key}"

        return self._run_task(task)

    def _run_task(self, task: Task) -> str:
        log.info("running %s", task.key)
        self.current = task.key
        try:
            result = task.run(self.ctx)
        except StopBot:
            raise
        except Exception as e:  # keep the bot alive; the screenshot shows what went wrong
            log.exception("%s crashed", task.key)
            save_failure(self._safe_capture(), self.failure_dir, f"crash_{task.key}")
            result = TaskResult.failed(f"crashed: {e}")
        finally:
            self.current = None

        if result.status is TaskStatus.FAILED:
            n = self.failures.get(task.key, 0) + 1
            self.failures[task.key] = n
            if not result.message.startswith("crashed"):
                save_failure(self._safe_capture(), self.failure_dir, f"failed_{task.key}")
            self.note(f"{task.key} failed: {result.message}")
            if n >= self.settings.bot.max_task_failures:
                self.disabled.add(task.key)
                log.error("%s failed %d times in a row and is now disabled: %s", task.key, n, result.message)
                self.alert(f"{task.key} failed {n} times and was turned off: {result.message}", task.key)
            else:
                retry = result.next_run_in if result.next_run_in is not None else 30.0 * n
                log.warning("%s failed (%s); retrying in %.0fs", task.key, result.message, retry)
                self.scheduler.schedule(task, retry)
        else:
            self.failures[task.key] = 0
            nxt = result.next_run_in if result.next_run_in is not None else task.default_interval
            log.info("%s: %s; next run in %.0fs", task.key, result.message or result.status.value, nxt)
            if result.status is TaskStatus.DONE:
                self.note(f"{task.key}: {result.message or 'done'}")
            self.scheduler.schedule(task, nxt)

        self._save_state()
        return f"{result.status.value}:{task.key}"

    def _wake_flagged(self) -> None:
        """Run tasks that wait on a flag (e.g. selling on silo_full) as soon as it is set."""
        for name, when in list(self.ctx.state.flags.items()):
            if self._flags_seen.get(name) == when:
                continue
            self._flags_seen[name] = when
            for task in self.tasks.values():
                if name in task.wake_on and task.key not in self.disabled:
                    self.scheduler.schedule(task, 0, keep_earlier=True)
                    self.note(f"{name}: running {task.key} now")

    # --- helpers ------------------------------------------------------------------

    def _safe_capture(self):
        try:
            return self.ctx.device.capture()
        except Exception:
            return None

    def _save_state(self) -> None:
        try:
            self.ctx.state.save(self.settings.bot.state_file)
        except OSError as e:
            log.warning("could not save state: %s", e)

    def _write_status(self, frame, label: str) -> None:
        if self.status is None:
            return
        try:
            self.status.write(self, frame, label)
        except OSError as e:
            log.debug("could not write status: %s", e)

    def run(self, max_steps: int | None = None) -> str:
        """Loop until stopped. Returns why it stopped."""
        log.info("bot started with tasks: %s", ", ".join(self.tasks) or "none")
        self.note("started")
        reason = "finished"
        try:
            while max_steps is None or self.steps < max_steps:
                if self.control is not None and self.control.stop_requested:
                    self.control.update(stop=False)
                    reason = "stopped from the dashboard"
                    break
                self.step()
        except StopBot as e:
            reason = str(e)
            save_failure(self._safe_capture(), self.failure_dir, "stopped")
            log.error("stopping: %s", e)
            self.alert(f"stopped: {e}", "stop")
        except KeyboardInterrupt:
            reason = "stopped by user"
        finally:
            self.state_label = "stopped"
            self.note(reason)
            self._save_state()
            self._write_status(None, reason)
        log.info(reason)
        return reason


# --- building a bot from the config files ------------------------------------------

def missing_templates(library: TemplateLibrary, names) -> list[str]:
    return [n for n in names if not library.has(n)]


def make_tasks(settings: Settings, layout: FarmLayout) -> list[Task]:
    """The tasks config/farming.yaml, config/selling.yaml and farm_layout.yaml ask for."""
    tasks: list[Task] = []
    farming_path = settings.config_dir / "farming.yaml"
    farming = load_yaml(farming_path) if farming_path.exists() else {}
    mode = farming.get("mode", "auto")
    if mode is False:       # YAML reads an unquoted `off` as false
        mode = "off"
    if mode not in FARMING_MODES:
        raise ValueError(f"config/farming.yaml: mode must be one of {', '.join(FARMING_MODES)}")
    if mode == "auto":
        tasks.append(FarmCrops(AutoFarmConfig.from_dict(farming.get("auto"))))
    elif mode == "calibrated":
        if not layout.field_blocks:
            log.warning("farming mode is calibrated but farm_layout.yaml has no field blocks")
        tasks += [TendFields(name) for name in layout.field_blocks]
    tasks += [TendAnimals(name) for name in layout.animal_pens]
    tasks += [RunBuilding(name) for name in layout.buildings]
    selling_path = settings.config_dir / "selling.yaml"
    selling = SellConfig.from_dict(load_yaml(selling_path) if selling_path.exists() else {})
    if selling.enabled:
        tasks.append(SellInShop(selling))
    return tasks


def connect_device(settings: Settings) -> ScaledDevice:
    """The emulator through ADB, shown to the bot at the configured resolution."""
    d = settings.device
    adb = AdbDevice(d.adb_path, d.serial, d.package, d.drag_method)
    adb.connect()
    first = adb.capture()
    real = (first.shape[1], first.shape[0])
    base = tuple(d.resolution)
    if aspect_difference(real, base) > 0.02:
        log.warning("the screen is %dx%d, not the shape of %dx%d; set the emulator to a 16:9 "
                    "resolution or templates will not match", *real, *base)
    elif real != base:
        log.info("the screen is %dx%d; the bot works at %dx%d and scales taps back", *real, *base)
    return ScaledDevice(adb, base, real)


def build_bot(settings: Settings, dry_run: bool = False, device: Device | None = None) -> Bot:
    if device is None:
        device = connect_device(settings)
    if dry_run:
        device = DryRunDevice(device)

    library = TemplateLibrary(settings.vision.template_dir, settings.vision.template_scale)
    vision = Vision(library, settings.vision.threshold)
    actor = Actor(device, settings.actions, settings.device.drag_step_px)
    navigator = Navigator(device, actor, vision)
    data = GameData.load(settings.data_dir)
    layout = FarmLayout.load(settings.config_dir / "farm_layout.yaml", data)
    state = GameState.load(settings.bot.state_file)
    ctx = BotContext(device=device, actor=actor, vision=vision, navigator=navigator,
                     state=state, data=data, layout=layout)
    classifier = ScreenClassifier.from_yaml(vision, settings.config_dir / "screens.yaml")
    recovery = RecoveryManager.from_yaml(
        settings.config_dir / "popups.yaml", device=device, actor=actor, vision=vision,
        settings=settings.recovery, state=state)
    a = settings.alerts
    bot = Bot(ctx, classifier, recovery, Scheduler(), settings,
              status=StatusWriter(settings.runtime_dir),
              control=Control(settings.runtime_dir / "control.json"),
              alerter=Alerter(a.discord_webhook, a.telegram_bot_token, a.telegram_chat_id, a.min_interval))
    bot.control.update(paused=False, stop=False)
    for task in make_tasks(settings, layout):
        bot.add(task)
    return bot
