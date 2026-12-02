"""The bot built from the real config files, run against real screenshots.

The screenshot never changes, so menus never open: this checks the wiring
(config -> tasks -> vision -> actions), not the game logic.
"""

import json

import cv2

from bot.config import Settings
from bot.device import FakeDevice
from bot.geometry import Rect
from bot.runner import build_bot
from bot.util import PROJECT_ROOT

SHOTS = PROJECT_ROOT / "tests" / "screenshots"


def settings_in(tmp_path):
    s = Settings.load()
    s.bot.log_dir = tmp_path / "logs"
    s.bot.state_file = tmp_path / "runtime" / "state.json"
    s.actions.delay_after_action = (0, 0)
    return s


def test_bot_runs_on_a_real_farm_screenshot(tmp_path):
    frame = cv2.imread(str(SHOTS / "farm_full_2.png"))
    dev = FakeDevice([frame])
    bot = build_bot(settings_in(tmp_path), device=dev)
    bot.sleeper = lambda s: None
    assert sorted(type(t).__name__ for t in bot.tasks.values()) == ["FarmCrops", "SellInShop"]

    labels = [bot.step() for _ in range(3)]
    assert labels[0] == "nothing:crops:auto:wheat"     # empty fields tapped, but no seed menu appears
    assert labels[1] == "failed:shop:sell"             # shop tapped, but it never opens
    assert labels[2] == "idle"
    assert bot.ctx.state.last_screen == "farm"

    taps = [a.args[0] for a in dev.actions if a.kind == "tap"]
    screen = Rect(0, 0, 1280, 720)
    assert taps and all(screen.contains(p) for p in taps)
    # first tap is inside the big block of empty fields
    assert Rect(246, 297, 486, 270).contains(taps[0])

    status = json.loads((tmp_path / "runtime" / "status.json").read_text())
    assert status["status"] == "running" and status["screen"] == "farm"
    assert any("shop:sell failed" in e["text"] for e in status["events"])


def test_dry_run_never_touches_the_device(tmp_path):
    frame = cv2.imread(str(SHOTS / "farm_full_2.png"))
    dev = FakeDevice([frame])
    bot = build_bot(settings_in(tmp_path), dry_run=True, device=dev)
    bot.sleeper = lambda s: None
    for _ in range(3):
        bot.step()
    assert dev.actions == []
    assert len(bot.ctx.device.actions) > 0


def test_popup_screens_are_closed_before_tasks(tmp_path):
    frame = cv2.imread(str(SHOTS / "silo_full_de.png"))
    canvas = cv2.copyMakeBorder(frame, 0, 720 - frame.shape[0], 0, 1280 - frame.shape[1],
                                cv2.BORDER_CONSTANT, value=(40, 40, 40))
    dev = FakeDevice([canvas])
    bot = build_bot(settings_in(tmp_path), device=dev)
    bot.sleeper = lambda s: None
    assert bot.step() == "recovery:handled"
    assert bot.ctx.state.has_flag("silo_full")
    assert bot.step() == "recovery:handled"     # still showing: closes again, no task runs
    assert all(a.kind == "tap" for a in dev.actions)
