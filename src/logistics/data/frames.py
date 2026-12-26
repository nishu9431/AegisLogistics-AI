"""Load tables for analysis and training. The final test period is left out by default."""
import pandas as pd

from logistics.config import M5_PARQUET, M5_TEST_START, TEST_START
from logistics.db import connect

NUMBERS = ["opening_qty", "received_qty", "issued_qty", "closing_qty",
           "temp_min_c", "temp_max_c", "rain_mm", "snow_cm", "wind_kmh", "delay_hours"]


def _query(sql: str, include_test: bool) -> pd.DataFrame:
    with connect() as conn:
        cur = conn.execute(sql, {"end": "9999-12-31" if include_test else TEST_START})
        table = pd.DataFrame(cur.fetchall(), columns=[c.name for c in cur.description])
    table["day"] = pd.to_datetime(table.day)
    for col in table.columns.intersection(NUMBERS):
        table[col] = table[col].astype(float)
    return table


def demand_history(include_test: bool = False) -> pd.DataFrame:
    """Stock records of forward sites with that day's weather. True demand is never included."""
    return _query("""
        SELECT l.code AS site, c.code AS category, s.day, s.opening_qty, s.received_qty,
               s.issued_qty, s.closing_qty, s.is_stockout,
               w.temp_min_c, w.temp_max_c, w.rain_mm, w.snow_cm, w.wind_kmh
        FROM stock_daily s
        JOIN location l ON l.id = s.location_id
        JOIN category c ON c.id = s.category_id
        JOIN weather_daily w USING (location_id, day)
        WHERE l.kind = 'forward' AND s.day < %(end)s
        ORDER BY 1, 2, 3""", include_test)


def road_history(include_test: bool = False) -> pd.DataFrame:
    """One row per road and day, with the worse weather of its two ends.

    Both directions always share the same status, so only one is kept.
    """
    return _query("""
        SELECT o.code AS origin, d.code AS destination, x.day, x.is_closed, x.delay_hours,
               r.max_elevation_m, greatest(a.snow_cm, b.snow_cm) AS snow_cm,
               greatest(a.rain_mm, b.rain_mm) AS rain_mm, greatest(a.wind_kmh, b.wind_kmh) AS wind_kmh
        FROM route_status_daily x
        JOIN route r ON r.id = x.route_id
        JOIN location o ON o.id = r.origin_id
        JOIN location d ON d.id = r.destination_id
        JOIN weather_daily a ON a.location_id = r.origin_id AND a.day = x.day
        JOIN weather_daily b ON b.location_id = r.destination_id AND b.day = x.day
        WHERE r.origin_id < r.destination_id AND x.day < %(end)s
        ORDER BY 1, 2, 3""", include_test)


def m5_history(include_test: bool = False) -> pd.DataFrame:
    table = pd.read_parquet(M5_PARQUET)
    return table if include_test else table[table.date < M5_TEST_START].copy()
