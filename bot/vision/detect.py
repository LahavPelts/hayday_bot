"""Finding areas on the farm (ripe crops, empty fields, grass) and paths across them.

Ripe wheat is a noisy texture that template matching handles badly, but its
bright yellow is easy to pick out by colour. Empty fields have a striped soil
texture that template matching finds well. Both become a mask: white where the
area is, black elsewhere. A sweep path then zig-zags across the mask so a
dragged tool passes over every field in it.
"""

from __future__ import annotations

from typing import Iterable, Sequence

import cv2
import numpy as np

from ..geometry import Point, Rect

HSV = tuple[int, int, int]

# OpenCV HSV: hue 0-180, saturation and value 0-255.
GRASS_HSV: tuple[HSV, HSV] = ((33, 150, 140), (46, 255, 235))


def region_mask(shape: Sequence[int], region: Rect | None) -> np.ndarray:
    """255 inside region (or everywhere if None), 0 outside."""
    h, w = shape[:2]
    mask = np.zeros((h, w), np.uint8)
    r = Rect(0, 0, w, h) if region is None else region.clip(w, h)
    mask[r.y:r.bottom, r.x:r.right] = 255
    return mask


def hsv_mask(frame: np.ndarray, lower: HSV, upper: HSV, region: Rect | None = None) -> np.ndarray:
    hsv = cv2.cvtColor(frame, cv2.COLOR_BGR2HSV)
    mask = cv2.inRange(hsv, np.array(lower, np.uint8), np.array(upper, np.uint8))
    if region is not None:
        mask = cv2.bitwise_and(mask, region_mask(frame.shape, region))
    return mask


def clean_mask(mask: np.ndarray, open_px: int = 3, close_px: int = 9) -> np.ndarray:
    """Remove specks (open), then fill small gaps (close)."""
    out = mask
    if open_px > 1:
        out = cv2.morphologyEx(out, cv2.MORPH_OPEN, np.ones((open_px, open_px), np.uint8))
    if close_px > 1:
        out = cv2.morphologyEx(out, cv2.MORPH_CLOSE, np.ones((close_px, close_px), np.uint8))
    return out


def keep_large(mask: np.ndarray, min_area: int) -> np.ndarray:
    """Only the connected areas of at least min_area pixels."""
    n, labels, stats, _ = cv2.connectedComponentsWithStats((mask > 0).astype(np.uint8), connectivity=8)
    keep = np.zeros(n, bool)
    keep[1:] = stats[1:, cv2.CC_STAT_AREA] >= min_area
    return (keep[labels] * 255).astype(np.uint8)


def areas(mask: np.ndarray) -> list[tuple[Rect, int]]:
    """(bounding box, pixel count) of each connected area, biggest first."""
    n, _, stats, _ = cv2.connectedComponentsWithStats((mask > 0).astype(np.uint8), connectivity=8)
    out = [(Rect(int(s[0]), int(s[1]), int(s[2]), int(s[3])), int(s[4])) for s in stats[1:]]
    return sorted(out, key=lambda a: -a[1])


def boxes_mask(shape: Sequence[int], rects: Iterable[Rect], shrink: float = 1.0) -> np.ndarray:
    """A mask with each rectangle filled (optionally shrunk around its centre)."""
    mask = np.zeros(shape[:2], np.uint8)
    for r in rects:
        r = r.shrink(shrink) if shrink != 1.0 else r
        cv2.rectangle(mask, (r.x, r.y), (r.right - 1, r.bottom - 1), 255, thickness=-1)
    return mask


def _runs(row: np.ndarray) -> list[tuple[int, int]]:
    """(start, end) of each run of True values, end inclusive."""
    padded = np.concatenate([[0], row.astype(np.int8), [0]])
    d = np.diff(padded)
    starts = np.flatnonzero(d == 1)
    ends = np.flatnonzero(d == -1) - 1
    return list(zip(starts.tolist(), ends.tolist()))


