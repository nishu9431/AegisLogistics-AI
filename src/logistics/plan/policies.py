"""Delivery policies that compete in the simulator."""
import numpy as np

from logistics.data.network import CATS, FLEET, FORWARD, SITE, VEHICLES
from logistics.data.simulate import DISPATCH_DAYS, DRIVING_HOURS, SPEED_KMH
from logistics.plan import closures
from logistics.plan.demand import ratio_table
from logistics.plan.optimizer import KG, Trip, need_segments, solve
from logistics.plan.roads import KEY, ROAD_KEYS, paths, tours

STEEPEST = max(v[5] for v in VEHICLES)


class ReorderRule:
    """The simple rule: when stock falls below a fixed number of days, fill up to a target.

    Trucks drive only the direct road. The site with the fewest days of supply is served first.
    """

    def __init__(self, safety=2.0, cover=6.0, together=True):
        self.safety, self.cover, self.together = safety, cover, together

    def __call__(self, sim, x, depot, t):
        since = max(0, t - 14)
        use = np.where((~x.short[since:t]).any(0), x.issued[since:t].mean(0), 0)
        use = np.maximum(use, .3 * sim.first)
        position = x.stock + sim.in_transit(x, t)
        trigger = use * (5 + self.safety)
        target = np.minimum(use * (5 + self.safety + self.cover), sim.capacity)
        low = position <= trigger
        if self.together:                       # if one supply is low, top up all of them
            low |= low.any(1, keepdims=True)
        order = np.where(low, np.maximum(0, np.ceil(target - position)), 0)
        days_left = position / use
        fleet, stock, trips = list(FLEET[depot]), x.depot[depot].copy(), []
        for s in sorted(sim.home[depot], key=lambda i: days_left[i].min()):
            if KEY[depot, FORWARD[s]] in sim.closed[t]:
                continue                        # wait for the direct road to open
            want = np.minimum(order[s], stock)
            stock -= want
            by_need = np.argsort(days_left[s])
            while (want @ KG) > 0:
                able = [v for v in range(len(VEHICLES)) if fleet[v]
                        and any(q.stops == (FORWARD[s],) for q in tours(depot, sim.closed[t], v))]
                if not able:
                    break
                fits = [v for v in able if VEHICLES[v][1] >= want @ KG]
                v = fits[0] if fits else able[-1]
                fleet[v] -= 1
                tour = next(q for q in tours(depot, sim.closed[t], v) if q.stops == (FORWARD[s],))
                space, q = float(VEHICLES[v][1]), np.zeros(len(CATS))
                for c in by_need:
                    q[c] = min(want[c], np.floor(space / KG[c] + 1e-9))
                    space -= q[c] * KG[c]
                want = want - q
                trips.append(Trip(tour, v, {FORWARD[s]: q}))
        return trips


class Optimized:
    """Forecast + uncertainty + road risk + optimizer. Switches turn parts off for the tests.

    ranges=False     use one forecast number x `margin` instead of a range (claim C1)
    road_risk=False  assume the next delivery always gets through (claim C2)
    weather=...      road_risk.Weather with forecasts; `road_models` is then a RoadRisk (Phase 8)
    """

    def __init__(self, forecaster, road_models, snow3, model="blend", penalty=2000.0, later=.8,
                 ranges=True, margin=1.0, road_risk=True, weather=None):
        self.forecaster, self.roads, self.snow3, self.model = forecaster, road_models, snow3, model
        self.penalty, self.later, self.ranges, self.margin, self.road_risk = penalty, later, ranges, margin, road_risk
        self.weather = weather
        self.draws = np.random.default_rng(0).random((200, 3, len(ROAD_KEYS)))
        self.table = None            # one policy object serves one simulated world

    def _next_deliveries(self, sim, t):
        """Days until the coming dispatch days of each site's own depot, within a week."""
        out = {}
        for s, code in enumerate(FORWARD):
            days = [g for g in range(1, closures.AHEAD + 1)
                    if (sim.w.days[t].dayofweek + g) % 7 in DISPATCH_DAYS[SITE[code].supplier]]
            out[s] = days
        return out

    def _open_chance(self, sim, t, gaps):
        """For each site, the chance that its depot can reach it on each coming dispatch day."""
        if self.table is None:
            self.table = closures.closed_table(sim.w)
        closed = self.table
        p = (closures.predict(self.roads, closed, self.snow3, sim.w.days, t) if self.weather is None
             else self.roads.closure(closed, self.weather, t))
        used = sorted({g for v in gaps.values() for g in v})
        reach = {}
        for j, g in enumerate(used):
            shut = self.draws[:, j % 3] < p[g - 1]
            sets, counts = np.unique(shut, axis=0, return_counts=True)
            for row, n in zip(sets, counts):
                ways = paths(frozenset(k for k, c in zip(ROAD_KEYS, row) if c), STEEPEST)
                for s, code in enumerate(FORWARD):
                    ok = ways[SITE[code].supplier, code][0] < 160
                    reach[s, g] = reach.get((s, g), 0) + ok * n / len(shut)
        return reach

    def prepare(self, sim, x, t):
        """Everything the optimizer needs to know about need. Also used for the explanations."""
        f = self.forecaster(x.issued, x.short, t)                    # f[..., 0] is today
        gaps = self._next_deliveries(sim, t)
        reach = self._open_chance(sim, t, gaps) if self.road_risk else None
        ratios = ratio_table(self.model, 7)
        on_way = sim.in_transit(x, t)
        daily = np.maximum(f[..., :7].mean(-1), .05)
        segments, credit = {}, {}
        for s in range(len(FORWARD)):
            # The stock we send now must last until a later delivery arrives, one day after dispatch.
            until, chance, left = [], [], 1.0
            for g in gaps[s]:
                ok = reach[s, g] if self.road_risk else 1.0
                until.append(g)
                chance.append(left * ok)
                left *= 1 - ok
            until.append(gaps[s][-1] + 3)
            chance.append(left)
            direct = paths(sim.closed[t], STEEPEST)[SITE[FORWARD[s]].supplier, FORWARD[s]][0]
            per_kg = (VEHICLES[1][3] + VEHICLES[1][4] * 2 * min(direct, 160)) / VEHICLES[1][1]
            for c in range(len(CATS)):
                have = max(0, x.stock[s, c] - f[s, c, 0]) + on_way[s, c]
                need = [f[s, c, 1:g + 1].sum() for g in until]       # tomorrow .. the day of the next arrival
                r = ratios[c] if self.ranges else np.full(100, self.margin)
                width, p = need_segments(have, need, chance, r)
                segments[s, c] = (width, p)
                top = max(have, np.dot(need, chance))
                later = f[s, c, until[0] + 1:until[0] + 5].sum()     # useful for the following delivery period
                credit[s, c] = (np.ceil(max(0, later - max(0, top - np.dot(need, chance)))), self.later * per_kg)
        room = sim.capacity - x.stock - on_way
        return f, daily, segments, credit, room, reach

    def __call__(self, sim, x, depot, t):
        _, daily, segments, credit, room, _ = self.prepare(sim, x, t)
        return solve([depot], FLEET, sim.closed[t], x.depot, segments, credit, room, daily, self.penalty)
