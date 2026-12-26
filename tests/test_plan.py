import copy
from functools import lru_cache

import numpy as np
import pytest

from logistics.data import simulate, weather
from logistics.data.network import FLEET, FORWARD, VEHICLES
from logistics.plan import closures, risk
from logistics.plan import policies as pol
from logistics.plan.optimizer import KG, Trip, need_segments, solve
from logistics.plan.roads import KEY, ROAD_KEYS, tours
from logistics.plan.simulation import NF, K, Simulation

NONE = frozenset()


@lru_cache
def small():
    w = weather.load()
    sim = Simulation(simulate.make_world(w, 5), 5)
    return w, sim, sim.run(pol.ReorderRule(), 0, 400, sim.start())[0]


@pytest.fixture(autouse=True)
def simple_errors(monkeypatch):
    """Use a fixed spread of forecast errors, so these tests need no database."""
    table = np.tile(np.linspace(.6, 1.4, 100), (K, 1))
    monkeypatch.setattr(pol, "ratio_table", lambda model, days: table)
    monkeypatch.setattr(risk, "ratio_table", lambda model, days: table)


class LastWeek:
    """A tiny stand-in forecaster: the average of the last 7 days."""

    def __call__(self, issued, short, t):
        return np.repeat(issued[t - 7:t].mean(0)[..., None], 30, 2)


def optimized(w, sim, **options):
    snow = closures.road_snow(w)
    models = closures.train(closures.closed_table(sim.w), snow, sim.w.days, 390)
    return pol.Optimized(LastWeek(), models, snow, **options)


def problem(need=1000.0, stock=1e6):
    seg = {(s, c): need_segments(0, [need / KG[c]], [1.0], np.linspace(.6, 1.4, 100)) for s in range(NF) for c in range(K)}
    credit = {k: (0, 0) for k in seg}
    big = np.full((NF, K), 1e6)
    return dict(depot_stock={"R1": np.full(K, stock), "R2": np.full(K, stock)}, segments=seg, credit=credit,
                room=big, daily=np.full((NF, K), need / 4) / KG)


def test_tours_avoid_closed_and_steep_roads():
    shut = frozenset({KEY["R1", "F2"], KEY["R2", "F6"]})
    for v in range(len(VEHICLES)):
        for t in tours("R1", shut, v):
            assert not shut & {KEY[e] for e in t.legs} and t.steepest <= VEHICLES[v][5]
            assert t.legs[0][0] == "R1" and t.legs[-1][1] == "R1"
            assert all(a[1] == b[0] for a, b in zip(t.legs, t.legs[1:]))
            assert [t.legs[n - 1][1] for n in t.reach] == list(t.stops)
    assert not tours("R1", frozenset(ROAD_KEYS), 0)


def test_need_steps_match_expected_shortage():
    ratios = np.linspace(.5, 1.5, 100)
    width, chance = need_segments(300, [1000, 2000], [.7, .3], ratios)
    exact = .7 * np.maximum(1000 * ratios - 300, 0).mean() + .3 * np.maximum(2000 * ratios - 300, 0).mean()
    assert width @ chance == pytest.approx(exact, rel=.05)
    assert (np.diff(chance) < 0).all()


@pytest.mark.parametrize("stock", [1e6, 3000])
def test_plan_respects_every_limit(stock):
    a, shut = problem(stock=stock), frozenset({KEY["R1", "F1"]})
    trips = solve(["R1", "R2"], FLEET, shut, penalty=2000, **a)
    assert trips
    for d in ("R1", "R2"):
        mine = [t for t in trips if t.tour.depot == d]
        assert sum((sum(t.load.values()) for t in mine), np.zeros(K)).max() <= stock + 1e-6
        for v in range(3):
            assert sum(t.vehicle == v for t in mine) <= FLEET[d][v]
    for t in trips:
        assert t.kg <= VEHICLES[t.vehicle][1] + .01
        assert not shut & {KEY[e] for e in t.tour.legs}


def test_higher_shortage_penalty_never_sends_less():
    a = problem(need=3000)
    sent = [sum(t.kg for t in solve(["R1"], FLEET, NONE, penalty=p, **a)) for p in (20, 200, 20000)]
    assert sent[0] < sent[1] <= sent[2] + 60             # loads are rounded to whole units


