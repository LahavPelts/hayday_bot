"""SellInShop against a simulated roadside shop drawn with the real templates."""

import pytest

from bot.device import FakeDevice
from bot.geometry import Point, Rect
from bot.knowledge import GameData
from bot.layout import FarmLayout
from bot.navigation import Navigator
from bot.state import GameState
from bot.tasks import BotContext, TaskStatus
from bot.tasks.selling import SaleItem, SellConfig, SellInShop
from bot.util import PROJECT_ROOT
from bot.vision.templates import TemplateLibrary, Vision
from conftest import background, make_actor, paste

LIB = TemplateLibrary(PROJECT_ROOT / "assets" / "templates")
BG = background(7)

STALL = Point(500, 600)
SHOP_CLOSE = Point(1180, 60)
SLOTS = [Point(200, 250), Point(380, 250), Point(560, 250), Point(740, 250), Point(200, 470), Point(380, 470)]
DIALOG_CLOSE = Point(1180, 80)
ITEM_AT = {"wheat": Point(300, 230), "carrot": Point(300, 420), "corn": Point(480, 420)}
QTY_PLUS, PRICE_PLUS = Point(1000, 200), Point(1000, 300)
PRICE_MIN, PRICE_MAX = Point(850, 400), Point(1000, 400)
NEWSPAPER = Point(760, 520)
PUT_ON_SALE = Point(900, 640)


