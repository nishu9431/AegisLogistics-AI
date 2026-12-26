"""Baselines, linear regression, random forest and XGBoost.

Each function trains on days up to `cut` and returns forecasts: origin x series x 30.
"""
import numpy as np
import pandas as pd

from logistics.ml.features import H, Features
from logistics.ml.panel import Panel

STEP = {"ours": 5, "m5": 13}     # days between training origins; both cover every weekday
SEED = 42


def _shape(values, origins, p):
    return np.maximum(values, 0).reshape(len(origins), p.y.shape[1], H)


def naive(p: Panel, cut, origins, dataset, **_):
    """Same as the latest known value on that weekday."""
    y = pd.DataFrame(p.y).ffill().to_numpy()
    h = np.arange(1, H + 1)
    back = h - 7 * np.ceil(h / 7).astype(int)
    return np.stack([y[o + back].T for o in origins])


def average28(p: Panel, cut, origins, dataset, **_):
    """The average of the last 28 days, repeated."""
    level = pd.DataFrame(p.y).rolling(28, min_periods=7).mean().ffill().to_numpy()  # ffill: long stockouts
    return np.stack([np.repeat(level[o][:, None], H, axis=1) for o in origins])


def _linear_inputs(x: pd.DataFrame) -> pd.DataFrame:
    x = x.drop(columns=["group", "site"])
    x["last_year"] = np.log(x.last_year.fillna(1))
    for d in range(1, 7):
        x[f"day{d}"] = (x.weekday == d).astype("float32")
    return x.drop(columns="weekday").fillna(1)


def _fit_linear(x, y, alpha=100.0):
    """One ridge regression per group. Ridge shrinks weights, which steadies related inputs."""
    from sklearn.linear_model import Ridge
    from sklearn.pipeline import make_pipeline
    from sklearn.preprocessing import StandardScaler

    inputs = _linear_inputs(x)
    return {int(g): make_pipeline(StandardScaler(), Ridge(alpha=alpha)).fit(inputs[x.group == g], y[x.group == g])
            for g in np.unique(x.group)}


def _predict_linear(fitted, new):
    inputs, out = _linear_inputs(new), np.empty(len(new))
    for g, model in fitted.items():
        rows = (new.group == g).to_numpy()
        out[rows] = model.predict(inputs[rows])
    return out


def _fit_xgboost(x, y, max_depth=5, learning_rate=.05, n_estimators=250, min_child_weight=50, reg_lambda=5.0, jobs=4):
    from xgboost import XGBRegressor

    return XGBRegressor(max_depth=max_depth, learning_rate=learning_rate, n_estimators=n_estimators,
                        min_child_weight=min_child_weight, reg_lambda=reg_lambda, subsample=.7,
                        colsample_bytree=.7, tree_method="hist", n_jobs=jobs, random_state=SEED).fit(x, y)


def train(p: Panel, cut, dataset, kind, settings=None, jobs=4) -> dict:
    """Train a model that can be saved and reused. kind: linear, xgboost or blend."""
    settings = settings or {}
    x, y, _ = Features(p).training_rows(cut, STEP[dataset])
    parts = {}
    if kind in ("linear", "blend"):
        parts["linear"] = _fit_linear(x, y, **(settings.get("linear", {}) if kind == "blend" else settings))
    if kind in ("xgboost", "blend"):
        parts["xgboost"] = _fit_xgboost(x, y, jobs=jobs, **(settings.get("xgboost", {}) if kind == "blend" else settings))
    return {"kind": kind, "parts": parts, "inputs": list(x.columns)}


def predict(saved: dict, p: Panel, origins) -> np.ndarray:
    new, _, scale = Features(p).rows(np.asarray(origins))
    if list(new.columns) != saved["inputs"]:
        raise ValueError("the data does not have the inputs this model was trained on")
    parts = [_predict_linear(m, new) if name == "linear" else m.predict(new) for name, m in saved["parts"].items()]
    return _shape(np.mean([np.maximum(q, 0) for q in parts], axis=0) * scale, origins, p)


def linear(p: Panel, cut, origins, dataset, jobs=4, **settings):
    return predict(train(p, cut, dataset, "linear", settings, jobs), p, origins)


def xgboost(p: Panel, cut, origins, dataset, jobs=4, **settings):
    return predict(train(p, cut, dataset, "xgboost", settings, jobs), p, origins)


def blend(p: Panel, cut, origins, dataset, jobs=4, **settings):
    """The average of linear regression and XGBoost."""
    return predict(train(p, cut, dataset, "blend", settings, jobs), p, origins)


def forest(p: Panel, cut, origins, dataset, min_samples_leaf=30, max_features=.4, jobs=4, **_):
    from sklearn.ensemble import RandomForestRegressor

    f = Features(p)
    x, y, _ = f.training_rows(cut, STEP[dataset])
    model = RandomForestRegressor(150, min_samples_leaf=min_samples_leaf, max_features=max_features,
                                  max_samples=.3, n_jobs=jobs, random_state=SEED).fit(x, y)
    new, _, scale = f.rows(origins)
    return _shape(model.predict(new) * scale, origins, p)
