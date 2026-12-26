"""Demand arranged as a table of days x series, plus what is known about each series."""
from dataclasses import dataclass

import numpy as np
import pandas as pd

from logistics.config import NORMALS_CSV, PERIODS
from logistics.data.frames import demand_history, m5_history
from logistics.data.network import CATS, FORWARD, SITE

HANDLING = ("raw", "drop", "impute")


@dataclass
class Panel:
    days: pd.DatetimeIndex
    y: np.ndarray            # day x series; the demand models learn from (may contain gaps)
    observed: np.ndarray     # day x series; recorded quantity, empty on stockout days
    stockout: np.ndarray     # day x series; True when some need was not met
    series: pd.DataFrame     # one row per series: group, site, elevation
    temp: np.ndarray | None  # day x series; recorded temperature
    typical: np.ndarray | None  # day of year (0-365) x series; 2013-2022 average
    event: np.ndarray        # per day; a holiday known in advance

    def position(self, day: str) -> int:
        return self.days.get_loc(pd.Timestamp(day))


def _wide(table, value, days, columns):
    return table.pivot(index="day", columns=["site", "category"], values=value).reindex(index=days, columns=columns).to_numpy()


def fill_stockouts(issued, stockout, days, groups, fit_until: int) -> np.ndarray:
    """Estimate demand on stockout days, when we only know it was "at least" the issued amount.

    1. Usual demand = average of the last 28 normal days x weekday effect.
    2. From normal days, learn how demand varies around usual (actual / usual) in each category.
    3. On a stockout day, average only the variations that are at least as large as what was issued.

    Each estimate uses past days only. Step 2 and the weekday effect are learned up to `fit_until`.
    """
    normal = pd.DataFrame(np.where(stockout, np.nan, issued))
    average = normal.shift(1).rolling(28, min_periods=5).mean().to_numpy()
    average = np.where(np.isnan(average), normal.expanding(1).mean().shift(1).to_numpy(), average)
    weekday = days.dayofweek.to_numpy()
    out = issued.copy()
    for g in np.unique(groups):
        cols = np.flatnonzero(groups == g)
        with np.errstate(divide="ignore", invalid="ignore"):
            ratio = normal.to_numpy()[:, cols] / average[:, cols]
        ratio[~np.isfinite(ratio)] = np.nan
        past = ratio[:fit_until + 1]
        effect = np.array([np.nanmean(past[weekday[:fit_until + 1] == d]) for d in range(7)])
        spread = past / effect[weekday[:fit_until + 1], None]
        spread = np.sort(spread[np.isfinite(spread)])
        tail_mean = np.cumsum(spread[::-1])[::-1] / np.arange(len(spread), 0, -1)
        for c in cols:
            for t in np.flatnonzero(stockout[:, c]):
                usual = average[t, c] * effect[weekday[t]]
                if not usual > 0:
                    continue
                k = np.searchsorted(spread, issued[t, c] / usual, side="right")
                if k < len(spread):
                    out[t, c] = max(issued[t, c], usual * tail_mean[k])
    return out


def ours(handling: str = "impute", period: str = "val2", include_test: bool = False) -> Panel:
    if handling not in HANDLING:
        raise ValueError(f"handling must be one of {HANDLING}")
    table = demand_history(include_test=include_test)
    days = pd.DatetimeIndex(sorted(table.day.unique()))
    columns = pd.MultiIndex.from_product([FORWARD, CATS], names=["site", "category"])
    issued = _wide(table, "issued_qty", days, columns).astype(float)
    stockout = _wide(table, "is_stockout", days, columns).astype(bool)
    table["temp"] = (table.temp_min_c + table.temp_max_c) / 2
    groups = columns.get_level_values("category").to_numpy()
    observed = np.where(stockout, np.nan, issued)
    if handling == "raw":
        y = issued.copy()
    elif handling == "drop":
        y = observed.copy()
    else:
        y = fill_stockouts(issued, stockout, days, groups, days.get_loc(pd.Timestamp(PERIODS["ours"][period][0])))
    sites = columns.get_level_values("site")
    normals = pd.read_csv(NORMALS_CSV).pivot(index="day_of_year", columns="site", values="typical_temp_c")
    series = pd.DataFrame({"group": groups, "site": sites, "elevation": [SITE[s].elevation_m for s in sites]})
    return Panel(days, y, observed, stockout, series, _wide(table, "temp", days, columns).astype(float),
                 normals[list(sites)].to_numpy(), np.zeros(len(days) + 30, bool))


def m5(include_test: bool = False) -> Panel:
    everything = m5_history(include_test=True)
    calendar = everything.drop_duplicates("date").set_index("date").has_event.sort_index()
    table = everything if include_test else m5_history()
    wide = table.pivot(index="date", columns=["dept_id", "store_id"], values="units").sort_index()
    y = wide.to_numpy(dtype=float)
    event = np.zeros(len(wide) + 30, bool)       # holidays are known in advance
    known = calendar.to_numpy()[:len(event)]
    event[:len(known)] = known
    series = pd.DataFrame({"group": wide.columns.get_level_values(0), "site": wide.columns.get_level_values(1),
                           "elevation": 0})
    return Panel(pd.DatetimeIndex(wide.index), y, y.copy(), np.zeros_like(y, bool), series, None, None, event)


def load_panel(dataset: str, handling="impute", period="val2", include_test=False) -> Panel:
    return ours(handling, period, include_test) if dataset == "ours" else m5(include_test)
