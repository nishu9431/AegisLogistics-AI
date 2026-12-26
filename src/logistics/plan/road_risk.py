"""Chance of closure and expected delay for every road, 1 to 7 days ahead, with weather forecasts.

Three ways to use weather are compared:
  none      only what has been measured up to yesterday (Phase 7)
  issued    trained on old forecasts, so the model learns how wrong forecasts usually are
  recorded  trained on measured weather, then given forecasts when used
A road takes the worse weather of its two ends.

Run: uv run python -m logistics.plan.road_risk choose    (scored on Jul 2024 - Jun 2025)
     uv run python -m logistics.plan.road_risk test      (once, on Jul - Dec 2025)
"""
import json
import sys

import numpy as np
import pandas as pd

from logistics.config import MODELS, SEED
from logistics.data.network import SITES
from logistics.plan import closures
from logistics.plan.closures import AHEAD
from logistics.plan.roads import ROAD_KEYS

KINDS = ("none", "issued", "recorded")
SEEN = 6                      # days of forecast used (today .. day 5); day 6 is missing in 2024
CHOICE, TESTED = MODELS / "road_risk_choice.json", MODELS / "road_risk_test.json"
_AT = {s.code: i for i, s in enumerate(SITES)}
ENDS = np.array([(_AT[a], _AT[b]) for a, b in ROAD_KEYS])


class Weather:
    """Measured and forecast weather per road. Index t is always the day of the plan."""

    def __init__(self, days, measured: pd.DataFrame, issued: pd.DataFrame):
        from logistics.data.forecast import cube

        self.days = pd.DatetimeIndex(days)
        codes = [s.code for s in SITES]

        def worst(a):
            return np.maximum(a[..., ENDS[:, 0]], a[..., ENDS[:, 1]])

        self.past, self.next = {}, {}
        for col in ("snow_cm", "rain_mm", "wind_kmh"):
            wide = measured.pivot(index="day", columns="site", values=col)[codes].reindex(self.days)
            self.past[col] = worst(wide.to_numpy())
            self.next[col] = worst(cube(issued, self.days, col)[:, :SEEN])

    def known(self, t) -> bool:
        """Is there a complete forecast for a plan made on day t?"""
        return all(np.isfinite(v[t]).all() for v in self.next.values())

    def view(self, t, perfect=False) -> dict:
        """Weather from two days before the plan day to five days after it: (2 + SEEN) x road."""
        out = {}
        for col, past in self.past.items():
            ahead = past[t:t + SEEN] if perfect else self.next[col][t]
            out[col] = np.vstack([past[t - 2:t], ahead])
        return out


def _base(closed, wx, t, ahead):
    return closures.inputs(closed, wx.snow3, wx.days, t, ahead)


def features(closed, wx, t, ahead, kind) -> np.ndarray:
    """One row per road. `closed` may be used up to day t, measured weather up to day t-1."""
    base = _base(closed, wx, t, ahead)
    if kind == "none":
        return base
    v, d = wx.view(t, kind == "perfect"), min(ahead, SEEN - 1)
    snow3 = np.stack([v["snow_cm"][i:i + 3].sum(0) for i in range(SEEN)])          # days 0..5
    before = snow3[:d].max(0)                                       # snow that may have shut it already
    return np.column_stack([base, snow3[d], v["rain_mm"][2 + d], v["wind_kmh"][2 + d], before])


class RoadRisk:
    def __init__(self, kind="issued"):
        self.kind = kind

    def fit(self, closed, delay, wx, cut):
        """Learn from days up to and including `cut`."""
        from sklearn.linear_model import LinearRegression, LogisticRegression
        from sklearn.pipeline import make_pipeline
        from sklearn.preprocessing import StandardScaler

        self.close, self.late = [], []
        use = {"none": "none", "issued": "issued", "recorded": "perfect"}[self.kind]
        for a in range(1, AHEAD + 1):
            t = [i for i in range(7, cut - max(a, SEEN - 1) + 1) if self.kind != "issued" or wx.known(i)]
            x = np.concatenate([features(closed, wx, i, a, use) for i in t])
            y = np.concatenate([closed[i + a] for i in t])
            h = np.concatenate([delay[i + a] for i in t])
            self.close.append(make_pipeline(StandardScaler(), LogisticRegression(max_iter=500)).fit(x, y))
            self.late.append(LinearRegression().fit(x[~y], h[~y]))  # delay exists only on open roads
        return self

    def _each(self, closed, wx, t):
        kind = "none" if self.kind == "none" else "issued"
        return [features(closed, wx, t, a, kind) for a in range(1, AHEAD + 1)]

    def closure(self, closed, wx, t) -> np.ndarray:
        """Days ahead (1-7) x road."""
        return np.stack([m.predict_proba(x)[:, 1] for m, x in zip(self.close, self._each(closed, wx, t))])

    def delay(self, closed, wx, t) -> np.ndarray:
        """Expected extra hours if the road is open: days ahead (1-7) x road."""
        return np.stack([np.maximum(0, m.predict(x)) for m, x in zip(self.late, self._each(closed, wx, t))])


def weather_for(days, measured, issued) -> Weather:
    wx = Weather(days, measured, issued)
    wx.snow3 = pd.DataFrame(wx.past["snow_cm"]).rolling(3, min_periods=1).sum().to_numpy()
    return wx


