# Hay Day Bot

A Python bot that plays Hay Day by looking at the screen of an Android emulator
and tapping, the way a person would. It controls the emulator through ADB, finds
things on screen with OpenCV, and runs a loop of tasks: harvest and replant
crops, sell in the roadside shop, feed animals, run production buildings, and
close pop-ups when they get in the way.

> Automating Hay Day is against Supercell's Terms of Service and accounts that
> use bots can be banned. Use a separate test account you are willing to lose.

![tests](https://github.com/LahavPelts/hayday_bot/actions/workflows/tests.yml/badge.svg)

<!-- Demo: record the bot harvesting with the dashboard open, save it as assets/demo.gif, then uncomment the next line. -->
<!-- ![The bot harvesting and replanting, with the live dashboard](assets/demo.gif) -->

## How it works

```
 screenshot (ADB) ──> vision ──> game state ──> scheduler ──> task ──> taps & drags (ADB)
                        │                                       │
   template matching, HSV color masks, OCR          recovery: closes pop-ups and gets
   (all scaled to 1280x720)                         back to the farm when lost
```

1. **See:** grab a screenshot from the emulator and scale it to 1280x720, so any 16:9 resolution works.
2. **Understand:** find fields, crops, buildings and buttons with OpenCV template matching and color masks; read coins and timers with OCR.
3. **Decide:** the scheduler keeps every task on a timer (crops ripen, shop slots free up) and picks the next one that's due. The planner works out what to produce from recipes.
4. **Act:** drag the sickle and seeds along a path that covers each field, or tap through menus, like a person would.
5. **Recover:** if a pop-up or an unexpected screen appears, close it or navigate back, and save the screenshot so the failure can be debugged.

## Status

| Phase | State |
|---|---|
| 1. Setup: emulator, ADB, screenshots, taps and drags | Done |
| 2. Crops and pop-ups | Done. Auto mode finds fields by itself; calibrated mode uses saved positions |
| 3. Animals and production buildings | Built. Needs templates of the menus from your game (see below) |
| 4. Selling and orders | Roadside shop done. Truck orders and the boat not started |
| 5. Planner | Recipe planner works (`python main.py plan`); not yet choosing what tasks make |
| 6. Extras | Dashboard, pause/stop and phone alerts done. Fishing, mine, Town, Derby and events not started |

Everything is tested against real Hay Day screenshots and against simulations
of the game's menus (158 tests). It has not been run against a live game yet,
so expect to tune a few thresholds on the first runs.

## Setup

1. Install Python 3.10 or later, then:
   ```
   pip install -r requirements.txt
   ```
2. Install [Android platform-tools](https://developer.android.com/tools/releases/platform-tools)
   so the `adb` command works (or set `device.adb_path` in `config/settings.yaml`).
3. Set up the emulator. With BlueStacks 5:
   - Use an **Android 11** instance (Multi-instance Manager > New instance >
     Android 11). Dragging the sickle and seeds along a path needs
     `input motionevent`, which older Android versions don't have.
   - Settings > Advanced > turn on **Android Debug Bridge**, and note the
     address it shows (usually `127.0.0.1:5555`).
   - Settings > Display: any 16:9 resolution works (1280x720, 1600x900,
     1920x1080). The bot scales everything to 1280x720 internally.
   - Install Hay Day and log in to your test account.
4. Put the ADB address in `config/settings.yaml` under `device.serial`
   (`python main.py devices` lists what's connected), then check everything:
   ```
   python main.py doctor
   ```
   Run it again with the farm on screen: it also checks the templates match.

## Running

Park the camera so your fields and the roadside shop are both on screen, then:

```
python main.py run --dry-run --max-steps 20 --dashboard   # looks and decides, only logs taps
python main.py run --dashboard                            # plays
```

Open http://127.0.0.1:8765 to watch: the latest screenshot, what it's doing,
what's coming up, totals, and the log, with Pause, Resume and Stop buttons.
`python main.py dashboard` serves the same page for a bot started without it.

Logs go to `logs/bot.log`. Every failure saves a screenshot in
`logs/failures/`; those are the best source of new templates.

## What it does

### Crops (`config/farming.yaml`)

**Auto mode** (default) needs no setup. Each run it:

1. Finds ripe wheat by its bright yellow colour (`ripe_hsv` in
   `data/crops.yaml`), taps the middle of the biggest patch, and if the sickle
   appears, drags it in a zig-zag over every ripe patch.
2. Finds empty fields by their striped soil, taps one, and drags the seed over
   all of them.
3. Waits for the crop to grow, then repeats.

If a tap doesn't bring up a menu (a yellow decoration that looked like wheat),
that spot is skipped for 10 minutes. If the camera shifts when a menu opens, the
path is shifted with it.

**Calibrated mode** uses field positions saved with `tools/calibrate.py` and
pans the camera back to them, so the fields don't have to stay on screen.

### Roadside shop (`config/selling.yaml`)

Every 10 minutes, and straight away when the "Silo full" pop-up appears, it
opens the shop, collects coins from sold slots, and fills empty slots: picks the
first item from your list that's in stock, sets the price to max (or min),
optionally taps + for a bigger quantity, and puts it on sale. Harvesting pauses
while the silo is full and resumes once something has sold.

Item counts aren't read (OCR misreads the game's digits), so `max_sales` limits
how many of each item it lists per visit. Replanting is safe either way: the
crop task replants straight after each harvest.

### Animals and production buildings (`config/farm_layout.yaml`)

Calibrate a pen or building once:

```
python main.py screenshot -o screenshots/farm.png
python tools/calibrate.py pen      screenshots/farm.png --name chickens --animal chicken
python tools/calibrate.py building screenshots/farm.png --name feed_mill --make chicken_feed --queue 2
```

- **Pens**: taps an animal; if the collect tool shows, drags it over all the
  animals, then does the same with the feed.
- **Buildings**: taps the building until the production menu opens (collecting
  finished goods on the way), then drags products onto it. If a pop-up appears
  (not enough ingredients, queue full) it closes it and tries the next product.
  It never buys anything.

These need templates from your own game: `tools/basket` (the collect tool),
`feed/<feed>` (e.g. `feed/chicken_feed`), and `products/<product>` for each
product icon in the menu.

### Pop-ups and errors (`config/popups.yaml`, `config/screens.yaml`)

Known pop-ups are closed by rule; unknown screens get Back, then a game
restart. A diamond purchase dialog is always dismissed, never confirmed. A
forced update stops the bot and sends an alert. A task that fails 3 times in a
row is turned off until restart, also with an alert.

### Phone alerts (`config/settings.yaml`)

Fill in a Discord webhook or a Telegram bot token and chat id to get a message
when the bot stops or turns a task off.

## Templates

The bot recognises things from small images in `assets/templates`. Most of what
it needs is already there, imported from
[hayday-farm-bot](https://github.com/LahavPelts/hayday-farm-bot) and scaled to
1280x720 (see `assets/templates/imports/hayday_farm_bot.yaml` for where each
came from). `assets/templates/README.md` lists them all and what's still
missing.

The game doesn't draw its buttons at the same size on every emulator. If the bot
sees `unknown` on the farm, run this with the farm on screen:

```
python main.py scale-check
```

It prints the `template_scale` to put in `config/settings.yaml`. To make your own
templates:

```
python main.py screenshot -o screenshots/shot.png
python tools/crop_template.py screenshots/shot.png tools/basket
python main.py find tools/basket screenshots/shot.png --show
```

Three shop templates contain English text (`shop/sold`, `shop/new_sale`,
`shop/put_on_sale`). If your game is in another language, capture those again.

## Planning production

```
python main.py plan cheese=1 bread=2 --have wheat=1 milk=1
```

Works backwards through the recipes in `data/` to list every field, animal and
building job needed. The data holds early-game items only: check the values
against the Hay Day wiki and add more as your farm grows.

## Known limits

- Path drags need Android 11+ (`input motionevent`). With
  `drag_method: swipe` a drag is one straight line, so field sweeps only cover
  part of a block.
- Long drags send one touch every 20 px, and each one is a separate `input`
  command, so a big block can take 10 to 30 seconds to sweep.
- In auto mode the fields and shop must stay on screen.
- Truck orders, the boat, fishing, the mine, Town, Derby and events aren't
  automated yet.

## Project layout

```
main.py                 command line (python main.py --help)
config/                 settings, farming, selling, farm layout, screens, pop-ups
data/                   crops, animals, products and recipes
assets/templates/       images the bot looks for, and their thresholds
bot/device.py           ADB control, scaling to 1280x720, fake and dry-run devices
bot/actions.py          taps, swipes and drags with jitter and pacing
bot/vision/             template matching, screen classifier, colour masks, OCR
bot/tasks/              auto_farming, farming (calibrated fields and pens),
                        production, selling
bot/recovery.py         pop-ups, unknown screens, network errors, restarts
bot/runner.py           the main loop and building the bot from config
bot/status.py           status and control files shared with the dashboard
bot/dashboard.py        the local web dashboard
bot/alerts.py           Discord and Telegram alerts
bot/planner.py          recipe planner
tools/                  capture, crop_template, calibrate, import_templates
tests/                  tests, with real screenshots in tests/screenshots
```

## Tests

```
python -m pytest
```

No emulator needed. `tests/test_real_screens.py` checks every template against
real screenshots; `test_auto_farming.py`, `test_selling.py` and
`test_animals_buildings.py` run the tasks against simulations of the game's
menus.