def sweep_path(mask: np.ndarray, spacing: int = 18, margin: int = 4, min_run: int = 6) -> list[Point]:
    """Zig-zag rows across the mask, `spacing` pixels apart.

    Hay Day fields are diamonds; rows half a field high apart cross every field.
    Each row contributes the two ends of each stretch of mask it crosses, and the
    direction alternates so the finger never jumps back across the area.
    """
    ys, _ = np.nonzero(mask)
    if ys.size == 0:
        return []
    top, bottom = int(ys.min()), int(ys.max())
    first = top + min(spacing // 2, (bottom - top) // 2)
    path: list[Point] = []
    forward = True
    for y in range(first, bottom + 1, max(1, spacing)):
        runs = [(s, e) for s, e in _runs(mask[y] > 0) if e - s + 1 >= min_run]
        if not runs:
            continue
        segments = []
        for s, e in runs:
            if e - s > 2 * margin:
                s, e = s + margin, e - margin
            segments.append((s, e))
        if not forward:
            segments = [(e, s) for s, e in reversed(segments)]
        for a, b in segments:
            path.append(Point(int(a), y))
            if b != a:
                path.append(Point(int(b), y))
        forward = not forward
    return path


def interior_point(mask: np.ndarray, avoid: Iterable[tuple[Point, int]] = ()) -> Point | None:
    """The point deepest inside the mask (farthest from its edges).

    `avoid` lists (point, radius) circles to stay out of.
    """
    m = (mask > 0).astype(np.uint8)
    for p, r in avoid:
        cv2.circle(m, (p.x, p.y), int(r), 0, thickness=-1)
    if not m.any():
        return None
    dist = cv2.distanceTransform(m, cv2.DIST_L2, 5)
    # The deepest points often form a ridge (a rectangle's middle line); take
    # the one nearest the ridge's centre rather than its first pixel.
    ys, xs = np.nonzero(dist >= dist.max() - 1.0)
    cx, cy = xs.mean(), ys.mean()
    i = int(np.argmin((xs - cx) ** 2 + (ys - cy) ** 2))
    return Point(int(xs[i]), int(ys[i]))


def coverage(mask: np.ndarray, path: Sequence[Point], radius: int) -> float:
    """Share of mask pixels within `radius` of the path (for checking sweeps)."""
    if not len(path):
        return 0.0
    drawn = np.zeros(mask.shape[:2], np.uint8)
    pts = np.array([(p.x, p.y) for p in path], np.int32)
    cv2.polylines(drawn, [pts], False, 255, thickness=2 * radius + 1)
    if len(path) == 1:
        cv2.circle(drawn, (path[0].x, path[0].y), radius, 255, -1)
    inside = mask > 0
    total = int(inside.sum())
    return float((drawn[inside] > 0).sum()) / total if total else 0.0


def estimate_shift(before: np.ndarray, after: np.ndarray, scale: float = 0.25,
                   min_response: float = 0.05) -> Point:
    """How far the picture moved between two screenshots (camera pans).

    A menu popping up over part of the screen doesn't count: phase correlation
    follows what most of the picture does. Returns (0, 0) when unsure.
    """
    if before.shape != after.shape:
        return Point(0, 0)

    def prep(img):
        small = cv2.resize(img, None, fx=scale, fy=scale, interpolation=cv2.INTER_AREA)
        gray = cv2.cvtColor(small, cv2.COLOR_BGR2GRAY) if small.ndim == 3 else small
        return gray.astype(np.float32)

    a, b = prep(before), prep(after)
    window = cv2.createHanningWindow((a.shape[1], a.shape[0]), cv2.CV_32F)
    (dx, dy), response = cv2.phaseCorrelate(a, b, window)
    if response < min_response:
        return Point(0, 0)
    return Point(int(round(dx / scale)), int(round(dy / scale)))


def grass_point(frame: np.ndarray, region: Rect | None = None,
                exclude: np.ndarray | None = None,
                avoid: Iterable[tuple[Point, int]] = (),
                hsv: tuple[HSV, HSV] = GRASS_HSV) -> Point | None:
    """A spot of open grass, as far from anything else as possible.

    Tapping it closes a field menu without touching a field or a building.
    """
    mask = clean_mask(hsv_mask(frame, hsv[0], hsv[1], region), 5, 5)
    if exclude is not None:
        grow = cv2.dilate((exclude > 0).astype(np.uint8) * 255, np.ones((25, 25), np.uint8))
        mask = cv2.bitwise_and(mask, cv2.bitwise_not(grow))
    return interior_point(mask, avoid)
