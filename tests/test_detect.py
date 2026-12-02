import cv2
import numpy as np
import pytest

from bot.geometry import Rect
from bot.util import PROJECT_ROOT
from bot.vision.detect import (areas, boxes_mask, clean_mask, coverage, estimate_shift, grass_point,
                               hsv_mask, interior_point, keep_large, sweep_path)

SHOTS = PROJECT_ROOT / "tests" / "screenshots"
RIPE = ((20, 150, 225), (33, 255, 255))


def diamond_mask(w=600, h=400, center=(300, 200), rx=200, ry=110):
    mask = np.zeros((h, w), np.uint8)
    cx, cy = center
    pts = np.array([(cx, cy - ry), (cx + rx, cy), (cx, cy + ry), (cx - rx, cy)], np.int32)
    cv2.fillPoly(mask, [pts], 255)
    return mask


def test_sweep_path_covers_a_diamond_and_stays_inside():
    mask = diamond_mask()
    path = sweep_path(mask, spacing=18, margin=4)
    assert len(path) > 10
    assert coverage(mask, path, radius=12) > 0.97
    for p in path:
        assert mask[p.y, p.x] == 255


def test_sweep_path_zigzags():
    mask = np.zeros((100, 200), np.uint8)
    mask[10:90, 20:180] = 255
    path = sweep_path(mask, spacing=20, margin=0)
    rows = [path[i:i + 2] for i in range(0, len(path), 2)]
    assert rows[0][0].x < rows[0][1].x   # first row left to right
    assert rows[1][0].x > rows[1][1].x   # second row right to left


def test_sweep_path_empty_and_thin():
    assert sweep_path(np.zeros((50, 50), np.uint8)) == []
    thin = np.zeros((50, 100), np.uint8)
    thin[20:24, 10:90] = 255
    assert len(sweep_path(thin, spacing=18)) == 2


def test_interior_point_is_deep_inside_and_avoids():
    mask = np.zeros((100, 200), np.uint8)
    mask[20:80, 20:180] = 255
    p = interior_point(mask)
    assert 80 <= p.x <= 120 and 45 <= p.y <= 55
    q = interior_point(mask, avoid=[(p, 40)])
    assert q.distance_to(p) > 40
    assert interior_point(np.zeros((10, 10), np.uint8)) is None


def test_keep_large_and_areas():
    mask = np.zeros((100, 100), np.uint8)
    mask[10:50, 10:50] = 255   # 1600
    mask[70:75, 70:75] = 255   # 25
    big = keep_large(mask, 100)
    assert big[30, 30] == 255 and big[72, 72] == 0
    found = areas(mask)
    assert found[0][1] == 1600 and found[0][0] == Rect(10, 10, 40, 40)


def test_boxes_mask():
    m = boxes_mask((50, 50), [Rect(10, 10, 10, 10)])
    assert m[15, 15] == 255 and m[25, 25] == 0 and int(m.sum() / 255) == 100


@pytest.mark.parametrize("dx,dy", [(0, 0), (40, 0), (-24, 16), (60, -32)])
def test_estimate_shift_follows_the_camera(dx, dy):
    img = cv2.imread(str(SHOTS / "farm_full_1.png"))
    m = np.float32([[1, 0, dx], [0, 1, dy]])
    moved = cv2.warpAffine(img, m, (img.shape[1], img.shape[0]), borderMode=cv2.BORDER_REFLECT)
    s = estimate_shift(img, moved)
    assert abs(s.x - dx) <= 4 and abs(s.y - dy) <= 4


def test_estimate_shift_ignores_a_popup_menu():
    img = cv2.imread(str(SHOTS / "farm_full_1.png"))
    with_menu = img.copy()
    cv2.circle(with_menu, (400, 400), 150, (240, 240, 240), -1)
    s = estimate_shift(img, with_menu)
    assert abs(s.x) <= 3 and abs(s.y) <= 3


def test_ripe_wheat_found_by_colour_on_real_screenshot():
    img = cv2.imread(str(SHOTS / "farm_ripe_wheat.png"))
    mask = keep_large(clean_mask(hsv_mask(img, *RIPE), 3, 9), 1500)
    found = areas(mask)
    assert len(found) == 1
    box, size = found[0]
    # the ripe block in the top half, not the green growing block bottom right
    assert box.x < 100 and box.right > 550 and box.bottom < 380
    assert size > 60000


def test_grass_point_lands_on_grass():
    img = cv2.imread(str(SHOTS / "farm_ripe_wheat.png"))
    p = grass_point(img)
    hsv = cv2.cvtColor(img, cv2.COLOR_BGR2HSV)[p.y, p.x]
    assert 33 <= hsv[0] <= 46
    ripe = hsv_mask(img, *RIPE)
    assert ripe[p.y, p.x] == 0
