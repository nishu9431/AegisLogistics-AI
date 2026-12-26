import subprocess
import sys
from copy import deepcopy

import numpy as np
import pandas as pd
import pytest

from logistics.ml import score
from logistics.ml.arima import arima
from logistics.ml.features import H, Features
from logistics.ml.models import average28, blend, forest, linear, naive, predict, train, xgboost
from logistics.ml.intervals import apply_factors, learn_factors
from logistics.ml.panel import Panel, fill_stockouts

CUT = 500


def fake_panel(n=640):
    """Six small invented series, so these tests need no database."""
    rng = np.random.default_rng(0)
    days = pd.date_range("2023-01-01", periods=n)
    level = np.array([5, 50, 500, 3, 80, 900.0])
    season = 1 + .3 * np.sin(2 * np.pi * np.arange(n) / 365)[:, None]
    y = rng.poisson(level * season * rng.uniform(.8, 1.2, (n, 6))).astype(float)
    out = rng.random(y.shape) < .05
    y[out] = np.floor(y[out] / 2)
    series = pd.DataFrame({"group": ["a", "b", "c"] * 2, "site": ["s1"] * 3 + ["s2"] * 3, "elevation": 2000})
    return Panel(days, y, np.where(out, np.nan, y), out, series, rng.normal(5, 8, y.shape),
                 rng.normal(5, 1, (366, 6)), np.zeros(n + 30, bool))


def corrupt_after(p, day):
    q = deepcopy(p)
    for name in ("y", "observed", "temp"):
        getattr(q, name)[day + 1:] = 99999
    q.stockout[day + 1:] = True
    return q


def test_inputs_use_only_the_past():
    p, day = fake_panel(), 450
    a = Features(p).rows(np.array([400, day]))
    b = Features(corrupt_after(p, day)).rows(np.array([400, day]))
    pd.testing.assert_frame_equal(a[0], b[0])
    assert np.array_equal(a[2], b[2])


def test_training_targets_stop_at_the_cut():
    _, _, key = Features(fake_panel()).training_rows(CUT, 5)
    assert (key[0] + key[2]).max() == CUT


@pytest.mark.parametrize("model", [naive, average28, linear, forest, xgboost, blend, arima])
def test_forecasts_use_only_the_past(model):
    p, origins = fake_panel(), np.array([CUT, CUT + 7])
    a = model(p, CUT, origins, "ours", jobs=2)
    b = model(corrupt_after(p, CUT + 7), CUT, origins, "ours", jobs=2)
    assert a.shape == (2, 6, H) and (a >= 0).all()
    np.testing.assert_allclose(a, b)


def test_lstm_uses_only_the_past():
    # Separate process: XGBoost and PyTorch can clash when loaded together on a Mac.
    code = """
import sys; sys.path.insert(0, "tests")
import numpy as np
from test_ml import CUT, corrupt_after, fake_panel
from logistics.ml.lstm import lstm
p, o = fake_panel(), np.array([CUT, CUT + 7])
a, b = (lstm(q, CUT, o, "ours", epochs=2, starts=1, jobs=2) for q in (p, corrupt_after(p, CUT + 7)))
np.testing.assert_allclose(a, b, rtol=1e-4)
"""
    done = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True)
    assert done.returncode == 0, done.stderr


def test_filled_stockouts_are_at_least_what_was_issued_and_use_only_the_past():
    p = fake_panel()
    groups = p.series.group.to_numpy()
    a = fill_stockouts(p.y, p.stockout, p.days, groups, 300)
    assert (a >= p.y).all() and np.array_equal(a[~p.stockout], p.y[~p.stockout])
    assert a[p.stockout].mean() > p.y[p.stockout].mean()
    later, late_out = p.y.copy(), p.stockout.copy()
    later[401:] = 99999
    b = fill_stockouts(later, late_out, p.days, groups, 300)
    assert np.array_equal(a[:401], b[:401])


def test_scores_match_a_hand_calculation():
    actual = np.full((1, 1, H), 10.0)
    actual[0, 0, 0] = np.nan                      # a stockout day is left out of both sides
    forecast = np.full((1, 1, H), 12.0)
    g = np.array(["a"])
    assert score.total_wape(forecast, actual, g).to_numpy() == pytest.approx(.2)
    d = score.daily(forecast, actual, g, np.array([4.0])).loc["a"]
    assert d.MAE == pytest.approx(2) and d.RMSE == pytest.approx(2) and d.MASE == pytest.approx(.5)


def test_forecast_and_actual_days_line_up():
    values = np.arange(100.0)[:, None]
    assert score.actuals(values, np.array([10]))[0, 0].tolist() == list(range(11, 41))


@pytest.mark.parametrize("model", [naive, average28, linear, xgboost])
def test_long_stockout_still_gets_a_forecast(model):
    p = fake_panel()
    p.y[CUT - 27:CUT + 1, 1] = np.nan               # four weeks with no usable record
    p.stockout[CUT - 27:CUT + 1, 1] = True
    assert np.isfinite(model(p, CUT, np.array([CUT]), "ours", jobs=2)).all()


def test_saved_model_gives_the_same_forecast(tmp_path):
    import joblib
    p, origins = fake_panel(), np.array([CUT])
    joblib.dump(train(p, CUT, "ours", "blend"), tmp_path / "m.joblib")
    np.testing.assert_allclose(predict(joblib.load(tmp_path / "m.joblib"), p, origins), blend(p, CUT, origins, "ours"), rtol=1e-6)


def test_ranges_cover_about_80_percent_when_errors_look_the_same():
    rng = np.random.default_rng(1)
    groups = np.array(["a"] * 20)
    forecast = rng.uniform(50, 200, (200, 20, 1)) * np.ones(H)
    actual = forecast * rng.gamma(5, 1 / 5, forecast.shape)
    factors = learn_factors(forecast[:100], actual[:100], groups)
    daily, total = apply_factors(forecast[100:], groups, factors)
    inside = (actual[100:] >= daily[0]) & (actual[100:] <= daily[2])
    assert inside.mean() == pytest.approx(.8, abs=.02)
    for q in [daily, *total.values()]:
        assert (q[0] <= q[1]).all() and (q[1] <= q[2]).all() and (q[0] >= 0).all()
