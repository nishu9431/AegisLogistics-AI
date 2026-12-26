"""Claim C3: does correcting stockout days improve forecasts of TRUE demand?

Run: uv run python -m logistics.ml.stockouts val1 val2     (or: test)
Only a simulation can answer this, because real records never show true demand.
"""
import json
import sys

import numpy as np

from logistics.config import MODELS
from logistics.ml.backtest import run
from logistics.ml.panel import HANDLING, load_panel
from logistics.ml.score import actuals, headline
from logistics.ml.truth import true_demand


def best(dataset, model):
    f = MODELS / f"tuning_{dataset}_{model}.json"
    return json.loads(f.read_text())[0]["settings"] if f.exists() else {}


if __name__ == "__main__":
    out = {}
    for period in sys.argv[1:]:
        for model in ("average28", "linear", "xgboost"):
            for handling in HANDLING:
                p = load_panel("ours", handling, period, include_test=period == "test")
                _, origins, f = run("ours", period, model, settings=best("ours", model), jobs=3, panel=p)
                a, g = actuals(true_demand(p.days), origins), p.series.group.to_numpy()
                bias = np.mean([(f - a)[:, g == k].sum() / a[:, g == k].sum() for k in np.unique(g)])
                out[f"{period}/{model}/{handling}"] = {"wape": headline(f, a, g), "bias": float(bias)}
                print(f"{period:5} {model:10} {handling:7} WAPE vs true demand {headline(f, a, g):.4f}  bias {bias:+.3f}", flush=True)
    (MODELS / f"stockout_study_{'_'.join(sys.argv[1:])}.json").write_text(json.dumps(out, indent=1))
