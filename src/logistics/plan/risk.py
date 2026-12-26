"""Shortage risk and reorder quantity.

The question answered is: "if nothing more is sent, will this supply run out within n days?"
Demand over the next n days = forecast x R, where R comes from past forecast errors. Stock runs
out if R is larger than the smallest ratio of (stock so far) / (forecast demand so far).
"""
import numpy as np

from logistics.config import HORIZONS
from logistics.plan.demand import LEVELS, ratio_table


def breaking_ratio(on_hand, arrivals, forecast, n) -> np.ndarray:
    """on_hand: site x cat. arrivals, forecast: site x cat x days. Arrivals are usable the same day."""
    supply = on_hand[..., None] + np.cumsum(arrivals[..., :n], -1)
    need = np.maximum(np.cumsum(forecast[..., :n], -1), 1e-9)
    return (supply / need).min(-1)


def stockout_probability(on_hand, arrivals, forecast, model="blend") -> dict:
    out = {}
    for n in HORIZONS:
        r, table = breaking_ratio(on_hand, arrivals, forecast, n), ratio_table(model, n)
        out[n] = np.stack([(table[c][None] > r[:, c][:, None]).mean(1) for c in range(r.shape[1])], 1)
    return out


def reorder_quantity(on_hand, in_transit, forecast, lead_days, capacity, service=.95, model="blend") -> dict:
    """Quantity that covers the delivery time plus n days with the chosen safety (95%)."""
    out = {}
    for n in HORIZONS:
        days = n + lead_days
        extra = max(0, days - 30) * forecast[..., -7:].mean(-1)
        high = np.array([np.interp(service, LEVELS, row) for row in ratio_table(model, n)])
        want = high * (forecast[..., :min(days, 30)].sum(-1) + extra) - on_hand - in_transit
        out[n] = np.ceil(np.clip(want, 0, np.maximum(0, capacity - on_hand - in_transit)))
    return out
