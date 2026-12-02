"""Record where a block of fields is. Same as `python tools/calibrate.py field ...`.

    python tools/calibrate_fields.py screenshots/farm.png --block main --crop wheat
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

import calibrate  # noqa: E402


def main():
    p = argparse.ArgumentParser()
    p.add_argument("image")
    p.add_argument("--block", default="main")
    p.add_argument("--crop", default="wheat")
    args = p.parse_args()
    calibrate.main(["field", args.image, "--name", args.block, "--crop", args.crop])


if __name__ == "__main__":
    main()
