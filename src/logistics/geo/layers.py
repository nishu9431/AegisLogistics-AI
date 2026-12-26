"""Map layers from PostGIS as GeoJSON-style dictionaries, ready for the API and the web map.

Coordinates are kilometres on an invented flat map, not longitude and latitude. A web map must
use a plain x/y grid (in Leaflet: L.CRS.Simple), never a real-world base map.
Run: uv run python -m logistics.geo.layers     (saves data/processed/map_layers.json and draws figure 13)
"""
import json

from logistics.config import DATA, ROOT
from logistics.db import connect
from logistics.geo.impact import road_effect

OUT = DATA / "processed" / "map_layers.json"

SITES = """
SELECT ST_AsGeoJSON(l.geom)::json, jsonb_build_object('code', l.code, 'name', l.name, 'kind', l.kind,
    'elevation_m', l.elevation_m, 'lowest_days_of_supply', s.days, 'lowest_supply', s.cat,
    'shortage_chance_7_days', r.p, 'shortage_supply', r.cat, 'supplies_at_risk', r.n,
    'level', CASE WHEN r.p >= .8 THEN 'critical' WHEN r.p >= .5 THEN 'warning' WHEN r.p IS NOT NULL THEN 'ok' END,
    'forecast', w.days)
FROM location l
LEFT JOIN LATERAL (SELECT v.days_of_supply AS days, c.name AS cat FROM v_stock_status v JOIN category c ON c.id = v.category_id
    WHERE v.location_id = l.id ORDER BY v.days_of_supply NULLS LAST LIMIT 1) s ON true
LEFT JOIN LATERAL (SELECT x.probability AS p, c.name AS cat, count(*) FILTER (WHERE x.probability >= .5) OVER () AS n
    FROM stockout_risk x JOIN model_version m ON m.id = x.model_version_id AND m.is_active JOIN category c ON c.id = x.category_id
    WHERE x.location_id = l.id AND x.horizon_days = 7 ORDER BY x.probability DESC LIMIT 1) r ON true
LEFT JOIN LATERAL (SELECT jsonb_agg(jsonb_build_object('day', f.target_day, 'temp_min_c', f.temp_min_c, 'temp_max_c', f.temp_max_c,
        'rain_mm', f.rain_mm, 'snow_cm', f.snow_cm, 'wind_kmh', f.wind_kmh) ORDER BY f.target_day) AS days
    FROM weather_forecast f WHERE f.location_id = l.id AND f.made_on = (SELECT max(made_on) FROM weather_forecast)) w ON true
ORDER BY l.code"""

# One line per road: both directions share the same conditions, so only one direction is drawn.
ROADS = """
SELECT ST_AsGeoJSON(r.geom)::json, jsonb_build_object('from', a.code, 'to', b.code, 'name', a.name || '-' || b.name,
    'distance_km', r.distance_km, 'max_elevation_m', r.max_elevation_m,
    'steepest_pct', greatest(r.max_gradient_pct, back.max_gradient_pct),
    'closed_at_last_report', d.is_closed, 'last_report', d.day, 'risk', k.days, 'highest_chance_3_days', k.top)
FROM route r JOIN location a ON a.id = r.origin_id JOIN location b ON b.id = r.destination_id
JOIN route back ON back.origin_id = r.destination_id AND back.destination_id = r.origin_id
LEFT JOIN LATERAL (SELECT day, is_closed FROM route_status_daily WHERE route_id = r.id ORDER BY day DESC LIMIT 1) d ON true
LEFT JOIN LATERAL (SELECT jsonb_agg(jsonb_build_object('day', x.target_day, 'closure_chance', x.closure_probability,
        'delay_hours_if_open', x.expected_delay_hours) ORDER BY x.target_day) AS days,
        max(x.closure_probability) FILTER (WHERE x.target_day <= x.made_on + 4) AS top
    FROM route_risk x JOIN model_version m ON m.id = x.model_version_id AND m.is_active WHERE x.route_id = r.id) k ON true
WHERE r.id < back.id ORDER BY r.id"""

# Joining the legs in driving order gives one line per truck.
TRIPS = """
SELECT ST_AsGeoJSON(ST_MakeLine(r.geom ORDER BY g.leg_no))::json, jsonb_build_object('trip', t.id, 'vehicle', v.name,
    'load_kg', round(o.load_kg, 1), 'capacity_kg', v.capacity_kg, 'km', sum(r.distance_km),
    'highest_chance_next_day', max(k.p),
    'stops', (SELECT jsonb_agg(DISTINCT l.name) FROM plan_delivery d JOIN location l ON l.id = d.location_id WHERE d.trip_id = t.id))
FROM plan_trip t JOIN vehicle_type v ON v.id = t.vehicle_type_id JOIN v_trip_load o ON o.trip_id = t.id
JOIN plan_trip_leg g ON g.trip_id = t.id JOIN route r ON r.id = g.route_id
LEFT JOIN LATERAL (SELECT x.closure_probability AS p FROM route_risk x JOIN model_version m ON m.id = x.model_version_id AND m.is_active
    WHERE x.route_id = r.id ORDER BY x.target_day LIMIT 1) k ON true
WHERE t.plan_id = %s GROUP BY t.id, v.name, v.capacity_kg, o.load_kg ORDER BY t.id"""


