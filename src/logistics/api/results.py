"""Model performance. Every number comes from saved test results or from the database."""
import json

from fastapi import APIRouter

from logistics.api.deps import Db, User
from logistics.api.replies import Comparisons, ModelVersion, Monitoring, Planning
from logistics.config import MODELS

router = APIRouter(prefix="/api/models", tags=["Model performance"])
WORSE = 1.25            # a month with an error 25% above the earlier months is flagged


def saved(name: str):
    return json.loads((MODELS / f"{name}.json").read_text())


@router.get("")
def versions(user: User, db: Db) -> list[ModelVersion]:
    """Every model version in use or kept for monitoring."""
    return db.execute("""SELECT id, task, algorithm, trained_at, train_start, train_end, is_active, params, metrics
                         FROM model_version ORDER BY task, id DESC""").fetchall()


@router.get("/comparison")
def comparison(user: User) -> Comparisons:
    """All forecasting models on the same splits. Error = WAPE of 7, 15 and 30-day totals; lower is better."""
    out = {}
    for name, kind in (("ours", "synthetic"), ("m5", "public")):
        chosen, test = saved(f"selection_{name}"), saved(f"test_{name}")
        out[name] = {"data_kind": kind, "winner": chosen["winner"], "chosen_by": chosen["rule"],
                     "models": [{"model": m, "validation": chosen["validation"][m]["mean"], "test": e} for m, e in sorted(test["test"].items(), key=lambda x: x[1])],
                     "gain_percent": {k: dict(zip(("mean", "low", "high"), v)) for k, v in test["gain_vs"].items()},
                     "winner_by_group": test["winner_total_wape"]}
    return out


@router.get("/planning")
def planning(user: User) -> Planning:
    """Shortage risk, road risk and the simulated comparison of delivery policies (synthetic data)."""
    return {"note": "Simulation on synthetic data. These numbers do not show real-world performance.",
            "policies": saved("policy_summary"), "shortage_risk": saved("risk_checks")["shortage"],
            "road_risk": saved("road_risk_test"), "weather_forecasts": saved("weather_policy_summary")}


@router.get("/monitoring")
def monitoring(user: User, db: Db) -> Monitoring:
    """Past daily forecasts against what was issued, by month. Stockout days are left out: they hide true demand."""
    rows = db.execute("""
        SELECT to_char(s.day, 'YYYY-MM') AS month, c.code AS category, count(*) AS days,
               (sum(abs(f.q50 - s.issued_qty)) / NULLIF(sum(s.issued_qty), 0))::float AS wape,
               (sum(f.q50 - s.issued_qty) / NULLIF(sum(s.issued_qty), 0))::float AS bias,
               avg((s.issued_qty BETWEEN f.q10 AND f.q90)::int)::float AS inside_range
        FROM forecast_daily f JOIN stock_daily s ON (s.location_id, s.category_id, s.day) = (f.location_id, f.category_id, f.target_day)
        JOIN category c ON c.id = f.category_id
        WHERE f.target_day <= f.made_on + 7 AND NOT s.is_stockout GROUP BY 1, 2, c.id ORDER BY c.id, 1""").fetchall()
    alerts = []
    for cat in dict.fromkeys(r["category"] for r in rows):
        mine = [r["wape"] for r in rows if r["category"] == cat and r["wape"] is not None]
        if len(mine) >= 3:
            before = sum(mine[:-1]) / len(mine[:-1])
            if mine[-1] > WORSE * before:
                alerts.append({"category": cat, "latest_wape": mine[-1], "earlier_wape": before})
    return {"horizon": "forecasts for 1 to 7 days ahead", "expected_inside_range": .8,
            "rule": f"alert when the newest month's error is more than {WORSE - 1:.0%} above the earlier average", "alerts": alerts, "months": rows}
