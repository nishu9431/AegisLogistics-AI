import numpy as np
import pandas as pd
import pytest

from logistics.data import simulate, weather
from logistics.data.clean import KEY, add_mistakes, clean
from logistics.data.network import FLEET, FORWARD, SITE, VEHICLES, routes


@pytest.fixture(scope="module")
def w():
    return weather.load()


@pytest.fixture(scope="module")
def world(w):
    return simulate.make_world(w, 42)


@pytest.fixture(scope="module")
def stock(world):
    return simulate.run_history(world, 42)[0]


def test_same_seed_gives_same_world_and_history(w, world, stock):
    again = simulate.make_world(w, 42)
    assert np.array_equal(world.demand, again.demand)
    pd.testing.assert_frame_equal(stock, simulate.run_history(again, 42)[0])
    assert not np.array_equal(world.demand, simulate.make_world(w, 43).demand)


def test_history_does_not_change_the_world(world):
    before = world.demand.copy()
    simulate.run_history(world, 1)
    assert np.array_equal(before, world.demand)


def test_future_weather_does_not_change_the_past(w, world):
    changed = w.copy()
    late = changed.day >= "2025-01-01"
    changed.loc[late, "snow_cm"] += 50
    changed.loc[late, "temp_max_c"] += 5
    other = simulate.make_world(changed, 42)
    past = world.days < "2025-01-01"
    assert np.array_equal(world.demand[past], other.demand[past])
    for road in world.closed:
        assert np.array_equal(world.closed[road][past], other.closed[road][past])
    # More snow must mean more closed roads.
    assert sum(c[~past].sum() for c in other.closed.values()) > sum(c[~past].sum() for c in world.closed.values())


def test_cleaning_restores_the_original_records(stock):
    raw = add_mistakes(stock, 7)
    fixed, report = clean(raw)
    original = stock.sort_values(KEY, ignore_index=True)
    pd.testing.assert_frame_equal(fixed, original)
    assert report["repeated rows removed"] == 150
    assert report["missing issues filled"] == 250
    assert 0 < report["wrong issues corrected"] <= 150  # ten times zero is still zero


def test_cleaning_refuses_problems_it_cannot_fix(stock):
    with pytest.raises(ValueError, match="day is missing|does not match"):
        clean(stock.drop(index=stock.index[len(stock) // 2]))
    conflict = stock.iloc[[0]].assign(closing_qty=lambda x: x.closing_qty + 1)
    with pytest.raises(ValueError, match="two different records"):
        clean(pd.concat([stock, conflict]))


def test_every_forward_site_can_be_reached_by_some_vehicle():
    steepest = {(r["origin"], r["destination"]): r["max_gradient_pct"] for r in routes()}
    for f in FORWARD:
        depot = SITE[f].supplier
        assert any(n > 0 and v[5] >= steepest[depot, f]
                   for v, n in zip(VEHICLES, FLEET[depot], strict=True)), f
