"""Animal pens and production buildings against small simulations."""

import pytest

from bot.device import FakeDevice
from bot.geometry import Point, Rect
from bot.knowledge import GameData
from bot.layout import FarmLayout
from bot.navigation import Navigator
from bot.state import GameState
from bot.tasks import BotContext, RunBuilding, TaskStatus, TendAnimals
from bot.util import PROJECT_ROOT
from conftest import background, make_actor, paste, texture

BG = background(3)
ANCHOR = Point(400, 300)
ANIMALS = [Point(80, 40), Point(130, 40), Point(80, 90), Point(130, 90)]
DATA = GameData.load(PROJECT_ROOT / "data")


# --- animals ------------------------------------------------------------------

class PenSim:
    """All animals share one state: 'ready' (goods to collect), 'hungry' or 'busy'."""

    def __init__(self, state="ready"):
        self.state = state
        self.menu = None
        self.seen = 0
        self.collected = self.fed = 0

    def positions(self):
        return [ANCHOR + o for o in ANIMALS]

    def apply(self, a):
        if a.kind == "tap":
            p = a.args[0]
            near = any(p.distance_to(q) <= 15 for q in self.positions())
            if near and self.state == "ready":
                self.menu = ("tools/basket", p + Point(-70, -70))
            elif near and self.state == "hungry":
                self.menu = ("feed/chicken_feed", p + Point(-70, -90))
            else:
                self.menu = None
        elif a.kind == "drag":
            path = a.args[0]
            if self.menu and path[0].distance_to(self.menu[1]) <= 10:
                if all(any(q.distance_to(p) <= 15 for p in path) for q in self.positions()):
                    if self.menu[0] == "tools/basket":
                        self.state, self.collected = "hungry", self.collected + 1
                    else:
                        self.state, self.fed = "busy", self.fed + 1
            self.menu = None

    def __call__(self, dev):
        for a in dev.actions[self.seen:]:
            self.apply(a)
        self.seen = len(dev.actions)
        f = paste(BG, texture(200), ANCHOR)
        if self.menu:
            f = paste(f, texture(201 if self.menu[0] == "tools/basket" else 202), self.menu[1])
        return f


@pytest.fixture
def pen_ctx(library, vision):
    library.add("farm/anchor_coop", texture(200))
    library.add("tools/basket", texture(201))
    library.add("feed/chicken_feed", texture(202))
    layout = FarmLayout.from_dict({"animal_pens": {"chickens": {
        "animal": "chicken", "anchor": "farm/anchor_coop", "anchor_home": [ANCHOR.x, ANCHOR.y],
        "dismiss": [-250, 200], "animals": [[o.x, o.y] for o in ANIMALS],
    }}}, DATA)

    def make(sim):
        dev = FakeDevice(sim)
        actor = make_actor(dev)
        return BotContext(dev, actor, vision, Navigator(dev, actor, vision, settle_s=0),
                          GameState(), DATA, layout), dev

    return make


def test_pen_defaults_come_from_game_data():
    layout = FarmLayout.from_dict({"animal_pens": {"cows": {
        "animal": "cow", "anchor": "a", "anchor_home": [1, 2], "animals": [[0, 0]]}}}, DATA)
    pen = layout.animal_pens["cows"]
    assert pen.tools == ("tools/basket", "feed/cow_feed")
    assert pen.time == 3600


def test_collects_then_feeds(pen_ctx):
    sim = PenSim("ready")
    ctx, dev = pen_ctx(sim)
    result = TendAnimals("chickens").run(ctx)
    dev.capture()
    assert result.status is TaskStatus.DONE
    assert sim.collected == 1 and sim.fed == 1
    assert result.message == "collected from and fed chickens"
    assert result.next_run_in == pytest.approx(20 * 60 + 5)
    assert ctx.state.stats == {"collect:chickens": 1, "feed:chickens": 1}


def test_feeds_hungry_animals(pen_ctx):
    sim = PenSim("hungry")
    ctx, dev = pen_ctx(sim)
    result = TendAnimals("chickens").run(ctx)
    dev.capture()
    assert sim.fed == 1 and sim.collected == 0
    assert result.message == "fed chickens"


