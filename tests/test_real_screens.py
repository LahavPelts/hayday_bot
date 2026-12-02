"""Checks against real Hay Day screenshots.

The screenshots and templates come from the hayday-farm-bot repository, scaled
to 1280x720 (see assets/templates/imports/hayday_farm_bot.yaml). Some dialogs
are in German, so templates with English text (shop/sold, shop/new_sale,
shop/put_on_sale) are not checked here.
"""

import cv2
import pytest

from bot.config import RecoverySettings
from bot.device import FakeDevice
from bot.geometry import Point
from bot.recovery import Outcome, RecoveryManager
from bot.state import GameState
from bot.util import PROJECT_ROOT
from bot.vision.classifier import ScreenClassifier
from bot.vision.templates import TemplateLibrary, Vision
from conftest import make_actor

SHOTS = PROJECT_ROOT / "tests" / "screenshots"


@pytest.fixture(scope="module")
def real_vision():
    return Vision(TemplateLibrary(PROJECT_ROOT / "assets" / "templates"), 0.85)


_cache = {}


def shot(name):
    if name not in _cache:
        img = cv2.imread(str(SHOTS / f"{name}.png"), cv2.IMREAD_COLOR)
        assert img is not None, f"missing test screenshot {name}"
        _cache[name] = img
    return _cache[name]


# (template, screenshot, roughly where it should be found)
FOUND = [
    ("hud/shop_button", "farm_full_1", (63, 642)),
    ("hud/shop_button", "farm_full_2", (63, 642)),
    ("farm/landmark_boat_sign", "farm_full_1", (732, 182)),
    ("farm/landmark_boat_sign", "farm_full_2", (732, 36)),
    ("farm/roadside_shop", "farm_full_2", (512, 663)),
    ("farm/roadside_shop", "shop_stall", None),
    ("farm/field_empty", "empty_fields", None),
    ("crops/growing/wheat", "farm_ripe_wheat", None),
    ("tools/sickle", "harvest_menu", (81, 271)),
    ("seeds/wheat", "planting_menu", None),
    ("buttons/close_red", "silo_full_de", None),
    ("buttons/close_red", "sale_dialog_de", None),
    ("buttons/close_red_2", "shop_de", None),
    ("popups/silo_full", "silo_full_de", None),
    ("shop/items/wheat", "sale_dialog_de", (318, 192)),
    ("shop/items/carrot", "sale_dialog_de", None),
    ("shop/items/corn", "sale_dialog_de", None),
    ("shop/newspaper", "sale_dialog_de", None),
    ("shop/plus", "sale_dialog_de", None),
    ("shop/price_min", "sale_dialog_de", None),
    ("shop/price_max", "sale_dialog_de", None),
]


@pytest.mark.parametrize("template,screenshot,near", FOUND)
def test_template_is_found(real_vision, template, screenshot, near):
    m = real_vision.find(shot(screenshot), template)
    assert m is not None, f"{template} not found in {screenshot} (best {real_vision.best_score(shot(screenshot), template):.3f})"
    if near:
        assert m.center.distance_to(Point(*near)) <= 8


def test_price_buttons_are_told_apart(real_vision):
    frame = shot("sale_dialog_de")
    lo = real_vision.find(frame, "shop/price_min")
    hi = real_vision.find(frame, "shop/price_max")
    assert lo.center.x < hi.center.x
    assert abs(lo.center.y - hi.center.y) <= 4


def test_quantity_plus_is_the_upper_plus(real_vision):
    pluses = sorted(real_vision.find_all(shot("sale_dialog_de"), "shop/plus"), key=lambda m: m.center.y)
    assert len(pluses) == 2
    assert pluses[0].center.y < pluses[1].center.y - 50


# Templates that must not appear on the plain farm view at their thresholds.
NOT_ON_FARM = ["buttons/close_red", "buttons/close_red_2", "popups/silo_full", "tools/sickle",
               "seeds/wheat", "shop/newspaper", "shop/plus", "shop/price_min", "shop/price_max",
               "shop/put_on_sale", "shop/new_sale", "shop/sold", "shop/items/wheat"]


@pytest.mark.parametrize("screenshot", ["farm_full_1", "farm_full_2", "farm_ripe_wheat", "empty_fields"])
def test_no_false_matches_on_farm(real_vision, screenshot):
    frame = shot(screenshot)
    found = [t for t in NOT_ON_FARM if real_vision.find(frame, t) is not None]
    assert found == []


@pytest.fixture(scope="module")
def classifier(real_vision):
    return ScreenClassifier.from_yaml(real_vision, PROJECT_ROOT / "config" / "screens.yaml")


@pytest.mark.parametrize("screenshot,expected,interrupt", [
    ("farm_full_1", "farm", False),
    ("farm_full_2", "farm", False),
    ("silo_full_de", "silo_full", True),
    ("sale_dialog_de", "sale_dialog", True),
    ("shop_de", "roadside_shop", True),
])
def test_classifies_real_screens(classifier, screenshot, expected, interrupt):
    screen = classifier.identify(shot(screenshot))
    assert screen.name == expected
    assert screen.is_interrupt is interrupt


def test_silo_full_popup_is_closed_and_flagged(real_vision):
    frame = shot("silo_full_de")
    dev = FakeDevice([frame])
    state = GameState()
    rm = RecoveryManager.from_yaml(PROJECT_ROOT / "config" / "popups.yaml", device=dev,
                                   actor=make_actor(dev), vision=real_vision,
                                   settings=RecoverySettings(), sleeper=lambda s: None, state=state)
    assert rm.handle(frame) is Outcome.HANDLED
    assert rm.last_rule == "silo_full"
    assert state.has_flag("silo_full")
    tap = dev.actions[0]
    close = real_vision.find(frame, "buttons/close_red")
    assert tap.kind == "tap" and close.rect.expand(2).contains(tap.args[0])


def test_shop_is_closed_with_its_own_button(real_vision):
    frame = shot("shop_de")
    dev = FakeDevice([frame])
    rm = RecoveryManager.from_yaml(PROJECT_ROOT / "config" / "popups.yaml", device=dev,
                                   actor=make_actor(dev), vision=real_vision,
                                   settings=RecoverySettings(), sleeper=lambda s: None)
    rm.handle(frame)
    assert rm.last_rule == "shop_close"
    close = real_vision.find(frame, "buttons/close_red_2")
    assert close.rect.expand(2).contains(dev.actions[0].args[0])


def test_every_imported_template_loads(real_vision):
    names = real_vision.library.names()
    assert len(names) >= 24
    for n in names:
        img = real_vision.library.get(n)
        assert img.ndim == 3 and img.shape[0] > 5 and img.shape[1] > 5
