"""Build the synthetic data, clean it and load everything into PostgreSQL.

Run: uv run python -m logistics.data.load           (empty database)
     uv run python -m logistics.data.load --reset   (replace existing data; keeps users)
"""
import sys

import pandas as pd

from logistics.config import SEED, SYNTHETIC
from logistics.data import network as net
from logistics.data import simulate, weather
from logistics.data.clean import add_mistakes, clean
from logistics.db import connect

# Everything except app_user
TABLES = """recommendation, shipment, plan_unmet, plan_delivery, plan_trip_leg, plan_trip, plan,
route_risk, stockout_risk, forecast_total, forecast_daily, model_version, stock_daily,
route_status_daily, weather_daily, weather_forecast, stock_policy, route, vehicle_fleet, vehicle_type,
category, location, data_source, sim.true_demand, sim.policy_run"""

CHECKS = {
    "opening stock equals previous closing stock": """
        SELECT count(*) FROM (SELECT opening_qty, lag(closing_qty) OVER
          (PARTITION BY location_id, category_id ORDER BY day) AS before FROM stock_daily) s
        WHERE opening_qty <> before""",
    "stock never exceeds storage capacity": """
        SELECT count(*) FROM stock_daily JOIN stock_policy USING (location_id, category_id)
        WHERE closing_qty > capacity_qty""",
    "every receipt matches arrived shipments": """
        SELECT count(*) FROM stock_daily s LEFT JOIN
          (SELECT destination_id, category_id, arrived_on, sum(qty) AS qty FROM shipment
           GROUP BY 1, 2, 3) h ON (h.destination_id, h.category_id, h.arrived_on)
                                = (s.location_id, s.category_id, s.day)
        WHERE s.received_qty <> COALESCE(h.qty, 0)""",
    "no shipment leaves on a closed road": """
        SELECT count(*) FROM shipment h JOIN route r USING (origin_id, destination_id)
        JOIN route_status_daily x ON x.route_id = r.id AND x.day = h.dispatched_on
        WHERE x.is_closed""",
    "issues equal true demand except on stockout days": """
        SELECT count(*) FROM sim.true_demand d JOIN stock_daily s USING (location_id, category_id, day)
        WHERE (s.issued_qty < d.demand_qty) <> s.is_stockout OR s.issued_qty > d.demand_qty""",
}


def copy(cur, table: str, columns: list[str], rows: pd.DataFrame) -> None:
    clean_rows = rows[columns].astype(object).where(rows[columns].notna(), None)
    with cur.copy(f"COPY {table} ({', '.join(columns)}) FROM STDIN") as out:
        for row in clean_rows.itertuples(index=False, name=None):
            out.write_row(row)


def build():
    w = weather.load()
    world = simulate.make_world(w, SEED)
    truth, shipments, settings = simulate.run_history(world, SEED)
    SYNTHETIC.mkdir(parents=True, exist_ok=True)
    raw = add_mistakes(truth, SEED)
    raw.to_csv(SYNTHETIC / "stock_raw_with_mistakes.csv", index=False)
    stock, fixes = clean(raw)
    return w, world, stock, shipments, settings, fixes


