"""Selling crops in the roadside shop.

Each visit:
1. Taps the shop stall on the farm (template farm/roadside_shop).
2. Collects coins from sold slots (shop/sold).
3. For each empty slot (shop/new_sale): opens it, picks the first item from the
   config that is in stock (shop/items/<item>), optionally taps + for more,
   sets the price (shop/price_max or shop/price_min), optionally advertises,
   and taps "Put on sale" (shop/put_on_sale).
4. Closes the shop.

The task also runs straight away when the silo_full or barn_full flag is set,
and clears those flags once something has been sold or listed.
"""

from __future__ import annotations

import logging
from dataclasses import dataclass, field

from ..util import parse_duration
from .base import BotContext, Task, TaskResult
from .helpers import close_popup, wait_for

log = logging.getLogger(__name__)

SHOP_MARKERS = ("buttons/close_red_2", "shop/new_sale", "shop/sold")
DIALOG_MARKERS = ("shop/put_on_sale", "shop/plus", "shop/newspaper", "shop/price_max", "shop/price_min")
SHOP_CLOSE = ("buttons/close_red_2", "buttons/close_red", "buttons/close_x")
DIALOG_CLOSE = ("buttons/close_red", "buttons/close_x")
PRICES = ("max", "min", "default")


@dataclass
class SaleItem:
    name: str
    max_sales: int = 3          # new sales of this item per visit
    quantity_taps: int = 0      # taps on + after picking it (0 keeps the game's amount)
    price: str = "max"          # max, min or default

    @classmethod
    def parse(cls, raw) -> "SaleItem":
        if isinstance(raw, str):
            return cls(raw)
        price = str(raw.get("price", "max"))
        if price not in PRICES:
            raise ValueError(f"{raw.get('name')}: price must be one of {', '.join(PRICES)}")
        return cls(str(raw["name"]), int(raw.get("max_sales", 3)), int(raw.get("quantity_taps", 0)), price)


@dataclass
class SellConfig:
    enabled: bool = True
    interval: float = 600.0
    shop_template: str = "farm/roadside_shop"
    items: list[SaleItem] = field(default_factory=lambda: [SaleItem("wheat")])
    advertise: bool = False
    max_new_sales: int = 6
    open_timeout: float = 4.0

    @classmethod
    def from_dict(cls, raw: dict | None) -> "SellConfig":
        raw = raw or {}
        d = cls()
        items = [SaleItem.parse(i) for i in raw["items"]] if raw.get("items") else d.items
        return cls(
            enabled=bool(raw.get("enabled", d.enabled)),
            interval=parse_duration(raw.get("interval", d.interval)),
            shop_template=str(raw.get("shop_template", d.shop_template)),
            items=items,
            advertise=bool(raw.get("advertise", d.advertise)),
            max_new_sales=int(raw.get("max_new_sales", d.max_new_sales)),
            open_timeout=float(raw.get("open_timeout", d.open_timeout)),
        )


