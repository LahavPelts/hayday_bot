"""Talking to the Android device or emulator that runs Hay Day.

`AdbDevice` drives a real emulator or phone through ADB. `FakeDevice` replays
images for tests, and `DryRunDevice` wraps a real device but only logs actions.
"""

from __future__ import annotations

import logging
import re
import subprocess
from dataclasses import dataclass, field
from typing import Callable, Protocol, Sequence

import cv2
import numpy as np

from .geometry import Point

log = logging.getLogger(__name__)

KEYCODE_BACK = 4
KEYCODE_HOME = 3


class DeviceError(RuntimeError):
    pass


class Device(Protocol):
    def capture(self) -> np.ndarray: ...
    def tap(self, p: Point) -> None: ...
    def swipe(self, start: Point, end: Point, duration_ms: int = 300) -> None: ...
    def drag_path(self, points: Sequence[Point]) -> None: ...
    def key(self, keycode: int) -> None: ...
    def start_game(self) -> None: ...
    def stop_game(self) -> None: ...
    def is_game_running(self) -> bool: ...


Runner = Callable[..., subprocess.CompletedProcess]


class AdbDevice:
    """Controls a device with the `adb` command-line tool."""

    def __init__(self, adb_path: str = "adb", serial: str | None = None,
                 package: str = "com.supercell.hayday", drag_method: str = "motionevent",
                 runner: Runner = subprocess.run, timeout: float = 20):
        if drag_method not in ("motionevent", "swipe"):
            raise ValueError(f"unknown drag_method {drag_method!r}")
        self.adb_path = adb_path
        self.serial = serial
        self.package = package
        self.drag_method = drag_method
        self._run_cmd = runner
        self.timeout = timeout

    # --- low level -------------------------------------------------------

    def _base(self) -> list[str]:
        cmd = [self.adb_path]
        if self.serial:
            cmd += ["-s", self.serial]
        return cmd

    def _run(self, args: Sequence[str], binary: bool = False, check: bool = True,
             timeout: float | None = None) -> subprocess.CompletedProcess:
        cmd = self._base() + list(args)
        try:
            result = self._run_cmd(cmd, capture_output=True, text=not binary,
                                   timeout=timeout or self.timeout)
        except FileNotFoundError as e:
            raise DeviceError(f"adb not found at {self.adb_path!r}. Install Android platform-tools "
                              "or set device.adb_path in config/settings.yaml") from e
        except subprocess.TimeoutExpired as e:
            raise DeviceError(f"adb timed out: {' '.join(cmd)}") from e
        if check and result.returncode != 0:
            err = result.stderr if isinstance(result.stderr, str) else (result.stderr or b"").decode(errors="replace")
            raise DeviceError(f"adb failed ({result.returncode}): {' '.join(cmd)}\n{err.strip()}")
        return result

    def shell(self, command: str, check: bool = True) -> str:
        return self._run(["shell", command], check=check).stdout or ""

    # --- connection ------------------------------------------------------

    def connect(self) -> None:
        """Connect over TCP when the serial looks like host:port (most emulators)."""
        if self.serial and ":" in self.serial:
            out = self._run(["connect", self.serial], check=False).stdout or ""
            if "connected" not in out:
                raise DeviceError(f"could not connect to {self.serial}: {out.strip()}")

    def devices(self) -> list[str]:
        out = self._run(["devices"], check=False).stdout or ""
        lines = out.strip().splitlines()[1:]
        return [ln.split()[0] for ln in lines if ln.strip().endswith("device")]

    def screen_size(self) -> tuple[int, int]:
        out = self.shell("wm size")
        sizes = re.findall(r"(\w+) size: (\d+)x(\d+)", out)
        if not sizes:
            raise DeviceError(f"cannot read screen size from: {out!r}")
        # An "Override size" line wins over "Physical size".
        found = {kind.lower(): (int(w), int(h)) for kind, w, h in sizes}
        return found.get("override", found.get("physical", next(iter(found.values()))))

    def supports_motionevent(self) -> bool:
        out = self._run(["shell", "input"], check=False)
        text = (out.stdout or "") + (out.stderr or "")
        return "motionevent" in text

    # --- seeing ----------------------------------------------------------

    def capture(self) -> np.ndarray:
        result = self._run(["exec-out", "screencap", "-p"], binary=True)
        data = np.frombuffer(result.stdout, dtype=np.uint8)
        img = cv2.imdecode(data, cv2.IMREAD_COLOR)
        if img is None:
            raise DeviceError("screencap returned no image (is the emulator screen on?)")
        return img

    # --- acting ----------------------------------------------------------

    def tap(self, p: Point) -> None:
        self.shell(f"input tap {p.x} {p.y}")

    def swipe(self, start: Point, end: Point, duration_ms: int = 300) -> None:
        self.shell(f"input swipe {start.x} {start.y} {end.x} {end.y} {int(duration_ms)}")

    def drag_path(self, points: Sequence[Point]) -> None:
        """Press at the first point, move through the rest, release at the last."""
        pts = list(points)
        if len(pts) < 2:
            raise ValueError("a drag needs at least two points")
        if self.drag_method == "swipe":
            if len(pts) > 2:
                log.debug("drag_method=swipe: dragging in a straight line from first to last point")
            self.swipe(pts[0], pts[-1], duration_ms=max(300, 120 * len(pts)))
            return
        cmds = [f"input motionevent DOWN {pts[0].x} {pts[0].y}", "sleep 0.15"]
        cmds += [f"input motionevent MOVE {p.x} {p.y}" for p in pts[1:]]
        cmds += [f"input motionevent UP {pts[-1].x} {pts[-1].y}"]
        self.shell("; ".join(cmds))

    def key(self, keycode: int) -> None:
        self.shell(f"input keyevent {int(keycode)}")

    # --- the game app ----------------------------------------------------

    def start_game(self) -> None:
        self.shell(f"monkey -p {self.package} -c android.intent.category.LAUNCHER 1")

    def stop_game(self) -> None:
        self.shell(f"am force-stop {self.package}")

    def is_game_running(self) -> bool:
        return bool(self.shell(f"pidof {self.package}", check=False).strip())


