"""Try a small, fixed list of settings for one model on the two validation periods.

Run: uv run python -m logistics.ml.tune ours xgboost
The test period is never loaded here.
"""
import argparse
import json
import time

import numpy as np

from logistics.config import MODELS
from logistics.ml.backtest import run
from logistics.ml.panel import load_panel
from logistics.ml.score import actuals, headline

GRID = {
    "linear": [{"alpha": a} for a in (10, 100, 1000, 10000)],
    "forest": [{"min_samples_leaf": m, "max_features": f} for m, f in ((30, .4), (100, .4), (100, .2), (300, .3))],
    "xgboost": [{"max_depth": d, "learning_rate": r, "n_estimators": n, "min_child_weight": w}
                for d, r, n, w in ((5, .05, 250, 50), (3, .05, 250, 50), (3, .05, 500, 50), (4, .03, 250, 200),
                                   (4, .03, 500, 200), (6, .03, 250, 200), (2, .1, 300, 50))],
    "arima": [{"order": o} for o in ((1, 0, 1), (2, 0, 1), (0, 1, 1), (1, 1, 1))],
    "lstm": [{"hidden": h, "dropout": d} for h, d in ((48, .2), (24, .3))],
}

if __name__ == "__main__":
    a = argparse.ArgumentParser()
    a.add_argument("dataset", choices=("ours", "m5"))
    a.add_argument("model", choices=GRID)
    a.add_argument("--jobs", type=int, default=3)
    args = a.parse_args()
    panels = {v: load_panel(args.dataset, "impute", v) for v in ("val1", "val2")}
    results = []
    for settings in GRID[args.model]:
        began, scores = time.time(), []
        for period, panel in panels.items():
            p, origins, out = run(args.dataset, period, args.model, settings=settings, jobs=args.jobs, panel=panel)
            scores.append(headline(out, actuals(p.observed, origins), p.series.group.to_numpy()))
        results.append({"settings": settings, "val1": scores[0], "val2": scores[1], "mean": float(np.mean(scores))})
        print(f"{args.dataset} {args.model} {settings} val1 {scores[0]:.4f} val2 {scores[1]:.4f} "
              f"mean {np.mean(scores):.4f} ({time.time() - began:.0f}s)", flush=True)
    results.sort(key=lambda r: r["mean"])
    MODELS.mkdir(exist_ok=True)
    (MODELS / f"tuning_{args.dataset}_{args.model}.json").write_text(json.dumps(results, indent=1))
