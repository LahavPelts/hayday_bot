import sys

import cv2
import numpy as np
import pytest

from bot.layout import FarmLayout
from bot.util import PROJECT_ROOT

sys.path.insert(0, str(PROJECT_ROOT / "tools"))

import calibrate  # noqa: E402
import import_templates as imp  # noqa: E402


# --- calibrate -------------------------------------------------------------------

def test_field_entry_is_relative_to_the_landmark():
    e = calibrate.make_entry("field", "farm/anchor_main", (500, 300), [(560, 340), (610, 365)],
                             (300, 450), (100, 600), crop="corn")
    assert e["crop"] == "corn" and e["anchor_home"] == [500, 300]
    assert e["fields"] == [[60, 40], [110, 65]] and e["dismiss"] == [-200, 150]
    layout = FarmLayout.from_dict(calibrate.update_layout({}, "field", "main", e))
    assert layout.field_blocks["main"].crop == "corn"


def test_pen_and_building_entries_load():
    pen = calibrate.make_entry("pen", "farm/anchor_coop", (400, 300), [(420, 330)], (300, 400), (50, 650),
                               animal="cow", tools=["tools/basket", "feed/cow_feed"])
    building = calibrate.make_entry("building", "farm/anchor_bakery", (700, 200), [(760, 260)],
                                    (600, 400), (50, 650), make=["bread"], queue=3)
    raw = calibrate.update_layout(calibrate.update_layout({}, "pen", "cows", pen), "building", "bakery", building)
    layout = FarmLayout.from_dict(raw)
    assert layout.animal_pens["cows"].animal == "cow"
    assert layout.buildings["bakery"].point.x == 60 and layout.buildings["bakery"].queue == 3


def test_building_needs_one_click_and_products():
    with pytest.raises(ValueError):
        calibrate.make_entry("building", "a", (0, 0), [(1, 1), (2, 2)], (0, 0), (0, 0), make=["bread"])
    with pytest.raises(ValueError):
        calibrate.make_entry("building", "a", (0, 0), [(1, 1)], (0, 0), (0, 0))


# --- import_templates --------------------------------------------------------------

def test_import_crops_scales_flips_and_resizes(tmp_path):
    src = tmp_path / "src"
    src.mkdir()
    img = np.zeros((200, 400, 4), np.uint8)
    img[:, :, 3] = 255
    img[:, :200, 2] = 255                 # left half red
    cv2.imwrite(str(src / "shot.png"), img)
    spec = {
        "source_game_size": [400, 225],
        "templates": {
            "a/left": {"from": "shot.png", "box": [0, 0, 100, 100]},
            "a/flipped": {"from": "shot.png", "box": [100, 0, 200, 100], "flip": True},
            "a/middle": {"from": "shot.png", "box": [0, 0, 100, 100], "center": 0.5},
        },
        "screenshots": {"full": {"from": "shot.png", "full": True}},
    }
    done = imp.run_import(spec, src, tmp_path / "tpl", tmp_path / "shots", (800, 450))
    sizes = {name: size for name, _, size in done}
    assert sizes["a/left"] == (200, 200)                # scale 2
    assert sizes["a/middle"] == (100, 100)
    assert sizes["full"] == (800, 450)
    left = cv2.imread(str(tmp_path / "tpl" / "a" / "left.png"), cv2.IMREAD_UNCHANGED)
    assert left.shape[2] == 3                           # opaque alpha dropped
    flipped = cv2.imread(str(tmp_path / "tpl" / "a" / "flipped.png"))
    assert flipped[50, 10, 2] == 0 and flipped[50, -10, 2] == 255   # red moved to the right


def test_import_rejects_bad_boxes_and_shapes(tmp_path):
    with pytest.raises(ValueError):
        imp.scale_for([400, 300], [1280, 720])
    entry = imp.Entry.parse("x", {"from": "a.png", "box": [0, 0, 500, 10]})
    with pytest.raises(ValueError):
        imp.convert(np.zeros((10, 10, 3), np.uint8), entry, 1.0)


def test_shipped_mapping_matches_the_templates():
    spec = imp.load_yaml(PROJECT_ROOT / "assets" / "templates" / "imports" / "hayday_farm_bot.yaml")
    for name in spec["templates"]:
        assert (PROJECT_ROOT / "assets" / "templates" / f"{name}.png").exists(), name
    for name in spec["screenshots"]:
        assert (PROJECT_ROOT / "tests" / "screenshots" / f"{name}.png").exists(), name