class SellInShop(Task):
    wake_on = ("silo_full", "barn_full")

    def __init__(self, config: SellConfig | None = None):
        self.cfg = config or SellConfig()
        self.default_interval = self.cfg.interval

    @property
    def key(self) -> str:
        return "shop:sell"

    def run(self, ctx: BotContext) -> TaskResult:
        frame = ctx.device.capture()
        stall = ctx.vision.find(frame, self.cfg.shop_template)
        if stall is None:
            return TaskResult.failed("the roadside shop is not on screen; park the camera so it shows",
                                     self.cfg.interval / 2)
        ctx.actor.tap(stall)
        frame, opened = wait_for(ctx, SHOP_MARKERS, self.cfg.open_timeout)
        if opened is None:
            close_popup(ctx, frame)
            return TaskResult.failed("the shop did not open", self.cfg.interval / 2)

        collected = self._collect(ctx, frame)
        sold: dict[str, int] = {}
        listed, out_of_stock = 0, False
        for _ in range(self.cfg.max_new_sales):
            frame = ctx.device.capture()
            slots = sorted(ctx.vision.find_all(frame, "shop/new_sale"), key=lambda m: (m.center.y, m.center.x))
            if not slots:
                break
            outcome = self._create_sale(ctx, slots[0], sold)
            if outcome == "no_items":
                out_of_stock = True
                break
            if outcome != "ok":
                break
            listed += 1

        close_popup(ctx, ctx.device.capture(), SHOP_CLOSE)
        if collected or listed:
            ctx.state.clear_flag("silo_full")
            ctx.state.clear_flag("barn_full")
        ctx.state.count("shop:collected", collected)
        ctx.state.count("shop:listed", listed)
        for name, n in sold.items():
            ctx.state.count(f"sell:{name}", n)

        parts = []
        if collected:
            parts.append(f"collected {collected} sale{'s' if collected != 1 else ''}")
        if listed:
            parts.append("listed " + ", ".join(f"{n} {k}" for k, n in sold.items()))
        if out_of_stock and not listed:
            parts.append("nothing to sell")
        message = "; ".join(parts) or "no free slots"
        if collected or listed:
            return TaskResult.done(message, self.cfg.interval)
        return TaskResult.nothing(message, self.cfg.interval)

    # ------------------------------------------------------------------------

    def _collect(self, ctx: BotContext, frame) -> int:
        sold = ctx.vision.find_all(frame, "shop/sold")
        for m in sorted(sold, key=lambda m: (m.center.y, m.center.x)):
            ctx.actor.tap(m)
        return len(sold)

    def _pick_item(self, ctx: BotContext, frame, sold: dict[str, int]):
        for item in self.cfg.items:
            if sold.get(item.name, 0) >= item.max_sales:
                continue
            icon = ctx.vision.find(frame, f"shop/items/{item.name}")
            if icon is not None:
                return item, icon
        return None, None

    def _create_sale(self, ctx: BotContext, slot, sold: dict[str, int]) -> str:
        ctx.actor.tap(slot)
        frame, dialog = wait_for(ctx, DIALOG_MARKERS, self.cfg.open_timeout)
        if dialog is None:
            log.warning("the sale window did not open")
            close_popup(ctx, frame, DIALOG_CLOSE)
            return "failed"

        item, icon = self._pick_item(ctx, frame, sold)
        if item is None:
            log.info("none of the items to sell are in stock")
            close_popup(ctx, frame, DIALOG_CLOSE)
            return "no_items"
        ctx.actor.tap(icon)
        frame = ctx.device.capture()

        for _ in range(item.quantity_taps):
            plus = self._quantity_plus(ctx, frame)
            if plus is None:
                log.info("no + button for the quantity; keeping the game's amount")
                break
            ctx.actor.tap(plus)
        if item.price in ("max", "min"):
            button = ctx.vision.find(frame, f"shop/price_{item.price}")
            if button is not None:
                ctx.actor.tap(button)
            else:
                log.info("no %s price button; keeping the game's price", item.price)
        if self.cfg.advertise:
            ad = ctx.vision.find(frame, "shop/newspaper")
            if ad is not None:
                ctx.actor.tap(ad)

        frame = ctx.device.capture()
        confirm = ctx.vision.find(frame, "shop/put_on_sale")
        if confirm is None:
            log.warning("no Put on sale button; closing the sale window")
            close_popup(ctx, frame, DIALOG_CLOSE)
            return "failed"
        ctx.actor.tap(confirm)
        frame = ctx.device.capture()
        if ctx.vision.find(frame, "shop/put_on_sale") is not None:
            log.warning("the sale window is still open after Put on sale; closing it")
            close_popup(ctx, frame, DIALOG_CLOSE)
            return "failed"
        sold[item.name] = sold.get(item.name, 0) + 1
        return "ok"

    def _quantity_plus(self, ctx: BotContext, frame):
        """The quantity + is the upper of the two + buttons."""
        pluses = ctx.vision.find_all(frame, "shop/plus")
        if not pluses:
            return None
        return min(pluses, key=lambda m: (m.center.y, -m.center.x))
