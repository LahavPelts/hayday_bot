import numpy as np

from bot.geometry import Point, Rect
from bot.vision import color
from bot.vision.classifier import ScreenClassifier
from bot.vision.ocr import parse_number, parse_timer
from bot.vision.templates import find, find_all
from conftest import background, paste, texture


def test_find_locates_template():
    tpl = texture(1)
    frame = paste(background(), tpl, (300, 200))
    m = find(frame, tpl, 0.9, name="t")
    assert m is not None
    assert m.center.distance_to(Point(300, 200)) <= 1
    assert m.score > 0.99


def test_find_returns_none_when_absent():
    assert find(background(), texture(1), 0.85) is None


def test_find_respects_region():
    tpl = texture(2)
    frame = paste(background(), tpl, (300, 200))
    assert find(frame, tpl, 0.9, region=Rect(600, 0, 300, 300)) is None
    m = find(frame, tpl, 0.9, region=Rect(200, 100, 200, 200))
    assert m is not None and m.center.distance_to(Point(300, 200)) <= 1


def test_find_all_returns_each_copy_once():
    tpl = texture(3)
    frame = background()
    centers = [(100, 100), (400, 300), (900, 600)]
    for c in centers:
        frame = paste(frame, tpl, c)
    matches = find_all(frame, tpl, 0.9)
    assert len(matches) == 3
    found = sorted((m.center.x, m.center.y) for m in matches)
    for (fx, fy), (cx, cy) in zip(found, sorted(centers)):
        assert abs(fx - cx) <= 1 and abs(fy - cy) <= 1


def test_transparent_template_ignores_background():
    tpl = texture(4)
    rgba = np.dstack([tpl, np.full(tpl.shape[:2], 255, np.uint8)])
    rgba[:5, :, 3] = 0  # top rows transparent
    frame = paste(background(), tpl, (500, 300))
    frame[300 - 15:300 - 10, 480:520] = (0, 0, 255)  # change pixels under the transparent part
    m = find(frame, rgba, 0.9)
    assert m is not None and m.center.distance_to(Point(500, 300)) <= 1


def test_vision_warns_and_skips_missing_template(vision):
    assert vision.find(background(), "nope/missing") is None


def test_classifier_picks_first_matching_screen(library, vision):
    library.add("popup/x", texture(10))
    library.add("hud/shop", texture(11))
    rules = ScreenClassifier.parse_rules([
        {"name": "popup", "any": ["popup/x"], "interrupt": True},
        {"name": "farm", "all": ["hud/shop"]},
    ])
    clf = ScreenClassifier(vision, rules)
    farm = paste(background(), texture(11), (1200, 650))
    assert clf.identify(farm).name == "farm"
    assert not clf.identify(farm).is_interrupt

    with_popup = paste(farm, texture(10), (640, 360))
    s = clf.identify(with_popup)
    assert s.name == "popup" and s.is_interrupt

    s = clf.identify(background())
    assert s.is_unknown and s.is_interrupt


def test_classifier_region_and_all(library, vision):
    library.add("a", texture(20))
    library.add("b", texture(21))
    rules = ScreenClassifier.parse_rules([
        {"name": "both", "all": [{"template": "a", "region": [0, 0, 400, 400]}, "b"]},
    ])
    clf = ScreenClassifier(vision, rules)
    frame = paste(paste(background(), texture(20), (100, 100)), texture(21), (800, 500))
    assert clf.identify(frame).name == "both"
    moved = paste(paste(background(), texture(20), (900, 100)), texture(21), (800, 500))
    assert clf.identify(moved).is_unknown


def test_color_helpers():
    frame = np.zeros((100, 100, 3), np.uint8)
    frame[10:20, 10:20] = (0, 200, 0)
    assert color.matches_color(frame, Point(15, 15), (0, 200, 0), 5)
    assert not color.matches_color(frame, Point(50, 50), (0, 200, 0), 5)
    assert color.fraction_of_color(frame, Rect(10, 10, 20, 10), (0, 200, 0), 5) == 0.5
    assert color.region_mean(frame, Rect(10, 10, 10, 10)) == (0, 200, 0)


def test_ocr_parsing():
    assert parse_number("12,345") == 12345
    assert parse_number("1 234") == 1234
    assert parse_number("abc") is None
    assert parse_timer("1h 20m") == 4800
    assert parse_timer("45s") == 45
    assert parse_timer("--") is None
