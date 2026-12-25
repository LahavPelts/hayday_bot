"""The game can draw its buttons smaller than the templates (seen on BlueStacks: 0.80x)."""

import re

import cv2
import numpy as np
import pytest

import main
from bot.config import Settings
from bot.util import PROJECT_ROOT
from bot.vision.classifier import ScreenClassifier
from bot.vision.templates import TemplateLibrary, Vision

TEMPLATES = PROJECT_ROOT / "assets" / "templates"


def small_buttons(name: str, scale: float) -> np.ndarray:
    """A real farm screenshot with everything drawn smaller, still in the bottom-left corner."""
    shot = cv2.imread(str(PROJECT_ROOT / "tests" / "screenshots" / f"{name}.png"))
    h, w = shot.shape[:2]
    small = cv2.resize(shot, (round(w * scale), round(h * scale)), interpolation=cv2.INTER_AREA)
    return cv2.copyMakeBorder(small, h - small.shape[0], 0, 0, w - small.shape[1], cv2.BORDER_REFLECT)


def screen_name(frame, scale: float) -> str:
    vision = Vision(TemplateLibrary(TEMPLATES, scale), 0.85)
    return ScreenClassifier.from_yaml(vision, PROJECT_ROOT / "config" / "screens.yaml").identify(frame).name


@pytest.mark.parametrize("scale", [0.7, 0.8, 0.9])
def test_farm_is_recognized_once_the_scale_is_set(scale):
    frame = small_buttons("farm_full_1", scale)
    assert screen_name(frame, 1.0) == "unknown"
    assert screen_name(frame, scale) == "farm"


def test_scale_check_prints_the_setting_that_fixes_it(tmp_path, capsys):
    shot = tmp_path / "farm.png"
    cv2.imwrite(str(shot), small_buttons("farm_full_1", 0.8))

    main.main(["scale-check", str(shot)])
    found = re.search(r"template_scale: ([\d.]+)", capsys.readouterr().out).group(1)
    assert float(found) == pytest.approx(0.8, abs=0.03)  # one small button can't be measured better

    config = tmp_path / "config"
    config.mkdir()
    for name in ("settings.yaml", "screens.yaml"):
        (config / name).write_text((PROJECT_ROOT / "config" / name).read_text(encoding="utf-8")
                                   .replace("template_scale: 1.0", f"template_scale: {found}"), encoding="utf-8")
    settings = ["--config", str(config / "settings.yaml")]
    main.main([*settings, "classify", str(shot)])
    assert "screen: farm" in capsys.readouterr().out
    main.main([*settings, "scale-check", str(shot)])
    assert "templates are the right size" in capsys.readouterr().out


def test_scale_is_read_from_the_settings_and_checked():
    assert Settings.from_dict({}).vision.template_scale == 1.0
    assert Settings.from_dict({"vision": {"template_scale": 0.8}}).vision.template_scale == 0.8
    with pytest.raises(ValueError, match="out of range"):
        TemplateLibrary(TEMPLATES, 0)


def test_transparent_templates_keep_their_mask():
    library = TemplateLibrary(TEMPLATES, 0.5)
    see_through = [n for n in library.names() if library.get(n).shape[2] == 4]
    full = TemplateLibrary(TEMPLATES)
    assert see_through == [n for n in full.names() if full.get(n).shape[2] == 4]
