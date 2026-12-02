"""FarmCrops against a simulated farm drawn with the real templates.

Fields are 64x40 cells of ripe (yellow), empty (tiled soil template) or
growing (dark green) crops on grass. Tapping a field opens the real sickle or
seed menu next to it. Like the game, dragging that tool changes every field a
touch point lands in.
"""

import cv2
import numpy as np
import pytest

from bot.actions import Actor
from bot.config import ActionSettings
from bot.device import FakeDevice
from bot.geometry import Point, Rect
from bot.knowledge import GameData
from bot.layout import FarmLayout
from bot.navigation import Navigator
from bot.state import GameState
from bot.tasks import BotContext, TaskStatus
from bot.tasks.auto_farming import AutoFarmConfig, FarmCrops
from bot.util import PROJECT_ROOT
from bot.vision.templates import TemplateLibrary, Vision
from conftest import paste

W, H, M = 1280, 720, 120
CELL_W, CELL_H = 64, 40
LIB = TemplateLibrary(PROJECT_ROOT / "assets" / "templates")


def hsv_fill(h, w, hsv, noise, seed):
    rng = np.random.default_rng(seed)
    img = np.empty((h, w, 3), np.int16)
    img[:] = hsv
    img[:, :, 2] += rng.integers(-noise, noise + 1, size=(h, w), dtype=np.int16)
    img = np.clip(img, 0, 255).astype(np.uint8)
    return cv2.cvtColor(img, cv2.COLOR_HSV2BGR)


WORLD = hsv_fill(H + 2 * M, W + 2 * M, (40, 200, 190), 10, 1)          # grass
RIPE = hsv_fill(H + 2 * M, W + 2 * M, (26, 220, 245), 8, 2)
GROWING = hsv_fill(H + 2 * M, W + 2 * M, (40, 200, 100), 8, 3)
SOIL = np.tile(LIB.get("farm/field_empty"), (40, 50, 1))[:H + 2 * M, :W + 2 * M]
LOOK = {"ripe": RIPE, "empty": SOIL, "growing": GROWING}


