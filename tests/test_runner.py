from bot.config import Settings
from bot.device import FakeDevice
from bot.knowledge import GameData
from bot.layout import FarmLayout
from bot.navigation import Navigator
from bot.recovery import RecoveryManager
from bot.runner import Bot
from bot.scheduler import Scheduler
from bot.state import GameState
from bot.tasks import BotContext, Task, TaskResult
from bot.vision.classifier import ScreenClassifier
from conftest import background, make_actor, paste, texture


class Clock:
    def __init__(self):
        self.now = 0.0

    def __call__(self):
        return self.now


class Scripted(Task):
    def __init__(self, key, results):
        self._key = key
        self.results = list(results)
        self.calls = 0

    @property
    def key(self):
        return self._key

    def run(self, ctx):
        self.calls += 1
        r = self.results.pop(0) if self.results else TaskResult.done()
        if isinstance(r, Exception):
            raise r
        return r


def make_bot(library, vision, frame, tmp_path, clock):
    library.add("hud/shop_button", texture(50))
    library.add("buttons/close_red", texture(51))
    settings = Settings.from_dict({"bot": {"log_dir": str(tmp_path / "logs"),
                                           "state_file": str(tmp_path / "state.json"),
                                           "max_task_failures": 2, "idle_sleep_max": 30}})
    dev = FakeDevice([frame])
    sleeps = []
    actor = make_actor(dev, sleeps)
    ctx = BotContext(dev, actor, vision, Navigator(dev, actor, vision), GameState(),
                     GameData.from_dicts({}, {}, {}), FarmLayout())
    clf = ScreenClassifier(vision, ScreenClassifier.parse_rules([
        {"name": "popup", "any": ["buttons/close_red"], "interrupt": True},
        {"name": "farm", "all": ["hud/shop_button"]},
    ]))
    rm = RecoveryManager(dev, actor, vision, [], sleeper=sleeps.append)
    bot = Bot(ctx, clf, rm, Scheduler(clock), settings, sleeper=sleeps.append)
    return bot, dev, sleeps


FARM = paste(background(), texture(50), (1200, 650))


def test_runs_due_task_and_reschedules(library, vision, tmp_path):
    clock = Clock()
    bot, _, _ = make_bot(library, vision, FARM, tmp_path, clock)
    task = Scripted("t", [TaskResult.done("ok", next_run_in=100)])
    bot.add(task)
    assert bot.step() == "done:t"
    assert bot.scheduler.pending() == [(100.0, "t")]
    assert (tmp_path / "state.json").exists()


def test_idles_until_next_task(library, vision, tmp_path):
    clock = Clock()
    bot, _, sleeps = make_bot(library, vision, FARM, tmp_path, clock)
    bot.add(Scripted("t", []), delay=12)
    assert bot.step() == "idle"
    assert sleeps == [12]


def test_popup_goes_to_recovery(library, vision, tmp_path):
    clock = Clock()
    popup = paste(FARM, texture(51), (900, 150))
    bot, dev, _ = make_bot(library, vision, popup, tmp_path, clock)
    bot.add(Scripted("t", []))
    assert bot.step().startswith("recovery")
    assert "t" in bot.scheduler  # task still waiting


def test_repeated_failures_disable_task(library, vision, tmp_path):
    clock = Clock()
    bot, _, _ = make_bot(library, vision, FARM, tmp_path, clock)
    task = Scripted("t", [TaskResult.failed("nope", 0), RuntimeError("boom")])
    bot.add(task)
    assert bot.step() == "failed:t"
    assert bot.step() == "failed:t"  # the crash is caught and counted
    assert "t" in bot.disabled
    assert "t" not in bot.scheduler
    assert list((tmp_path / "logs" / "failures").glob("*.png"))


def test_wrong_screen_is_closed_first(library, vision, tmp_path):
    clock = Clock()
    library.add("screens/order_board_title", texture(52))
    board = paste(background(), texture(52), (640, 60))
    bot, dev, _ = make_bot(library, vision, board, tmp_path, clock)
    bot.classifier.rules.append(*ScreenClassifier.parse_rules(
        [{"name": "order_board", "all": ["screens/order_board_title"]}]))
    task = Scripted("t", [])
    bot.add(task)
    assert bot.step() == "wrong_screen:t"
    assert task.calls == 0 and dev.kinds() == ["key"]
