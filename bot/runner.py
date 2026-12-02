"""The main loop: look, recover if needed, run the next due task, repeat."""

from __future__ import annotations

import logging
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Callable

from .actions import Actor
from .config import Settings
from .device import AdbDevice, Device, DryRunDevice
from .knowledge import GameData
from .layout import FarmLayout
from .logging_setup import save_failure
from .navigation import Navigator
from .recovery import Outcome, RecoveryManager, StopBot
from .scheduler import Scheduler
from .state import GameState
from .tasks import BotContext, Task, TaskResult, TaskStatus, TendFields
from .vision.classifier import ScreenClassifier
from .vision.templates import TemplateLibrary, Vision

log = logging.getLogger(__name__)

# Templates the loop cannot work without.
REQUIRED_TEMPLATES = ("hud/shop_button", "buttons/close_red")


@dataclass
class Bot:
    ctx: BotContext
    classifier: ScreenClassifier
    recovery: RecoveryManager
    scheduler: Scheduler
    settings: Settings
    sleeper: Callable[[float], None] = time.sleep
    failures: dict[str, int] = field(default_factory=dict)
    disabled: set[str] = field(default_factory=set)
    steps: int = 0

    @property
    def failure_dir(self) -> Path:
        return self.settings.bot.log_dir / "failures"

    def add(self, task: Task, delay: float = 0.0) -> None:
        self.scheduler.schedule(task, delay)

    def step(self) -> str:
        """One pass of the loop. Returns a short label of what happened."""
        self.steps += 1
        frame = self.ctx.device.capture()
        screen = self.classifier.identify(frame)
        self.ctx.state.last_screen = screen.name

        if screen.is_interrupt:
            outcome = self.recovery.handle(frame, screen)
            if outcome in (Outcome.TRIED, Outcome.RESTARTED):
                save_failure(frame, self.failure_dir, f"screen_{screen.name}")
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
        try:
            result = task.run(self.ctx)
        except StopBot:
            raise
        except Exception as e:  # keep the bot alive; the screenshot shows what went wrong
            log.exception("%s crashed", task.key)
            frame = self._safe_capture()
            save_failure(frame, self.failure_dir, f"crash_{task.key}")
            result = TaskResult.failed(f"crashed: {e}")

        if result.status is TaskStatus.FAILED:
            n = self.failures.get(task.key, 0) + 1
            self.failures[task.key] = n
            if not result.message.startswith("crashed"):
                save_failure(self._safe_capture(), self.failure_dir, f"failed_{task.key}")
            if n >= self.settings.bot.max_task_failures:
                self.disabled.add(task.key)
                log.error("%s failed %d times in a row and is now disabled: %s", task.key, n, result.message)
            else:
                retry = result.next_run_in if result.next_run_in is not None else 30.0 * n
                log.warning("%s failed (%s); retrying in %.0fs", task.key, result.message, retry)
                self.scheduler.schedule(task, retry)
        else:
            self.failures[task.key] = 0
            nxt = result.next_run_in if result.next_run_in is not None else task.default_interval
            log.info("%s: %s; next run in %.0fs", task.key, result.message or result.status.value, nxt)
            self.scheduler.schedule(task, nxt)

        self._save_state()
        return f"{result.status.value}:{task.key}"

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

    def run(self, max_steps: int | None = None) -> None:
        log.info("bot started")
        try:
            while max_steps is None or self.steps < max_steps:
                self.step()
        except StopBot as e:
            save_failure(self._safe_capture(), self.failure_dir, "stopped")
            log.error("stopping: %s", e)
        except KeyboardInterrupt:
            log.info("stopped by user")
        finally:
            self._save_state()


def missing_templates(library: TemplateLibrary, names) -> list[str]:
    return [n for n in names if not library.has(n)]


def build_bot(settings: Settings, dry_run: bool = False, device: Device | None = None) -> Bot:
    if device is None:
        adb = AdbDevice(settings.device.adb_path, settings.device.serial,
                        settings.device.package, settings.device.drag_method)
        adb.connect()
        w, h = adb.screen_size()
        if (w, h) != tuple(settings.device.resolution) and (h, w) != tuple(settings.device.resolution):
            log.warning("device screen is %dx%d but settings say %s; templates may not match",
                        w, h, settings.device.resolution)
        device = adb
    if dry_run:
        device = DryRunDevice(device)

    library = TemplateLibrary(settings.vision.template_dir)
    vision = Vision(library, settings.vision.threshold)
    actor = Actor(device, settings.actions, settings.device.drag_step_px)
    navigator = Navigator(device, actor, vision)
    layout = FarmLayout.load(settings.config_dir / "farm_layout.yaml")
    ctx = BotContext(
        device=device, actor=actor, vision=vision, navigator=navigator,
        state=GameState.load(settings.bot.state_file),
        data=GameData.load(settings.data_dir), layout=layout,
    )
    classifier = ScreenClassifier.from_yaml(vision, settings.config_dir / "screens.yaml")
    recovery = RecoveryManager.from_yaml(
        settings.config_dir / "popups.yaml", device=device, actor=actor, vision=vision,
        settings=settings.recovery)
    bot = Bot(ctx, classifier, recovery, Scheduler(), settings)
    for name in layout.field_blocks:
        bot.add(TendFields(name))
    return bot
