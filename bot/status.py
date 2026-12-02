"""What the bot is doing (runtime/status.json) and requests to it (runtime/control.json).

The bot writes its status and latest screenshot to the runtime folder; the
dashboard reads them. The dashboard writes pause / resume / stop requests to
control.json; the bot reads them between steps. Plain files keep the bot and
dashboard independent: either can be restarted without the other.
"""

from __future__ import annotations

import json
import os
import time
from pathlib import Path
from typing import Any

import cv2
import numpy as np


def _atomic_write(path: Path, data: bytes) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(path.name + f".{os.getpid()}.tmp")
    tmp.write_bytes(data)
    os.replace(tmp, path)


class Control:
    def __init__(self, path: str | Path):
        self.path = Path(path)

    def read(self) -> dict[str, Any]:
        try:
            data = json.loads(self.path.read_text(encoding="utf-8"))
            return data if isinstance(data, dict) else {}
        except (OSError, ValueError):
            return {}

    def update(self, **changes) -> dict[str, Any]:
        data = {**self.read(), **changes}
        _atomic_write(self.path, json.dumps(data).encode("utf-8"))
        return data

    def apply(self, action: str) -> dict[str, Any]:
        if action == "pause":
            return self.update(paused=True)
        if action == "resume":
            return self.update(paused=False)
        if action == "stop":
            return self.update(stop=True, paused=False)
        raise ValueError(f"unknown action {action!r}")

    @property
    def paused(self) -> bool:
        return bool(self.read().get("paused"))

    @property
    def stop_requested(self) -> bool:
        return bool(self.read().get("stop"))


class StatusWriter:
    def __init__(self, runtime_dir: str | Path, screenshot_every: float = 5.0, clock=time.time):
        self.dir = Path(runtime_dir)
        self.screenshot_every = screenshot_every
        self.clock = clock
        self.started = clock()
        self._last_shot = 0.0

    @property
    def status_path(self) -> Path:
        return self.dir / "status.json"

    @property
    def screenshot_path(self) -> Path:
        return self.dir / "latest.jpg"

    def write(self, bot, frame: np.ndarray | None = None, label: str = "") -> dict[str, Any]:
        now = self.clock()
        state = bot.ctx.state
        status = {
            "status": bot.state_label,
            "updated": now,
            "started": self.started,
            "steps": bot.steps,
            "last": label,
            "current_task": bot.current,
            "screen": state.last_screen,
            "upcoming": [{"task": k, "in": round(s, 1)} for s, k in bot.scheduler.pending()],
            "failures": {k: v for k, v in bot.failures.items() if v},
            "disabled": sorted(bot.disabled),
            "flags": {k: v for k, v in state.flags.items()},
            "stats": dict(sorted(state.stats.items())),
            "events": list(bot.events)[-30:],
        }
        _atomic_write(self.status_path, json.dumps(status, indent=1).encode("utf-8"))
        if frame is not None and now - self._last_shot >= self.screenshot_every:
            ok, jpg = cv2.imencode(".jpg", frame, [cv2.IMWRITE_JPEG_QUALITY, 70])
            if ok:
                _atomic_write(self.screenshot_path, jpg.tobytes())
                self._last_shot = now
        return status
