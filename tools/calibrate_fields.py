"""Record where a block of fields is, relative to a landmark.

    python main.py screenshot -o screenshots/farm.png
    python tools/calibrate_fields.py screenshots/farm.png --block main --crop wheat

Steps (a window guides you):
  1. Drag a box around a landmark next to the fields that never moves or
     animates (a fence corner, a decoration). Enter to confirm.
  2. Click the centre of each field in the order a finger should pass over them
     (snake back and forth across rows). Right-click undoes. Enter when done.
  3. Click one spot of empty grass near the fields. Tapping it closes menus.
  4. Click a second spot of empty grass to start camera pans from.

The landmark is saved as the template farm/anchor_<block>, and the block is
written to config/farm_layout.yaml.
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import cv2  # noqa: E402
import yaml  # noqa: E402

from bot.config import Settings  # noqa: E402
from bot.util import load_yaml  # noqa: E402

WINDOW = "calibrate"


def click_points(img, prompt: str, single: bool = False) -> list[tuple[int, int]]:
    points: list[tuple[int, int]] = []

    def redraw():
        view = img.copy()
        for i, (x, y) in enumerate(points):
            cv2.circle(view, (x, y), 6, (0, 0, 255), -1)
            cv2.putText(view, str(i + 1), (x + 8, y - 8), cv2.FONT_HERSHEY_SIMPLEX, 0.6,
                        (0, 0, 255), 2)
        for a, b in zip(points, points[1:]):
            cv2.line(view, a, b, (0, 200, 255), 2)
        cv2.putText(view, prompt, (10, 30), cv2.FONT_HERSHEY_SIMPLEX, 0.7, (255, 255, 255), 2)
        cv2.imshow(WINDOW, view)

    def on_mouse(event, x, y, flags, param):
        if event == cv2.EVENT_LBUTTONDOWN:
            if single:
                points.clear()
            points.append((x, y))
            redraw()
        elif event == cv2.EVENT_RBUTTONDOWN and points:
            points.pop()
            redraw()

    cv2.namedWindow(WINDOW)
    cv2.setMouseCallback(WINDOW, on_mouse)
    redraw()
    while True:
        key = cv2.waitKey(20) & 0xFF
        if key in (13, 10, 32) and points:
            break
        if key == 27:
            sys.exit("cancelled")
    return points


def main():
    p = argparse.ArgumentParser()
    p.add_argument("image")
    p.add_argument("--block", default="main")
    p.add_argument("--crop", default="wheat")
    args = p.parse_args()

    settings = Settings.load()
    img = cv2.imread(args.image, cv2.IMREAD_COLOR)
    if img is None:
        sys.exit(f"cannot read {args.image}")

    x, y, w, h = cv2.selectROI(WINDOW, img, showCrosshair=True)
    if w == 0 or h == 0:
        sys.exit("cancelled")
    anchor_name = f"farm/anchor_{args.block}"
    anchor_path = settings.vision.template_dir / f"{anchor_name}.png"
    anchor_path.parent.mkdir(parents=True, exist_ok=True)
    cv2.imwrite(str(anchor_path), img[y:y + h, x:x + w])
    ax, ay = x + w // 2, y + h // 2

    fields = click_points(img, "Click fields in drag order. Right-click undo. Enter done.")
    dismiss = click_points(img, "Click empty grass (closes menus). Enter.", single=True)[0]
    pan_from = click_points(img, "Click empty grass to pan from. Enter.", single=True)[0]
    cv2.destroyAllWindows()

    layout_path = settings.config_dir / "farm_layout.yaml"
    layout = load_yaml(layout_path) if layout_path.exists() else {}
    blocks = layout.get("field_blocks") or {}
    blocks[args.block] = {
        "crop": args.crop,
        "anchor": anchor_name,
        "anchor_home": [ax, ay],
        "pan_from": list(pan_from),
        "dismiss": [dismiss[0] - ax, dismiss[1] - ay],
        "fields": [[fx - ax, fy - ay] for fx, fy in fields],
    }
    layout["field_blocks"] = blocks
    with open(layout_path, "w", encoding="utf-8") as f:
        yaml.safe_dump(layout, f, sort_keys=False, default_flow_style=None)
    print(f"saved landmark {anchor_path}")
    print(f"saved block {args.block!r} with {len(fields)} fields to {layout_path}")


if __name__ == "__main__":
    main()
