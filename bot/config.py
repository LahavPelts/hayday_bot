"""Settings loaded from config/settings.yaml."""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from .util import PROJECT_ROOT, load_yaml, resolve


@dataclass
class DeviceSettings:
    adb_path: str = "adb"
    serial: str | None = None
    package: str = "com.supercell.hayday"
    resolution: tuple[int, int] = (1280, 720)
    drag_method: str = "motionevent"
    drag_step_px: int = 40


@dataclass
class VisionSettings:
    template_dir: Path = PROJECT_ROOT / "assets/templates"
    threshold: float = 0.85


@dataclass
class ActionSettings:
    tap_jitter_px: int = 4
    delay_after_action: tuple[float, float] = (0.4, 0.9)


@dataclass
class BotSettings:
    idle_sleep_max: float = 30
    max_task_failures: int = 3
    log_dir: Path = PROJECT_ROOT / "logs"
    state_file: Path = PROJECT_ROOT / "runtime/state.json"


@dataclass
class RecoverySettings:
    max_unknown_attempts: int = 3
    backoff_base: float = 5
    backoff_max: float = 120
    restart_wait: float = 25


@dataclass
class SafetySettings:
    allow_diamond_spending: bool = False


@dataclass
class Settings:
    device: DeviceSettings = field(default_factory=DeviceSettings)
    vision: VisionSettings = field(default_factory=VisionSettings)
    actions: ActionSettings = field(default_factory=ActionSettings)
    bot: BotSettings = field(default_factory=BotSettings)
    recovery: RecoverySettings = field(default_factory=RecoverySettings)
    safety: SafetySettings = field(default_factory=SafetySettings)
    config_dir: Path = PROJECT_ROOT / "config"
    data_dir: Path = PROJECT_ROOT / "data"

    @classmethod
    def load(cls, path: str | Path | None = None, root: Path = PROJECT_ROOT) -> "Settings":
        path = resolve(path or "config/settings.yaml", root)
        raw: dict[str, Any] = load_yaml(path) if path.exists() else {}
        return cls.from_dict(raw, root=root, config_dir=path.parent)

    @classmethod
    def from_dict(cls, raw: dict[str, Any], root: Path = PROJECT_ROOT,
                  config_dir: Path | None = None) -> "Settings":
        d = raw.get("device", {})
        v = raw.get("vision", {})
        a = raw.get("actions", {})
        b = raw.get("bot", {})
        r = raw.get("recovery", {})
        s = raw.get("safety", {})
        dev = DeviceSettings()
        vis = VisionSettings()
        act = ActionSettings()
        bot = BotSettings()
        rec = RecoverySettings()
        return cls(
            device=DeviceSettings(
                adb_path=d.get("adb_path", dev.adb_path),
                serial=d.get("serial", dev.serial),
                package=d.get("package", dev.package),
                resolution=tuple(d.get("resolution", dev.resolution)),
                drag_method=d.get("drag_method", dev.drag_method),
                drag_step_px=int(d.get("drag_step_px", dev.drag_step_px)),
            ),
            vision=VisionSettings(
                template_dir=resolve(v.get("template_dir", vis.template_dir), root),
                threshold=float(v.get("threshold", vis.threshold)),
            ),
            actions=ActionSettings(
                tap_jitter_px=int(a.get("tap_jitter_px", act.tap_jitter_px)),
                delay_after_action=tuple(a.get("delay_after_action", act.delay_after_action)),
            ),
            bot=BotSettings(
                idle_sleep_max=float(b.get("idle_sleep_max", bot.idle_sleep_max)),
                max_task_failures=int(b.get("max_task_failures", bot.max_task_failures)),
                log_dir=resolve(b.get("log_dir", bot.log_dir), root),
                state_file=resolve(b.get("state_file", bot.state_file), root),
            ),
            recovery=RecoverySettings(
                max_unknown_attempts=int(r.get("max_unknown_attempts", rec.max_unknown_attempts)),
                backoff_base=float(r.get("backoff_base", rec.backoff_base)),
                backoff_max=float(r.get("backoff_max", rec.backoff_max)),
                restart_wait=float(r.get("restart_wait", rec.restart_wait)),
            ),
            safety=SafetySettings(
                allow_diamond_spending=bool(s.get("allow_diamond_spending", False)),
            ),
            config_dir=config_dir or root / "config",
            data_dir=root / "data",
        )
