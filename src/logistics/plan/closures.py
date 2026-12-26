"""Chance that a road is closed 1 to 7 days from now.

One small logistic regression per day ahead. Inputs known on the morning of day t: whether the
road is closed today, how often it was closed in the last week, snow up to yesterday, height,
and time of year. Recorded future weather is never used.
"""
import numpy as np
import pandas as pd

from logistics.data.network import ROADS, SITE
from logistics.plan.roads import ROAD_KEYS

AHEAD = 7
TOP = np.array([max(SITE[a].elevation_m, SITE[b].elevation_m) + c for a, b, c in ROADS]) / 1000


def road_snow(weather: pd.DataFrame) -> np.ndarray:
    """Day x road: snow over three days, at the worse end of the road."""
    s = weather.pivot(index="day", columns="site", values="snow_cm").rolling(3, min_periods=1).sum()
    return np.column_stack([np.maximum(s[a], s[b]) for a, b in ROAD_KEYS])


def closed_table(world) -> np.ndarray:
    return np.column_stack([world.closed[k] for k in ROAD_KEYS])


def inputs(closed, snow3, days, t, ahead) -> np.ndarray:
    """One row per road for each day in `t`."""
    t = np.atleast_1d(t)
    week = np.stack([closed[max(0, i - 6):i + 1].mean(0) for i in t])
    angle = 2 * np.pi * (days.dayofyear.to_numpy()[t] + ahead) / 365.25
    n = closed.shape[1]
    cols = [closed[t].astype(float), week, np.log1p(snow3[t - 1]), np.tile(TOP, (len(t), 1)),
            np.repeat(np.sin(angle)[:, None], n, 1), np.repeat(np.cos(angle)[:, None], n, 1)]
    return np.stack(cols, 2).reshape(-1, len(cols))


def train(closed, snow3, days, cut: int) -> list:
    from sklearn.linear_model import LogisticRegression
    from sklearn.pipeline import make_pipeline
    from sklearn.preprocessing import StandardScaler

    models = []
    for ahead in range(1, AHEAD + 1):
        t = np.arange(7, cut - ahead + 1)
        models.append(make_pipeline(StandardScaler(), LogisticRegression()).fit(
            inputs(closed, snow3, days, t, ahead), closed[t + ahead].ravel()))
    return models


def predict(models, closed, snow3, days, t) -> np.ndarray:
    """Days ahead (1-7) x road."""
    return np.stack([m.predict_proba(inputs(closed, snow3, days, t, i + 1))[:, 1] for i, m in enumerate(models)])
