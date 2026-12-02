"""Save screenshots while you play, to build templates and test data.

    python tools/capture.py                 # press Enter to save, q + Enter to quit
    python tools/capture.py --every 5       # save one every 5 seconds until Ctrl+C
"""

from __future__ import annotations

import argparse
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import cv2  # noqa: E402

from bot.config import Settings  # noqa: E402
from bot.runner import connect_device  # noqa: E402
from bot.util import PROJECT_ROOT  # noqa: E402


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--every", type=float, help="seconds between automatic captures")
    p.add_argument("--out", default=str(PROJECT_ROOT / "screenshots" / "raw"))
    args = p.parse_args()

    # Saved at the bot's resolution, so templates cut from them match.
    dev = connect_device(Settings.load())
    out = Path(args.out)
    out.mkdir(parents=True, exist_ok=True)

    def save():
        path = out / f"{time.strftime('%Y%m%d-%H%M%S')}.png"
        cv2.imwrite(str(path), dev.capture())
        print(f"saved {path}")

    try:
        if args.every:
            while True:
                save()
                time.sleep(args.every)
        else:
            while input("Enter to capture, q to quit: ").strip().lower() != "q":
                save()
    except KeyboardInterrupt:
        pass


if __name__ == "__main__":
    main()
