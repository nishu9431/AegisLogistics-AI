"""Create synthetic demand, road status, stock and shipments.

SYNTHETIC DATA. Every number in the rules below is an invented assumption.
Real weather drives fictional demand and fictional roads.

make_world() creates what planners cannot control: demand and road conditions.
run_history() then applies a simple reorder rule to that world. They are separate so
that Phase 7 can test other policies on exactly the same demand and roads.
"""
from dataclasses import dataclass

import numpy as np
import pandas as pd

from logistics.data.network import CATS, FORWARD, REGIONAL, ROADS, SITE, routes

# Share of the usual demand on Monday..Sunday
WEEKDAY = {
    "rations": [1, 1, 1, 1, 1, 1, 1], "water": [1, 1, 1, 1, 1, 1.03, 1.05],
    "fuel": [1.08, 1.08, 1.05, 1.05, 1.04, .9, .8], "medical": [1.2, 1.1, 1, 1, 1, .9, .8],
    "clothing": [1.4, 1.2, 1.1, 1, 1, .7, .6], "spares": [1.3, 1.2, 1.1, 1.1, 1, .7, .6],
}
SPEED_KMH, DRIVING_HOURS = 20, 8  # slow convoys, daylight driving only
NOMINAL_LEAD_DAYS = 4        # what the reorder rule assumes
DISPATCH_DAYS = {"R1": (0, 3), "R2": (1, 4), "C0": (0, 2, 4)}  # Monday = 0


@dataclass
class World:
    days: pd.DatetimeIndex
    demand: np.ndarray          # day x forward site x category
    closed: dict                # (end, end) -> bool per day
    delay: dict                 # (end, end) -> hours per day


def _smooth_noise(rng, n, keep, size):
    """Noise in which each day partly remembers the day before."""
    steps = rng.normal(0, size * np.sqrt(1 - keep**2), n)
    out = np.empty(n)
    out[0] = rng.normal(0, size)
    for t in range(1, n):
        out[t] = keep * out[t - 1] + steps[t]
    return out


def _people(rng, base, n):
    """Headcount with slow growth, drift and a few temporary surges each year."""
    level = base * (1 + rng.uniform(-.04, .08) * np.arange(n) / 365)
    level *= np.exp(_smooth_noise(rng, n, .98, .06))
    for start in np.flatnonzero(rng.random(n) < 2.5 / 365):
        level[start:start + rng.integers(10, 26)] *= rng.uniform(1.2, 1.5)
    return level


def _demand(seed, i, site, w, days):
    n = len(days)
    people = _people(np.random.default_rng([seed, 1, i]), SITE[site].people, n)
    temp = ((w.temp_min_c + w.temp_max_c) / 2).to_numpy()
    cold, hot = np.maximum(0, 10 - temp), np.maximum(0, temp - 15)
    autumn = np.exp(-((days.dayofyear.to_numpy() - 290) / 25.0) ** 2)
    rate = {  # average need per person per day
        "rations": 1.8 + .012 * cold,
        "water": 10 + .35 * hot,
        "fuel": 3 + .22 * cold,
        "medical": .012 + .0006 * cold,
        "clothing": .006 + .0003 * cold + .02 * autumn,
        "spares": .007 + .0002 * cold,
    }
    out = np.empty((n, len(CATS)))
    for k, cat in enumerate(CATS):
        rng = np.random.default_rng([seed, 5, i, k])
        mean = people * rate[cat] * np.array(WEEKDAY[cat])[days.dayofweek]
        if cat in ("medical", "clothing", "spares"):
            # Small whole numbers with irregular bursts
            out[:, k] = rng.poisson(mean * rng.gamma(2.5, 1 / 2.5, n))
        else:
            out[:, k] = np.round(mean * np.exp(rng.normal(0, .07, n)))
    return out


def _road(rng, a, b, climb, weather, n):
    """Heavy recent snow, rain, wind and height raise the chance that a road closes."""
    wa, wb = weather[a], weather[b]
    snow, rain, wind = (np.maximum(wa[c].to_numpy(), wb[c].to_numpy())
                        for c in ("snow_cm", "rain_mm", "wind_kmh"))
    snow3 = pd.Series(snow).rolling(3, min_periods=1).sum().to_numpy()
    top_km = (max(SITE[a].elevation_m, SITE[b].elevation_m) + climb) / 1000
    score = -6.3 + .28 * snow3 + .08 * rain + .05 * wind + .9 * (top_km - 2)
    close_chance = 1 / (1 + np.exp(-score))
    draw, clear = rng.random(n), rng.random(n)
    closed = np.zeros(n, bool)
    for t in range(n):
        still_shut = t > 0 and closed[t - 1] and clear[t] > .45
        closed[t] = still_shut or draw[t] < close_chance[t]
    delay = np.round(rng.gamma(1.2, .4, n) + .35 * snow3 + .15 * rain, 2)
    return closed, delay


def make_world(weather: pd.DataFrame, seed: int) -> World:
    by_site = {s: g.sort_values("day").reset_index(drop=True) for s, g in weather.groupby("site")}
    days = pd.DatetimeIndex(by_site["C0"].day)
    n = len(days)
    # Each site, category and road has its own random stream, so changing one leaves the rest alone.
    demand = np.stack([_demand(seed, i, s, by_site[s], days)
                       for i, s in enumerate(FORWARD)], axis=1)
    closed, delay = {}, {}
    for i, (a, b, climb) in enumerate(ROADS):
        closed[a, b], delay[a, b] = _road(np.random.default_rng([seed, 2, i]), a, b, climb, by_site, n)
    return World(days, demand, closed, delay)


