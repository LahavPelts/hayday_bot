"""Command line for the Hay Day bot. Run `python main.py --help`."""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

import cv2

from bot.config import Settings
from bot.device import AdbDevice, DeviceError
from bot.geometry import Point
from bot.knowledge import GameData
from bot.logging_setup import setup_logging
from bot.planner import plan_production
from bot.runner import REQUIRED_TEMPLATES, build_bot, missing_templates
from bot.util import PROJECT_ROOT
from bot.vision.classifier import ScreenClassifier
from bot.vision.templates import TemplateLibrary, Vision


def _device(settings: Settings, connect: bool = True) -> AdbDevice:
    d = settings.device
    dev = AdbDevice(d.adb_path, d.serial, d.package, d.drag_method)
    if connect:
        dev.connect()
    return dev


def _frame(settings: Settings, image: str | None):
    if image:
        img = cv2.imread(image, cv2.IMREAD_COLOR)
        if img is None:
            sys.exit(f"cannot read image {image}")
        return img
    return _device(settings).capture()


def _vision(settings: Settings) -> Vision:
    return Vision(TemplateLibrary(settings.vision.template_dir), settings.vision.threshold)


def cmd_devices(settings, args):
    dev = _device(settings, connect=False)
    found = dev.devices()
    print("\n".join(found) if found else "no devices; start the emulator and enable ADB")


def cmd_doctor(settings, args):
    ok = True

    def check(label, fn):
        nonlocal ok
        try:
            result = fn()
            print(f"[ok]   {label}: {result}")
            return result
        except Exception as e:
            ok = False
            print(f"[fail] {label}: {e}")
            return None

    dev = _device(settings, connect=False)
    check("adb devices", lambda: dev.devices() or "none listed")
    check("connect", lambda: dev.connect() or settings.device.serial)
    size = check("screen size", dev.screen_size)
    if size and tuple(size) != tuple(settings.device.resolution):
        ok = False
        print(f"[fail] resolution: device is {size}, settings say {settings.device.resolution}")
    check("Hay Day installed", lambda: _require(
        settings.device.package in dev.shell("pm list packages"), "package not found"))
    has_me = check("input motionevent", dev.supports_motionevent)
    if has_me is False and settings.device.drag_method == "motionevent":
        ok = False
        print("[fail] this Android has no 'input motionevent'; set device.drag_method: swipe "
              "or use an emulator with a newer Android")
    lib = TemplateLibrary(settings.vision.template_dir)
    missing = missing_templates(lib, REQUIRED_TEMPLATES)
    if missing:
        ok = False
        print(f"[fail] required templates missing: {', '.join(missing)}")
    else:
        print("[ok]   required templates present")
    print("\nall good" if ok else "\nfix the items marked [fail]")


def _require(cond, msg):
    if not cond:
        raise RuntimeError(msg)
    return "yes"


def cmd_screenshot(settings, args):
    out = Path(args.output) if args.output else PROJECT_ROOT / "screenshots" / "latest.png"
    out.parent.mkdir(parents=True, exist_ok=True)
    cv2.imwrite(str(out), _device(settings).capture())
    print(f"saved {out}")


def cmd_tap(settings, args):
    _device(settings).tap(Point(args.x, args.y))


def cmd_swipe(settings, args):
    _device(settings).swipe(Point(args.x1, args.y1), Point(args.x2, args.y2), args.ms)


def cmd_start(settings, args):
    _device(settings).start_game()
    print("started")


def cmd_stop(settings, args):
    _device(settings).stop_game()
    print("stopped")


def cmd_classify(settings, args):
    vision = _vision(settings)
    clf = ScreenClassifier.from_yaml(vision, settings.config_dir / "screens.yaml")
    screen = clf.identify(_frame(settings, args.image))
    print(f"screen: {screen.name} (interrupt={screen.is_interrupt})")
    for m in screen.matches:
        print(f"  {m.name} at {m.rect} score {m.score:.3f}")


def cmd_find(settings, args):
    vision = _vision(settings)
    frame = _frame(settings, args.image)
    threshold = args.threshold if args.threshold is not None else settings.vision.threshold
    matches = vision.find_all(frame, args.template, threshold=threshold)
    best = vision.best_score(frame, args.template)
    print(f"best score {best:.3f} (threshold {threshold})")
    for m in matches:
        print(f"  match at {m.rect} centre {m.center} score {m.score:.3f}")
    if args.show and matches:
        for m in matches:
            r = m.rect
            cv2.rectangle(frame, (r.x, r.y), (r.right, r.bottom), (0, 0, 255), 2)
        cv2.imshow(args.template, frame)
        cv2.waitKey(0)


