"""TendFields against a small simulation of how the game reacts to taps and drags."""

import pytest

from bot.device import FakeDevice
from bot.geometry import Point
from bot.knowledge import GameData
from bot.layout import FarmLayout
from bot.navigation import Navigator
from bot.state import GameState
from bot.tasks import BotContext, TaskStatus, TendFields
from bot.util import PROJECT_ROOT
from conftest import background, make_actor, paste, texture

ANCHOR_HOME = Point(400, 300)
OFFSETS = [Point(100, 0), Point(160, 0), Point(220, 0)]
SICKLE_SHIFT = Point(-60, -60)
SEED_SHIFT = Point(-60, -90)
BG = background()


class FarmSim:
    """Fields are all in one state: ripe, empty or growing."""

    def __init__(self, fields="ripe", camera=Point(0, 0), anchor_visible=True):
        self.fields = fields
        self.camera = camera
        self.anchor_visible = anchor_visible
        self.menu = None  # (kind, position)
        self.seen = 0
        self.harvests = 0
        self.plantings = 0

    def field_positions(self):
        return [ANCHOR_HOME + self.camera + o for o in OFFSETS]

    def _near_field(self, p, tol=20):
        return next((f for f in self.field_positions() if f.distance_to(p) <= tol), None)

    def apply(self, action):
        if action.kind == "tap":
            f = self._near_field(action.args[0])
            if f is None or self.fields == "growing":
                self.menu = None
            elif self.fields == "ripe":
                self.menu = ("sickle", f + SICKLE_SHIFT)
            else:
                self.menu = ("seed", f + SEED_SHIFT)
        elif action.kind == "drag":
            path = action.args[0]
            if self.menu and path[0].distance_to(self.menu[1]) <= 10:
                touched = [f for f in self.field_positions()
                           if any(p.distance_to(f) <= 15 for p in path)]
                if len(touched) == len(OFFSETS):
                    if self.menu[0] == "sickle":
                        self.fields, self.harvests = "empty", self.harvests + 1
                    else:
                        self.fields, self.plantings = "growing", self.plantings + 1
            self.menu = None
        elif action.kind == "swipe":
            start, end, _ = action.args
            self.camera = self.camera + (end - start)

    def sync(self, dev):
        """Apply every action the device has received since the last sync."""
        for a in dev.actions[self.seen:]:
            self.apply(a)
        self.seen = len(dev.actions)

    def __call__(self, dev):
        self.sync(dev)
        frame = BG
        if self.anchor_visible:
            frame = paste(frame, texture(100), ANCHOR_HOME + self.camera)
        if self.menu:
            tpl = texture(101) if self.menu[0] == "sickle" else texture(102)
            frame = paste(frame, tpl, self.menu[1])
        return frame


@pytest.fixture
def setup(library, vision):
    library.add("farm/anchor_main", texture(100))
    library.add("tools/sickle", texture(101))
    library.add("seeds/wheat", texture(102))
    data = GameData.load(PROJECT_ROOT / "data")
    layout = FarmLayout.from_dict({"field_blocks": {"main": {
        "crop": "wheat", "anchor": "farm/anchor_main",
        "anchor_home": [ANCHOR_HOME.x, ANCHOR_HOME.y], "pan_from": [100, 650],
        "dismiss": [-200, 200], "fields": [[o.x, o.y] for o in OFFSETS],
    }}}, data)

    def make(sim):
        dev = FakeDevice(sim)
        actor = make_actor(dev)
        ctx = BotContext(dev, actor, vision, Navigator(dev, actor, vision, settle_s=0),
                         GameState(), data, layout)
        return ctx, dev

    return make


def test_harvests_and_replants_ripe_fields(setup):
    sim = FarmSim("ripe")
    ctx, dev = setup(sim)
    result = TendFields("main").run(ctx)
    sim.sync(dev)
    assert result.status is TaskStatus.DONE
    assert sim.harvests == 1 and sim.plantings == 1 and sim.fields == "growing"
    assert result.next_run_in == pytest.approx(120 + 5)
    assert ctx.state.stats == {"harvest:wheat": 1, "plant:wheat": 1}
    assert dev.kinds().count("drag") == 2


def test_plants_empty_fields(setup):
    sim = FarmSim("empty")
    ctx, dev = setup(sim)
    result = TendFields("main").run(ctx)
    sim.sync(dev)
    assert result.status is TaskStatus.DONE
    assert sim.harvests == 0 and sim.plantings == 1


def test_leaves_growing_fields_alone(setup):
    sim = FarmSim("growing")
    ctx, dev = setup(sim)
    result = TendFields("main", probe_limit=2).run(ctx)
    assert result.status is TaskStatus.NOTHING_TO_DO
    assert "drag" not in dev.kinds()
    # two probes, each a field tap followed by a dismiss tap
    assert dev.kinds() == ["tap", "tap", "tap", "tap"]


def test_pans_camera_back_to_the_landmark(setup):
    sim = FarmSim("ripe", camera=Point(80, -50))
    ctx, dev = setup(sim)
    result = TendFields("main").run(ctx)
    sim.sync(dev)
    assert dev.kinds()[0] == "swipe"
    assert sim.camera == Point(0, 0)
    assert result.status is TaskStatus.DONE and sim.plantings == 1


def test_fails_when_landmark_is_missing(setup):
    ctx, _ = setup(FarmSim(anchor_visible=False))
    result = TendFields("main").run(ctx)
    assert result.status is TaskStatus.FAILED
    assert "landmark" in result.message


def test_unknown_block_fails(setup):
    ctx, _ = setup(FarmSim())
    assert TendFields("nope").run(ctx).status is TaskStatus.FAILED
