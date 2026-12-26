"""Train one model on one period and save its forecasts.

Run: uv run python -m logistics.ml.backtest ours val1 xgboost
Options: --handling raw|drop|impute, --set max_depth=4, --tag name
"""
import argparse
import json
import time

import numpy as np

from logistics.config import FORECASTS, MODELS, PERIODS
from logistics.ml.panel import HANDLING, load_panel
from logistics.ml.score import actuals, headline, origins_for

NAMES = ("naive", "average28", "linear", "forest", "xgboost", "arima", "lstm", "blend")


def get(name: str):
    # Imported only when needed: XGBoost and PyTorch should not share one process on a Mac.
    if name == "lstm":
        from logistics.ml.lstm import lstm
        return lstm
    if name == "arima":
        from logistics.ml.arima import arima
        return arima
    from logistics.ml import models
    return getattr(models, name)


def path(dataset, period, name, handling="impute", tag=""):
    return FORECASTS / f"{dataset}_{period}_{name}_{handling}{'_' + tag if tag else ''}.npy"


def run(dataset, period, name, handling="impute", settings=None, jobs=4, panel=None):
    p = panel or load_panel(dataset, handling, period, include_test=period == "test")
    origins = origins_for(p, dataset, period)
    out = get(name)(p, p.position(PERIODS[dataset][period][0]), origins, dataset, jobs=jobs, **(settings or {}))
    if not np.isfinite(out).all():
        raise ValueError(f"{name} produced empty forecasts")
    return p, origins, out


if __name__ == "__main__":
    a = argparse.ArgumentParser()
    a.add_argument("dataset", choices=PERIODS)
    a.add_argument("period", choices=("val1", "val2", "test"))
    a.add_argument("model", choices=NAMES)
    a.add_argument("--handling", choices=HANDLING, default="impute")
    a.add_argument("--set", nargs="*", default=[], help="settings such as max_depth=4")
    a.add_argument("--tuned", action="store_true", help="use the best settings found by tune.py")
    a.add_argument("--tag", default="")
    a.add_argument("--jobs", type=int, default=4)
    args = a.parse_args()
    settings = {k: json.loads(v) for k, v in (s.split("=") for s in args.set)}
    if args.tuned:
        from logistics.ml.select import settings_for
        settings = settings_for(args.dataset, args.model) | settings
    if args.period == "test" and not (MODELS / f"selection_{args.dataset}.json").exists():
        a.error("choose a model with logistics.ml.select before using the test period")
    began = time.time()
    p, origins, out = run(args.dataset, args.period, args.model, args.handling, settings, args.jobs)
    FORECASTS.mkdir(parents=True, exist_ok=True)
    np.save(path(args.dataset, args.period, args.model, args.handling, args.tag), out)
    value = headline(out, actuals(p.observed, origins), p.series.group.to_numpy())
    print(f"{args.dataset} {args.period} {args.model} {args.handling} {args.tag} {' '.join(args.set)} "
          f"total WAPE {value:.4f} ({time.time() - began:.0f}s)", flush=True)
