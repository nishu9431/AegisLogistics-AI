"""What happens to each site if a road closes? Uses the road network and vehicle gradient limits.

Run: uv run python -m logistics.geo.impact             (every road, most important first)
     uv run python -m logistics.geo.impact R1-F2 R2-F6 (close these roads together)
"""
import sys
from math import isinf

from logistics.data.network import FORWARD, SITE, VEHICLES
from logistics.plan.roads import KEY, ROAD_KEYS, paths

STEEPEST = max(v[5] for v in VEHICLES)


def supply_km(closed: frozenset, gradient=STEEPEST) -> dict:
    """Shortest open distance from each forward site's own depot."""
    ways = paths(frozenset(closed), gradient)
    return {s: ways[SITE[s].supplier, s][0] for s in FORWARD}


def cut_off_by(roads, already: frozenset = frozenset()) -> list[dict]:
    """Sites whose supply route changes when `roads` close, on top of roads already closed.

    roads: one (end, end) pair or a list of pairs. The roads under test count as open before.
    """
    pairs = [roads] if isinstance(roads[0], str) else roads
    shut = {KEY[p] for p in pairs}
    before, after = supply_km(already - shut), supply_km(already | shut)
    out = []
    for s in FORWARD:
        if after[s] > before[s] + 1e-9:
            lost = isinf(after[s])
            out.append({"site": s, "name": SITE[s].name, "cut_off": lost, "usual_km": round(before[s], 1),
                        "detour_km": None if lost else round(after[s], 1)})
    return out


def describe(effect: list[dict]) -> str:
    if not effect:
        return "No site needs a longer route."
    return " ".join(f"{e['name']} is cut off from its depot." if e["cut_off"] else
                    f"{e['name']} needs a detour: {e['detour_km']:.0f} km instead of {e['usual_km']:.0f} km." for e in effect)


def road_effect(road, already: frozenset = frozenset()) -> str:
    """One sentence for a planner about losing this road alone."""
    if "C0" in road:                                   # the central depot supplies only the regional depots
        depot = next(SITE[c].name for c in road if c != "C0")
        return f"New stock from {SITE['C0'].name} cannot reach {depot} while it is closed."
    return describe(cut_off_by(road, already))


def ranking() -> list[dict]:
    """Every road between depots and sites, with the extra distance its closure causes."""
    rows = []
    for k in ROAD_KEYS:
        if "C0" in k:
            continue                                   # the central depot supplies the regional depots only
        effect = cut_off_by(k)
        rows.append({"road": k, "sites": len(effect), "cut_off": sum(e["cut_off"] for e in effect), "effect": effect,
                     "extra_km": round(sum((e["detour_km"] or 0) - e["usual_km"] for e in effect if not e["cut_off"]), 1)})
    return sorted(rows, key=lambda r: (-r["cut_off"], -r["extra_km"]))


if __name__ == "__main__":
    if len(sys.argv) > 1:
        chosen = [tuple(a.split("-")) for a in sys.argv[1:]]
        if any(p not in KEY for p in chosen):
            sys.exit("Unknown road. Known roads: " + ", ".join("-".join(k) for k in ROAD_KEYS))
        print(describe(cut_off_by(chosen)))
    else:
        for r in ranking():
            print(f"{'-'.join(r['road']):7} +{r['extra_km']:>5} km  {describe(r['effect'])}")