class FarmSim:
    """World coordinates equal screen coordinates while the camera is at (0, 0)."""

    def __init__(self, patches, decorations=(), silo_full=False, pan_on_tap=Point(0, 0)):
        self.cells = {}
        for name, (rect, state) in patches.items():
            rect = Rect.of(rect)
            for y in range(rect.y, rect.bottom, CELL_H):
                for x in range(rect.x, rect.right, CELL_W):
                    cell = Rect(x, y, min(CELL_W, rect.right - x), min(CELL_H, rect.bottom - y))
                    self.cells[(name, x, y)] = [cell, state]
        self.decorations = [Rect.of(r) for r in decorations]
        self.silo_full = silo_full
        self.pan_on_tap = pan_on_tap
        self.camera = Point(0, 0)
        self.menu = None          # (template, centre on screen)
        self.popup = False
        self.seen = 0
        self.log = []

    def states(self, name):
        return {s for (n, _, _), (_, s) in self.cells.items() if n == name}

    # --- game rules ---------------------------------------------------------

    def cell_at(self, world: Point):
        for key, (rect, _) in self.cells.items():
            if rect.contains(world):
                return key
        return None

    def close_rect(self):
        tpl = LIB.get("buttons/close_red")
        return Rect(900 - tpl.shape[1] // 2, 120 - tpl.shape[0] // 2, tpl.shape[1], tpl.shape[0])

    def apply(self, a):
        if a.kind == "tap":
            p = a.args[0]
            if self.popup:
                if self.close_rect().expand(3).contains(p):
                    self.popup = False
                    self.log.append("closed popup")
                return
            self.menu = None
            key = self.cell_at(p - self.camera)
            if key is None:
                return
            state = self.cells[key][1]
            if state in ("ripe", "empty"):
                self.camera = self.camera + self.pan_on_tap
                tool = "tools/sickle" if state == "ripe" else "seeds/wheat"
                self.menu = (tool, p + self.pan_on_tap + Point(-90, -90))
                self.log.append(f"menu {tool}")
        elif a.kind == "drag":
            path = list(a.args[0])
            if self.menu and path[0].distance_to(self.menu[1]) <= 12:
                tool = self.menu[0]
                want = "ripe" if tool == "tools/sickle" else "empty"
                touches = [p - self.camera for p in path[1:]]
                for key, (rect, state) in self.cells.items():
                    inner = Rect(rect.x + 4, rect.y + 4, rect.w - 8, rect.h - 8)
                    if state != want or not any(inner.contains(t) for t in touches):
                        continue
                    if tool == "tools/sickle" and self.silo_full:
                        self.popup = True
                        continue
                    self.cells[key][1] = "empty" if want == "ripe" else "growing"
                changed = {k[0] for k, (_, s) in self.cells.items()}
                self.log.append(f"{tool} dragged over {sorted(changed)}")
            self.menu = None
        elif a.kind == "key":
            self.menu = None

    def sync(self, dev):
        for a in dev.actions[self.seen:]:
            self.apply(a)
        self.seen = len(dev.actions)

    # --- drawing --------------------------------------------------------------

    def __call__(self, dev):
        self.sync(dev)
        cx, cy = self.camera.x, self.camera.y
        world = WORLD.copy()

        def put(rect, look):
            ys, xs = slice(rect.y + M, rect.bottom + M), slice(rect.x + M, rect.right + M)
            world[ys, xs] = look[ys, xs]

        for rect, state in self.cells.values():
            put(rect, LOOK[state])
        for rect in self.decorations:
            put(rect, RIPE)
        # world point (x, y) is stored at array (x + M, y + M) and shows on
        # screen at (x + cx, y + cy)
        frame = world[M - cy:M - cy + H, M - cx:M - cx + W].copy()
        if self.menu:
            frame = paste(frame, LIB.get(self.menu[0]), self.menu[1])
        if self.popup:
            frame = paste(frame, LIB.get("popups/silo_full"), Point(640, 380))
            frame = paste(frame, LIB.get("buttons/close_red"), Point(900, 120))
        return frame


class Clock:
    def __init__(self):
        self.now = 1000.0

    def __call__(self):
        return self.now


@pytest.fixture
def setup():
    vision = Vision(LIB, 0.85)
    data = GameData.load(PROJECT_ROOT / "data")

    def make(sim, clock=None):
        dev = FakeDevice(sim)
        # A 20 px drag step, like a real run, so touches land in every field crossed.
        actor = Actor(dev, ActionSettings(tap_jitter_px=0, delay_after_action=(0, 0)),
                      drag_step_px=20, sleeper=lambda s: None)
        ctx = BotContext(dev, actor, vision, Navigator(dev, actor, vision), GameState(), data, FarmLayout())
        task = FarmCrops(AutoFarmConfig(), clock=clock or Clock())
        return ctx, dev, task

    return make


FIELD_A = Rect(300, 250, 320, 160)
FIELD_B = Rect(704, 290, 192, 120)


def test_harvests_and_replants_in_one_run(setup):
    sim = FarmSim({"a": (FIELD_A, "ripe"), "b": (FIELD_B, "ripe")})
    ctx, dev, task = setup(sim)
    result = task.run(ctx)
    sim.sync(dev)
    assert result.status is TaskStatus.DONE, result.message
    assert sim.states("a") == {"growing"} and sim.states("b") == {"growing"}
    assert ctx.state.stats == {"harvest:wheat": 1, "plant:wheat": 1}
    assert result.next_run_in == pytest.approx(120 + 5)


def test_plants_empty_fields(setup):
    sim = FarmSim({"a": (FIELD_A, "empty")})
    ctx, dev, task = setup(sim)
    result = task.run(ctx)
    sim.sync(dev)
    assert result.status is TaskStatus.DONE and result.message == "planted wheat"
    assert sim.states("a") == {"growing"}


def test_leaves_growing_fields_alone(setup):
    sim = FarmSim({"a": (FIELD_A, "growing")})
    ctx, dev, task = setup(sim)
    result = task.run(ctx)
    assert result.status is TaskStatus.NOTHING_TO_DO
    assert dev.actions == []


def test_follows_a_camera_pan_after_the_tap(setup):
    sim = FarmSim({"a": (FIELD_A, "ripe")}, pan_on_tap=Point(60, 25))
    ctx, dev, task = setup(sim)
    task.run(ctx)
    sim.sync(dev)
    assert "ripe" not in sim.states("a")


def test_yellow_decoration_is_tried_once(setup):
    clock = Clock()
    sim = FarmSim({}, decorations=[Rect(500, 300, 120, 60)])
    ctx, dev, task = setup(sim, clock)
    first = task.run(ctx)
    assert first.status is TaskStatus.NOTHING_TO_DO
    taps = [a.args[0] for a in dev.actions if a.kind == "tap"]
    assert len(taps) == 2                       # the decoration, then grass to close
    assert not Rect(500, 300, 120, 60).contains(taps[1])
    task.run(ctx)
    assert len(dev.actions) == 2                # skipped this time
    clock.now += 601
    task.run(ctx)
    assert len(dev.actions) == 4                # tried again after a while


def test_silo_full_pauses_harvest_and_sets_flag(setup):
    sim = FarmSim({"a": (FIELD_A, "ripe")}, silo_full=True)
    ctx, dev, task = setup(sim)
    result = task.run(ctx)
    sim.sync(dev)
    assert ctx.state.has_flag("silo_full")
    assert "closed popup" in sim.log and not sim.popup
    assert sim.states("a") == {"ripe"}
    assert "harvest:wheat" not in ctx.state.stats
    assert result.status is TaskStatus.NOTHING_TO_DO
    n = len(dev.actions)
    task.run(ctx)                               # flag still set: no new harvest attempt
    assert len(dev.actions) == n


def test_config_from_dict():
    cfg = AutoFarmConfig.from_dict({"crop": "corn", "search_region": [0, 0, 100, 100], "retry": 12})
    assert cfg.crop == "corn" and cfg.search_region == Rect(0, 0, 100, 100) and cfg.retry == 12
    assert AutoFarmConfig.from_dict(None) == AutoFarmConfig()
