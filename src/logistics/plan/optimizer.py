"""Choose trucks, tours and loads for one dispatch day.

This is a vehicle routing problem solved as a mixed-integer program:
  - whole numbers: how many vehicles of each type drive each tour;
  - quantities: how much of each supply goes to each site.
It minimises transport cost + the expected cost of running short. Each extra unit is worth less
than the one before, because it is less likely to be needed. Hard limits: vehicles, truck
capacity, road gradient, closed roads, depot stock and storage space.
"""
from dataclasses import dataclass, field

import numpy as np
from ortools.linear_solver import pywraplp

from logistics.data.network import CATEGORIES, CATS, FORWARD, VEHICLES
from logistics.plan.roads import Tour, tours

KG = np.array([c[3] for c in CATEGORIES])
CUTS = np.array([1, .95, .85, .7, .5, .35, .22, .12, .06, .02, 0])   # chance that a unit is needed


@dataclass
class Trip:
    tour: Tour
    vehicle: int
    load: dict = field(default_factory=dict)      # site -> quantity of each category

    @property
    def cost(self):
        return VEHICLES[self.vehicle][3] + VEHICLES[self.vehicle][4] * self.tour.km

    @property
    def kg(self):
        return sum(float(q @ KG) for q in self.load.values())


def need_segments(have, scenarios, weights, ratios):
    """Split possible need into steps of falling value.

    have: stock that will be there. scenarios: average need in each case. weights: chance of each.
    Returns the widths of the steps above `have`, and the chance that each step is needed.
    """
    v = (np.asarray(scenarios)[:, None] * ratios[None]).ravel()
    w = np.repeat(np.asarray(weights) / len(ratios), len(ratios))
    order = np.argsort(v)
    v, needed = v[order], 1 - np.cumsum(w[order])
    levels = np.ceil(np.array([0, *(v[np.searchsorted(-needed, -c, side="left").clip(0, len(v) - 1)] for c in CUTS[1:-1]), v[-1]]))
    levels = np.maximum.accumulate(levels)
    low = np.maximum(levels[:-1], np.floor(have))
    return np.maximum(levels[1:] - low, 0), (CUTS[:-1] + CUTS[1:]) / 2


def solve(depots, fleet, closed, depot_stock, segments, credit, room, daily, penalty, seconds=2.0, gap=.01):
    """fleet: {depot: vehicles per type}. depot_stock: {depot: per category}. room, daily: site x category.

    segments: {(site, cat): (widths, chance needed)}. credit: (widths, value per kg), stock useful later.
    """
    m = pywraplp.Solver.CreateSolver("SCIP")
    m.SetTimeLimit(int(seconds * 1000))
    options = [(d, v, t) for d in depots for v in range(len(VEHICLES)) if fleet[d][v]
               for t in tours(d, closed, v)]
    count, load = {}, {}
    for i, (d, v, t) in enumerate(options):
        count[i] = m.IntVar(0, int(fleet[d][v]), "")
        for s in t.stops:
            load[i, s] = m.NumVar(0, m.infinity(), "")
        m.Add(sum(load[i, s] for s in t.stops) <= VEHICLES[v][1] * count[i])
    for d in depots:
        for v in range(len(VEHICLES)):
            m.Add(sum(count[i] for i, o in enumerate(options) if o[:2] == (d, v)) <= int(fleet[d][v]))
    ship = {(d, s, c): m.NumVar(0, max(0., float(depot_stock[d][c])), "")
            for d in depots for s in range(len(FORWARD)) for c in range(len(CATS))}
    for d in depots:
        for c in range(len(CATS)):
            m.Add(sum(ship[d, s, c] for s in range(len(FORWARD))) <= max(0., float(depot_stock[d][c])))
        for s, code in enumerate(FORWARD):
            m.Add(sum(load[i, code] for i, o in enumerate(options) if o[0] == d and code in o[2].stops)
                  == sum(KG[c] * ship[d, s, c] for c in range(len(CATS))))
    worth = []
    for s in range(len(FORWARD)):
        for c in range(len(CATS)):
            width, chance = segments[s, c]
            parts = [(m.NumVar(0, float(w), ""), penalty * p / max(daily[s, c], .05)) for w, p in zip(width, chance) if w > 0]
            later_width, later_value = credit[s, c]
            if later_width > 0:
                parts.append((m.NumVar(0, float(later_width), ""), later_value * KG[c]))
            sent = sum(ship[d, s, c] for d in depots)
            m.Add(sent <= max(0., float(room[s, c])))
            m.Add(sum(q for q, _ in parts) == sent if parts else sent <= 0)
            worth += [q * value for q, value in parts]
    cost = sum(count[i] * (VEHICLES[v][3] + VEHICLES[v][4] * t.km) for i, (_, v, t) in enumerate(options))
    m.Minimize(cost - sum(worth))
    settings = pywraplp.MPSolverParameters()
    settings.SetDoubleParam(settings.RELATIVE_MIP_GAP, gap)
    status = m.Solve(settings)
    if status not in (m.OPTIMAL, m.FEASIBLE):
        return []                                             # sending nothing is always allowed
    return _split(options, count, load, ship)


def _split(options, count, load, ship) -> list[Trip]:
    """Turn totals per tour into a loading list for each truck, in whole units."""
    left = {k: np.floor(v.solution_value() + 1e-6) for k, v in ship.items()}
    trips = []
    for i, (d, v, t) in enumerate(options):
        n = int(round(count[i].solution_value()))
        due = {s: load[i, s].solution_value() for s in t.stops}
        for _ in range(n):
            trip, space = Trip(t, v), float(VEHICLES[v][1])
            for s in t.stops:
                k, q = FORWARD.index(s), np.zeros(len(CATS))
                for c in np.argsort(KG)[::-1]:                 # small, heavy items first
                    fit = min(left[d, k, c], np.floor((min(space, due[s]) + 1e-6) / KG[c]))
                    q[c], left[d, k, c] = fit, left[d, k, c] - fit
                    space, due[s] = space - fit * KG[c], due[s] - fit * KG[c]
                if q.any():
                    trip.load[s] = q
            if trip.load:
                trips.append(trip)
    return trips
