import numpy as np

from bot.device import FakeDevice, ScaledDevice, aspect_difference
from bot.geometry import Point


def frame(w, h):
    img = np.zeros((h, w, 3), np.uint8)
    img[: h // 2, : w // 2] = (0, 0, 255)  # top-left quarter red
    return img


def test_capture_is_resized_to_base():
    dev = ScaledDevice(FakeDevice([frame(1920, 1080)]), (1280, 720))
    img = dev.capture()
    assert img.shape == (720, 1280, 3)
    assert tuple(img[100, 100]) == (0, 0, 255)
    assert tuple(img[600, 1200]) == (0, 0, 0)
    assert dev.real_size == (1920, 1080) and dev.is_scaled


def test_points_are_scaled_back_to_the_device():
    inner = FakeDevice([frame(1920, 1080)])
    dev = ScaledDevice(inner, (1280, 720))
    dev.capture()
    dev.tap(Point(640, 360))
    dev.swipe(Point(0, 0), Point(100, 50), 400)
    dev.drag_path([Point(10, 10), Point(20, 30)])
    assert inner.actions[0].args[0] == Point(960, 540)
    assert inner.actions[1].args[:2] == (Point(0, 0), Point(150, 75))
    assert inner.actions[2].args[0] == (Point(15, 15), Point(30, 45))


def test_same_size_is_left_alone():
    inner = FakeDevice([frame(1280, 720)])
    dev = ScaledDevice(inner, (1280, 720))
    img = dev.capture()
    assert img.shape == (720, 1280, 3) and not dev.is_scaled
    dev.tap(Point(5, 7))
    assert inner.actions[0].args[0] == Point(5, 7)


def test_known_size_before_first_capture():
    inner = FakeDevice([frame(1600, 900)])
    dev = ScaledDevice(inner, (1280, 720), real_size=(1600, 900))
    dev.tap(Point(1280, 720))
    assert inner.actions[0].args[0] == Point(1600, 900)


def test_aspect_difference():
    assert aspect_difference((1920, 1080), (1280, 720)) < 0.001
    assert aspect_difference((2400, 1080), (1280, 720)) > 0.2
