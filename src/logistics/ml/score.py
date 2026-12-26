"""Forecast scoring. Forecast and actual arrays have the shape origin x series x 30 days."""
import numpy as np
import pandas as pd

from logistics.config import HORIZONS, PERIODS
from logistics.ml.features import H
from logistics.ml.panel import Panel


def origins_for(p: Panel, dataset: str, period: str) -> np.ndarray:
    """One forecast per week. All 30 target days must fall inside the period."""
    cut, end = PERIODS[dataset][period]
    return np.arange(p.position(cut), p.days[0:].searchsorted(pd.Timestamp(end)) - H + 1, 7)


def actuals(values: np.ndarray, origins: np.ndarray) -> np.ndarray:
    return np.stack([values[o + 1:o + 1 + H].T for o in origins])


def total_wape(forecast, actual, groups) -> pd.DataFrame:
    """Error of 7, 15 and 30-day totals, as a share of actual demand, for each group.

    Days with no known actual (stockouts) are left out of both totals.
    """
    known = np.isfinite(actual)
    f, a = np.where(known, forecast, 0), np.where(known, actual, 0)
    out = {}
    for n in HORIZONS:
        miss = np.abs(f[:, :, :n].sum(2) - a[:, :, :n].sum(2))
        size = a[:, :, :n].sum(2)
        out[n] = {g: miss[:, groups == g].sum() / size[:, groups == g].sum() for g in np.unique(groups)}
    return pd.DataFrame(out)


def daily(forecast, actual, groups, naive_mae) -> pd.DataFrame:
    """MAE, RMSE, WAPE and MASE per group. `naive_mae` is each series' training error of
    "same as last week", so a MASE below 1 beats that simple rule."""
    error = forecast - actual
    rows = {}
    for g in np.unique(groups):
        e, a, m = error[:, groups == g], actual[:, groups == g], naive_mae[groups == g]
        rows[g] = {"MAE": np.nanmean(np.abs(e)), "RMSE": np.sqrt(np.nanmean(e**2)),
                   "WAPE": np.nansum(np.abs(e)) / np.nansum(a),
                   "MASE": np.nanmean(np.nanmean(np.abs(e), axis=(0, 2)) / m),
                   "bias": np.nansum(e) / np.nansum(a)}
    return pd.DataFrame(rows).T


def naive_mae(p: Panel, cut: int) -> np.ndarray:
    y = p.observed[:cut + 1]
    return np.nanmean(np.abs(y[7:] - y[:-7]), axis=0)


def headline(forecast, actual, groups) -> float:
    """The number used to choose models: total WAPE averaged over groups and horizons."""
    return float(total_wape(forecast, actual, groups).to_numpy().mean())
