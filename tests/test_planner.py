import pytest

from bot.knowledge import GameData, UnknownItem
from bot.planner import plan_production
from bot.util import PROJECT_ROOT


@pytest.fixture
def data():
    return GameData.load(PROJECT_ROOT / "data")


def test_shipped_data_loads(data):
    assert data.crops["wheat"].time == 120
    assert data.products["bread"].ingredients == {"wheat": 3}
    assert data.building_for("milk") == "cow"


def test_uses_stock_before_making(data):
    plan = plan_production({"bread": 1}, {"bread": 1}, data)
    assert plan.jobs == []
    assert plan.uses_from_stock == {"bread": 1}


def test_bread_needs_wheat_fields(data):
    plan = plan_production({"bread": 2}, {"wheat": 1}, data)
    # 6 wheat needed, 1 in stock, each field nets 1 wheat -> 5 plantings
    assert plan.runs_of("wheat") == 5
    assert plan.runs_of("bread") == 2
    assert [j.item for j in plan.jobs] == ["wheat", "bread"]


def test_cheese_walks_the_whole_chain(data):
    plan = plan_production({"cheese": 1}, {}, data)
    assert plan.runs_of("cheese") == 1
    assert plan.runs_of("milk") == 3          # 3 cow feedings
    assert plan.runs_of("cow_feed") == 1      # one batch makes 3
    assert plan.runs_of("soybean") == 2
    assert plan.runs_of("corn") == 1
    order = [j.item for j in plan.jobs]
    assert order.index("soybean") < order.index("cow_feed") < order.index("milk") < order.index("cheese")


def test_leftovers_from_batches_are_reused(data):
    # 2 chicken feed batches would make 6; asking for 4 eggs needs 4 feed = 2 batches,
    # and a later need for 2 more feed should come from the leftover.
    plan = plan_production({"egg": 4, "chicken_feed": 2}, {}, data)
    assert plan.runs_of("chicken_feed") == 2


def test_unknown_item_raises(data):
    with pytest.raises(UnknownItem):
        plan_production({"unicorn_pie": 1}, {}, data)


def test_bad_recipe_is_rejected():
    with pytest.raises(UnknownItem):
        GameData.from_dicts({}, {}, {"cake": {"building": "bakery", "time": "1h",
                                              "ingredients": {"flour": 1}}})
