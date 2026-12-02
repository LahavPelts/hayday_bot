from dataclasses import dataclass

from bot.scheduler import Scheduler
from bot.state import GameState


@dataclass
class T:
    key: str


class Clock:
    def __init__(self):
        self.now = 0.0

    def __call__(self):
        return self.now


def test_tasks_come_out_when_due_in_order():
    clock = Clock()
    s = Scheduler(clock)
    s.schedule(T("b"), 10)
    s.schedule(T("a"), 5)
    assert s.next_due() is None
    assert s.seconds_until_next() == 5
    clock.now = 6
    assert s.next_due().key == "a"
    assert s.next_due() is None
    clock.now = 11
    assert s.next_due().key == "b"
    assert len(s) == 0


def test_rescheduling_replaces_the_pending_run():
    clock = Clock()
    s = Scheduler(clock)
    s.schedule(T("a"), 100)
    s.schedule(T("a"), 1)
    assert len(s) == 1
    clock.now = 2
    assert s.next_due().key == "a"
    clock.now = 200
    assert s.next_due() is None


def test_keep_earlier_and_cancel():
    clock = Clock()
    s = Scheduler(clock)
    s.schedule(T("a"), 5)
    s.schedule(T("a"), 50, keep_earlier=True)
    assert s.pending() == [(5.0, "a")]
    s.cancel("a")
    assert s.seconds_until_next() is None
    assert "a" not in s


def test_state_round_trip(tmp_path):
    st = GameState(coins=100, inventory={"wheat": 5})
    st.set_ready_in("fields:main", 120, now=1000)
    st.count("harvest:wheat")
    path = tmp_path / "state.json"
    st.save(path)
    loaded = GameState.load(path)
    assert loaded.coins == 100 and loaded.inventory == {"wheat": 5}
    assert loaded.seconds_until_ready("fields:main", now=1060) == 60
    assert loaded.stats == {"harvest:wheat": 1}
    assert GameState.load(tmp_path / "missing.json") == GameState()
