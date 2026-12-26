"""Read-only endpoints. Every logged-in role may use them."""
from datetime import date
from typing import Annotated, Literal

from fastapi import APIRouter, HTTPException, Query
from psycopg.rows import tuple_row
from pydantic import BaseModel

from logistics.api.deps import Db, User
from logistics.api.replies import Level, MapLayers, Meta, SiteKind, Summary, Weather, WhatIf
from logistics.data.network import CATS, SITE
from logistics.geo.impact import cut_off_by, describe
from logistics.geo.layers import latest_plans, layers
from logistics.plan.roads import KEY

router = APIRouter(prefix="/api", tags=["Data"])
LEVEL = "CASE WHEN {0} >= .8 THEN 'critical' WHEN {0} >= .5 THEN 'warning' WHEN {0} IS NOT NULL THEN 'ok' END"


class Stock(BaseModel):
    site: str
    site_name: str
    site_kind: SiteKind
    category: str
    category_name: str
    unit: str
    as_of: date
    on_hand: float
    in_transit: float
    capacity: float
    average_daily_use: float | None
    days_of_supply: float | None
    chance_7_days: float | None         # of running out if nothing more is sent; empty for depots
    chance_15_days: float | None
    chance_30_days: float | None
    reorder_7_days: float | None        # quantity that covers 7 days plus delivery with 95% safety
    level: Level | None
    data_kind: Literal["synthetic", "public"]


class Day(BaseModel):
    day: date
    issued: float
    closing: float
    received: float
    stockout: bool


class ForecastDay(BaseModel):
    day: date
    low: float
    middle: float
    high: float


class ForecastTotal(BaseModel):
    days: int
    low: float
    middle: float
    high: float


class Forecast(BaseModel):
    site: str
    category: str
    unit: str
    made_on: date
    model_id: int
    algorithm: str
    range_meaning: str = "80% range: about 8 in 10 values should fall between low and high"
    history: list[Day]
    daily: list[ForecastDay]
    totals: list[ForecastTotal]


def known(site: str, category: str) -> None:
    if site not in SITE or category not in CATS:
        raise HTTPException(404, "Unknown site or category.")


@router.get("/meta")
def meta(user: User, db: Db) -> Meta:
    """Names, units and the origin of every dataset."""
    return {"notice": "Fictional network with synthetic stock, demand and roads. This is not Indian Army data.",
            "as_of": db.execute("SELECT max(day) AS d FROM stock_daily").fetchone()["d"],
            "sites": db.execute("SELECT code, name, kind, elevation_m FROM location ORDER BY code").fetchall(),
            "categories": db.execute("SELECT code, name, unit, kg_per_unit::float FROM category ORDER BY id").fetchall(),
            "sources": db.execute("SELECT name, kind, url, licence, notes FROM data_source ORDER BY id").fetchall()}


@router.get("/summary")
def summary(user: User, db: Db) -> Summary:
    """The numbers at the top of the dashboard."""
    return db.execute("""
        WITH risk AS (SELECT r.probability AS p, r.location_id FROM stockout_risk r
                      JOIN model_version m ON m.id = r.model_version_id AND m.is_active WHERE r.horizon_days = 7)
        SELECT (SELECT max(day) FROM stock_daily) AS as_of,
               (SELECT count(*) FROM risk) AS supplies,
               (SELECT count(*) FROM risk WHERE p >= .5) AS supplies_at_risk,
               (SELECT count(*) FROM risk WHERE p >= .8) AS supplies_critical,
               (SELECT count(DISTINCT location_id) FROM risk WHERE p >= .5) AS sites_at_risk,
               (SELECT count(*) / 2 FROM route_status_daily WHERE is_closed AND day = (SELECT max(day) FROM route_status_daily)) AS roads_closed,
               (SELECT count(*) FROM shipment WHERE arrived_on IS NULL) AS shipments_in_transit,
               (SELECT count(*) FROM recommendation WHERE status = 'open') AS open_recommendations,
               (SELECT max(plan_day) FROM plan) AS plan_day,
               EXISTS (SELECT FROM plan WHERE status = 'approved' AND plan_day = (SELECT max(plan_day) FROM plan)) AS plan_approved,
               (SELECT avg(is_stockout::int)::float FROM stock_daily s JOIN location l ON l.id = s.location_id
                WHERE l.kind = 'forward' AND day > (SELECT max(day) FROM stock_daily) - 30) AS stockout_share_last_30_days""").fetchone()