@dataclass
class Action:
    kind: str
    args: tuple


@dataclass
class FakeDevice:
    """A device for tests and offline development.

    `screen` is either a list of images (one per state, advanced after each action
    when `advance_on_action` is true) or a function that receives this device and
    returns the current image, which lets a test simulate how the game reacts.
    """

    screen: Sequence[np.ndarray] | Callable[["FakeDevice"], np.ndarray]
    advance_on_action: bool = True
    actions: list[Action] = field(default_factory=list)
    running: bool = True
    index: int = 0

    def _record(self, kind: str, *args) -> None:
        self.actions.append(Action(kind, args))
        if self.advance_on_action and not callable(self.screen):
            self.index = min(self.index + 1, len(self.screen) - 1)

    def capture(self) -> np.ndarray:
        if callable(self.screen):
            return self.screen(self).copy()
        return self.screen[self.index].copy()

    def tap(self, p: Point) -> None:
        self._record("tap", p)

    def swipe(self, start: Point, end: Point, duration_ms: int = 300) -> None:
        self._record("swipe", start, end, duration_ms)

    def drag_path(self, points: Sequence[Point]) -> None:
        self._record("drag", tuple(points))

    def key(self, keycode: int) -> None:
        self._record("key", keycode)

    def start_game(self) -> None:
        self.running = True
        self._record("start_game")

    def stop_game(self) -> None:
        self.running = False
        self._record("stop_game")

    def is_game_running(self) -> bool:
        return self.running

    def kinds(self) -> list[str]:
        return [a.kind for a in self.actions]


def aspect_difference(a: tuple[int, int], b: tuple[int, int]) -> float:
    """Relative difference between the width/height ratios of two sizes."""
    ra, rb = a[0] / a[1], b[0] / b[1]
    return abs(ra - rb) / rb


class ScaledDevice:
    """Shows the bot a screen of `base_size`, whatever size the device really is.

    Screenshots are resized to base_size and every point the bot sends is scaled
    back, so templates and calibrations made at 1280x720 keep working when the
    emulator runs at 1920x1080 or 1600x900. The real size is learned from each
    screenshot, so a rotation or resolution change is picked up.
    """

    def __init__(self, inner: Device, base_size: tuple[int, int],
                 real_size: tuple[int, int] | None = None):
        self.inner = inner
        self.base_size = (int(base_size[0]), int(base_size[1]))
        self.real_size = tuple(real_size) if real_size else None

    @property
    def scale(self) -> tuple[float, float]:
        if self.real_size is None:
            return 1.0, 1.0
        return self.real_size[0] / self.base_size[0], self.real_size[1] / self.base_size[1]

    @property
    def is_scaled(self) -> bool:
        return self.real_size is not None and self.real_size != self.base_size

    def to_device(self, p: Point) -> Point:
        sx, sy = self.scale
        return Point(int(round(p.x * sx)), int(round(p.y * sy)))

    def capture(self) -> np.ndarray:
        img = self.inner.capture()
        h, w = img.shape[:2]
        if self.real_size != (w, h):
            if aspect_difference((w, h), self.base_size) > 0.02:
                log.warning("screen is %dx%d, which is not the shape of %dx%d; templates may not match",
                            w, h, *self.base_size)
            self.real_size = (w, h)
        if (w, h) == self.base_size:
            return img
        interp = cv2.INTER_AREA if w > self.base_size[0] else cv2.INTER_LINEAR
        return cv2.resize(img, self.base_size, interpolation=interp)

    def tap(self, p: Point) -> None:
        self.inner.tap(self.to_device(p))

    def swipe(self, start: Point, end: Point, duration_ms: int = 300) -> None:
        self.inner.swipe(self.to_device(start), self.to_device(end), duration_ms)

    def drag_path(self, points: Sequence[Point]) -> None:
        self.inner.drag_path([self.to_device(p) for p in points])

    def key(self, keycode: int) -> None:
        self.inner.key(keycode)

    def start_game(self) -> None:
        self.inner.start_game()

    def stop_game(self) -> None:
        self.inner.stop_game()

    def is_game_running(self) -> bool:
        return self.inner.is_game_running()


class DryRunDevice:
    """Sees through a real device, but only logs the actions it would take."""

    def __init__(self, inner: Device):
        self.inner = inner
        self.actions: list[Action] = []

    def _log(self, kind: str, *args) -> None:
        self.actions.append(Action(kind, args))
        log.info("[dry run] %s %s", kind, " ".join(map(str, args)))

    def capture(self) -> np.ndarray:
        return self.inner.capture()

    def tap(self, p: Point) -> None:
        self._log("tap", p)

    def swipe(self, start: Point, end: Point, duration_ms: int = 300) -> None:
        self._log("swipe", start, end, duration_ms)

    def drag_path(self, points: Sequence[Point]) -> None:
        self._log("drag", list(points))

    def key(self, keycode: int) -> None:
        self._log("key", keycode)

    def start_game(self) -> None:
        self._log("start_game")

    def stop_game(self) -> None:
        self._log("stop_game")

    def is_game_running(self) -> bool:
        return self.inner.is_game_running()
