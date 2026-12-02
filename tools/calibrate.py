"""Record where fields, animals or a building are, relative to a landmark.

    python main.py screenshot -o screenshots/farm.png
    python tools/calibrate.py field    screenshots/farm.png --name main --crop wheat
    python tools/calibrate.py pen      screenshots/farm.png --name chickens --animal chicken
    python tools/calibrate.py building screenshots/farm.png --name bakery --make bread --queue 2

Steps (a window guides you; Enter confirms each step, right-click undoes a point):
  1. Drag a box around a landmark next to it that never moves or animates
     (a fence corner, a decoration). Enter to confirm.
  2. field: click the centre of each field in the order a finger should pass
     over them (snake back and forth across rows).
     pen: click each animal, in a path that passes over all of them.
     building: click the building once.
  3. Click one spot of empty grass near it. Tapping it closes menus.
  4. Click a second spot of empty grass to start camera pans from.

The landmark is saved as the template farm/anchor_<name>, and the entry is
written to config/farm_layout.yaml.
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import yaml  # noqa: E402

from bot.util import load_yaml  # noqa: E402

WINDOW = "calibrate"
SECTIONS = {"field": "field_blocks", "pen": "animal_pens", "building": "buildings"}


def make_entry(kind: str, anchor: str, anchor_center, points, dismiss, pan_from, **opts) -> dict:
    """The farm_layout.yaml entry for what was clicked (screen pixels in, offsets out)."""
    ax, ay = anchor_center
    rel = [[int(x - ax), int(y - ay)] for x, y in points]
    entry = {
        "anchor": anchor,
        "anchor_home": [int(ax), int(ay)],
        "pan_from": [int(pan_from[0]), int(pan_from[1])],
        "dismiss": [int(dismiss[0] - ax), int(dismiss[1] - ay)],
    }
    if kind == "field":
        entry = {"crop": opts.get("crop", "wheat"), **entry, "fields": rel}
    elif kind == "pen":
        entry = {"animal": opts.get("animal", "chicken"), **entry, "animals": rel}
        if opts.get("tools"):
            entry["tools"] = list(opts["tools"])
    elif kind == "building":
        if len(rel) != 1:
            raise ValueError("click the building exactly once")
        make = list(opts.get("make") or [])
        if not make:
            raise ValueError("say what the building should make with --make")
        entry = {**entry, "point": rel[0], "make": make, "queue": int(opts.get("queue", 2))}
    else:
        raise ValueError(f"unknown kind {kind!r}")
    return entry


def update_layout(layout: dict | None, kind: str, name: str, entry: dict) -> dict:
    layout = dict(layout or {})
    section = dict(layout.get(SECTIONS[kind]) or {})
    section[name] = entry
    layout[SECTIONS[kind]] = section
    return layout


def click_points(img, prompt: str, single: bool = False):
    import cv2

    points: list[tuple[int, int]] = []

    def redraw():
        view = img.copy()
        for i, (x, y) in enumerate(points):
            cv2.circle(view, (x, y), 6, (0, 0, 255), -1)
            cv2.putText(view, str(i + 1), (x + 8, y - 8), cv2.FONT_HERSHEY_SIMPLEX, 0.6, (0, 0, 255), 2)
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


def main(argv=None):
    import cv2

    from bot.config import Settings

    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("kind", choices=sorted(SECTIONS))
    p.add_argument("image")
    p.add_argument("--name", default="main")
    p.add_argument("--crop", default="wheat", help="field: crop to plant")
    p.add_argument("--animal", default="chicken", help="pen: animal name from data/products.yaml")
    p.add_argument("--tools", nargs=2, metavar=("COLLECT", "FEED"),
                   help="pen: templates of the collect tool and the feed (default tools/basket feed/<feed>)")
    p.add_argument("--make", nargs="*", help="building: products to queue, first choice first")
    p.add_argument("--queue", type=int, default=2, help="building: how many to add per visit")
    args = p.parse_args(argv)

    settings = Settings.load()
    img = cv2.imread(args.image, cv2.IMREAD_COLOR)
    if img is None:
        sys.exit(f"cannot read {args.image}")

    x, y, w, h = cv2.selectROI(WINDOW, img, showCrosshair=True)
    if w == 0 or h == 0:
        sys.exit("cancelled")
    anchor = f"farm/anchor_{args.name}"
    anchor_path = settings.vision.template_dir / f"{anchor}.png"
    anchor_path.parent.mkdir(parents=True, exist_ok=True)
    cv2.imwrite(str(anchor_path), img[y:y + h, x:x + w])
    center = (x + w // 2, y + h // 2)

    prompt = {"field": "Click fields in drag order. Right-click undo. Enter done.",
              "pen": "Click each animal. Right-click undo. Enter done.",
              "building": "Click the building. Enter."}[args.kind]
    points = click_points(img, prompt, single=args.kind == "building")
    dismiss = click_points(img, "Click empty grass (closes menus). Enter.", single=True)[0]
    pan_from = click_points(img, "Click empty grass to pan from. Enter.", single=True)[0]
    cv2.destroyAllWindows()

    entry = make_entry(args.kind, anchor, center, points, dismiss, pan_from, crop=args.crop,
                       animal=args.animal, tools=args.tools, make=args.make, queue=args.queue)
    layout_path = settings.config_dir / "farm_layout.yaml"
    layout = update_layout(load_yaml(layout_path) if layout_path.exists() else {}, args.kind, args.name, entry)
    with open(layout_path, "w", encoding="utf-8") as f:
        yaml.safe_dump(layout, f, sort_keys=False, default_flow_style=None)
    print(f"saved landmark {anchor_path}")
    print(f"saved {args.kind} {args.name!r} to {layout_path}")


if __name__ == "__main__":
    main()