def cmd_check_templates(settings, args):
    """Best score of every template across a folder of screenshots."""
    vision = _vision(settings)
    shots = sorted(Path(args.folder).glob("*.png"))
    if not shots:
        sys.exit(f"no .png screenshots in {args.folder}")
    frames = [cv2.imread(str(p)) for p in shots]
    for name in vision.library.names():
        scores = [(vision.best_score(f, name), p.name) for f, p in zip(frames, shots)]
        best, where = max(scores)
        flag = "ok " if best >= settings.vision.threshold else "LOW"
        print(f"{flag} {best:.3f}  {name}  (best in {where})")


def _parse_amounts(items):
    out = {}
    for item in items or []:
        name, _, qty = item.partition("=")
        out[name.strip()] = int(qty or 1)
    return out


def cmd_plan(settings, args):
    data = GameData.load(settings.data_dir)
    plan = plan_production(_parse_amounts(args.items), _parse_amounts(args.have), data)
    print(plan)


def cmd_run(settings, args):
    lib = TemplateLibrary(settings.vision.template_dir)
    missing = missing_templates(lib, REQUIRED_TEMPLATES)
    if missing and not args.force:
        sys.exit("Capture these templates first (see assets/templates/README.md): "
                 + ", ".join(missing) + "\nOr pass --force to run anyway.")
    bot = build_bot(settings, dry_run=args.dry_run)
    if not bot.ctx.layout.field_blocks:
        print("note: no field blocks in config/farm_layout.yaml, so there is nothing to farm yet. "
              "Run tools/calibrate_fields.py first.")
    bot.run(max_steps=args.max_steps)


def main(argv=None):
    p = argparse.ArgumentParser(description="Hay Day bot")
    p.add_argument("--config", default=None, help="settings file (default config/settings.yaml)")
    p.add_argument("-v", "--verbose", action="store_true")
    sub = p.add_subparsers(dest="cmd", required=True)

    sub.add_parser("devices", help="list ADB devices").set_defaults(fn=cmd_devices)
    sub.add_parser("doctor", help="check the setup").set_defaults(fn=cmd_doctor)

    s = sub.add_parser("screenshot", help="save a screenshot")
    s.add_argument("-o", "--output")
    s.set_defaults(fn=cmd_screenshot)

    s = sub.add_parser("tap", help="tap a point")
    s.add_argument("x", type=int)
    s.add_argument("y", type=int)
    s.set_defaults(fn=cmd_tap)

    s = sub.add_parser("swipe", help="swipe between two points")
    for a in ("x1", "y1", "x2", "y2"):
        s.add_argument(a, type=int)
    s.add_argument("--ms", type=int, default=500)
    s.set_defaults(fn=cmd_swipe)

    sub.add_parser("start-game", help="open Hay Day").set_defaults(fn=cmd_start)
    sub.add_parser("stop-game", help="close Hay Day").set_defaults(fn=cmd_stop)

    s = sub.add_parser("classify", help="say which screen is showing")
    s.add_argument("image", nargs="?", help="a screenshot file (default: live screen)")
    s.set_defaults(fn=cmd_classify)

    s = sub.add_parser("find", help="look for a template")
    s.add_argument("template")
    s.add_argument("image", nargs="?")
    s.add_argument("--threshold", type=float)
    s.add_argument("--show", action="store_true", help="open a window with the matches drawn")
    s.set_defaults(fn=cmd_find)

    s = sub.add_parser("check-templates", help="score every template against a folder of screenshots")
    s.add_argument("folder")
    s.set_defaults(fn=cmd_check_templates)

    s = sub.add_parser("plan", help="what to grow and make for some items")
    s.add_argument("items", nargs="+", help="e.g. bread=2 cheese=1")
    s.add_argument("--have", nargs="*", help="current stock, e.g. wheat=4 milk=1")
    s.set_defaults(fn=cmd_plan)

    s = sub.add_parser("run", help="run the bot")
    s.add_argument("--dry-run", action="store_true", help="look and plan, but only log taps")
    s.add_argument("--max-steps", type=int)
    s.add_argument("--force", action="store_true", help="run even if required templates are missing")
    s.set_defaults(fn=cmd_run)

    args = p.parse_args(argv)
    settings = Settings.load(args.config)
    setup_logging(settings.bot.log_dir if args.cmd == "run" else None, args.verbose)
    try:
        args.fn(settings, args)
    except DeviceError as e:
        sys.exit(f"device error: {e}")


if __name__ == "__main__":
    main()