@router.get("/inventory")
def inventory(user: User, db: Db, site: str | None = None, category: str | None = None, level: Level | None = None) -> list[Stock]:
    """Stock, days of supply and shortage risk, most urgent first."""
    rows = db.execute(f"""
        SELECT l.code AS site, l.name AS site_name, l.kind AS site_kind, c.code AS category, c.name AS category_name, c.unit,
               v.as_of, v.on_hand_qty::float AS on_hand, v.in_transit_qty::float AS in_transit, p.capacity_qty::float AS capacity,
               v.avg_daily_use::float AS average_daily_use, v.days_of_supply::float AS days_of_supply,
               r.p7 AS chance_7_days, r.p15 AS chance_15_days, r.p30 AS chance_30_days, r.q7 AS reorder_7_days,
               {LEVEL.format('r.p7')} AS level, src.kind AS data_kind
        FROM v_stock_status v JOIN location l ON l.id = v.location_id JOIN category c ON c.id = v.category_id
        JOIN stock_policy p ON (p.location_id, p.category_id) = (v.location_id, v.category_id)
        JOIN stock_daily s ON (s.location_id, s.category_id, s.day) = (v.location_id, v.category_id, v.as_of)
        JOIN data_source src ON src.id = s.source_id
        LEFT JOIN (SELECT location_id, category_id, max(probability) FILTER (WHERE horizon_days = 7)::float AS p7,
                       max(probability) FILTER (WHERE horizon_days = 15)::float AS p15, max(probability) FILTER (WHERE horizon_days = 30)::float AS p30,
                       max(reorder_qty) FILTER (WHERE horizon_days = 7)::float AS q7
                   FROM stockout_risk x JOIN model_version m ON m.id = x.model_version_id AND m.is_active GROUP BY 1, 2) r
          ON (r.location_id, r.category_id) = (v.location_id, v.category_id)
        WHERE (%(site)s::text IS NULL OR l.code = %(site)s) AND (%(category)s::text IS NULL OR c.code = %(category)s)
        ORDER BY r.p7 DESC NULLS LAST, v.days_of_supply NULLS LAST, l.code, c.id""", {"site": site, "category": category}).fetchall()
    return [r for r in rows if level is None or r["level"] == level]


@router.get("/forecasts/{site}/{category}")
def forecast(site: str, category: str, user: User, db: Db, history_days: Annotated[int, Query(ge=0, le=365)] = 60) -> Forecast:
    """The live 30-day demand forecast with its range, after recent history."""
    known(site, category)
    head = db.execute("""SELECT m.id AS model_id, m.algorithm, max(f.made_on) AS made_on, l.id AS l, c.id AS c, c.unit
        FROM forecast_daily f JOIN model_version m ON m.id = f.model_version_id AND m.is_active
        JOIN location l ON l.id = f.location_id JOIN category c ON c.id = f.category_id
        WHERE l.code = %s AND c.code = %s GROUP BY m.id, l.id, c.id""", (site, category)).fetchone()
    if head is None:
        raise HTTPException(404, "There is no forecast for this supply. Forecasts cover forward sites only.")
    db_history = db.execute("""SELECT day, issued_qty::float AS issued, closing_qty::float AS closing, received_qty::float AS received,
        is_stockout AS stockout FROM stock_daily WHERE location_id = %(l)s AND category_id = %(c)s
        AND day > %(made_on)s - %(n)s::int AND day <= %(made_on)s ORDER BY day""", head | {"n": history_days}).fetchall()
    which = "WHERE model_version_id = %(model_id)s AND location_id = %(l)s AND category_id = %(c)s AND made_on = %(made_on)s"
    numbers = "q10::float AS low, q50::float AS middle, q90::float AS high"
    return Forecast(site=site, category=category, unit=head["unit"], made_on=head["made_on"], model_id=head["model_id"],
                    algorithm=head["algorithm"], history=db_history,
                    daily=db.execute(f"SELECT target_day AS day, {numbers} FROM forecast_daily {which} ORDER BY 1", head).fetchall(),
                    totals=db.execute(f"SELECT horizon_days AS days, {numbers} FROM forecast_total {which} ORDER BY 1", head).fetchall())


