import pytest

from bot.config import RecoverySettings
from bot.device import FakeDevice
from bot.geometry import Point
from bot.recovery import Outcome, PopupRule, RecoveryManager, StopBot
from conftest import background, make_actor, paste, texture


def manager(device, vision, rules, forbidden=None, sleeps=None):
    sleeps = [] if sleeps is None else sleeps
    actor = make_actor(device, sleeps)
    return RecoveryManager(device, actor, vision, rules, forbidden,
                           RecoverySettings(max_unknown_attempts=2, backoff_base=5,
                                            backoff_max=60, restart_wait=1),
                           sleeper=sleeps.append)


def test_tap_detected_closes_popup(library, vision):
    library.add("buttons/close_red", texture(1))
    frame = paste(background(), texture(1), (900, 150))
    dev = FakeDevice([frame])
    rm = manager(dev, vision, [PopupRule("close", "buttons/close_red", {"tap_detected": True})])
    assert rm.handle(frame) is Outcome.HANDLED
    assert dev.actions[0].kind == "tap"
    assert dev.actions[0].args[0].distance_to(Point(900, 150)) <= 2


def test_forbidden_dialog_is_dismissed_first(library, vision):
    library.add("popups/diamond_confirm", texture(2))
    library.add("buttons/close_red", texture(1))
    library.add("buttons/confirm", texture(3))
    frame = paste(paste(paste(background(), texture(2), (640, 300)),
                        texture(1), (900, 150)), texture(3), (640, 500))
    dev = FakeDevice([frame])
    rm = manager(
        dev, vision,
        rules=[PopupRule("confirm_anything", "buttons/confirm", {"tap_detected": True})],
        forbidden=[PopupRule("diamonds", "popups/diamond_confirm", {"tap": "buttons/close_red"})])
    rm.handle(frame)
    taps = [a.args[0] for a in dev.actions if a.kind == "tap"]
    assert len(taps) == 1 and taps[0].distance_to(Point(900, 150)) <= 2


def test_stop_rule_raises(library, vision):
    library.add("popups/update_required", texture(4))
    frame = paste(background(), texture(4), (640, 360))
    rm = manager(FakeDevice([frame]), vision,
                 [PopupRule("update", "popups/update_required", {"stop": True})])
    with pytest.raises(StopBot):
        rm.handle(frame)


def test_network_backoff_grows(library, vision):
    library.add("popups/connection_lost", texture(5))
    frame = paste(background(), texture(5), (640, 360))
    sleeps = []
    rm = manager(FakeDevice([frame]), vision,
                 [PopupRule("net", "popups/connection_lost", {"backoff": True})], sleeps=sleeps)
    for _ in range(3):
        rm.handle(frame)
    assert sleeps == [5, 10, 20]
    rm.note_normal_screen()
    rm.handle(frame)
    assert sleeps[-1] == 5


def test_unknown_screen_presses_back_then_restarts(vision):
    frame = background()
    dev = FakeDevice([frame])
    rm = manager(dev, vision, [])
    assert rm.handle(frame) is Outcome.TRIED
    assert rm.handle(frame) is Outcome.TRIED
    assert rm.handle(frame) is Outcome.RESTARTED
    assert dev.kinds() == ["key", "key", "stop_game", "start_game"]


def test_restarts_when_game_closed(vision):
    dev = FakeDevice([background()])
    dev.running = False
    rm = manager(dev, vision, [])
    assert rm.handle(background()) is Outcome.RESTARTED
    assert dev.running
