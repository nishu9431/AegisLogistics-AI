"""Charts for the model report. Run: uv run python -m logistics.ml.charts"""
import json

import matplotlib.pyplot as plt
import numpy as np

from logistics import style
from logistics.config import MODELS
from logistics.ml.backtest import path
from logistics.ml.intervals import apply_factors
from logistics.ml.panel import load_panel
from logistics.ml.score import origins_for

LABEL = {"naive": "Same as last week", "average28": "28-day average", "linear": "Linear Regression", "forest": "Random Forest",
         "xgboost": "XGBoost", "arima": "ARIMA", "lstm": "LSTM", "blend": "Linear + XGBoost"}


def comparison():
    fig, axes = plt.subplots(1, 2, figsize=(12, 4.2))
    for ax, dataset, title in zip(axes, ("ours", "m5"), ("Our synthetic data", "M5 (real sales)")):
        test, chosen = (json.loads((MODELS / f"{k}_{dataset}.json").read_text()) for k in ("test", "selection"))
        order = sorted(test["test"], key=test["test"].get)
        values = [100 * test["test"][m] for m in order]
        ax.barh(range(len(order)), values, height=.5, color=style.BLUE)
        for i, v in enumerate(values):
            ax.text(v + max(values) * .015, i, f"{v:.1f}%", va="center", fontsize=9)
        ax.set_yticks(range(len(order)), [LABEL[m] + (" (chosen)" if m == chosen["winner"] else "") for m in order])
        ax.invert_yaxis(); ax.grid(False); ax.set_xticks([]); ax.spines["bottom"].set_visible(False)
        ax.set_title(title); ax.set_xlim(0, max(values) * 1.12)
    fig.suptitle("Test error of 7, 15 and 30-day totals (WAPE, lower is better)", x=.06, ha="left")
    fig.tight_layout(); style.save(fig, "09_model_comparison")


def examples():
    chosen = json.loads((MODELS / "selection_ours.json").read_text())
    p = load_panel("ours", "impute", "test", include_test=True)
    origins, groups = origins_for(p, "ours", "test"), p.series.group.to_numpy()
    f = np.load(path("ours", "test", chosen["winner"]))
    day, _ = apply_factors(f, groups, chosen["factors"])
    i = 16                                                    # fixed before looking: a late-October forecast
    o = origins[i]
    fig, axes = plt.subplots(1, 2, figsize=(12, 3.8))
    for ax, cat, unit in zip(axes, ("fuel", "medical"), ("litres", "kits")):
        s = int(np.flatnonzero((p.series.site == "F5") & (p.series.group == cat))[0])
        past, future = slice(o - 29, o + 1), slice(o + 1, o + 31)
        ax.plot(p.days[past], p.observed[past, s], color=style.MUTED, lw=1.5)
        ax.fill_between(p.days[future], day[0, i, s], day[2, i, s], color=style.BLUE, alpha=.15, lw=0, label="80% range")
        ax.plot(p.days[future], day[1, i, s], color=style.BLUE, label="Forecast (q50)")
        ax.plot(p.days[future], p.observed[future, s], color=style.ORANGE, lw=0, marker="o", ms=5, mec="white", label="Actual")
        ax.axvline(p.days[o], color=style.MUTED, lw=1, ls=(0, (6, 4)))
        ax.set_ylim(0); ax.set_title(f"{cat.capitalize()} at Harrowmere ({unit} per day)")
        ax.xaxis.set_major_locator(plt.matplotlib.dates.WeekdayLocator(interval=2))
        ax.xaxis.set_major_formatter(plt.matplotlib.dates.DateFormatter("%d %b"))
    axes[0].legend(loc="lower left", ncols=3)
    fig.suptitle(f"Example forecasts made on {p.days[o]:%d %B %Y} (grey line = the 30 days before)", x=.06, ha="left")
    fig.tight_layout(); style.save(fig, "10_forecast_examples")


if __name__ == "__main__":
    style.use()
    comparison()
    examples()
