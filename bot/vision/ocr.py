"""Reading numbers and timers from the screen.

Needs `pytesseract` and the Tesseract program. Parsing helpers work without them.
"""

from __future__ import annotations

import re

import cv2
import numpy as np

from ..geometry import Rect
from ..util import parse_duration


class OcrUnavailable(RuntimeError):
    pass


def _tesseract():
    try:
        import pytesseract  # type: ignore
    except ImportError as e:
        raise OcrUnavailable("pip install pytesseract and install Tesseract to read text") from e
    return pytesseract


def preprocess(frame: np.ndarray, rect: Rect, scale: int = 3, invert: bool = False) -> np.ndarray:
    """Crop tightly, enlarge and binarise. Raises OCR accuracy a lot on game fonts."""
    r = rect.clip(frame.shape[1], frame.shape[0])
    crop = frame[r.y:r.bottom, r.x:r.right]
    gray = cv2.cvtColor(crop, cv2.COLOR_BGR2GRAY) if crop.ndim == 3 else crop
    gray = cv2.resize(gray, None, fx=scale, fy=scale, interpolation=cv2.INTER_CUBIC)
    _, binary = cv2.threshold(gray, 0, 255, cv2.THRESH_BINARY + cv2.THRESH_OTSU)
    if invert:
        binary = cv2.bitwise_not(binary)
    return binary


def parse_number(text: str) -> int | None:
    """'12,345' / '12 345' / '1.234' -> 12345. Returns None if there are no digits."""
    digits = re.sub(r"\D", "", text or "")
    return int(digits) if digits else None


def parse_timer(text: str) -> float | None:
    """'1h 20m' / '45s' / '2d 3h' -> seconds. Returns None if it can't be read."""
    cleaned = re.sub(r"[^0-9dhms ]", "", (text or "").lower()).strip()
    if not cleaned:
        return None
    try:
        return parse_duration(cleaned)
    except ValueError:
        return None


def read_text(frame: np.ndarray, rect: Rect, whitelist: str | None = None,
              invert: bool = False) -> str:
    tess = _tesseract()
    img = preprocess(frame, rect, invert=invert)
    config = "--psm 7"
    if whitelist:
        config += f" -c tessedit_char_whitelist={whitelist}"
    return tess.image_to_string(img, config=config).strip()


def read_number(frame: np.ndarray, rect: Rect, invert: bool = False) -> int | None:
    return parse_number(read_text(frame, rect, whitelist="0123456789,. ", invert=invert))


def read_timer(frame: np.ndarray, rect: Rect, invert: bool = False) -> float | None:
    return parse_timer(read_text(frame, rect, whitelist="0123456789dhms ", invert=invert))