def rect_of(name, at):
    t = LIB.get(name)
    h, w = t.shape[:2]
    return Rect(at.x - w // 2, at.y - h // 2, w, h)


class ShopSim:
    def __init__(self, slots, stock, opens=True, stall_visible=True):
        self.slots = list(slots)          # "sold" | "empty" | "listed"
        self.stock = dict(stock)
        self.opens = opens
        self.stall_visible = stall_visible
        self.screen = "farm"
        self.slot = None
        self.pick = None
        self.qty = 0
        self.price = "default"
        self.ad = False
        self.sales = []
        self.collected = 0
        self.seen = 0

    def hit(self, name, at, p):
        return rect_of(name, at).contains(p)

    def apply(self, a):
        if a.kind == "key":
            self.screen = {"dialog": "shop", "shop": "farm"}.get(self.screen, "farm")
            return
        if a.kind != "tap":
            return
        p = a.args[0]
        if self.screen == "farm":
            if self.stall_visible and self.hit("farm/roadside_shop", STALL, p) and self.opens:
                self.screen = "shop"
        elif self.screen == "shop":
            if self.hit("buttons/close_red_2", SHOP_CLOSE, p):
                self.screen = "farm"
                return
            for i, at in enumerate(SLOTS[:len(self.slots)]):
                kind = self.slots[i]
                tpl = {"sold": "shop/sold", "empty": "shop/new_sale"}.get(kind)
                if tpl and self.hit(tpl, at, p):
                    if kind == "sold":
                        self.slots[i] = "empty"
                        self.collected += 1
                    else:
                        self.screen, self.slot = "dialog", i
                        self.pick, self.qty, self.price, self.ad = None, 0, "default", False
        elif self.screen == "dialog":
            if self.hit("buttons/close_red", DIALOG_CLOSE, p):
                self.screen = "shop"
                return
            for item, at in ITEM_AT.items():
                if self.stock.get(item, 0) > 0 and self.hit(f"shop/items/{item}", at, p):
                    self.pick, self.qty = item, 1
            if self.hit("shop/plus", QTY_PLUS, p) and self.pick:
                self.qty += 1
            if self.hit("shop/price_min", PRICE_MIN, p):
                self.price = "min"
            if self.hit("shop/price_max", PRICE_MAX, p):
                self.price = "max"
            if self.hit("shop/newspaper", NEWSPAPER, p):
                self.ad = True
            if self.hit("shop/put_on_sale", PUT_ON_SALE, p) and self.pick:
                self.stock[self.pick] -= self.qty
                self.slots[self.slot] = "listed"
                self.sales.append((self.pick, self.qty, self.price, self.ad))
                self.screen = "shop"

    def __call__(self, dev):
        for a in dev.actions[self.seen:]:
            self.apply(a)
        self.seen = len(dev.actions)
        f = BG
        if self.screen == "farm":
            if self.stall_visible:
                f = paste(f, LIB.get("farm/roadside_shop"), STALL)
            return f
        if self.screen == "shop":
            f = paste(f, LIB.get("buttons/close_red_2"), SHOP_CLOSE)
            for kind, at in zip(self.slots, SLOTS):
                if kind in ("sold", "empty"):
                    f = paste(f, LIB.get("shop/sold" if kind == "sold" else "shop/new_sale"), at)
            return f
        f = paste(f, LIB.get("buttons/close_red"), DIALOG_CLOSE)
        for item, at in ITEM_AT.items():
            if self.stock.get(item, 0) > 0:
                f = paste(f, LIB.get(f"shop/items/{item}"), at)
        for name, at in (("shop/plus", QTY_PLUS), ("shop/plus", PRICE_PLUS), ("shop/price_min", PRICE_MIN),
                         ("shop/price_max", PRICE_MAX), ("shop/newspaper", NEWSPAPER),
                         ("shop/put_on_sale", PUT_ON_SALE)):
            f = paste(f, LIB.get(name), at)
        return f


@pytest.fixture
def setup():
    vision = Vision(LIB, 0.85)

    def make(sim, config=None):
        dev = FakeDevice(sim)
        actor = make_actor(dev)
        ctx = BotContext(dev, actor, vision, Navigator(dev, actor, vision), GameState(),
                         GameData.from_dicts({}, {}, {}), FarmLayout())
        return ctx, dev, SellInShop(config or SellConfig())

    return make


def test_collects_coins_and_fills_slots(setup):
    sim = ShopSim(["sold", "sold", "empty", "empty", "empty", "listed"], {"wheat": 50})
    ctx, dev, task = setup(sim)
    ctx.state.set_flag("silo_full")
    result = task.run(ctx)
    dev.capture()
    assert result.status is TaskStatus.DONE, result.message
    assert sim.collected == 2
    # 3 wheat sales max per visit; 5 empty slots after collecting
    assert sim.sales == [("wheat", 1, "max", False)] * 3
    assert sim.screen == "farm"
    assert not ctx.state.has_flag("silo_full")
    assert ctx.state.stats["sell:wheat"] == 3 and ctx.state.stats["shop:collected"] == 2
    assert result.message == "collected 2 sales; listed 3 wheat"


def test_falls_back_to_the_next_item(setup):
    sim = ShopSim(["empty", "empty", "empty"], {"wheat": 0, "carrot": 9})
    items = [SaleItem("wheat"), SaleItem("carrot", max_sales=1, price="min")]
    ctx, dev, task = setup(sim, SellConfig(items=items))
    result = task.run(ctx)
    dev.capture()
    assert sim.sales == [("carrot", 1, "min", False)]
    assert result.status is TaskStatus.DONE
    assert sim.screen == "farm"


def test_quantity_and_advert(setup):
    sim = ShopSim(["empty"], {"wheat": 50})
    cfg = SellConfig(items=[SaleItem("wheat", quantity_taps=2)], advertise=True)
    ctx, dev, task = setup(sim, cfg)
    task.run(ctx)
    dev.capture()
    assert sim.sales == [("wheat", 3, "max", True)]


def test_nothing_in_stock(setup):
    sim = ShopSim(["empty", "empty"], {"wheat": 0})
    ctx, dev, task = setup(sim)
    ctx.state.set_flag("silo_full")
    result = task.run(ctx)
    dev.capture()
    assert result.status is TaskStatus.NOTHING_TO_DO
    assert result.message == "nothing to sell"
    assert sim.screen == "farm" and sim.sales == []
    assert ctx.state.has_flag("silo_full")


def test_shop_not_on_screen(setup):
    sim = ShopSim(["empty"], {"wheat": 5}, stall_visible=False)
    ctx, dev, task = setup(sim)
    result = task.run(ctx)
    assert result.status is TaskStatus.FAILED and "not on screen" in result.message
    assert dev.actions == []


def test_shop_does_not_open(setup):
    sim = ShopSim(["empty"], {"wheat": 5}, opens=False)
    ctx, dev, task = setup(sim)
    result = task.run(ctx)
    assert result.status is TaskStatus.FAILED and "did not open" in result.message


def test_wakes_on_silo_full_and_parses_config():
    assert "silo_full" in SellInShop.wake_on
    cfg = SellConfig.from_dict({"interval": "5m", "items": ["corn", {"name": "wheat", "price": "min"}]})
    assert cfg.interval == 300
    assert [i.name for i in cfg.items] == ["corn", "wheat"] and cfg.items[1].price == "min"
    with pytest.raises(ValueError):
        SellConfig.from_dict({"items": [{"name": "wheat", "price": "cheap"}]})
