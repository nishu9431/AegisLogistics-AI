"""Plans and recommendations. The system proposes; a named planner decides."""
from datetime import date, datetime
from typing import Literal

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel

from logistics.api.deps import Db, Planner, User

router = APIRouter(prefix="/api", tags=["Plans and recommendations"])
WHO = "u.email AS decided_by, {0}.decided_at"


class PlanDecision(BaseModel):
    decision: Literal["approved", "rejected"]


class AdviceDecision(BaseModel):
    decision: Literal["accepted", "rejected"]


class Plan(BaseModel):
    id: int
    plan_day: date
    strategy: Literal["lowest_cost", "balanced", "lowest_risk"]
    status: Literal["proposed", "approved", "rejected"]
    cost: float                       # invented cost units
    trips: int
    tonnes: float
    expected_lost_supply_days: float | None
    unmet_supplies: int
    limits: list[str]
    decided_by: str | None
    decided_at: datetime | None


class Advice(BaseModel):
    id: int
    kind: str
    severity: Literal["critical", "warning", "info"]
    message: str
    evidence: dict                    # the numbers and the rule behind the message
    site: str | None
    category: str | None
    road: str | None
    plan_id: int | None
    model_id: int | None
    model: str | None
    status: Literal["open", "accepted", "rejected"]
    created_at: datetime
    decided_by: str | None
    decided_at: datetime | None


PLAN = f"""SELECT p.id, p.plan_day, p.strategy, p.status, p.total_cost::float AS cost,
    (SELECT count(*) FROM plan_trip t WHERE t.plan_id = p.id) AS trips,
    (SELECT COALESCE(sum(load_kg), 0)::float / 1000 FROM v_trip_load t WHERE t.plan_id = p.id) AS tonnes,
    (p.params ->> 'expected_lost_supply_days')::float AS expected_lost_supply_days,
    (SELECT count(*) FROM plan_unmet x WHERE x.plan_id = p.id) AS unmet_supplies,
    COALESCE(p.params -> 'limits', '[]') AS limits, {WHO.format('p')}
    FROM plan p LEFT JOIN app_user u ON u.id = p.decided_by"""
ADVICE = f"""SELECT r.id, r.kind, r.severity, r.message, r.evidence, l.code AS site, c.code AS category, a.code || '-' || b.code AS road,
    r.plan_id, r.model_version_id AS model_id, m.algorithm AS model, r.status, r.created_at, {WHO.format('r')}
    FROM recommendation r LEFT JOIN location l ON l.id = r.location_id LEFT JOIN category c ON c.id = r.category_id
    LEFT JOIN route w ON w.id = r.route_id LEFT JOIN location a ON a.id = w.origin_id LEFT JOIN location b ON b.id = w.destination_id
    LEFT JOIN model_version m ON m.id = r.model_version_id LEFT JOIN app_user u ON u.id = r.decided_by"""


@router.get("/plans")
def plans(user: User, db: Db, all_days: bool = False) -> list[Plan]:
    """The plans of the newest day, cheapest first. `all_days` adds earlier ones."""
    return db.execute(PLAN + """ WHERE %s OR p.plan_day = (SELECT max(plan_day) FROM plan)
                      ORDER BY p.plan_day DESC, p.total_cost""", (all_days,)).fetchall()


