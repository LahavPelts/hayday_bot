"""A timed queue of tasks. Each task key is scheduled at most once."""

from __future__ import annotations

import heapq
import itertools
import time
from dataclasses import dataclass, field
from typing import Callable, Protocol


class HasKey(Protocol):
    key: str


@dataclass(order=True)
class _Entry:
    due: float
    seq: int
    task: HasKey = field(compare=False)
    cancelled: bool = field(default=False, compare=False)


class Scheduler:
    def __init__(self, clock: Callable[[], float] = time.monotonic):
        self.clock = clock
        self._heap: list[_Entry] = []
        self._by_key: dict[str, _Entry] = {}
        self._seq = itertools.count()

    def schedule(self, task: HasKey, delay: float = 0.0, keep_earlier: bool = False) -> None:
        """Run task after `delay` seconds. Replaces any pending run of the same key,
        unless keep_earlier is true and the pending run is sooner."""
        due = self.clock() + max(0.0, delay)
        existing = self._by_key.get(task.key)
        if existing is not None:
            if keep_earlier and existing.due <= due:
                return
            existing.cancelled = True
        entry = _Entry(due, next(self._seq), task)
        self._by_key[task.key] = entry
        heapq.heappush(self._heap, entry)

    def cancel(self, key: str) -> None:
        entry = self._by_key.pop(key, None)
        if entry is not None:
            entry.cancelled = True

    def _drop_cancelled(self) -> None:
        while self._heap and self._heap[0].cancelled:
            heapq.heappop(self._heap)

    def next_due(self):
        """Pop and return the earliest task whose time has come, or None."""
        self._drop_cancelled()
        if self._heap and self._heap[0].due <= self.clock():
            entry = heapq.heappop(self._heap)
            self._by_key.pop(entry.task.key, None)
            return entry.task
        return None

    def seconds_until_next(self) -> float | None:
        self._drop_cancelled()
        if not self._heap:
            return None
        return max(0.0, self._heap[0].due - self.clock())

    def pending(self) -> list[tuple[float, str]]:
        """(seconds from now, key) for every scheduled task, soonest first."""
        now = self.clock()
        return sorted((max(0.0, e.due - now), e.task.key)
                      for e in self._heap if not e.cancelled)

    def __contains__(self, key: str) -> bool:
        return key in self._by_key

    def __len__(self) -> int:
        return len(self._by_key)
