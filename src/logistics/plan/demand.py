"""How uncertain is demand over the next days? Learned from validation forecasts of Phase 6."""
from functools import lru_cache

import numpy as np

from logistics.data.network import CATS
from logistics.ml.panel import Panel, fill_stockouts

LEVELS = np.arange(.005, 1, .01)          # 100 equally likely outcomes


@lru_cache
def ratio_table(model: str, days: int) -> np.ndarray:
    """Category x 100: actual / forecast for totals over `days`, from lowest to highest."""
    from logistics.ml.select import validation

    f, a, groups = validation("ours", model)
    f, a = np.concatenate(f), np.concatenate(a)
    known = np.isfinite(a[:, :, :days])
    tf, ta = np.where(known, f[:, :, :days], 0).sum(2), np.where(known, a[:, :, :days], 0).sum(2)
    ok = known.mean(2) >= .5
    ratio = np.divide(ta, tf, out=np.ones_like(ta), where=tf > 0)
    return np.stack([np.quantile(ratio[:, groups == c][ok[:, groups == c]], LEVELS) for c in CATS])


class Forecaster:
    """Makes the 30-day forecast from records available on the morning of day t."""

    def __init__(self, full: Panel, model, window: int = 420):
        self.full, self.model, self.window = full, model, window
        self.groups = full.series.group.to_numpy()

    def __call__(self, issued, short, t) -> np.ndarray:
        """`issued` and `short` are day x site x category. Returns site x category x 30."""
        from logistics.ml.models import predict

        lo = max(0, t - self.window)
        raw = issued[lo:t].reshape(t - lo, -1)
        out = short[lo:t].reshape(t - lo, -1)
        days = self.full.days[lo:t]
        y = fill_stockouts(raw, out, days, self.groups, t - lo - 1)
        p = Panel(days, y, np.where(out, np.nan, raw), out, self.full.series, self.full.temp[lo:t],
                  self.full.typical, np.zeros(t - lo + 30, bool))
        if self.model == "average28":
            from logistics.ml.models import average28
            f = average28(p, None, [t - lo - 1], "ours")
        else:
            f = predict(self.model, p, [t - lo - 1])
        return f[0].reshape(issued.shape[1], issued.shape[2], 30)