@router.get("/plans/{plan_id}")
def plan(plan_id: int, user: User, db: Db) -> dict:
    """One plan with every truck, its route and its load."""
    row = db.execute(PLAN + " WHERE p.id = %s", (plan_id,)).fetchone()
    if row is None:
        raise HTTPException(404, "No such plan.")
    row["trips_detail"] = db.execute("""
        SELECT t.id, v.name AS vehicle, o.load_kg::float, o.capacity_kg::float, g.route, g.km,
            (SELECT json_agg(json_build_object('site', l.code, 'site_name', l.name, 'category', c.code, 'quantity', d.qty::float, 'unit', c.unit)
                ORDER BY l.code, c.id) FROM plan_delivery d JOIN location l ON l.id = d.location_id JOIN category c ON c.id = d.category_id
                WHERE d.trip_id = t.id) AS deliveries
        FROM plan_trip t JOIN vehicle_type v ON v.id = t.vehicle_type_id JOIN v_trip_load o ON o.trip_id = t.id
        JOIN LATERAL (SELECT (array_agg(a.code ORDER BY leg_no))[1:1] || array_agg(b.code ORDER BY leg_no) AS route, sum(r.distance_km)::float AS km
            FROM plan_trip_leg e JOIN route r ON r.id = e.route_id JOIN location a ON a.id = r.origin_id JOIN location b ON b.id = r.destination_id
            WHERE e.trip_id = t.id) g ON true
        WHERE t.plan_id = %s ORDER BY t.id""", (plan_id,)).fetchall()
    row["unmet"] = db.execute("""SELECT l.code AS site, l.name AS site_name, c.code AS category, x.qty::float AS quantity, c.unit FROM plan_unmet x
        JOIN location l ON l.id = x.location_id JOIN category c ON c.id = x.category_id WHERE x.plan_id = %s ORDER BY 1, c.id""", (plan_id,)).fetchall()
    return row


@router.post("/plans/{plan_id}/decision")
def decide_plan(plan_id: int, body: PlanDecision, planner: Planner, db: Db) -> Plan:
    """Approve or reject a plan. Only one plan per day can be approved. Nothing is sent automatically."""
    with db.transaction():
        day = db.execute("SELECT plan_day FROM plan WHERE id = %s", (plan_id,)).fetchone()
        if day is None:
            raise HTTPException(404, "No such plan.")
        # Lock all plans of the day in a fixed order, so two planners cannot approve two plans together.
        today = db.execute("SELECT id, status, plan_day = (SELECT max(plan_day) FROM plan) AS newest FROM plan WHERE plan_day = %s ORDER BY id FOR UPDATE",
                           (day["plan_day"],)).fetchall()
        mine = next((p for p in today if p["id"] == plan_id), None)
        if mine is None:
            raise HTTPException(404, "This plan was replaced by a newer one.")
        if mine["status"] != "proposed":
            raise HTTPException(409, f"This plan is already {mine['status']}.")
        if body.decision == "approved":
            if not mine["newest"]:
                raise HTTPException(409, "This plan is for an earlier day.")
            if any(p["status"] == "approved" for p in today):
                raise HTTPException(409, "Another plan for this day is already approved.")
        db.execute("UPDATE plan SET status = %s, decided_by = %s, decided_at = now() WHERE id = %s", (body.decision, planner["id"], plan_id))
        return db.execute(PLAN + " WHERE p.id = %s", (plan_id,)).fetchone()


@router.get("/recommendations")
def recommendations(user: User, db: Db, status: Literal["open", "accepted", "rejected"] | None = "open",
                    kind: Literal["shortage", "demand_rise", "capacity", "weather", "replenish"] | None = None,
                    severity: Literal["critical", "warning", "info"] | None = None, site: str | None = None) -> list[Advice]:
    """Alerts and advice, most serious first."""
    return db.execute(ADVICE + """ WHERE (%(status)s::text IS NULL OR r.status = %(status)s) AND (%(kind)s::text IS NULL OR r.kind = %(kind)s)
        AND (%(severity)s::text IS NULL OR r.severity = %(severity)s) AND (%(site)s::text IS NULL OR l.code = %(site)s)
        ORDER BY array_position(ARRAY['critical','warning','info'], r.severity), r.id""",
        {"status": status, "kind": kind, "severity": severity, "site": site}).fetchall()


@router.post("/recommendations/{advice_id}/decision")
def decide_advice(advice_id: int, body: AdviceDecision, planner: Planner, db: Db) -> Advice:
    with db.transaction():
        done = db.execute("""UPDATE recommendation SET status = %s, decided_by = %s, decided_at = now()
            WHERE id = %s AND status = 'open' RETURNING id""", (body.decision, planner["id"], advice_id)).fetchone()
        row = db.execute(ADVICE + " WHERE r.id = %s", (advice_id,)).fetchone()
        if row is None:
            raise HTTPException(404, "No such recommendation. It may have been replaced by a newer one.")
        if done is None:
            raise HTTPException(409, f"This recommendation is already {row['status']}.")
        return row
