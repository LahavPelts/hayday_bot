"""What every task looks like, and what tasks get to work with."""

from __future__ import annotations

from abc import ABC, abstractmethod
from dataclasses import dataclass
from enum import Enum

from ..actions import Actor
from ..device import Device
from ..knowledge import GameData
from ..layout import FarmLayout
from ..navigation import Navigator
from ..state import GameState
from ..vision.templates import Vision


class TaskStatus(Enum):
    DONE = "done"                  # did its work
    NOTHING_TO_DO = "nothing"      # checked, nothing was ready
    FAILED = "failed"              # could not do its work


@dataclass
class TaskResult:
    status: TaskStatus
    message: str = ""
    next_run_in: float | None = None

    @classmethod
    def done(cls, message: str = "", next_run_in: float | None = None) -> "TaskResult":
        return cls(TaskStatus.DONE, message, next_run_in)

    @classmethod
    def nothing(cls, message: str = "", next_run_in: float | None = None) -> "TaskResult":
        return cls(TaskStatus.NOTHING_TO_DO, message, next_run_in)

    @classmethod
    def failed(cls, message: str, next_run_in: float | None = None) -> "TaskResult":
        return cls(TaskStatus.FAILED, message, next_run_in)


@dataclass
class BotContext:
    device: Device
    actor: Actor
    vision: Vision
    navigator: Navigator
    state: GameState
    data: GameData
    layout: FarmLayout


class Task(ABC):
    #: The screen the task starts from. The bot closes other screens first.
    needs_screen: str | None = "farm"
    #: Seconds until the next run when the task doesn't say.
    default_interval: float = 60.0
    #: Flags (see GameState.flags) that make the task run straight away when set.
    wake_on: tuple[str, ...] = ()

    @property
    @abstractmethod
    def key(self) -> str:
        """Unique name; the scheduler keeps one pending run per key."""

    @abstractmethod
    def run(self, ctx: BotContext) -> TaskResult:
        ...

    def __repr__(self) -> str:
        return f"<{type(self).__name__} {self.key}>"
