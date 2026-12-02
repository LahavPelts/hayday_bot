import random

import pytest

from bot.geometry import Point, Rect, interpolate_path, jitter
from bot.util import format_duration, parse_duration


def test_rect_center_contains_and_clip():
    r = Rect(10, 20, 100, 50)
    assert r.center == Point(60, 45)
    assert r.contains(Point(10, 20))
    assert not r.contains(Point(110, 20))
    assert Rect(-10, -10, 30, 30).clip(100, 100) == Rect(0, 0, 20, 20)
    assert Rect(200, 200, 10, 10).clip(100, 100).w == 0


def test_jitter_stays_in_bounds():
    rng = random.Random(1)
    bounds = Rect(95, 95, 10, 10)
    for _ in range(200):
        p = jitter(Point(100, 100), 4, rng, bounds)
        assert bounds.contains(p)
        assert abs(p.x - 100) <= 4 and abs(p.y - 100) <= 4


def test_interpolate_keeps_endpoints_and_spacing():
    pts = [Point(0, 0), Point(100, 0), Point(100, 50)]
    path = interpolate_path(pts, 30)
    for p in pts:
        assert p in path
    assert path[0] == pts[0] and path[-1] == pts[-1]
    assert all(a.distance_to(b) <= 30 for a, b in zip(path, path[1:]))


@pytest.mark.parametrize("text,seconds", [
    ("2m", 120), ("1h 30m", 5400), ("45s", 45), ("1d 2h", 93600), (90, 90), ("30", 30),
])
def test_parse_duration(text, seconds):
    assert parse_duration(text) == seconds


@pytest.mark.parametrize("bad", ["", "soon", "5x", "2m later"])
def test_parse_duration_rejects_garbage(bad):
    with pytest.raises(ValueError):
        parse_duration(bad)


def test_format_duration():
    assert format_duration(45) == "45s"
    assert format_duration(5400) == "1h 30m"
