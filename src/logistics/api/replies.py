"""Exact shapes of the larger replies. The web interface generates its own types from these.

FastAPI leaves out any field that is not listed here; tests/test_api.py checks that none is lost.
"""
from datetime import date, datetime
from typing import Literal

from pydantic import BaseModel, Field

SiteKind = Literal["central", "regional", "forward"]
Level = Literal["critical", "warning", "ok"]
Strategy = Literal["lowest_cost", "balanced", "lowest_risk"]
PlanStatus = Literal["proposed", "approved", "rejected"]
DataKind = Literal["synthetic", "public"]
Point = tuple[float, float]             # km east, km north on the invented flat map


# ---------- General ----------
class Health(BaseModel):
    status: Literal["ok"]


class SiteInfo(BaseModel):
    code: str
    name: str
    kind: SiteKind
    elevation_m: int


class CategoryInfo(BaseModel):
    code: str
    name: str
    unit: str
    kg_per_unit: float


class SourceInfo(BaseModel):
    name: str
    kind: DataKind
    url: str | None
    licence: str | None
    notes: str | None


class Meta(BaseModel):
    notice: str
    as_of: date | None
    sites: list[SiteInfo]
    categories: list[CategoryInfo]
    sources: list[SourceInfo]


class Summary(BaseModel):
    as_of: date | None
    supplies: int
    supplies_at_risk: int               # 50% or more chance of running out within 7 days
    supplies_critical: int              # 80% or more
    sites_at_risk: int
    roads_closed: int
    shipments_in_transit: int
    open_recommendations: int
    plan_day: date | None               # empty until the first plans are made
    plan_approved: bool
    stockout_share_last_30_days: float | None


# ---------- Map ----------
class DayWeather(BaseModel):
    day: date
    temp_min_c: float
    temp_max_c: float
    rain_mm: float
    snow_cm: float
    wind_kmh: float


class DayRisk(BaseModel):
    day: date
    closure_chance: float
    delay_hours_if_open: float


class PointShape(BaseModel):
    type: Literal["Point"]
    coordinates: Point


class LineShape(BaseModel):
    type: Literal["LineString"]
    coordinates: list[Point]


class SiteProperties(SiteInfo):
    level: Level | None                 # empty for depots
    lowest_days_of_supply: float | None
    lowest_supply: str | None
    shortage_chance_7_days: float | None
    shortage_supply: str | None
    supplies_at_risk: int | None
    forecast: list[DayWeather] | None


class RoadProperties(BaseModel):
    start: str = Field(alias="from")
    to: str
    name: str
    distance_km: float
    max_elevation_m: int
    steepest_pct: float
    closed_at_last_report: bool | None
    last_report: date | None
    risk: list[DayRisk] | None
    highest_chance_3_days: float | None
    if_closed: str


class TripProperties(BaseModel):
    trip: int
    vehicle: str
    load_kg: float
    capacity_kg: float
    km: float
    stops: list[str] | None
    highest_chance_next_day: float | None


class SiteFeature(BaseModel):
    type: Literal["Feature"]
    geometry: PointShape
    properties: SiteProperties


class RoadFeature(BaseModel):
    type: Literal["Feature"]
    geometry: LineShape
    properties: RoadProperties


class TripFeature(BaseModel):
    type: Literal["Feature"]
    geometry: LineShape
    properties: TripProperties


class SiteLayer(BaseModel):
    type: Literal["FeatureCollection"]
    features: list[SiteFeature]


class RoadLayer(BaseModel):
    type: Literal["FeatureCollection"]
    features: list[RoadFeature]


class TripLayer(BaseModel):
    plan_id: int
    plan_day: date
    strategy: Strategy
    status: PlanStatus
    type: Literal["FeatureCollection"]
    features: list[TripFeature]


class MapLayers(BaseModel):
    coordinates: str
    data: str
    sites: SiteLayer
    roads: RoadLayer
    trips: list[TripLayer]              # one entry per plan


# ---------- Weather and roads ----------
class SiteWeather(DayWeather):
    site: str
    name: str
    made_on: date


class RoadRisk(DayRisk):
    road: str
    name: str


class Weather(BaseModel):
    credit: str
    sites: list[SiteWeather]
    roads: list[RoadRisk]