def run_history(world: World, seed: int):
    """Run a simple reorder rule day by day. Returns stock, shipments and settings."""
    rng = np.random.default_rng([seed, 3])
    n, k = len(world.days), len(CATS)
    held = REGIONAL + FORWARD                      # the central depot is assumed never to run out
    typical = {s: world.demand[:365, i].mean(0) for i, s in enumerate(FORWARD)}
    for r in REGIONAL:
        typical[r] = sum(typical[f] for f in FORWARD if SITE[f].supplier == r)
    km = {(r["origin"], r["destination"]): r["distance_km"] for r in routes()}
    capacity = {s: np.ceil(typical[s] * (40 if s in REGIONAL else 30)) for s in held}
    safety = {s: 4 if s in REGIONAL else 1 for s in held}

    stock = {s: np.round(typical[s] * 16) for s in held}
    on_order = {s: np.zeros(k) for s in held}      # ordered but not yet arrived
    waiting = {s: np.zeros(k) for s in held}       # ordered but not yet sent
    arrivals = {s: {} for s in held}               # day -> quantities
    issued_log = {s: np.zeros((n, k)) for s in held}
    rows, shipments = [], []

    for t in range(n):
        opening = {s: stock[s].copy() for s in held}
        received = {s: arrivals[s].pop(t, np.zeros(k)) for s in held}
        lost = {s: np.zeros(k) for s in held}
        issued = {s: np.zeros(k) for s in held}
        short = {s: np.zeros(k, bool) for s in held}
        for s in held:
            stock[s] += received[s]
            on_order[s] -= received[s]
            if rng.random() < .02:                 # occasional spoiled rations
                lost[s][0] = np.floor(stock[s][0] * rng.uniform(.005, .03))
                stock[s] -= lost[s]

        for s in held:                             # send waiting orders
            origin = SITE[s].supplier
            road = (origin, s)                     # always listed supplier first in ROADS
            if world.days[t].dayofweek not in DISPATCH_DAYS[origin] or world.closed[road][t]:
                continue
            want = waiting[s].copy()
            if not want.any():
                continue
            send = want if origin == "C0" else np.minimum(want, stock[origin])
            if origin != "C0":
                stock[origin] -= send
                issued[origin] += send
                short[origin] |= send < want
            on_order[s] -= want - send             # the unsent part is cancelled
            waiting[s][:] = 0
            base = km[road] / SPEED_KMH
            travel = 1 + int((base + world.delay[road][t]) // DRIVING_HOURS)
            planned = 1 + int(base // DRIVING_HOURS)
            arrivals[s][t + travel] = arrivals[s].get(t + travel, np.zeros(k)) + send
            for c in np.flatnonzero(send):
                shipments.append((origin, s, CATS[c], send[c], t, t + planned, t + travel))

        for i, s in enumerate(FORWARD):            # meet today's demand if possible
            need = world.demand[t, i]
            issued[s] = np.minimum(need, stock[s])
            short[s] = issued[s] < need
            stock[s] -= issued[s]

        for s in held:                             # end of day: record, then reorder
            issued_log[s][t] = issued[s]
            for c in range(k):
                rows.append((s, CATS[c], t, opening[s][c], received[s][c], issued[s][c],
                             lost[s][c], stock[s][c], short[s][c]))
            recent = issued_log[s][max(0, t - 13):t + 1].mean(0) if t >= 6 else typical[s]
            use = np.maximum(recent, typical[s] * .3)
            position = stock[s] + on_order[s]
            trigger = use * (NOMINAL_LEAD_DAYS + safety[s])
            target = np.minimum(use * (NOMINAL_LEAD_DAYS + safety[s] + 8), capacity[s])
            order = np.where(position <= trigger, np.maximum(0, np.ceil(target - position)), 0)
            on_order[s] += order
            waiting[s] += order

    stock_table = pd.DataFrame(rows, columns=[
        "site", "category", "t", "opening_qty", "received_qty", "issued_qty",
        "lost_qty", "closing_qty", "is_stockout"])
    stock_table.insert(2, "day", world.days[stock_table.pop("t")])
    ship = pd.DataFrame(shipments, columns=[
        "origin", "destination", "category", "qty", "dispatched_on", "expected_on", "arrived_on"])
    first = world.days[0]
    for col in ("dispatched_on", "expected_on", "arrived_on"):
        ship[col] = first + pd.to_timedelta(ship[col], unit="D")
    ship.loc[ship.arrived_on > world.days[-1], "arrived_on"] = pd.NaT  # still on the road
    settings = pd.DataFrame(
        [(s, CATS[c], NOMINAL_LEAD_DAYS, capacity[s][c]) for s in held for c in range(k)],
        columns=["site", "category", "lead_time_days", "capacity_qty"])
    return stock_table, ship, settings


def demand_table(world: World) -> pd.DataFrame:
    index = pd.MultiIndex.from_product([world.days, FORWARD, CATS], names=["day", "site", "category"])
    return pd.DataFrame({"demand_qty": world.demand.ravel()}, index=index).reset_index()


def road_table(world: World) -> pd.DataFrame:
    """One row per direction and day. Both directions share the same conditions."""
    frames = []
    for (a, b), closed in world.closed.items():
        delay = np.where(closed, np.nan, world.delay[a, b])
        for s, e in ((a, b), (b, a)):
            frames.append(pd.DataFrame({"origin": s, "destination": e, "day": world.days,
                                        "is_closed": closed, "delay_hours": delay}))
    return pd.concat(frames, ignore_index=True)