@router.get("/map")
def map_layers(user: User, db: Db, plan_id: int | None = None) -> MapLayers:
    """Sites, roads and planned trips. Coordinates are km on an invented flat map, not longitude and latitude.

    `plan_id` shows the trips of one plan, such as an approved one. Without it, trips of the newest plan of each strategy.
    Stock, risks and roads are always the newest ones.
    """
    with db.cursor(row_factory=tuple_row) as cur:
        ids = [plan_id] if plan_id is not None else list(latest_plans(cur).values())
        plans = db.execute("""SELECT id AS plan_id, plan_day, strategy, status FROM plan WHERE id = ANY(%s)
                              ORDER BY array_position(ARRAY['lowest_cost','balanced','lowest_risk'], strategy)""", (ids,)).fetchall()
        if plan_id is not None and not plans:
            raise HTTPException(404, "No such plan.")
        found = layers(cur, {p["plan_id"]: p["plan_id"] for p in plans})
    found["trips"] = [p | found["trips"][p["plan_id"]] for p in plans]
    return found


@router.get("/weather")
def weather(user: User, db: Db) -> Weather:
    """Newest stored weather forecast for each site, and the risk for each road and day."""
    return {"credit": "Weather data by Open-Meteo.com, CC BY 4.0. Civilian towns in Colorado, USA, assigned to fictional sites.",
            "sites": db.execute("""SELECT l.code AS site, l.name, f.made_on, f.target_day AS day, f.temp_min_c::float, f.temp_max_c::float,
                f.rain_mm::float, f.snow_cm::float, f.wind_kmh::float FROM weather_forecast f JOIN location l ON l.id = f.location_id
                WHERE f.made_on = (SELECT max(made_on) FROM weather_forecast) ORDER BY l.code, f.target_day""").fetchall(),
            "roads": db.execute("""SELECT a.code || '-' || b.code AS road, a.name || '-' || b.name AS name, x.target_day AS day,
                x.closure_probability::float AS closure_chance, x.expected_delay_hours::float AS delay_hours_if_open
                FROM route_risk x JOIN model_version m ON m.id = x.model_version_id AND m.is_active JOIN route r ON r.id = x.route_id
                JOIN location a ON a.id = r.origin_id JOIN location b ON b.id = r.destination_id
                WHERE a.id < b.id ORDER BY 1, x.target_day""").fetchall()}


@router.get("/what-if/roads")
def what_if(user: User, closed: Annotated[list[str], Query(min_length=1, max_length=19, examples=[["R1-F2"]])]) -> WhatIf:
    """Which sites need a detour, or are cut off, if these roads close together?"""
    pairs = [tuple(r.split("-")) for r in closed]
    if any(p not in KEY for p in pairs):
        raise HTTPException(422, "Unknown road. Use codes such as R1-F2.")
    effect = cut_off_by(pairs)
    blocked = [SITE[c].name for p in pairs if "C0" in p for c in p if c != "C0"]
    text = describe(effect) if effect or not blocked else ""
    if blocked:
        text = f"{text} New stock cannot reach {' or '.join(blocked)} directly from {SITE['C0'].name}.".strip()
    return {"sites": effect, "message": text}
