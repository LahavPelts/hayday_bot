"""Cheap pixel-colour checks, e.g. whether a button is green (enabled) or grey."""

from __future__ import annotations

import numpy as np

from ..geometry import Point, Rect

BGR = tuple[int, int, int]


def pixel(frame: np.ndarray, p: Point) -> BGR:
    b, g, r = frame[p.y, p.x][:3]
    return int(b), int(g), int(r)


def color_close(a: BGR, b: BGR, tolerance: int) -> bool:
    return all(abs(x - y) <= tolerance for x, y in zip(a, b))


def matches_color(frame: np.ndarray, p: Point, bgr: BGR, tolerance: int = 20) -> bool:
    return color_close(pixel(frame, p), bgr, tolerance)


def region_mean(frame: np.ndarray, rect: Rect) -> BGR:
    r = rect.clip(frame.shape[1], frame.shape[0])
    if r.w == 0 or r.h == 0:
        raise ValueError(f"region {rect} is outside the frame")
    mean = frame[r.y:r.bottom, r.x:r.right, :3].reshape(-1, 3).mean(axis=0)
    return int(mean[0]), int(mean[1]), int(mean[2])


def fraction_of_color(frame: np.ndarray, rect: Rect, bgr: BGR, tolerance: int = 20) -> float:
    """Share of pixels in rect within tolerance of bgr (0..1)."""
    r = rect.clip(frame.shape[1], frame.shape[0])
    if r.w == 0 or r.h == 0:
        return 0.0
    area = frame[r.y:r.bottom, r.x:r.right, :3].astype(np.int16)
    target = np.array(bgr, dtype=np.int16)
    close = np.all(np.abs(area - target) <= tolerance, axis=2)
    return float(close.mean())
