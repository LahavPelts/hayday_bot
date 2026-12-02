import json
import threading
import urllib.request

import pytest

from bot.alerts import Alerter
from bot.config import Settings
from bot.dashboard import make_server, tail
from bot.device import FakeDevice
from bot.knowledge import GameData
from bot.layout import FarmLayout
from bot.navigation import Navigator
from bot.recovery import RecoveryManager
from bot.runner import Bot, make_tasks
from bot.scheduler import Scheduler
from bot.state import GameState
from bot.status import Control, StatusWriter
from bot.tasks import BotContext, FarmCrops, SellInShop, Task, TaskResult
from bot.vision.classifier import ScreenClassifier
from conftest import background, make_actor, paste, texture


class Clock:
    def __init__(self):
        self.now = 1000.0

    def __call__(self):
        return self.now


class Noop(Task):
    def __init__(self, key, wake_on=()):
        self._key = key
        self.wake_on = wake_on
        self.runs = 0

    @property
    def key(self):
        return self._key

    def run(self, ctx):
        self.runs += 1
        return TaskResult.done("ok", 1000)


def make_bot(library, vision, tmp_path, clock, alerter=None):
    library.add("hud/shop_button", texture(50))
    frame = paste(background(), texture(50), (100, 650))
    settings = Settings.from_dict({"bot": {"log_dir": str(tmp_path / "logs"),
                                           "state_file": str(tmp_path / "runtime" / "state.json"),
                                           "max_task_failures": 1}})
    dev = FakeDevice([frame])
    actor = make_actor(dev)
    state = GameState()
    ctx = BotContext(dev, actor, vision, Navigator(dev, actor, vision), state,
                     GameData.from_dicts({}, {}, {}), FarmLayout())
    clf = ScreenClassifier(vision, ScreenClassifier.parse_rules([{"name": "farm", "all": ["hud/shop_button"]}]))
    rm = RecoveryManager(dev, actor, vision, [], sleeper=lambda s: None, state=state)
    return Bot(ctx, clf, rm, Scheduler(clock), settings, sleeper=lambda s: None,
               status=StatusWriter(tmp_path / "runtime", screenshot_every=0, clock=clock),
               control=Control(tmp_path / "runtime" / "control.json"), alerter=alerter, clock=clock)


def test_status_file_and_screenshot(library, vision, tmp_path):
    clock = Clock()
    bot = make_bot(library, vision, tmp_path, clock)
    bot.add(Noop("t"))
    assert bot.step() == "done:t"
    status = json.loads((tmp_path / "runtime" / "status.json").read_text())
    assert status["status"] == "running" and status["last"] == "done:t"
    assert status["upcoming"] == [{"task": "t", "in": 1000.0}]
    assert status["events"][-1]["text"] == "t: ok"
    assert (tmp_path / "runtime" / "latest.jpg").stat().st_size > 1000


def test_pause_resume_and_stop(library, vision, tmp_path):
    clock = Clock()
    bot = make_bot(library, vision, tmp_path, clock)
    task = Noop("t")
    bot.add(task)
    bot.control.apply("pause")
    assert bot.step() == "paused"
    assert task.runs == 0
    assert json.loads(bot.status.status_path.read_text())["status"] == "paused"
    bot.control.apply("resume")
    assert bot.step() == "done:t"
    bot.control.apply("stop")
    assert bot.run(max_steps=100) == "stopped from the dashboard"
    assert not bot.control.stop_requested
    with pytest.raises(ValueError):
        bot.control.apply("explode")


def test_flag_wakes_waiting_task_once(library, vision, tmp_path):
    clock = Clock()
    bot = make_bot(library, vision, tmp_path, clock)
    seller = Noop("sell", wake_on=("silo_full",))
    bot.add(seller, delay=999)
    bot.step()                                   # idle: nothing due
    assert seller.runs == 0
    bot.ctx.state.set_flag("silo_full", now=5)
    bot.step()                                   # notices the flag, schedules the seller now
    bot.step()
    assert seller.runs == 1
    bot.step()
    assert seller.runs == 1                      # same flag doesn't wake it again


def test_alert_when_a_task_is_turned_off(library, vision, tmp_path):
    sent = []
    alerter = Alerter(discord_webhook="https://example.invalid/hook", opener=sent.append)

    class Broken(Noop):
        def run(self, ctx):
            return TaskResult.failed("no landmark")

    bot = make_bot(library, vision, tmp_path, Clock(), alerter)
    bot.add(Broken("b"))
    bot.step()
    assert "b" in bot.disabled
    assert len(sent) == 1
    assert "turned off" in json.loads(sent[0].data)["content"]


def test_alerter_rate_limits_and_survives_errors():
    clock = Clock()
    calls = []
    a = Alerter(telegram_token="T", telegram_chat_id="42", min_interval=60, opener=calls.append, clock=clock)
    assert a.send("hello", "k")
    assert not a.send("hello again", "k")
    clock.now += 61
    assert a.send("later", "k")
    assert calls[0].full_url == "https://api.telegram.org/botT/sendMessage"
    assert not Alerter().send("nobody listening")

    def boom(req):
        raise OSError("offline")

    assert not Alerter(discord_webhook="https://x.invalid", opener=boom).send("hi")


def test_dashboard_serves_status_and_takes_commands(tmp_path):
    runtime = tmp_path / "runtime"
    runtime.mkdir()
    (runtime / "status.json").write_text(json.dumps({"status": "running"}))
    log = tmp_path / "bot.log"
    log.write_text("".join(f"line {i}\n" for i in range(300)))
    server = make_server(runtime, log, port=0)
    port = server.server_address[1]
    threading.Thread(target=server.serve_forever, daemon=True).start()
    base = f"http://127.0.0.1:{port}"
    try:
        page = urllib.request.urlopen(base + "/").read().decode()
        assert "<title>Hay Day Bot</title>" in page
        assert json.loads(urllib.request.urlopen(base + "/status.json").read()) == {"status": "running"}
        text = urllib.request.urlopen(base + "/log").read().decode()
        assert text.startswith("line 100") and text.endswith("line 299\n")
        req = urllib.request.Request(base + "/control", data=json.dumps({"action": "pause"}).encode(),
                                     headers={"Content-Type": "application/json"}, method="POST")
        assert json.loads(urllib.request.urlopen(req).read())["paused"] is True
        assert Control(runtime / "control.json").paused
        with pytest.raises(urllib.error.HTTPError):
            urllib.request.urlopen(base + "/latest.jpg")
    finally:
        server.shutdown()
        server.server_close()
    assert tail(tmp_path / "missing.log") == "(no log yet)"


def test_make_tasks_follows_the_config(tmp_path):
    cfg = tmp_path / "config"
    cfg.mkdir()
    (cfg / "farming.yaml").write_text("mode: auto\nauto: {crop: wheat}\n")
    (cfg / "selling.yaml").write_text("enabled: true\nitems: [wheat]\n")
    settings = Settings.from_dict({}, config_dir=cfg)
    tasks = make_tasks(settings, FarmLayout())
    assert [type(t) for t in tasks] == [FarmCrops, SellInShop]
    (cfg / "farming.yaml").write_text("mode: off\n")
    (cfg / "selling.yaml").write_text("enabled: false\n")
    assert make_tasks(settings, FarmLayout()) == []
    (cfg / "farming.yaml").write_text("mode: sometimes\n")
    with pytest.raises(ValueError):
        make_tasks(settings, FarmLayout())