class RoadEffect(BaseModel):
    site: str
    name: str
    cut_off: bool
    usual_km: float
    detour_km: float | None             # empty when the site is cut off


class WhatIf(BaseModel):
    sites: list[RoadEffect]
    message: str


# ---------- Plans ----------
class Plan(BaseModel):
    id: int
    plan_day: date
    strategy: Strategy
    status: PlanStatus
    cost: float                         # invented cost units
    trips: int
    tonnes: float
    expected_lost_supply_days: float | None
    unmet_supplies: int
    limits: list[str]
    decided_by: str | None
    decided_at: datetime | None


class Quantity(BaseModel):
    site: str
    site_name: str
    category: str
    quantity: float
    unit: str


class PlanTrip(BaseModel):
    id: int
    vehicle: str
    load_kg: float
    capacity_kg: float
    km: float
    route: list[str]                    # site codes in driving order, starting and ending at the depot
    deliveries: list[Quantity] | None


class PlanDetail(Plan):
    trips_detail: list[PlanTrip]
    unmet: list[Quantity]


# ---------- Model performance ----------
class ModelVersion(BaseModel):
    id: int
    task: Literal["demand", "stockout", "route_risk"]
    algorithm: str
    trained_at: datetime
    train_start: date
    train_end: date
    is_active: bool
    params: dict                        # differs for each kind of model
    metrics: dict


class ModelScore(BaseModel):
    model: str
    validation: float
    test: float


class Range(BaseModel):
    mean: float
    low: float
    high: float


class Comparison(BaseModel):
    data_kind: DataKind
    winner: str
    chosen_by: str
    models: list[ModelScore]            # best test score first
    gain_percent: dict[str, Range]      # winner against each named model
    winner_by_group: dict[str, dict[str, float]]    # group -> days ahead -> error


class Comparisons(BaseModel):
    ours: Comparison
    m5: Comparison


class PolicyAverage(BaseModel):
    score: float
    cost: float
    stockout_days: float
    lost_supply_days: float
    unmet_kg: float
    average_stock_days: float


class PolicyDetail(PolicyAverage):
    stockout_pct: float
    trips: float
    km: float
    load_pct: float


class Difference(Range):
    percent: float
    worlds_better: int                  # out of 10 simulated years


class PolicyDifference(BaseModel):
    score: Difference
    cost: Difference
    stockout_days: Difference
    lost_supply_days: Difference
    unmet_kg: Difference
    average_stock_days: Difference


class Policies(BaseModel):
    average: dict[str, PolicyDetail]
    claims: dict[str, PolicyDifference]


Calibration = list[tuple[float, float, int]]        # predicted chance, how often it happened, cases


class ShortageScore(BaseModel):
    cases: int
    share_running_out: float
    brier: float
    brier_rule: float
    pr_auc: float
    pr_auc_rule: float
    precision: float
    recall: float
    precision_rule: float
    recall_rule: float
    calibration: Calibration


class RoadScore(BaseModel):
    brier: list[float]                  # one value per day ahead, 1 to 7
    auc: list[float]
    delay_mae: list[float]


class RoadGain(BaseModel):
    brier: tuple[float, float, float]   # mean, low, high
    delay_mae: tuple[float, float, float]


class RoadTest(BaseModel):
    winner: str
    plan_days: int
    closed_share: float
    result: dict[str, RoadScore]
    winner_minus_other: dict[str, RoadGain]
    calibration: Calibration


class WeatherTest(BaseModel):
    average: dict[str, PolicyAverage]
    with_forecast_minus: dict[str, PolicyDifference]
    road_risk_minus_none: PolicyDifference


class Planning(BaseModel):
    note: str
    policies: Policies
    shortage_risk: dict[str, ShortageScore]         # days ahead -> scores
    road_risk: RoadTest
    weather_forecasts: WeatherTest


class ErrorAlert(BaseModel):
    category: str
    latest_wape: float
    earlier_wape: float


class MonthError(BaseModel):
    month: str
    category: str
    days: int
    wape: float | None
    bias: float | None
    inside_range: float


class Monitoring(BaseModel):
    horizon: str
    expected_inside_range: float
    rule: str
    alerts: list[ErrorAlert]
    months: list[MonthError]
