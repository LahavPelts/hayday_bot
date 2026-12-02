"""Import template images from another folder, such as an older bot.

    python tools/import_templates.py assets/templates/imports/hayday_farm_bot.yaml --from ../hayday-farm-bot

The mapping file lists, for each template name, the source image and optionally
a box to cut out of it, a centre fraction to keep, or a mirror flip. Images are
scaled from the game size in the source screenshots to the resolution in
config/settings.yaml, so templates captured on a different screen still match.

Mapping file format:

    source_game_size: [1774, 995]      # size of the game picture in the source images
    templates:
      buttons/close_red: {from: templates/interface/close.png, center: 0.5}
      shop/price_max:    {from: templates/interface/arrow_left.png, flip: true}
      hud/shop_button:   {from: test-environments/boat_pos.png, box: [100, 880, 90, 80]}
    screenshots:                       # optional: full or partial screenshots for tests
      farm_full_1: {from: test-environments/boat_pos.png, box: [57, 33, 1774, 995], full: true}

Boxes are [x, y, w, h] in source pixels, before scaling. `full: true` resizes
the result to exactly the target resolution, for whole-screen images.
"""

from __future__ import annotations

import argparse
import sys
from dataclasses import dataclass
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import cv2  # noqa: E402
import numpy as np  # noqa: E402

from bot.config import Settings  # noqa: E402
from bot.util import PROJECT_ROOT, load_yaml  # noqa: E402


@dataclass(frozen=True)
class Entry:
    name: str
    source: str
    box: tuple[int, int, int, int] | None = None
    center: float | None = None
    flip: bool = False
    full: bool = False      # resize to exactly the target resolution (whole-screen images)

    @classmethod
    def parse(cls, name: str, raw) -> "Entry":
        if isinstance(raw, str):
            return cls(name, raw)
        box = tuple(int(v) for v in raw["box"]) if raw.get("box") else None
        center = float(raw["center"]) if raw.get("center") else None
        if center is not None and not 0 < center <= 1:
            raise ValueError(f"{name}: center must be between 0 and 1")
        return cls(name, raw["from"], box, center, bool(raw.get("flip", False)),
                   bool(raw.get("full", False)))


def scale_for(source_game_size, target_size) -> float:
    """Scale that turns the source game picture into the target resolution."""
    sw, sh = source_game_size
    tw, th = target_size
    sx, sy = tw / sw, th / sh
    if abs(sx - sy) / max(sx, sy) > 0.02:
        raise ValueError(f"source game size {sw}x{sh} and target {tw}x{th} have different shapes")
    return sx


def to_bgr(img: np.ndarray) -> np.ndarray:
    """Drop a fully opaque alpha channel; keep a real transparency mask."""
    if img.ndim == 2:
        return cv2.cvtColor(img, cv2.COLOR_GRAY2BGR)
    if img.shape[2] == 4 and img[:, :, 3].min() == 255:
        return np.ascontiguousarray(img[:, :, :3])
    return img


def convert(img: np.ndarray, entry: Entry, scale: float,
            target_size: tuple[int, int] | None = None) -> np.ndarray:
    img = to_bgr(img)
    if entry.box:
        x, y, w, h = entry.box
        if x < 0 or y < 0 or x + w > img.shape[1] or y + h > img.shape[0]:
            raise ValueError(f"{entry.name}: box {entry.box} is outside the {img.shape[1]}x{img.shape[0]} image")
        img = img[y:y + h, x:x + w]
    if entry.center:
        h, w = img.shape[:2]
        mh, mw = int(round(h * (1 - entry.center) / 2)), int(round(w * (1 - entry.center) / 2))
        img = img[mh:h - mh, mw:w - mw]
    if entry.flip:
        img = cv2.flip(img, 1)
    if entry.full:
        if target_size is None:
            raise ValueError(f"{entry.name}: full needs a target size")
        interp = cv2.INTER_AREA if img.shape[1] > target_size[0] else cv2.INTER_CUBIC
        return np.ascontiguousarray(cv2.resize(img, tuple(target_size), interpolation=interp))
    if scale != 1.0:
        h, w = img.shape[:2]
        size = (max(1, int(round(w * scale))), max(1, int(round(h * scale))))
        interp = cv2.INTER_AREA if scale < 1 else cv2.INTER_CUBIC
        img = cv2.resize(img, size, interpolation=interp)
    return np.ascontiguousarray(img)


def run_import(spec: dict, source_root: Path, template_dir: Path, screenshot_dir: Path,
               target_size, scale: float | None = None, only: set[str] | None = None,
               dry_run: bool = False) -> list[tuple[str, Path, tuple[int, int]]]:
    if scale is None:
        scale = scale_for(spec["source_game_size"], target_size)
    jobs = [(Entry.parse(n, r), template_dir) for n, r in (spec.get("templates") or {}).items()]
    jobs += [(Entry.parse(n, r), screenshot_dir) for n, r in (spec.get("screenshots") or {}).items()]
    done = []
    for entry, out_dir in jobs:
        if only and entry.name not in only:
            continue
        src = source_root / entry.source
        img = cv2.imread(str(src), cv2.IMREAD_UNCHANGED)
        if img is None:
            raise FileNotFoundError(f"{entry.name}: cannot read {src}")
        out = convert(img, entry, scale, tuple(target_size))
        path = out_dir / f"{entry.name}.png"
        if not dry_run:
            path.parent.mkdir(parents=True, exist_ok=True)
            cv2.imwrite(str(path), out, [cv2.IMWRITE_PNG_COMPRESSION, 9])
        done.append((entry.name, path, (out.shape[1], out.shape[0])))
    return done


def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("mapping", help="mapping YAML file")
    p.add_argument("--from", dest="source", required=True, help="folder the mapping's paths start from")
    p.add_argument("--scale", type=float, help="override the scale worked out from source_game_size")
    p.add_argument("--only", nargs="*", help="import only these names")
    p.add_argument("--screenshots-to", default=str(PROJECT_ROOT / "tests" / "screenshots"),
                   help="where to put entries from the screenshots section")
    p.add_argument("--dry-run", action="store_true")
    args = p.parse_args(argv)

    settings = Settings.load()
    spec = load_yaml(args.mapping)
    done = run_import(spec, Path(args.source), settings.vision.template_dir, Path(args.screenshots_to),
                      settings.device.resolution, args.scale, set(args.only) if args.only else None,
                      args.dry_run)
    for name, path, (w, h) in done:
        print(f"{'would write' if args.dry_run else 'wrote'} {path} ({w}x{h})")
    print(f"{len(done)} images")


if __name__ == "__main__":
    main()
