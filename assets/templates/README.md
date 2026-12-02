# Templates

Small PNG images the bot looks for on screen. A template's name is its path in
this folder without `.png`, so `buttons/close_red.png` is `buttons/close_red`.
They must match the bot's 1280x720 view: cut new ones from
`python main.py screenshot`, which saves at that size.

```
python main.py screenshot -o screenshots/shot.png
python tools/crop_template.py screenshots/shot.png buttons/close_x
python main.py find buttons/close_x screenshots/shot.png --show
```

Tips:

- Crop tightly around the part that never changes. Leave out numbers, timers and
  anything animated.
- Prefer distinctive parts: the red X of a close button, not the whole window.
- A PNG with a transparent background is matched only on its visible pixels.
- A template can have its own match threshold in `thresholds.yaml`.
- After a game update, run `python main.py check-templates screenshots/` to see
  which templates no longer match.

## Included

Imported from [hayday-farm-bot](https://github.com/LahavPelts/hayday-farm-bot)
and scaled from its 1774 px wide game picture to 1280x720. The mapping in
`imports/hayday_farm_bot.yaml` records the source of each one.

| Template | What it is |
|---|---|
| `hud/shop_button` | Shop button, bottom left of the farm view. Tells the bot it is on the farm |
| `farm/field_empty` | Striped soil of an empty field |
| `farm/roadside_shop` | The roadside shop stall |
| `farm/landmark_boat_sign`, `farm/landmark_rowboat` | Landmarks by the river |
| `crops/ripe/wheat`, `crops/ripe/corn`, `crops/ripe/carrot`, `crops/growing/wheat` | Crops on fields (wheat is found by colour instead) |
| `tools/sickle` | The sickle menu after tapping a ripe field |
| `seeds/wheat` | Wheat in the seed menu after tapping an empty field |
| `buttons/close_red` | Red X on most windows |
| `buttons/close_red_2` | Red X of the roadside shop |
| `popups/silo_full` | "Silo full" window |
| `shop/sold`, `shop/new_sale`, `shop/put_on_sale` | Shop slots and button (English text) |
| `shop/newspaper`, `shop/plus`, `shop/price_min`, `shop/price_max` | Sale window buttons |
| `shop/items/wheat`, `shop/items/carrot`, `shop/items/corn` | Items in the sale window |

## Still to capture

These are named in the config but no screenshot had them yet. Until they exist
the bot skips them (with one warning each in the log).

| Template | Where |
|---|---|
| `buttons/close_x` | Plain X close button, if your game has one |
| `buttons/continue` | Continue button on the level-up window |
| `buttons/try_again` | Retry button on the connection error |
| `popups/level_up`, `popups/connection_lost`, `popups/update_required` | Those windows |
| `popups/barn_full` | "Barn full" window |
| `popups/diamond_confirm` | Any window asking to spend diamonds (so it is always closed) |
| `screens/loading_logo` | Loading screen |
| `seeds/corn`, `seeds/carrot`, ... | Other crops in the seed menu, to plant them |
| `tools/basket`, `feed/chicken_feed`, ... | Animal menus, for animal pens |
| `products/bread`, ... | Product icons in production menus, for buildings |