def load(cur, w, world, stock, shipments, settings) -> None:
    def add(sql, rows):
        cur.executemany(sql, rows)

    cur.execute("""INSERT INTO data_source (name, kind, url, licence, notes) VALUES
        ('Open-Meteo historical weather', 'public', 'https://open-meteo.com', 'CC BY 4.0',
         'Weather of civilian towns in Colorado, USA, assigned to fictional sites'),
        ('Project simulator', 'synthetic', NULL, NULL, 'Invented rules and numbers, seed ' || %s)
        """, (str(SEED),))
    add("INSERT INTO location (code, name, kind, elevation_m, geom) VALUES (%s,%s,%s,%s,ST_MakePoint(%s,%s))",
        [(s.code, s.name, s.kind, s.elevation_m, s.x, s.y) for s in net.SITES])
    add("INSERT INTO category (code, name, unit, kg_per_unit) VALUES (%s,%s,%s,%s)", net.CATEGORIES)
    add("""INSERT INTO vehicle_type (name, capacity_kg, speed_kmh, fixed_cost, cost_per_km, max_gradient_pct)
        VALUES (%s,%s,%s,%s,%s,%s)""", net.VEHICLES)

    def ids(sql):
        return dict(cur.execute(sql).fetchall())

    source = ids("SELECT kind, id FROM data_source")
    site = ids("SELECT code, id FROM location")
    cat = ids("SELECT code, id FROM category")
    vehicle = ids("SELECT name, id FROM vehicle_type")
    add("INSERT INTO vehicle_fleet VALUES (%s,%s,%s)",
        [(site[d], vehicle[v[0]], n) for d, counts in net.FLEET.items()
         for v, n in zip(net.VEHICLES, counts, strict=True)])
    add("""INSERT INTO route (origin_id, destination_id, distance_km, max_elevation_m, max_gradient_pct, geom)
        VALUES (%s,%s,%s,%s,%s,ST_GeomFromText(%s, 0))""",
        [(site[r["origin"]], site[r["destination"]], r["distance_km"], r["max_elevation_m"],
          r["max_gradient_pct"], r["wkt"]) for r in net.routes()])
    road = {(a, b): i for a, b, i in cur.execute("SELECT origin_id, destination_id, id FROM route").fetchall()}

    def with_ids(t: pd.DataFrame) -> pd.DataFrame:
        t = t.copy()
        for old, new, table in (("site", "location_id", site), ("category", "category_id", cat),
                                ("origin", "origin_id", site), ("destination", "destination_id", site)):
            if old in t:
                t[new] = t[old].map(table)
        for col in ("day", "dispatched_on", "expected_on", "arrived_on"):
            if col in t:
                t[col] = t[col].dt.strftime("%Y-%m-%d")
        return t

    copy(cur, "stock_policy", ["location_id", "category_id", "lead_time_days", "capacity_qty"], with_ids(settings))
    copy(cur, "weather_daily", ["location_id", "day", "temp_min_c", "temp_max_c", "rain_mm", "snow_cm",
                                "wind_kmh", "source_id"], with_ids(w).assign(source_id=source["public"]))
    status = with_ids(simulate.road_table(world)).assign(source_id=source["synthetic"])
    status["route_id"] = [road[pair] for pair in zip(status.origin_id, status.destination_id)]
    copy(cur, "route_status_daily", ["route_id", "day", "is_closed", "delay_hours", "source_id"], status)
    copy(cur, "stock_daily", ["location_id", "category_id", "day", "opening_qty", "received_qty", "issued_qty",
                              "lost_qty", "closing_qty", "is_stockout", "source_id"],
         with_ids(stock).assign(source_id=source["synthetic"]))
    copy(cur, "shipment", ["origin_id", "destination_id", "category_id", "qty", "dispatched_on", "expected_on",
                           "arrived_on"], with_ids(shipments))
    copy(cur, "sim.true_demand", ["location_id", "category_id", "day", "demand_qty"],
         with_ids(simulate.demand_table(world)))


def main() -> None:
    w, world, stock, shipments, settings, fixes = build()
    for name, count in fixes.items():
        print(f"Cleaning: {count} {name}")
    # One transaction: if any check fails, the database stays as it was.
    with connect() as conn, conn.cursor() as cur:
        if "--reset" in sys.argv:
            cur.execute(f"TRUNCATE {TABLES} RESTART IDENTITY")
        elif cur.execute("SELECT EXISTS (SELECT FROM location)").fetchone()[0]:
            sys.exit("The database already has data. Use --reset to replace it.")
        load(cur, w, world, stock, shipments, settings)
        for name, sql in CHECKS.items():
            bad = cur.execute(sql).fetchone()[0]
            if bad:
                raise ValueError(f"Check failed: {name} ({bad} rows)")
            print(f"Check passed: {name}")
        for table in ("weather_daily", "route_status_daily", "stock_daily", "shipment", "sim.true_demand"):
            print(f"Loaded {cur.execute(f'SELECT count(*) FROM {table}').fetchone()[0]:>7,} rows into {table}")
    with connect() as conn:
        conn.autocommit = True
        conn.execute("ANALYZE")


if __name__ == "__main__":
    main()
