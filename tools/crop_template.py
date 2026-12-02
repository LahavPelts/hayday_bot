"""Cut a template out of a screenshot.

    python tools/crop_template.py screenshots/farm.png buttons/close_red

A window opens: drag a box around the part you want, press Enter or Space to
save, or c to cancel. The template is saved to assets/templates/<name>.png and
the box is printed so you can use it as a search region in config/screens.yaml.
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import cv2  # noqa: E402

from bot.config import Settings  # noqa: E402


def crop(image_path: str, name: str, template_dir: Path) -> Path | None:
    img = cv2.imread(image_path, cv2.IMREAD_COLOR)
    if img is None:
        sys.exit(f"cannot read {image_path}")
    x, y, w, h = cv2.selectROI(f"select {name} (Enter to save, c to cancel)", img,
                               showCrosshair=True)
    cv2.destroyAllWindows()
    if w == 0 or h == 0:
        print("cancelled")
        return None
    out = template_dir / f"{name}.png"
    out.parent.mkdir(parents=True, exist_ok=True)
    cv2.imwrite(str(out), img[y:y + h, x:x + w])
    print(f"saved {out}")
    print(f"box: [{x}, {y}, {w}, {h}]  centre: [{x + w // 2}, {y + h // 2}]")
    return out


def main():
    p = argparse.ArgumentParser()
    p.add_argument("image")
    p.add_argument("name", help="template name, e.g. buttons/close_red")
    args = p.parse_args()
    crop(args.image, args.name, Settings.load().vision.template_dir)


if __name__ == "__main__":
    main()
