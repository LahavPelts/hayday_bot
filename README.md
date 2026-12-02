# Hay Day Bot

A Python bot that plays Hay Day by looking at the screen of an Android emulator
and tapping, the way a person would. It follows the project plan: device control
through ADB, template matching with OpenCV, a planner that works out what to
grow and make, and a recovery manager for pop-ups and errors.

> Automating Hay Day is against Supercell's Terms of Service and accounts that
> use bots can be banned. Use a separate test account you are willing to lose.

## Status

| Phase | State |
|---|---|
| 1. Setup: emulator, ADB, screenshots, taps and swipes | Done |
| 2. Auto-farmer: harvest and replant a block of fields, close pop-ups | Built and tested against a simulation; needs your templates and calibration |
| 3. Animals and production buildings | Not started |
| 4. Orders, roadside shop, boat | Not started |
| 5. Full planner | Recipe planner done (`python main.py plan`); not yet wired to tasks |
| 6. Extras and dashboard | Not started |

## Setup

1. Install Python 3.10 or later, then:
   ```
   pip install -r requirements.txt
   ```
2. Install [Android platform-tools](https://developer.android.com/tools/releases/platform-tools)
   so the `adb` command works (or set `device.adb_path` in `config/settings.yaml`).
3. Install an emulator, set its resolution to **1280 x 720** and turn on ADB in its
   settings. Pick one with a recent Android version (11 or later) so multi-point
   drags work. Install Hay Day and log in to your test account.
4. Find your device and put it in `config/settings.yaml` under `device.serial`:
   ```
   python main.py devices
   ```
5. Check everything:
   ```
   python main.py doctor
   ```

## Phase 1 checks

```
python main.py start-game                    # opens Hay Day
python main.py screenshot -o screenshots/farm.png
python main.py tap 640 360                   # tap the barn (use its position from the screenshot)
python main.py swipe 300 500 600 500         # pan the camera
```

## Teaching the bot your farm

The bot only knows what things look like from small images you cut out of your
own screenshots. See `assets/templates/README.md` for the full list.

1. **Capture screenshots** while you play:
   ```
   python tools/capture.py
   ```
2. **Cut out templates**, starting with the two the bot needs to run:
   ```
   python tools/crop_template.py screenshots/raw/<file>.png hud/shop_button
   python tools/crop_template.py screenshots/raw/<file>.png buttons/close_red
   ```
   Then the sickle (tap a ripe field first) and the seed icon (tap an empty field):
   ```
   python tools/crop_template.py <shot>.png tools/sickle
   python tools/crop_template.py <shot>.png seeds/wheat
   ```
3. **Check a template** is found:
   ```
   python main.py find buttons/close_red screenshots/raw/<file>.png --show
   python main.py classify screenshots/raw/<file>.png
   ```
4. **Calibrate a block of fields.** Put your fields in one tidy block, take a
   screenshot, then:
   ```
   python tools/calibrate_fields.py screenshots/farm.png --block main --crop wheat
   ```
   This saves a landmark template and writes the field positions to
   `config/farm_layout.yaml`.

## Running

```
python main.py run --dry-run --max-steps 20   # sees and decides, but only logs taps
python main.py run                            # plays
```

Logs go to `logs/bot.log`. Every failure saves a screenshot in `logs/failures/`;
those images are the best source of new templates and test cases.

### How field farming works

Tapping a field opens a menu that shows its state: a sickle when it is ripe,
seeds when it is empty, a timer while it grows. The `TendFields` task taps a
field, looks for the sickle or seed, and drags it across every field in the
block, then schedules itself for when the crop will be ripe. Before that it finds
the landmark and pans the camera back if it has drifted.

Known limit: if the crop you want is not on the first page of the seed menu,
the bot will harvest but not replant. Keep early crops (wheat, corn) on the
first page or add paging to `bot/tasks/farming.py`.

## Planning production

```
python main.py plan cheese=1 bread=2 --have wheat=1 milk=1
```

Works backwards through recipes in `data/` to list every field, animal and
building job needed. The data files hold early-game items only: check the values
against the Hay Day wiki and add more as your farm grows.

## Project layout

```
main.py                 command line
config/                 settings, screen rules, pop-up rules, farm layout
data/                   crops, animals, products and recipes
assets/templates/       images the bot looks for (you make these)
bot/device.py           ADB control, plus fake and dry-run devices
bot/actions.py          taps, swipes and drags with jitter and pacing
bot/vision/             template matching, screen classifier, colours, OCR
bot/navigation.py       camera panning to a landmark
bot/recovery.py         pop-ups, unknown screens, network errors, restarts
bot/scheduler.py        timed task queue
bot/state.py            the bot's memory of the farm, saved to runtime/
bot/knowledge.py        game data loader
bot/planner.py          recipe planner
bot/tasks/              tasks the bot runs (farming so far)
bot/runner.py           the main loop
tools/                  capture, template cropping, field calibration
tests/                  tests, including a simulated farm
```

## Safety

- The bot never confirms a diamond purchase. Capture the diamond confirmation
  window as `popups/diamond_confirm` so it is always closed.
- If the game asks for an update, the bot stops and saves a screenshot.
- If you open the account on another device, the game logs the bot out; stop the
  bot first.

## Tests

```
python -m pytest
```

The tests run without an emulator. `tests/test_farming.py` simulates how fields
react to taps and drags, so the farming logic is checked end to end.
