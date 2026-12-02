"""The bot's picture of the farm, saved between runs."""

from __future__ import annotations

import json
import time
from dataclasses import asdict, dataclass, field
from pathlib import Path


@dataclass
class GameState:
    coins: int | None = None
    diamonds: int | None = None
    level: int | None = None
    inventory: dict[str, int] = field(default_factory=dict)
    # key -> wall-clock time (time.time()) when it is ready
    ready_at: dict[str, float] = field(default_factory=dict)
    stats: dict[str, int] = field(default_factory=dict)
    # Things that happened and other tasks should react to, e.g. "silo_full",
    # with the wall-clock time they were set.
    flags: dict[str, float] = field(default_factory=dict)
    last_screen: str | None = None

    def set_ready_in(self, key: str, seconds: float, now: float | None = None) -> None:
        self.ready_at[key] = (time.time() if now is None else now) + seconds

    def seconds_until_ready(self, key: str, now: float | None = None) -> float | None:
        if key not in self.ready_at:
            return None
        return max(0.0, self.ready_at[key] - (time.time() if now is None else now))

    def count(self, stat: str, n: int = 1) -> None:
        self.stats[stat] = self.stats.get(stat, 0) + n

    def set_flag(self, name: str, now: float | None = None) -> None:
        self.flags[name] = time.time() if now is None else now

    def clear_flag(self, name: str) -> None:
        self.flags.pop(name, None)

    def has_flag(self, name: str, max_age: float | None = None, now: float | None = None) -> bool:
        """True if the flag is set (and, with max_age, was set within that many seconds)."""
        if name not in self.flags:
            return False
        if max_age is None:
            return True
        return (time.time() if now is None else now) - self.flags[name] <= max_age

    def save(self, path: str | Path) -> None:
        path = Path(path)
        path.parent.mkdir(parents=True, exist_ok=True)
        tmp = path.with_suffix(".tmp")
        tmp.write_text(json.dumps(asdict(self), indent=2), encoding="utf-8")
        tmp.replace(path)

    @classmethod
    def load(cls, path: str | Path) -> "GameState":
        path = Path(path)
        if not path.exists():
            return cls()
        raw = json.loads(path.read_text(encoding="utf-8"))
        known = {k: v for k, v in raw.items() if k in cls.__dataclass_fields__}
        return cls(**known)
