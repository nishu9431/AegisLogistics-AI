"""How good are the shortage probabilities and the road-closure model?

Run: uv run python -m logistics.plan.checks
Shortage risk is scored on Jul-Dec 2025 (seed 42), with the model trained up to June 2025. The
question "would stock run out if nothing more were sent?" can be answered exactly only in a
simulator, because it needs true demand. Synthetic data only.
"""
import json

import numpy as np
from sklearn.metrics import average_precision_score, brier_score_loss, roc_auc_score

from logistics.config import MODELS, SEED
from logistics.data import simulate, weather
from logistics.data.network import CATS, FORWARD
from logistics.ml.backtest import path
from logistics.ml.panel import load_panel
from logistics.ml.score import origins_for
from logistics.plan import closures
from logistics.plan.risk import stockout_probability


def shortage(world) -> dict:
    stock, ship, _ = simulate.run_history(world, SEED)
    n = len(world.days)
    index = {d: i for i, d in enumerate(world.days)}
    closing = stock[stock.site.isin(FORWARD)].pivot(index="day", columns=["site", "category"], values="closing_qty")
    closing = closing[[(s, c) for s in FORWARD for c in CATS]].to_numpy().reshape(n, len(FORWARD), len(CATS))
    issued = stock[stock.site.isin(FORWARD)].pivot(index="day", columns=["site", "category"], values="issued_qty")
    issued = issued[[(s, c) for s in FORWARD for c in CATS]].to_numpy().reshape(closing.shape)
    p = load_panel("ours", "impute", "test", include_test=True)
    origins = origins_for(p, "ours", "test")
    forecast = np.load(path("ours", "test", json.loads((MODELS / "selection_ours.json").read_text())["winner"]))
    ship = ship[ship.destination.isin(FORWARD)]
    prob, truth, days_left = {7: [], 15: []}, {7: [], 15: []}, []
    for i, o in enumerate(origins):
        on_way = ship[(ship.dispatched_on <= world.days[o]) & ~(ship.arrived_on <= world.days[o])]
        due = {"expected_on": np.zeros((len(FORWARD), len(CATS), 30)), "arrived_on": np.zeros((len(FORWARD), len(CATS), 30))}
        for r in on_way.itertuples():
            for col in due:                                   # planners know the expected day only
                day = getattr(r, col)
                h = index.get(day, n) - o - 1 if day == day else 30
                if h < 30:
                    due[col][FORWARD.index(r.destination), CATS.index(r.category), max(0, h)] += r.qty
        f = forecast[i].reshape(len(FORWARD), len(CATS), 30)
        est = stockout_probability(closing[o], due["expected_on"], f)
        supply = closing[o][..., None] + np.cumsum(due["arrived_on"], -1)
        need = np.cumsum(world.demand[o + 1:o + 31].transpose(1, 2, 0), -1)
        for h in prob:
            prob[h].append(est[h])
            truth[h].append((need > supply)[..., :h].any(-1))
        # The simple alternative: stock and deliveries divided by recent average use
        days_left.append((closing[o] + due["expected_on"].sum(-1)) / np.maximum(issued[o - 27:o + 1].mean(0), 1e-9))
    out, left = {}, np.array(days_left).ravel()
    for h in prob:
        q, y = np.array(prob[h]).ravel(), np.array(truth[h]).ravel()
        flag, rule = q >= .5, left < h
        bins = np.clip((q * 5).astype(int), 0, 4)
        out[str(h)] = {
            "cases": len(y), "share_running_out": float(y.mean()),
            "brier": brier_score_loss(y, q), "brier_rule": float(np.mean(rule != y)),
            "pr_auc": average_precision_score(y, q), "pr_auc_rule": average_precision_score(y, -left),
            "precision": float(y[flag].mean()), "recall": float(flag[y].mean()),
            "precision_rule": float(y[rule].mean()), "recall_rule": float(rule[y].mean()),
            "calibration": [[float(q[bins == b].mean()), float(y[bins == b].mean()), int((bins == b).sum())]
                            for b in range(5) if (bins == b).any()]}
    return out


def roads(world, w) -> dict:
    """Trained to June 2025, scored on July-December 2025."""
    closed, snow3, days = closures.closed_table(world), closures.road_snow(w), world.days
    cut = days.get_loc("2025-06-30")
    models, out = closures.train(closed, snow3, days, cut), {}
    usual = np.stack([closed[:cut + 1][days[:cut + 1].month == m].mean(0) for m in range(1, 13)])
    for ahead in (1, 3, 7):
        t = np.arange(cut + 1, len(days) - ahead)
        y = closed[t + ahead].ravel()
        q = models[ahead - 1].predict_proba(closures.inputs(closed, snow3, days, t, ahead))[:, 1]
        base = usual[days[t + ahead].month - 1].ravel()
        out[str(ahead)] = {"closed_share": float(y.mean()), "auc": roc_auc_score(y, q), "auc_usual": roc_auc_score(y, base),
                           "brier": brier_score_loss(y, q), "brier_usual": float(np.mean((base - y) ** 2))}
    return out


if __name__ == "__main__":
    w = weather.load()
    world = simulate.make_world(w, SEED)
    result = {"shortage": shortage(world), "roads": roads(world, w)}
    (MODELS / "risk_checks.json").write_text(json.dumps(result, indent=1, default=float))
    print(json.dumps(result, indent=1, default=lambda v: round(float(v), 4)))