def test_optimizer_finds_the_best_plan_of_a_tiny_problem():
    """One site needs exactly 5,000 kg for certain: one medium truck beats any mix."""
    a = problem()
    a["segments"] = {k: (np.zeros(1), np.zeros(1)) for k in a["segments"]}
    a["segments"][0, 0] = (np.array([5000.0]), np.array([1.0]))
    trips = solve(["R1"], FLEET, NONE, penalty=1e5, gap=0, **a)
    assert [t.vehicle for t in trips] == [1] and trips[0].load[FORWARD[0]][0] == 5000


def test_simulator_refuses_impossible_trips():
    _, sim, x = small()
    t = next(i for i in range(400, 500) if sim.w.days[i].dayofweek == 0 and not sim.closed[i])
    tour = next(q for q in tours("R1", NONE, 0) if len(q.stops) == 1)
    load = np.zeros(K)
    load[0] = 5000
    with pytest.raises(ValueError, match="overloaded"):
        sim._check([Trip(tour, 0, {tour.stops[0]: load})], x, "R1", t)
    load = load / 5000
    with pytest.raises(ValueError, match="more vehicles"):
        sim._check([Trip(tour, 0, {tour.stops[0]: load})] * 7, x, "R1", t)


@pytest.mark.parametrize("name", ["rule", "optimized"])
def test_stock_is_never_created_or_lost(name):
    w, sim, x = small()
    policy = pol.ReorderRule() if name == "rule" else optimized(w, sim)
    y, r = sim.run(policy, 400, 420, x)
    sent = sum(y.sent[d][400:420].sum(0) for d in y.sent)
    before = x.stock.sum(0) + x.due[400:].sum((0, 1))
    after = y.stock.sum(0) + y.due[420:].sum((0, 1))
    missing = before + sent - y.issued[400:420].sum((0, 1)) - after
    assert np.allclose(missing[1:], 0) and missing[0] >= 0      # only rations can spoil
    assert r["cost"] > 0 and (y.stock >= 0).all()


def test_decisions_do_not_look_ahead():
    """Changing all demand and road conditions after today must not change today's plan."""
    w, sim, x = small()
    t = next(i for i in range(400, 420) if sim.w.days[i].dayofweek == 0)
    other = copy.deepcopy(sim)
    other.w.demand[t:] *= 5
    for k in ROAD_KEYS:
        other.w.closed[k][t + 1:] = True
        other.w.delay[k][t:] = 99
    snow2 = w.copy()
    snow2.loc[snow2.day >= sim.w.days[t], "snow_cm"] = 200
    a, b = optimized(w, sim), optimized(w, sim)
    b.snow3 = closures.road_snow(snow2)
    plans = [[(q.tour, q.vehicle, {k: v.tolist() for k, v in q.load.items()}) for q in p(s, x, "R1", t)]
             for p, s in ((a, sim), (b, other))]
    assert plans[0] and plans[0] == plans[1]


def test_risk_behaves_sensibly():
    f = np.full((NF, K, 30), 10.0)
    nothing = np.zeros((NF, K, 30))
    low, high = (risk.stockout_probability(np.full((NF, K), q), nothing, f) for q in (50.0, 90.0))
    assert (low[7] > high[7]).all() and (high[15] >= high[7]).all()
    assert high[7] == pytest.approx(np.mean(np.linspace(.6, 1.4, 100) > 90 / 70))
    late, soon = nothing.copy(), nothing.copy()
    late[..., 6], soon[..., 2] = 100, 100
    a, b = (risk.stockout_probability(np.full((NF, K), 40.0), q, f)[7] for q in (late, soon))
    assert (a > b).all()                             # a delivery that comes too late does not help
    q = risk.reorder_quantity(np.full((NF, K), 50.0), nothing.sum(-1), f, 4, np.full((NF, K), 1000.0))
    assert (q[7] == np.ceil(np.interp(.95, risk.LEVELS, np.linspace(.6, 1.4, 100)) * 110 - 50)).all()
    assert (q[30] >= q[15]).all()
