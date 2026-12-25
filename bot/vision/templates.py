"""Finding small reference images (templates) in screenshots with OpenCV."""

from __future__ import annotations

import logging
from dataclasses import dataclass
from pathlib import Path

import cv2
import numpy as np

from ..geometry import Point, Rect
from ..util import load_yaml

log = logging.getLogger(__name__)

THRESHOLDS_FILE = "thresholds.yaml"


@dataclass(frozen=True)
class Match:
    name: str
    rect: Rect
    score: float

    @property
    def center(self) -> Point:
        return self.rect.center


class TemplateNotFound(KeyError):
    pass


class TemplateLibrary:
    """Loads templates from a folder. `buttons/close_red` is buttons/close_red.png.

    An optional thresholds.yaml in the folder gives templates their own match
    threshold, e.g. `shop/price_max: 0.65`.

    `scale` resizes every template as it's loaded, for screens where the game
    draws its buttons bigger or smaller than where the templates came from.
    """

    def __init__(self, root: str | Path | None = None, scale: float = 1.0):
        if not 0.2 <= scale <= 5:
            raise ValueError(f"template scale {scale} is out of range (0.2 to 5)")
        self.root = Path(root) if root else None
        self.scale = scale
        self._cache: dict[str, np.ndarray] = {}
        self._warned: set[str] = set()
        self.thresholds: dict[str, float] = {}
        if self.root and (self.root / THRESHOLDS_FILE).exists():
            raw = load_yaml(self.root / THRESHOLDS_FILE) or {}
            self.thresholds = {str(k): float(v) for k, v in raw.items()}

    def add(self, name: str, image: np.ndarray) -> None:
        self._cache[name] = image

    def path_for(self, name: str) -> Path | None:
        return self.root / f"{name}.png" if self.root else None

    def has(self, name: str) -> bool:
        if name in self._cache:
            return True
        p = self.path_for(name)
        return bool(p and p.exists())

    def get(self, name: str) -> np.ndarray:
        if name in self._cache:
            return self._cache[name]
        p = self.path_for(name)
        if p is None or not p.exists():
            raise TemplateNotFound(f"template {name!r} not found (expected {p})")
        img = cv2.imread(str(p), cv2.IMREAD_UNCHANGED)
        if img is None:
            raise TemplateNotFound(f"template {name!r} could not be read from {p}")
        if img.ndim == 2:
            img = cv2.cvtColor(img, cv2.COLOR_GRAY2BGR)
        img = resized(img, self.scale)
        self._cache[name] = img
        return img

    def warn_missing_once(self, name: str) -> None:
        if name not in self._warned:
            self._warned.add(name)
            log.warning("template %r is missing; capture it with tools/crop_template.py", name)

    def names(self) -> list[str]:
        names = set(self._cache)
        if self.root and self.root.exists():
            for p in self.root.rglob("*.png"):
                names.add(p.relative_to(self.root).with_suffix("").as_posix())
        return sorted(names)


def resized(template: np.ndarray, scale: float) -> np.ndarray:
    if scale == 1:
        return template
    h, w = template.shape[:2]
    size = (max(1, int(round(w * scale))), max(1, int(round(h * scale))))
    return cv2.resize(template, size, interpolation=cv2.INTER_AREA if scale < 1 else cv2.INTER_CUBIC)


def _prepare(template: np.ndarray) -> tuple[np.ndarray, np.ndarray | None]:
    """Split a template into BGR pixels and an optional mask from its alpha channel."""
    if template.ndim == 3 and template.shape[2] == 4:
        bgr = np.ascontiguousarray(template[:, :, :3])
        alpha = template[:, :, 3]
        if alpha.min() < 255:
            mask = (alpha > 127).astype(np.uint8) * 255
            return bgr, cv2.merge([mask, mask, mask])
        return bgr, None
    return template, None


def _score_map(frame: np.ndarray, template: np.ndarray) -> np.ndarray:
    tpl, mask = _prepare(template)
    if mask is None:
        scores = cv2.matchTemplate(frame, tpl, cv2.TM_CCOEFF_NORMED)
    else:
        try:
            scores = cv2.matchTemplate(frame, tpl, cv2.TM_CCOEFF_NORMED, mask=mask)
        except cv2.error:  # older OpenCV: masks only work with CCORR
            scores = cv2.matchTemplate(frame, tpl, cv2.TM_CCORR_NORMED, mask=mask)
    # Flat areas give NaN or inf; treat them as no match.
    return np.nan_to_num(scores, nan=0.0, posinf=0.0, neginf=0.0)