def main_world():
    from logistics.data import forecast, simulate, weather

    w = weather.load()
    world = simulate.make_world(w, SEED)
    closed = closures.closed_table(world)
    delay = np.column_stack([world.delay[k] for k in ROAD_KEYS])
    return closed, delay, weather_for(world.days, w, forecast.load())


def predictions(closed, delay, wx, cut, end, kinds):
    """Forecasts from every plan day after `cut` whose seven days ahead are inside the period."""
    t = np.arange(cut + 1, end - AHEAD + 1)
    truth = np.stack([closed[i + 1:i + AHEAD + 1] for i in t])      # plan day x days ahead x road
    late = np.where(truth, np.nan, np.stack([delay[i + 1:i + AHEAD + 1] for i in t]))
    out = {}
    for k in kinds:
        m = RoadRisk(k).fit(closed, delay, wx, cut)
        out[k] = np.stack([m.closure(closed, wx, i) for i in t]), np.stack([m.delay(closed, wx, i) for i in t])
    past_month, target = wx.days[:cut + 1].month, wx.days
    rate = np.stack([closed[:cut + 1][past_month == m].mean(0) for m in range(1, 13)])
    hours = np.stack([np.nanmean(np.where(closed, np.nan, delay)[:cut + 1][past_month == m], 0) for m in range(1, 13)])
    months = np.stack([target[i + 1:i + AHEAD + 1].month - 1 for i in t])
    out["usual"] = rate[months], hours[months]
    return truth, late, out


def measures(truth, late, q, h) -> dict:
    """Closure: Brier and AUC. Delay: mean absolute error in hours, on open roads."""
    from sklearn.metrics import roc_auc_score

    return {"brier": [float(np.mean((q[:, a] - truth[:, a]) ** 2)) for a in range(AHEAD)],
            "auc": [float(roc_auc_score(truth[:, a].ravel(), q[:, a].ravel())) for a in range(AHEAD)],
            "delay_mae": [float(np.nanmean(np.abs(h[:, a] - late[:, a]))) for a in range(AHEAD)]}


def choose():
    closed, delay, wx = main_world()
    at, out = wx.days.get_loc, {}
    for name, cut, end in (("jul_dec_2024", "2024-06-30", "2024-12-31"), ("jan_jun_2025", "2024-12-31", "2025-06-30")):
        truth, late, p = predictions(closed, delay, wx, at(cut), at(end), KINDS)
        out[name] = {k: measures(truth, late, *v) for k, v in p.items()}
    score = {k: float(np.mean([out[n][k]["brier"] for n in out])) for k in KINDS}
    CHOICE.write_text(json.dumps({"rule": "lowest average Brier score over both periods and days 1-7",
                                  "winner": min(score, key=score.get), "score": score, "periods": out}, indent=1))
    show(out)
    print("average Brier", {k: round(v, 5) for k, v in score.items()}, "-> winner", min(score, key=score.get))


def show(out):
    for name, kinds in out.items():
        print(f"\n{name}")
        for m in ("auc", "brier", "delay_mae"):
            for k, v in kinds.items():
                print(f"  {m:10}{k:10}", " ".join(f"{x:.4f}" if m == "brier" else f"{x:.2f}  " for x in v[m]))


def interval(diff, weeks=4, times=2000):
    """90% range of a daily average, resampling blocks of four weeks because weather comes in spells."""
    size, n = weeks * 7, len(diff)
    starts = np.random.default_rng(0).integers(0, n - size + 1, (times, int(np.ceil(n / size))))
    means = np.array([diff[(s[:, None] + np.arange(size)).ravel()[:n]].mean() for s in starts])
    return [float(np.quantile(means, .05)), float(np.quantile(means, .95))]


def test():
    if TESTED.exists():
        sys.exit("The test has already been run. The choice may no longer be changed.")
    winner = json.loads(CHOICE.read_text())["winner"]
    closed, delay, wx = main_world()
    at = wx.days.get_loc
    truth, late, p = predictions(closed, delay, wx, at("2025-06-30"), at("2025-12-31"), dict.fromkeys((winner, "none")))
    out = {k: measures(truth, late, *v) for k, v in p.items()}
    gain = {}
    for other in ("none", "usual"):
        a, b = (((p[k][0] - truth) ** 2).mean((1, 2)) for k in (winner, other))
        e, f = (np.nanmean(np.abs(p[k][1] - late), (1, 2)) for k in (winner, other))
        gain[other] = {"brier": [float((a - b).mean()), *interval(a - b)], "delay_mae": [float((e - f).mean()), *interval(e - f)]}
    q, y = p[winner][0].ravel(), truth.ravel()
    group = np.digitize(q, [.02, .05, .1, .2, .4])
    calibration = [[float(q[group == g].mean()), float(y[group == g].mean()), int((group == g).sum())]
                   for g in range(6) if (group == g).any()]
    TESTED.write_text(json.dumps({"winner": winner, "plan_days": len(truth), "closed_share": float(truth.mean()),
                                  "result": out, "winner_minus_other": gain, "calibration": calibration}, indent=1))
    show({"test_jul_dec_2025": out})
    print(json.dumps({"gain": gain, "calibration": calibration}, indent=1))


if __name__ == "__main__":
    {"choose": choose, "test": test}[sys.argv[1]]()
