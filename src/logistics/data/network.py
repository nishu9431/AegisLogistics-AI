"""The fictional supply network.

Site names, positions and headcounts are invented. Each site borrows real weather
from a civilian town in Colorado, USA, so its weather patterns are realistic.
Positions are kilometres on an invented flat map and do not match those towns.
"""
from dataclasses import dataclass
from math import hypot


@dataclass(frozen=True)
class Site:
    code: str
    name: str
    kind: str
    elevation_m: int
    x: float
    y: float
    people: int                    # invented; 0 for depots
    supplier: str | None           # where it normally gets stock from
    weather_from: str
    lat: float                     # weather town only, never stored in the database
    lon: float


SITES = [
    Site("C0", "Aldervane", "central", 1400, 15, 60, 0, None, "Grand Junction", 39.06, -108.55),
    Site("R1", "Brackmoor", "regional", 1770, 65, 90, 0, "C0", "Montrose", 38.48, -107.88),
    Site("R2", "Corrivale", "regional", 2350, 70, 30, 0, "C0", "Gunnison", 38.54, -106.93),
    Site("F1", "Dunmarrow", "forward", 2150, 100, 115, 320, "R1", "Salida", 38.53, -106.00),
    Site("F2", "Eskhollow", "forward", 2370, 95, 90, 260, "R1", "Ouray", 38.02, -107.67),
    Site("F3", "Fennwick", "forward", 2640, 125, 95, 180, "R1", "Lake City", 38.03, -107.32),
    Site("F4", "Glenvarr", "forward", 2670, 120, 70, 240, "R1", "Telluride", 37.94, -107.81),
    Site("F5", "Harrowmere", "forward", 2700, 105, 45, 280, "R2", "Crested Butte", 38.87, -106.99),
    Site("F6", "Ivernook", "forward", 2840, 135, 50, 150, "R2", "Silverton", 37.81, -107.66),
    Site("F7", "Kestrelgap", "forward", 3100, 130, 20, 130, "R2", "Leadville", 39.25, -106.29),
    Site("F8", "Larkholm", "forward", 2930, 100, 10, 210, "R2", "Breckenridge", 39.48, -106.04),
]
SITE = {s.code: s for s in SITES}
FORWARD = [s.code for s in SITES if s.kind == "forward"]
REGIONAL = [s.code for s in SITES if s.kind == "regional"]

# code, name, unit, kg per unit
CATEGORIES = [
    ("rations", "Rations", "kg", 1.0),
    ("water", "Water", "litre", 1.0),
    ("fuel", "Fuel", "litre", 0.8),
    ("medical", "Medical supplies", "kit", 2.5),
    ("clothing", "Clothing", "set", 3.0),
    ("spares", "Spares", "item", 6.0),
]
CATS = [c[0] for c in CATEGORIES]

# name, capacity kg, speed km/h, fixed cost, cost per km, steepest road %
VEHICLES = [
    ("Light truck", 2000, 40, 60, 1.2, 18),
    ("Medium truck", 5000, 35, 110, 2.0, 14),
    ("Heavy truck", 10000, 30, 180, 3.1, 10),
]
# Vehicles per depot, in the same order as VEHICLES
FLEET = {"C0": (4, 8, 8), "R1": (6, 6, 2), "R2": (6, 6, 2)}

# Roads: end, end, height of the pass above the higher end (m)
ROADS = [
    ("C0", "R1", 50), ("C0", "R2", 50), ("R1", "R2", 200),
    ("R1", "F1", 150), ("R1", "F2", 100), ("R1", "F3", 250), ("R1", "F4", 200),
    ("R2", "F5", 100), ("R2", "F6", 300), ("R2", "F7", 200), ("R2", "F8", 150),
    ("R2", "F4", 350), ("F1", "F3", 200), ("F2", "F3", 150), ("F2", "F4", 200),
    ("F4", "F6", 250), ("F5", "F6", 150), ("F6", "F7", 250), ("F7", "F8", 200),
]
WINDING = 1.4  # mountain roads are longer than a straight line


def routes() -> list[dict]:
    """Every road in both directions, with distance, gradient and a bent map line."""
    out = []
    for a, b, climb in ROADS:
        p, q = SITE[a], SITE[b]
        straight = hypot(q.x - p.x, q.y - p.y)
        km = round(straight * WINDING, 2)
        top = max(p.elevation_m, q.elevation_m) + climb
        # Middle point moved sideways, so the road is not a straight line on the map.
        mid = ((p.x + q.x) / 2 - (q.y - p.y) * 0.12, (p.y + q.y) / 2 + (q.x - p.x) * 0.12)
        for s, e in ((p, q), (q, p)):
            # Average climb to the pass, scaled up to approximate the steepest section.
            gradient = round(3 + 3 * 100 * (top - s.elevation_m) / (km / 2 * 1000), 1)
            line = f"LINESTRING({s.x} {s.y},{mid[0]:.2f} {mid[1]:.2f},{e.x} {e.y})"
            out.append(dict(origin=s.code, destination=e.code, distance_km=km,
                            max_elevation_m=top, max_gradient_pct=gradient, wkt=line))
    return out
