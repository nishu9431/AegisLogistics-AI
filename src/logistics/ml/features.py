"""Turn a panel into model inputs.

One row = one forecast: made at the end of day t (the origin), for day t + h.
Every input is known by the end of day t. tests/test_ml.py checks this.
Demand is divided by the series' recent average, so one model can serve every series.
"""
import warnings

import numpy as np
import pandas as pd

from logistics.ml.panel import Panel

H = 30


def scale_of(p: Panel) -> np.ndarray:
    """Recent average demand per day and series, kept away from zero.

    fmax ignores gaps, so a long stockout falls back to the 180-day average.
    """
    y = pd.DataFrame(p.y)
    recent = y.rolling(28, min_periods=7).mean()
    long = y.rolling(180, min_periods=7).mean()
    return np.fmax(np.fmax(recent, .25 * long), .1).to_numpy()


class Features:
    def __init__(self, p: Panel):
        self.p, self.scale = p, scale_of(p)
        y = pd.DataFrame(p.y)
        self.last = y.ffill().to_numpy()
        self.mean = {n: y.rolling(n, min_periods=max(2, n // 4)).mean().to_numpy() for n in (7, 14, 28, 180)}
        self.sd = y.rolling(28, min_periods=7).std().to_numpy()
        self.window15 = y.rolling(15, min_periods=8).mean().to_numpy()   # ends on its row's day
        with warnings.catch_warnings():
            warnings.simplefilter("ignore", RuntimeWarning)              # all-gap weeks give a gap
            lagged = np.stack([y.shift(7 * k).to_numpy() for k in range(4)])
            self.weekday4 = np.nanmean(lagged, axis=0)                   # same weekday, last 4 weeks
        self.short = pd.DataFrame(p.stockout.astype(float)).rolling(28, min_periods=1).mean().to_numpy()
        self.temp7 = None if p.temp is None else pd.DataFrame(p.temp).rolling(7, min_periods=1).mean().to_numpy()
        self.group = p.series.group.astype("category").cat.codes.to_numpy()
        self.site = p.series.site.astype("category").cat.codes.to_numpy()

    def rows(self, origins: np.ndarray) -> tuple[pd.DataFrame, np.ndarray, np.ndarray]:
        """Returns inputs, (origin, series, horizon) of each row, and the scale of each row."""
        p, n = self.p, self.p.y.shape[1]
        o, s, h = (a.ravel() for a in np.meshgrid(origins, np.arange(n), np.arange(1, H + 1), indexing="ij"))
        scale = self.scale[o, s]
        target_day = p.days[0] + pd.to_timedelta(o + h, unit="D")
        doy = target_day.dayofyear.to_numpy()
        angle = 2 * np.pi * doy / 365.25
        same_weekday = o + h - 7 * np.ceil(h / 7).astype(int)            # latest known day with that weekday
        # Last year: demand around the target date compared with demand around the origin date
        a, b = o + h - 364 + 7, o - 364 + 7
        ok = b >= 14
        last_year = np.full(len(o), np.nan)
        with np.errstate(divide="ignore", invalid="ignore"):
            last_year[ok] = self.window15[a[ok], s[ok]] / self.window15[b[ok], s[ok]]
        last_year = np.clip(np.where(np.isfinite(last_year), last_year, np.nan), .1, 10)
        x = {
            "h": h, "weekday": target_day.dayofweek.to_numpy(),
            "sin1": np.sin(angle), "cos1": np.cos(angle), "sin2": np.sin(2 * angle), "cos2": np.cos(2 * angle),
            "last": self.last[o, s] / scale, "mean7": self.mean[7][o, s] / scale,
            "mean14": self.mean[14][o, s] / scale, "mean180": self.mean[180][o, s] / scale,
            "sd28": self.sd[o, s] / scale, "weekday4": self.weekday4[same_weekday, s] / scale,
            "last_year": last_year, "short28": self.short[o, s],
            "event": p.event[o + h].astype(float), "level": np.log(scale),
            "group": self.group[s], "site": self.site[s],
        }
        if p.temp is not None:
            typical = p.typical[doy - 1, s]
            x |= {"temp7": self.temp7[o, s], "typical_temp": typical, "warming": typical - self.temp7[o, s],
                  "elevation": p.series.elevation.to_numpy()[s]}
        return pd.DataFrame(x).astype("float32"), np.stack([o, s, h]), scale

    def training_rows(self, cut: int, step: int):
        """All training rows whose target day is on or before `cut`."""
        x, key, scale = self.rows(np.arange(cut % step + 28 // step * step, cut, step))
        target = key[0] + key[2]
        keep = target <= cut
        y = np.full(len(x), np.nan)
        y[keep] = self.p.y[target[keep], key[1][keep]] / scale[keep]
        keep &= np.isfinite(y)
        return x[keep].reset_index(drop=True), y[keep].astype("float32"), key[:, keep]
