"""Shortest open paths and possible truck tours."""
from dataclasses import dataclass
from functools import lru_cache
from itertools import combinations, permutations
from math import inf

from logistics.data.network import FORWARD, ROADS, SITES, VEHICLES, routes

ROAD_KEYS = [(a, b) for a, b, _ in ROADS]            # one key for both directions
KEY = {pair: k for k in ROAD_KEYS for pair in (k, k[::-1])}
LINKS = {(r["origin"], r["destination"]): r for r in routes()}
NODES = [s.code for s in SITES if s.kind != "central"]   # tours never pass through the central depot


@dataclass(frozen=True)
class Tour:
    depot: str
    stops: tuple          # sites in visiting order
    legs: tuple           # every road driven, including the way back: ((from, to), ...)
    reach: tuple          # number of legs driven when each stop is reached
    km: float
    steepest: float

    def hours_to(self, stop: int, speed: float, delay=None) -> float:
        legs = self.legs[:self.reach[stop]]
        return sum(LINKS[e]["distance_km"] for e in legs) / speed + sum(delay[KEY[e]] for e in legs if delay)


@lru_cache(maxsize=4096)
def paths(closed: frozenset, max_gradient: float) -> dict:
    """Shortest path between all pairs of sites, using open roads a vehicle can climb."""
    best = {(a, b): (0.0, ()) if a == b else (inf, ()) for a in NODES for b in NODES}
    for (a, b), r in LINKS.items():
        if a in NODES and b in NODES and KEY[a, b] not in closed and r["max_gradient_pct"] <= max_gradient:
            best[a, b] = (r["distance_km"], ((a, b),))
    for k in NODES:
        for a in NODES:
            for b in NODES:
                d = best[a, k][0] + best[k, b][0]
                if d < best[a, b][0] - 1e-9:
                    best[a, b] = (d, best[a, k][1] + best[k, b][1])
    return best


@lru_cache(maxsize=8192)
def tours(depot: str, closed: frozenset, vehicle: int, max_km: float = 320) -> tuple:
    """Shortest round trip to every site and every pair of sites this vehicle can reach."""
    p, out = paths(closed, VEHICLES[vehicle][5]), []
    for size in (1, 2):
        for group in combinations(FORWARD, size):
            best = None
            for order in permutations(group):
                points = (depot, *order, depot)
                steps = [p[a, b] for a, b in zip(points, points[1:])]
                km = sum(s[0] for s in steps)
                if km <= max_km and (best is None or km < best[0]):
                    best = (km, order, steps)
            if best is None:
                continue
            km, order, steps = best
            legs = tuple(e for s in steps for e in s[1])
            reach, n = [], 0
            for s in steps[:-1]:
                n += len(s[1])
                reach.append(n)
            out.append(Tour(depot, order, legs, tuple(reach), round(km, 2),
                            max(LINKS[e]["max_gradient_pct"] for e in legs)))
    return tuple(out)
