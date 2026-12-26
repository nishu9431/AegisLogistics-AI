"""Judge the claims, store the simulation runs in the database and draw the charts.

Run: uv run python -m logistics.plan.report
"""
import json
from datetime import date, timedelta

import matplotlib.pyplot as plt
import numpy as np
import pandas as pd
from psycopg.types.json import Jsonb
from scipy import stats

from logistics import style
from logistics.config import MODELS
from logistics.db import connect
from logistics.plan.experiment import RESULT, SCORE, STAGES

NAMES = {"rule": "Simple reorder rule", "simple_forecast": "Optimizer + 28-day average", "one_number": "Optimizer + one number",
         "no_road_risk": "Full system, no road risk", "full": "Full system"}
CLAIMS = {"C1 ranges": "one_number", "C2 road risk": "no_road_risk", "C4 full system": "rule", "Extra: ML forecast": "simple_forecast"}
MEASURES = ("score", "cost", "stockout_days", "lost_supply_days", "unmet_kg", "average_stock_days")


def compare(r: pd.DataFrame, other: str) -> dict:
    """Full system minus the other policy, paired world by world, with a 95% interval."""
    out = {}
    for m in MEASURES:
        t = r.pivot(index="seed", columns="name", values=m)
        diff = t["full"] - t[other]
        half = stats.t.ppf(.975, len(diff) - 1) * diff.std(ddof=1) / np.sqrt(len(diff)) if diff.std() else 0
        out[m] = {"mean": diff.mean(), "low": diff.mean() - half, "high": diff.mean() + half,
                  "percent": 100 * diff.mean() / t[other].mean(), "worlds_better": int((diff < 0).sum())}
    return out


def charts(r: pd.DataFrame) -> None:
    style.use()
    mean = r.groupby("name")[["cost", "stockout_days"]].mean().loc[list(NAMES)]
    fig, axes = plt.subplots(1, 2, figsize=(11.5, 3.4), sharey=True)
    for ax, col, title, form in ((axes[0], "stockout_days", "Stockout days per year (all sites and supplies)", "{:,.0f}"),
                                 (axes[1], "cost", "Transport cost per year (invented cost units)", "{:,.0f}")):
        ax.barh(range(len(mean)), mean[col], height=.5, color=style.BLUE)
        for i, (name, v) in enumerate(mean[col].items()):
            ax.text(v + mean[col].max() * .015, i, form.format(v), va="center", fontsize=9)
        ax.set_title(title); ax.grid(False); ax.set_xticks([]); ax.spines["bottom"].set_visible(False)
        ax.set_xlim(0, mean[col].max() * 1.15)
    axes[0].set_yticks(range(len(mean)), [NAMES[n] for n in mean.index]); axes[0].invert_yaxis()
    fig.suptitle("Average of 10 simulated years (synthetic data, lower is better)", x=.06, ha="left")
    fig.tight_layout(); style.save(fig, "11_policy_comparison"); plt.close(fig)

    c = json.loads((MODELS / "risk_checks.json").read_text())["shortage"]["7"]["calibration"]
    fig, ax = plt.subplots(figsize=(4.8, 4))
    ax.plot([0, 100], [0, 100], color=style.MUTED, lw=1.5, ls=(0, (6, 4)), label="Perfect")
    ax.plot([100 * x[0] for x in c], [100 * x[1] for x in c], color=style.BLUE, marker="o", ms=7, mec="white", label="Our model")
    ax.set(xlabel="Predicted chance of running out (%)", ylabel="How often it happened (%)", xlim=(0, 102), ylim=(0, 102))
    ax.set_title("7-day shortage risk matches reality\nin the simulator"); ax.legend(loc="upper left")
    style.save(fig, "12_shortage_calibration"); plt.close(fig)


def main():
    data = json.loads(RESULT.read_text())
    r = pd.DataFrame(data["results"])
    summary = {"average": r.groupby("name")[[*MEASURES, "stockout_pct", "trips", "km", "load_pct"]].mean().T.to_dict(),
               "claims": {k: compare(r, v) for k, v in CLAIMS.items()}}
    (MODELS / "policy_summary.json").write_text(json.dumps(summary, indent=1, default=float))
    _, cut, end, _ = STAGES["test"]
    start = date.fromisoformat(cut) + timedelta(days=1)
    with connect() as conn, conn.cursor() as cur:
        cur.execute("DELETE FROM sim.policy_run")
        cur.executemany("""INSERT INTO sim.policy_run (policy, seed, start_day, end_day, config, stockout_days, unmet_kg, total_cost)
            VALUES (%s,%s,%s,%s,%s,%s,%s,%s)""", [(x["name"], x["seed"], start, end, Jsonb(x["settings"] | {
                "lost_supply_days": x["lost_supply_days"], "score": x["score"], "score_per_lost_day": SCORE}),
                x["stockout_days"], x["unmet_kg"], x["cost"]) for x in data["results"]])
    charts(r)
    pd.set_option("display.width", 220)
    print(pd.DataFrame(summary["average"])[list(NAMES)].round(1).to_string())
    for k, v in summary["claims"].items():
        print(f"\n{k}: full system minus {CLAIMS[k]}")
        for m, d in v.items():
            print(f"  {m:20} {d['mean']:>12,.1f}  [{d['low']:,.1f} to {d['high']:,.1f}]  {d['percent']:+.1f}%  better in {d['worlds_better']}/10")


if __name__ == "__main__":
    main()
