"""Run any delivery policy day by day on a simulated world and count shortages and costs.

Every policy gets the same demand, roads, vehicles, starting stock and depot resupply rule.
The simulator checks each trip and stops if a policy breaks a physical limit.
Synthetic data only.
"""
import copy
from dataclasses import dataclass

import numpy as np

from logistics.data.network import CATS, FLEET, FORWARD, REGIONAL, SITE, VEHICLES
from logistics.data.simulate import DISPATCH_DAYS, DRIVING_HOURS, SPEED_KMH, World
from logistics.plan.optimizer import KG, Trip
from logistics.plan.roads import KEY, LINKS, ROAD_KEYS

NF, K = len(FORWARD), len(CATS)


@dataclass
class State:
    stock: np.ndarray           # forward site x category
    depot: dict                 # regional depot -> per category
    depot_order: dict           # on order for the depot, not yet arrived
    depot_wait: dict            # ordered, not yet sent
    depot_due: dict             # depot -> {day: quantity}
    due: np.ndarray             # day x site x category still on the way (by true arrival day)
    planned: np.ndarray         # the same, by expected arrival day (all a planner can know)
    issued: np.ndarray          # day x site x category
    short: np.ndarray
    sent: dict                  # depot -> day x category, what left the depot


class Simulation:
    def __init__(self, world: World, seed: int):
        self.w, self.n = world, len(world.days)
        first = world.demand[:365].mean(0)
        self.capacity = np.ceil(first * 30)
        self.home = {d: [i for i, s in enumerate(FORWARD) if SITE[s].supplier == d] for d in REGIONAL}
        self.typical = {d: first[i].sum(0) for d, i in self.home.items()}
        rng = np.random.default_rng([seed, 9])
        self.spoil = np.where(rng.random((self.n, NF)) < .02, rng.uniform(.005, .03, (self.n, NF)), 0)
        self.closed = [frozenset(k for k in ROAD_KEYS if world.closed[k][t]) for t in range(self.n)]
        self.first = first

    def start(self) -> State:
        shape = (self.n + 40, NF, K)
        return State(np.round(self.first * 16), {d: np.round(q * 16) for d, q in self.typical.items()},
                     *({d: np.zeros(K) for d in REGIONAL} for _ in range(2)), {d: {} for d in REGIONAL},
                     np.zeros(shape), np.zeros(shape), np.zeros((self.n, NF, K)), np.zeros((self.n, NF, K), bool),
                     {d: np.zeros((self.n, K)) for d in REGIONAL})

    def run(self, policy, begin: int, end: int, state: State):
        """Runs days begin..end-1. Returns the final state and the results. The input state is not changed."""
        x, w = copy.deepcopy(state), self.w
        cost = trips = 0
        kg = km = space = held = 0.0
        for t in range(begin, end):
            x.stock += x.due[t]
            x.stock[:, 0] -= np.floor(x.stock[:, 0] * self.spoil[t])
            for d in REGIONAL:
                got = x.depot_due[d].pop(t, None)
                if got is not None:
                    x.depot[d] += got
                    x.depot_order[d] -= got
            weekday = w.days[t].dayofweek
            for d in REGIONAL:
                if weekday in DISPATCH_DAYS["C0"] and not w.closed["C0", d][t] and x.depot_wait[d].any():
                    hours = LINKS["C0", d]["distance_km"] / SPEED_KMH + w.delay["C0", d][t]
                    x.depot_due[d][t + 1 + int(hours // DRIVING_HOURS)] = x.depot_wait[d].copy()
                    x.depot_wait[d][:] = 0
                if weekday in DISPATCH_DAYS[d]:
                    chosen = policy(self, x, d, t)
                    self._check(chosen, x, d, t)
                    for trip in chosen:
                        cost += trip.cost
                        trips += 1
                        kg += trip.kg
                        space += VEHICLES[trip.vehicle][1]
                        km += trip.tour.km
                        for i, s in enumerate(trip.tour.stops):
                            if s not in trip.load:
                                continue
                            q, site = trip.load[s], FORWARD.index(s)
                            true = trip.tour.hours_to(i, SPEED_KMH, {k: w.delay[k][t] for k in ROAD_KEYS})
                            x.due[t + 1 + int(true // DRIVING_HOURS), site] += q
                            x.planned[t + 1 + int(trip.tour.hours_to(i, SPEED_KMH) // DRIVING_HOURS), site] += q
                            x.depot[d] -= q
                            x.sent[d][t] += q
            x.issued[t] = np.minimum(w.demand[t], x.stock)
            x.short[t] = x.issued[t] < w.demand[t]
            x.stock -= x.issued[t]
            held += float((x.stock / self.first).mean())
            for d in REGIONAL:                      # the same resupply rule for every policy
                recent = x.sent[d][max(0, t - 13):t + 1].mean(0) if t >= 14 else self.typical[d]
                use = np.maximum(recent, self.typical[d] * .5)
                position = x.depot[d] + x.depot_order[d]
                order = np.where(position <= use * 10, np.maximum(0, np.ceil(use * 18 - position)), 0)
                x.depot_order[d] += order
                x.depot_wait[d] += order
        need, got, out = w.demand[begin:end], x.issued[begin:end], x.short[begin:end]
        lost = (need - got).sum(0) / need.mean(0)   # days of supply not delivered, per site and category
        result = {"stockout_days": int(out.sum()), "stockout_pct": 100 * float(out.mean()),
                  "lost_supply_days": float(lost.sum()), "unmet_kg": float(((need - got) @ KG).sum()),
                  "cost": float(cost), "trips": trips, "load_pct": 100 * kg / max(1.0, space),
                  "km": float(km), "average_stock_days": held / (end - begin)}
        return x, result

    def in_transit(self, x: State, t: int) -> np.ndarray:
        """Site x category on the way on the morning of day t, after that day's arrivals."""
        return x.due[t + 1:].sum(0)

    def _check(self, chosen: list[Trip], x: State, d: str, t: int) -> None:
        used, out = np.zeros(len(VEHICLES), int), np.zeros(K)
        for trip in chosen:
            v = VEHICLES[trip.vehicle]
            used[trip.vehicle] += 1
            if trip.tour.depot != d or trip.kg > v[1] + .01:
                raise ValueError("wrong depot or overloaded truck")
            if any(KEY[e] in self.closed[t] for e in trip.tour.legs) or trip.tour.steepest > v[5]:
                raise ValueError("a trip uses a closed or too steep road")
            for q in trip.load.values():
                if (q < 0).any():
                    raise ValueError("negative load")
                out += q
        if (used > FLEET[d]).any():
            raise ValueError("more vehicles used than available")
        if (out > x.depot[d] + 1e-6).any():
            raise ValueError("more sent than the depot holds")