def test_busy_animals_are_left_alone(pen_ctx):
    sim = PenSim("busy")
    ctx, dev = pen_ctx(sim)
    result = TendAnimals("chickens").run(ctx)
    assert result.status is TaskStatus.NOTHING_TO_DO
    assert "drag" not in dev.kinds()


# --- buildings ------------------------------------------------------------------

BUILDING = Point(60, -20)     # offset from the anchor
MENU = {"bread": Point(250, 200), "popcorn": Point(330, 200)}


class BakerySim:
    def __init__(self, finished=0, can_make=("bread",), slots=2):
        self.finished = finished
        self.can_make = set(can_make)
        self.slots = slots
        self.menu = False
        self.popup = False
        self.queue = []
        self.collected = 0
        self.seen = 0

    def at(self):
        return ANCHOR + BUILDING

    def apply(self, a):
        if a.kind == "tap":
            p = a.args[0]
            if self.popup:
                if Rect.around(Point(900, 100), 20).contains(p):
                    self.popup = False
                return
            if p.distance_to(self.at()) <= 15:
                if self.finished:
                    self.finished -= 1
                    self.collected += 1
                else:
                    self.menu = True
            else:
                self.menu = False
        elif a.kind == "drag":
            start, end = a.args[0][0], a.args[0][-1]
            if self.menu and end.distance_to(self.at()) <= 15:
                for name, at in MENU.items():
                    if start.distance_to(at) <= 10:
                        if name in self.can_make and len(self.queue) < self.slots:
                            self.queue.append(name)
                        else:
                            self.popup, self.menu = True, False

    def __call__(self, dev):
        for a in dev.actions[self.seen:]:
            self.apply(a)
        self.seen = len(dev.actions)
        f = paste(BG, texture(300), ANCHOR)
        if self.menu:
            for name, at in MENU.items():
                f = paste(f, texture(310 if name == "bread" else 311), at)
        if self.popup:
            f = paste(f, texture(320), Point(900, 100))
        return f


@pytest.fixture
def bakery_ctx(library, vision):
    library.add("farm/anchor_bakery", texture(300))
    library.add("products/bread", texture(310))
    library.add("products/popcorn", texture(311))
    library.add("buttons/close_red", texture(320))

    def make(sim, make=("bread",), queue=2):
        layout = FarmLayout.from_dict({"buildings": {"bakery": {
            "anchor": "farm/anchor_bakery", "anchor_home": [ANCHOR.x, ANCHOR.y], "dismiss": [-250, 200],
            "point": [BUILDING.x, BUILDING.y], "make": list(make), "queue": queue}}}, DATA)
        dev = FakeDevice(sim)
        actor = make_actor(dev)
        return BotContext(dev, actor, vision, Navigator(dev, actor, vision, settle_s=0),
                          GameState(), DATA, layout), dev

    return make


def test_collects_finished_goods_then_queues(bakery_ctx):
    sim = BakerySim(finished=2)
    ctx, dev = bakery_ctx(sim)
    result = RunBuilding("bakery").run(ctx)
    dev.capture()
    assert result.status is TaskStatus.DONE, result.message
    assert sim.collected == 2
    assert sim.queue == ["bread", "bread"]
    assert ctx.state.stats == {"collect:bakery": 2, "make:bread": 2}
    assert result.next_run_in == pytest.approx(5 * 60 + 5)


def test_missing_ingredients_moves_to_next_product(bakery_ctx):
    sim = BakerySim(can_make=("popcorn",))
    ctx, dev = bakery_ctx(sim, make=("bread", "popcorn"), queue=1)
    result = RunBuilding("bakery").run(ctx)
    dev.capture()
    assert sim.queue == ["popcorn"]
    assert not sim.popup
    assert result.message == "queued popcorn at bakery"


def test_full_queue_stops_cleanly(bakery_ctx):
    sim = BakerySim(slots=0)
    ctx, dev = bakery_ctx(sim)
    result = RunBuilding("bakery").run(ctx)
    dev.capture()
    assert sim.queue == [] and not sim.popup
    assert result.status is TaskStatus.NOTHING_TO_DO


def test_layout_rejects_building_without_products():
    with pytest.raises(ValueError):
        FarmLayout.from_dict({"buildings": {"x": {"anchor": "a", "anchor_home": [0, 0], "make": []}}})
