"""Compare tuned models on the validation periods, choose one and lock the choice.

Run: uv run python -m logistics.ml.select ours
The test period is not used. The choice cannot be changed after the test has been scored.
"""
import json
import sys
from datetime import date

import numpy as np

from logistics.config import MODELS
from logistics.ml.backtest import NAMES, path
from logistics.ml.intervals import learn_factors
from logistics.ml.panel import load_panel
from logistics.ml.score import actuals, headline, origins_for


def settings_for(dataset, name) -> dict:
    if name == "blend":
        return {m: settings_for(dataset, m) for m in ("linear", "xgboost")}
    f = MODELS / f"tuning_{dataset}_{name}.json"
    return json.loads(f.read_text())[0]["settings"] if f.exists() else {}


def validation(dataset, name):
    """Forecasts, observed demand and groups, with both validation periods joined."""
    f, a = [], []
    for v in ("val1", "val2"):
        p = load_panel(dataset, "impute", v)
        f.append(np.load(path(dataset, v, name)))
        a.append(actuals(p.observed, origins_for(p, dataset, v)))
    return f, a, p.series.group.to_numpy()


if __name__ == "__main__":
    dataset = sys.argv[1]
    if (MODELS / f"test_{dataset}.json").exists():
        sys.exit("The test period has already been scored, so the choice is locked.")
    table = {}
    for name in NAMES:
        f, a, groups = validation(dataset, name)
        v = [headline(x, y, groups) for x, y in zip(f, a)]
        table[name] = {"val1": v[0], "val2": v[1], "mean": float(np.mean(v)), "settings": settings_for(dataset, name)}
    winner = min(table, key=lambda m: table[m]["mean"])
    f, a, groups = validation(dataset, winner)
    MODELS.mkdir(exist_ok=True)
    (MODELS / f"selection_{dataset}.json").write_text(json.dumps({
        "winner": winner, "chosen_on": str(date.today()), "rule": "lowest mean validation total WAPE",
        "validation": table, "factors": learn_factors(np.concatenate(f), np.concatenate(a), groups)}, indent=1))
    for name, r in sorted(table.items(), key=lambda x: x[1]["mean"]):
        print(f"{dataset} {name:10} val1 {r['val1']:.4f}  val2 {r['val2']:.4f}  mean {r['mean']:.4f}{'  <- chosen' if name == winner else ''}")
