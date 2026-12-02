import sys
from pathlib import Path

import numpy as np
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from bot.actions import Actor  # noqa: E402
from bot.config import ActionSettings  # noqa: E402
from bot.vision.templates import TemplateLibrary, Vision  # noqa: E402

W, H = 1280, 720


def texture(seed: int, w: int = 40, h: int = 30) -> np.ndarray:
    """A random, distinctive image to use as a template."""
    rng = np.random.default_rng(seed)
    return rng.integers(0, 256, size=(h, w, 3), dtype=np.uint8)


def background(seed: int = 0) -> np.ndarray:
    """A smooth, low-contrast background so random templates stand out."""
    rng = np.random.default_rng(seed)
    base = np.full((H, W, 3), (60, 140, 80), dtype=np.int16)
    noise = rng.integers(-8, 9, size=(H, W, 3), dtype=np.int16)
    return np.clip(base + noise, 0, 255).astype(np.uint8)


def paste(frame: np.ndarray, img: np.ndarray, center) -> np.ndarray:
    """Copy img into frame centred on center (a Point or an (x, y) pair)."""
    cx, cy = (center.x, center.y) if hasattr(center, "x") else center
    out = frame.copy()
    h, w = img.shape[:2]
    x, y = cx - w // 2, cy - h // 2
    out[y:y + h, x:x + w] = img[:, :, :3]
    return out


@pytest.fixture
def library():
    return TemplateLibrary(None)


@pytest.fixture
def vision(library):
    return Vision(library, threshold=0.85)


@pytest.fixture
def no_sleep():
    calls = []
    return calls.append, calls


def make_actor(device, sleeps=None):
    settings = ActionSettings(tap_jitter_px=0, delay_after_action=(0, 0))
    return Actor(device, settings, drag_step_px=0,
                 sleeper=(sleeps.append if sleeps is not None else (lambda s: None)))