def _crop(frame: np.ndarray, region: Rect | None) -> tuple[np.ndarray, Point]:
    if region is None:
        return frame, Point(0, 0)
    r = region.clip(frame.shape[1], frame.shape[0])
    return frame[r.y:r.bottom, r.x:r.right], Point(r.x, r.y)


def find(frame: np.ndarray, template: np.ndarray, threshold: float = 0.85,
         region: Rect | None = None, name: str = "") -> Match | None:
    """Best match of template in frame (optionally within region), or None."""
    area, offset = _crop(frame, region)
    th, tw = template.shape[:2]
    if area.shape[0] < th or area.shape[1] < tw:
        return None
    scores = _score_map(area, template)
    _, best, _, loc = cv2.minMaxLoc(scores)
    if best < threshold:
        return None
    return Match(name, Rect(loc[0] + offset.x, loc[1] + offset.y, tw, th), float(best))


def find_all(frame: np.ndarray, template: np.ndarray, threshold: float = 0.85,
             region: Rect | None = None, name: str = "", max_results: int = 50) -> list[Match]:
    """All non-overlapping matches above threshold, best first."""
    area, offset = _crop(frame, region)
    th, tw = template.shape[:2]
    if area.shape[0] < th or area.shape[1] < tw:
        return []
    scores = _score_map(area, template)
    matches: list[Match] = []
    while len(matches) < max_results:
        _, best, _, loc = cv2.minMaxLoc(scores)
        if best < threshold:
            break
        x, y = loc
        matches.append(Match(name, Rect(x + offset.x, y + offset.y, tw, th), float(best)))
        # Suppress everything that would overlap this match.
        x1, y1 = max(0, x - tw + 1), max(0, y - th + 1)
        scores[y1:y + th, x1:x + tw] = -1.0
    return matches


def best_scale(frame: np.ndarray, template: np.ndarray, scales) -> tuple[float, float]:
    """Try the template at several sizes; return (scale, score) of the best match.

    Used to work out how much imported templates need resizing for a screen.
    """
    best = (1.0, 0.0)
    for s in scales:
        tpl = resized(template, s)
        if tpl.shape[1] > frame.shape[1] or tpl.shape[0] > frame.shape[0]:
            continue
        score = float(_score_map(frame, tpl).max())
        if score > best[1]:
            best = (float(s), score)
    return best


class Vision:
    """Template lookups by name.

    The threshold used is, in order: the one passed to the call, the template's
    own entry in thresholds.yaml, then the default given here.
    """

    def __init__(self, library: TemplateLibrary, threshold: float = 0.85):
        self.library = library
        self.threshold = threshold

    def _template(self, name: str) -> np.ndarray | None:
        try:
            return self.library.get(name)
        except TemplateNotFound:
            self.library.warn_missing_once(name)
            return None

    def threshold_for(self, name: str, threshold: float | None = None) -> float:
        if threshold is not None:
            return threshold
        return self.library.thresholds.get(name, self.threshold)

    def has(self, name: str) -> bool:
        return self.library.has(name)

    def find(self, frame: np.ndarray, name: str, threshold: float | None = None,
             region: Rect | None = None) -> Match | None:
        tpl = self._template(name)
        if tpl is None:
            return None
        return find(frame, tpl, self.threshold_for(name, threshold), region, name)

    def find_all(self, frame: np.ndarray, name: str, threshold: float | None = None,
                 region: Rect | None = None, max_results: int = 50) -> list[Match]:
        tpl = self._template(name)
        if tpl is None:
            return []
        return find_all(frame, tpl, self.threshold_for(name, threshold), region, name, max_results)

    def find_any(self, frame: np.ndarray, names, threshold: float | None = None,
                 region: Rect | None = None) -> Match | None:
        """First of several templates that is on screen, in the order given."""
        for name in names:
            m = self.find(frame, name, threshold, region)
            if m is not None:
                return m
        return None

    def exists(self, frame: np.ndarray, name: str, threshold: float | None = None,
               region: Rect | None = None) -> bool:
        return self.find(frame, name, threshold, region) is not None

    def best_score(self, frame: np.ndarray, name: str, region: Rect | None = None) -> float:
        """Highest score anywhere, useful for tuning thresholds."""
        tpl = self._template(name)
        if tpl is None:
            return 0.0
        area, _ = _crop(frame, region)
        if area.shape[0] < tpl.shape[0] or area.shape[1] < tpl.shape[1]:
            return 0.0
        return float(_score_map(area, tpl).max())
