# Templates

Small PNG images the bot looks for on screen. A template's name is its path in
this folder without `.png`, so `buttons/close_red.png` is `buttons/close_red`.

Make them from your own screenshots at the resolution in `config/settings.yaml`:

```
python main.py screenshot -o screenshots/farm.png
python tools/crop_template.py screenshots/farm.png buttons/close_red
```

Tips:

- Crop tightly around the part that never changes. Leave out numbers, timers and
  anything animated.
- Prefer distinctive parts: the red X of a close button, not the whole window.
- A PNG with a transparent background is matched only on its visible pixels.
- After a game update, run `python main.py check-templates screenshots/` to see
  which templates no longer match.

Templates the config files expect (capture them as you meet each screen):

| Template | Where |
|---|---|
| `hud/shop_button` | Shop button on the main farm view |
| `buttons/close_red` | Red close button on most windows |
| `buttons/close_x` | Plain X close button |
| `buttons/continue` | Continue button on the level-up window |
| `buttons/try_again` | Retry button on the connection error |
| `popups/connection_lost` | Connection error window |
| `popups/update_required` | Forced update window |
| `popups/level_up` | Level-up window |
| `popups/silo_full` / `popups/barn_full` | Storage full windows |
| `popups/diamond_confirm` | Any window asking to spend diamonds |
| `screens/loading_logo` | Loading screen |
| `screens/order_board_title` | Order board header |
| `screens/roadside_shop_title` | Roadside shop header |
| `tools/sickle` | Sickle that appears when you tap a ripe field |
| `seeds/wheat`, `seeds/corn`, ... | Seed icons in the planting menu |
| `farm/anchor_main` | Landmark next to your fields (made by the calibrate tool) |