def collection(cur, sql, args=()) -> dict:
    return {"type": "FeatureCollection", "features": [
        {"type": "Feature", "geometry": g, "properties": p} for g, p in cur.execute(sql, args).fetchall()]}


def latest_plans(cur) -> dict:
    """Newest plan of each strategy for the newest plan day."""
    return dict(cur.execute("""SELECT DISTINCT ON (strategy) strategy, id FROM plan
        WHERE plan_day = (SELECT max(plan_day) FROM plan) ORDER BY strategy, id DESC""").fetchall())


def layers(cur, plans: dict | None = None) -> dict:
    """All layers. `plans` = {name: plan id} chooses the trips; the default is the newest plan of each strategy."""
    roads = collection(cur, ROADS)
    shut = frozenset((f["properties"]["from"], f["properties"]["to"]) for f in roads["features"] if f["properties"]["closed_at_last_report"])
    for f in roads["features"]:
        p = f["properties"]
        p["if_closed"] = road_effect((p["from"], p["to"]), shut)
    return {"coordinates": "kilometres on an invented flat map (not longitude/latitude)",
            "data": "Synthetic network and stock. Weather: Open-Meteo.com, CC BY 4.0, civilian towns assigned to fictional sites.",
            "sites": collection(cur, SITES), "roads": roads,
            "trips": {name: collection(cur, TRIPS, (i,)) for name, i in (latest_plans(cur) if plans is None else plans).items()}}


def draw(data: dict, plan="balanced") -> None:
    import matplotlib.pyplot as plt
    import numpy as np

    from logistics import style

    style.use()
    fig, ax = plt.subplots(figsize=(10.5, 7.6))
    use = {}
    for f in data["trips"].get(plan, {"features": []})["features"]:
        line = f["geometry"]["coordinates"]
        for a, b in zip(line, line[1:]):
            key = tuple(sorted((tuple(a), tuple(b))))
            use[key] = use.get(key, 0) + .5                 # out and back count as one truck
    for f in data["roads"]["features"]:
        p, xy = f["properties"], np.array(f["geometry"]["coordinates"])
        trucks = use.get(tuple(sorted((tuple(xy[0]), tuple(xy[1])))), 0)
        if trucks:
            ax.plot(*xy.T, color="#b9d6f7", lw=4 + 1.6 * trucks, solid_capstyle="round", zorder=1)
        top, shut = float(p["highest_chance_3_days"] or 0), p["closed_at_last_report"]
        risky = shut or top >= .1
        ax.plot(*xy.T, color=style.ORANGE if risky else "#8a8a8a", lw=2.4 if risky else 1.2, ls="--" if shut else "-", zorder=2)
        if risky:
            ax.annotate("closed" if shut else f"{top:.0%}", xy[1], fontsize=8.5, ha="center", va="center", color=style.INK, zorder=5,
                        bbox=dict(boxstyle="round,pad=.2", fc="white", ec=style.ORANGE, lw=.8))
    look = {"critical": ("#b52a2c", "D", "Critical: 80% or more"), "warning": ("#f0b429", "^", "Warning: 50-80%"), "ok": (style.AQUA, "o", "Below 50%"),
            None: ("#444444", "s", "Depot")}
    seen = set()
    for f in data["sites"]["features"]:
        p, (x, y) = f["properties"], f["geometry"]["coordinates"]
        color, mark, label = look[p["level"]]
        ax.scatter(x, y, s=130, color=color, marker=mark, ec="white", lw=1.5, zorder=4, label=None if mark in seen else label)
        seen.add(mark)
        note = p["name"] if p["level"] is None else f"{p['name']}\n{p['supplies_at_risk']} of 6 supplies at risk"
        ax.annotate(note, (x, y), xytext=(0, -11), textcoords="offset points", ha="center", va="top", fontsize=8.5, color=style.INK, zorder=6,
                    bbox=dict(boxstyle="round,pad=.1", fc="white", ec="none", alpha=.8))
    ax.plot([], [], color="#b9d6f7", lw=8, label="Balanced plan (wider = more trucks)")
    if any(f["properties"]["closed_at_last_report"] or float(f["properties"]["highest_chance_3_days"] or 0) >= .1 for f in data["roads"]["features"]):
        ax.plot([], [], color=style.ORANGE, lw=2.4, label="Road: 10% or more chance of closing in 3 days")
    ax.set_aspect("equal"); ax.grid(False); ax.set(xlabel="km (invented flat map)", ylabel="km"); ax.margins(.06); ax.set_ylim(-2, 142)
    ax.legend(loc="upper left", fontsize=8.5, title="Highest chance that a supply runs out in 7 days\nif nothing more is sent", title_fontsize=8.5, alignment="left")
    ax.set_title("Fictional supply network: shortage risk, road risk and the balanced plan (synthetic data)")
    style.save(fig, "13_network_map"); plt.close(fig)


if __name__ == "__main__":
    with connect() as conn, conn.cursor() as cur:
        data = layers(cur)
    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_text(json.dumps(data, default=str))
    draw(data)
    print(f"Saved {len(data['sites']['features'])} sites, {len(data['roads']['features'])} roads and "
          f"{ {k: len(v['features']) for k, v in data['trips'].items()} } trips to {OUT.relative_to(ROOT)}")
