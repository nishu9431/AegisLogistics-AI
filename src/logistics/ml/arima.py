"""One ARIMA model per series, with weekday and time-of-year inputs.

Weights are estimated once, on days up to `cut`. Before each forecast the model is updated
with the newest days, but its weights stay fixed, as for the other models.
"""
import warnings

import numpy as np
from joblib import Parallel, delayed

from logistics.ml.features import H
from logistics.ml.panel import Panel

HISTORY = 730      # days used to estimate the weights


def _inputs(p: Panel) -> np.ndarray:
    n = len(p.days) + H
    days = np.arange(n)
    weekday = (p.days[0].dayofweek + days) % 7
    angle = 2 * np.pi * (p.days[0].dayofyear + days) / 365.25
    cols = [weekday == d for d in range(1, 7)] + [f(k * angle) for k in (1, 2) for f in (np.sin, np.cos)]
    if p.event.any():
        cols.append(p.event[:n])
    return np.column_stack(cols).astype(float)


def _one(y, x, cut, origins, order):
    from statsmodels.tsa.arima.model import ARIMA

    start = max(0, cut + 1 - HISTORY)
    scale = np.nanmean(y[start:cut + 1])
    z = y / scale
    with warnings.catch_warnings():
        warnings.simplefilter("ignore")
        trend = "c" if order[1] == 0 else "n"
        fit = ARIMA(z[start:cut + 1], x[start:cut + 1], order=order, trend=trend).fit(method_kwargs={"maxiter": 60})
        out, at = [], cut
        for o in origins:
            if o > at:
                fit = fit.append(z[at + 1:o + 1], x[at + 1:o + 1], refit=False)
                at = o
            out.append(fit.forecast(H, exog=x[o + 1:o + 1 + H]))
    return np.maximum(np.array(out) * scale, 0)


def arima(p: Panel, cut, origins, dataset, order=(1, 0, 1), jobs=4, **_):
    x = _inputs(p)
    parts = Parallel(n_jobs=jobs)(delayed(_one)(p.y[:, s], x, cut, origins, tuple(order)) for s in range(p.y.shape[1]))
    return np.stack(parts, axis=1)
