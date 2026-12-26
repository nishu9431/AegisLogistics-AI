"""Score every model on the test period, after the choice is locked.

Run: uv run python -m logistics.ml.evaluate ours
"""
import json
import sys

import numpy as np
import pandas as pd

from logistics.config import MODELS, PERIODS
from logistics.ml import intervals as iv
from logistics.ml.backtest import NAMES, path
from logistics.ml.panel import load_panel
from logistics.ml.score import actuals, daily, headline, naive_mae, origins_for, total_wape
from logistics.ml.select import validation

BULK = ("fuel", "rations", "water")


def difference(a_fc, b_fc, actual, groups, rounds=400):
    """How much lower the error of `a` is than `b`, in %, with a 90% interval.

    Neighbouring forecasts overlap, so blocks of 4 weeks are redrawn, not single weeks.
    """
    rng, n = np.random.default_rng(0), len(actual)
    def gain(i):
        return 100 * (1 - headline(a_fc[i], actual[i], groups) / headline(b_fc[i], actual[i], groups))
    draws = []
    for _ in range(rounds):
        starts = rng.integers(0, n - 3, size=int(np.ceil(n / 4)))
        draws.append(gain(np.concatenate([np.arange(s, s + 4) for s in starts])[:n]))
    return [round(float(x), 1) for x in (gain(np.arange(n)), *np.quantile(draws, [.05, .95]))]


if __name__ == "__main__":
    dataset = sys.argv[1]
    choice = json.loads((MODELS / f"selection_{dataset}.json").read_text())
    winner = choice["winner"]
    p = load_panel(dataset, "impute", "test", include_test=True)
    origins, groups = origins_for(p, dataset, "test"), p.series.group.to_numpy()
    actual = actuals(p.observed, origins)
    f = {m: np.load(path(dataset, "test", m)) for m in NAMES}
    out = {"winner": winner, "origins": len(origins), "test": {m: headline(f[m], actual, groups) for m in NAMES}}
    if dataset == "ours":
        from logistics.ml.truth import true_demand
        truth = actuals(true_demand(p.days), origins)
        out["against_true_demand"] = {m: headline(f[m], truth, groups) for m in NAMES}
    others = sorted((m for m in NAMES if m != winner), key=lambda m: choice["validation"][m]["mean"])
    out["gain_vs"] = {m: difference(f[winner], f[m], actual, groups) for m in ("naive", "average28", others[0])}
    by_total = total_wape(f[winner], actual, groups)
    out["winner_total_wape"] = {g: {str(n): v for n, v in r.items()} for g, r in by_total.T.to_dict().items()}
    scale = naive_mae(p, p.position(PERIODS[dataset]["test"][0]))
    out["daily"] = {m: daily(f[m], actual, groups, scale).to_dict("index") for m in NAMES}
    if dataset == "ours":
        out["daily_mape_bulk"] = {g: float(np.nanmean(np.abs(f[winner] - actual)[:, groups == g] / actual[:, groups == g]))
                                  for g in BULK}
    # Ranges: factors were learned on validation only
    base_f, base_a, _ = validation(dataset, "average28")
    for name, factors in ((winner, choice["factors"]),
                          ("average28", iv.learn_factors(np.concatenate(base_f), np.concatenate(base_a), groups))):
        day, total = iv.apply_factors(f[name], groups, factors)
        full = {n: np.where(np.isfinite(actual[:, :, :n]).all(2), actual[:, :, :n].sum(2), np.nan) for n in total}
        out[f"ranges_{name}"] = {
            "daily_coverage": {g: iv.coverage(day[:, :, groups == g], actual[:, groups == g]) for g in np.unique(groups)},
            "daily_coverage_all": iv.coverage(day, actual),
            "daily_pinball": {g: iv.pinball(day[:, :, groups == g], actual[:, groups == g]) for g in np.unique(groups)},
            "total_coverage": {str(n): iv.coverage(total[n], full[n]) for n in total}}
    (MODELS / f"test_{dataset}.json").write_text(json.dumps(out, indent=1, default=float))
    pd.set_option("display.width", 200)
    print(pd.DataFrame({"validation": {m: choice["validation"][m]["mean"] for m in NAMES}, "test": out["test"],
                        **({"true demand": out["against_true_demand"]} if dataset == "ours" else {})}).sort_values("validation").round(4))
    print("winner:", winner, "| % lower error [value, 90% low, 90% high]:", out["gain_vs"])
    print(by_total.round(3))
    print(pd.DataFrame(out["daily"][winner]).T.round(3))
    print({k: v for k, v in out.items() if k in ("daily_mape_bulk",) or k.startswith("ranges")})
