import subprocess

import cv2
import numpy as np
import pytest

from bot.device import AdbDevice, DeviceError, DryRunDevice, FakeDevice
from bot.geometry import Point


class FakeRunner:
    def __init__(self, outputs=None, returncode=0):
        self.calls = []
        self.outputs = outputs or {}
        self.returncode = returncode

    def __call__(self, cmd, capture_output, text, timeout):
        self.calls.append(cmd)
        key = " ".join(cmd[cmd.index("shell") + 1:]) if "shell" in cmd else cmd[-1]
        out = self.outputs.get(key, b"" if not text else "")
        return subprocess.CompletedProcess(cmd, self.returncode, out, "" if text else b"")


def test_tap_and_swipe_commands():
    r = FakeRunner()
    d = AdbDevice("adb", "127.0.0.1:5555", runner=r)
    d.tap(Point(10, 20))
    d.swipe(Point(1, 2), Point(3, 4), 500)
    assert r.calls[0] == ["adb", "-s", "127.0.0.1:5555", "shell", "input tap 10 20"]
    assert r.calls[1][-1] == "input swipe 1 2 3 4 500"


def test_drag_path_motionevent_is_one_shell_call():
    r = FakeRunner()
    d = AdbDevice(runner=r)
    d.drag_path([Point(0, 0), Point(10, 0), Point(20, 5)])
    assert len(r.calls) == 1
    script = r.calls[0][-1]
    assert script.startswith("input motionevent DOWN 0 0")
    assert "input motionevent MOVE 10 0" in script
    assert script.endswith("input motionevent UP 20 5")


def test_drag_path_swipe_fallback():
    r = FakeRunner()
    d = AdbDevice(runner=r, drag_method="swipe")
    d.drag_path([Point(0, 0), Point(10, 0), Point(20, 5)])
    assert r.calls[0][-1].startswith("input swipe 0 0 20 5")


def test_capture_decodes_png():
    img = np.zeros((10, 20, 3), np.uint8)
    img[:, :, 2] = 255
    ok, png = cv2.imencode(".png", img)
    r = FakeRunner({"-p": png.tobytes()})
    out = AdbDevice(runner=r).capture()
    assert out.shape == (10, 20, 3) and out[0, 0, 2] == 255


def test_screen_size_prefers_override():
    r = FakeRunner({"wm size": "Physical size: 1080x1920\nOverride size: 720x1280\n"})
    assert AdbDevice(runner=r).screen_size() == (720, 1280)


def test_failure_raises_device_error():
    with pytest.raises(DeviceError):
        AdbDevice(runner=FakeRunner(returncode=1)).tap(Point(1, 1))


def test_missing_adb_is_explained():
    def runner(*a, **k):
        raise FileNotFoundError

    with pytest.raises(DeviceError, match="adb not found"):
        AdbDevice(runner=runner).tap(Point(1, 1))


def test_fake_device_advances_frames():
    frames = [np.zeros((2, 2, 3), np.uint8), np.ones((2, 2, 3), np.uint8)]
    d = FakeDevice(frames)
    assert d.capture().max() == 0
    d.tap(Point(0, 0))
    assert d.capture().max() == 1
    d.tap(Point(0, 0))
    assert d.capture().max() == 1
    assert d.kinds() == ["tap", "tap"]


def test_dry_run_only_logs_actions():
    inner = FakeDevice([np.zeros((2, 2, 3), np.uint8)])
    d = DryRunDevice(inner)
    d.tap(Point(1, 1))
    d.drag_path([Point(0, 0), Point(5, 5)])
    assert inner.actions == []
    assert [a.kind for a in d.actions] == ["tap", "drag"]
