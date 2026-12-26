from functools import lru_cache

import numpy as np
import pandas as pd
import pytest

from logistics.data import forecast, simulate, weather
from logistics.data.network import SITES
from logistics.plan.closures import AHEAD, closed_table
from logistics.plan.road_risk import RoadRisk, weather_for
from logistics.plan.roads import ROAD_KEYS

T = pd.Timestamp("2025-01-15")


@lru_cache
def setup():
    w = weather.load()
    world = simulate.make_world(w, 5)
    delay = np.column_stack([world.delay[k] for k in ROAD_KEYS])
    return w, forecast.load(), world.days, closed_table(world), delay


def test_archive_holds_only_forecasts_made_before_the_day():
    f = forecast.load()
    assert ((f.day - f.made_on).dt.days == f.offset).all() and f.offset.between(1, 7).all()
    used = f[(f.made_on >= "2024-01-31") & (f.offset <= 6)]
    assert used[forecast.VALUES].notna().all().all()
    assert (used.groupby("made_on").size() == 6 * len(SITES)).all()


def test_plan_sees_only_forecasts_issued_the_day_before():
    _, f, days, _, _ = setup()
    c, t = forecast.cube(f, days, "snow_cm"), days.get_loc(T)
    row = f[(f.site == "F6") & (f.made_on == T - pd.Timedelta(days=1))].set_index("day").snow_cm
    assert c[t, 3, 8] == row[T + pd.Timedelta(days=3)] and SITES[8].code == "F6"


@pytest.mark.parametrize("kind", ["none", "issued", "recorded"])
def test_road_risk_does_not_look_ahead(kind):
    """Change every record after the plan morning, and every later forecast: nothing may change."""
    w, f, days, closed, delay = setup()
    t = days.get_loc(T)
    wx = weather_for(days, w, f)
    w2, f2, closed2, delay2 = w.copy(), f.copy(), closed.copy(), delay.copy()
    w2.loc[w2.day >= T, ["snow_cm", "rain_mm", "wind_kmh"]] = 99
    f2.loc[f2.made_on >= T, ["snow_cm", "rain_mm", "wind_kmh"]] = 99
    closed2[t + 1:], delay2[t:] = ~closed2[t + 1:], 99
    wx2 = weather_for(days, w2, f2)
    a = RoadRisk(kind).fit(closed, delay, wx, t - 1)
    b = RoadRisk(kind).fit(closed2, delay2, wx2, t - 1)
    assert np.array_equal(a.closure(closed, wx, t), b.closure(closed2, wx2, t))
    assert np.array_equal(a.delay(closed, wx, t), b.delay(closed2, wx2, t))
    assert a.closure(closed, wx, t).shape == (AHEAD, len(ROAD_KEYS))


def test_forecast_snow_raises_risk_and_delay():
    w, f, days, closed, delay = setup()
    t = days.get_loc(T)
    m = RoadRisk("recorded").fit(closed, delay, weather_for(days, w, f), t - 1)
    calm, storm = f.copy(), f.copy()
    calm[["snow_cm", "rain_mm"]] = 0
    storm.loc[:, "snow_cm"] = 15
    lo, hi = (weather_for(days, w, x) for x in (calm, storm))
    assert (m.closure(closed, hi, t) > m.closure(closed, lo, t)).all()
    assert (m.delay(closed, hi, t)[:5] > m.delay(closed, lo, t)[:5]).all()


def test_no_internet_gives_a_clear_answer(monkeypatch, tmp_path):
    def broken(*a, **k):
        raise forecast.requests.ConnectionError

    monkeypatch.setattr(forecast.requests, "get", broken)
    monkeypatch.setattr(forecast, "CACHE_CSV", tmp_path / "cache.csv")
    day = pd.Timestamp("2030-01-01").date()
    monkeypatch.setattr(forecast, "today", lambda: day)
    assert forecast.for_plan(day) == (None, "unavailable")
    old = forecast.load().query("made_on == '2025-01-01'").drop(columns="offset")
    old.assign(made_on="2029-12-31").to_csv(tmp_path / "cache.csv", index=False)
    assert forecast.for_plan(day)[1] == "unavailable"              # yesterday's copy is not today's
    old.assign(made_on="2030-01-01").to_csv(tmp_path / "cache.csv", index=False)
    assert forecast.for_plan(day)[1] == "cache"
    assert forecast.for_plan(pd.Timestamp("2026-01-01").date())[1] == "archive"


def test_road_effects_are_described_correctly():
    from logistics.geo.impact import cut_off_by, road_effect

    alone = cut_off_by(("R1", "F2"))
    assert [e["site"] for e in alone] == ["F2"] and alone[0]["detour_km"] > alone[0]["usual_km"]
    everything = cut_off_by([k for k in ROAD_KEYS if "F2" in k])
    assert [e["name"] for e in everything if e["cut_off"]] == ["Eskhollow"]
    assert "cannot reach Brackmoor" in road_effect(("C0", "R1"))
    assert cut_off_by(("R1", "F2"), frozenset({("R1", "F2")})) == alone       # already closed: same answer
