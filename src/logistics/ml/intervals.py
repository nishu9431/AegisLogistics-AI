"""Turn one forecast into a range, using errors made on the validation periods.

For each category we look at actual / forecast on days the model had not seen. If 10% of those
ratios were below 0.8, then q10 = 0.8 x forecast. Daily values and 7/15/30-day totals each get
their own factors, because daily errors partly cancel out in a total.
"""
import numpy as np

from logistics.config import HORIZONS
from logistics.ml.features import H

QUANTILES = (.1, .5, .9)
BLOCKS = ((0, 7), (7, 15), (15, 30))     # days ahead that share daily factors


def _totals(values, known, n):
    return np.where(known, values, 0)[:, :, :n].sum(2)


def learn_factors(forecast, actual, groups) -> dict:
    known, out = np.isfinite(actual), {}
    for g in np.unique(groups):
        f, a, k = forecast[:, groups == g], actual[:, groups == g], known[:, groups == g]
        day = {}
        for lo, hi in BLOCKS:
            use = k[:, :, lo:hi] & (f[:, :, lo:hi] > 0)
            day[f"{lo}-{hi}"] = np.quantile((a[:, :, lo:hi][use] / f[:, :, lo:hi][use]), QUANTILES).tolist()
        total = {}
        for n in HORIZONS:
            tf, ta = _totals(f, k, n), _totals(a, k, n)
            enough = k[:, :, :n].mean(2) >= .5       # skip totals that are mostly unknown
            total[str(n)] = np.quantile(ta[enough] / tf[enough], QUANTILES).tolist()
        out[str(g)] = {"day": day, "total": total}
    return out


def apply_factors(forecast, groups, factors):
    """Returns daily (3 x origin x series x 30) and totals {n: 3 x origin x series} for q10, q50, q90."""
    day = np.empty((3, *forecast.shape))
    total = {n: np.empty((3, *forecast.shape[:2])) for n in HORIZONS}
    for s, g in enumerate(groups):
        for lo, hi in BLOCKS:
            day[:, :, s, lo:hi] = np.array(factors[str(g)]["day"][f"{lo}-{hi}"])[:, None, None] * forecast[:, s, lo:hi]
        for n in HORIZONS:
            total[n][:, :, s] = np.array(factors[str(g)]["total"][str(n)])[:, None] * forecast[:, s, :n].sum(1)
    assert forecast.shape[2] == H
    return day, total


def pinball(q, actual) -> float:
    """Average quantile loss. Lower is better; it rewards ranges that are both narrow and right."""
    known = np.isfinite(actual)
    losses = [np.maximum(t * (actual - q[i]), (t - 1) * (actual - q[i]))[known].mean() for i, t in enumerate(QUANTILES)]
    return float(np.mean(losses))


def coverage(q, actual) -> float:
    known = np.isfinite(actual)
    return float(((actual >= q[0]) & (actual <= q[2]))[known].mean())
