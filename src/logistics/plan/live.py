"""Read the latest records, then store road risks, shortage risks, three delivery plans and recommendations.

Run: uv run python -m logistics.plan.live
Plans are proposals. A named person must approve or reject them. Running this again replaces
open recommendations and undecided plans, and keeps decided ones.
"""
import json
from types import SimpleNamespace

import joblib
import numpy as np
import pandas as pd
from psycopg.types.json import Jsonb

from logistics.config import HORIZONS, MODELS, ROOT
from logistics.data import forecast, weather
from logistics.data.network import CATEGORIES, CATS, FLEET, FORWARD, REGIONAL, SITE, SITES, VEHICLES
from logistics.db import connect
from logistics.ml.panel import load_panel
from logistics.geo.impact import cut_off_by, describe, road_effect
from logistics.plan import road_risk
from logistics.plan.demand import Forecaster
from logistics.plan.optimizer import KG, solve
from logistics.plan.policies import Optimized
from logistics.plan.risk import reorder_quantity, stockout_probability
from logistics.plan.roads import KEY, ROAD_KEYS

NF, K = len(FORWARD), len(CATS)
UNIT = {c[0]: c[2] for c in CATEGORIES}
LEAD_DAYS = 4
ROAD_MODEL = MODELS / "road_risk_live.joblib"
WARN = .3                    # chance of closing that is worth a warning


def read_state(cur):
    """The position on the morning after the last recorded day."""
    def table(sql):
        rows = cur.execute(sql).fetchall()
        return pd.DataFrame(rows, columns=[c.name for c in cur.description])

    stock = table("""SELECT l.code AS site, c.code AS cat, s.day, s.issued_qty::float AS issued, s.is_stockout AS short,
        s.closing_qty::float AS closing FROM stock_daily s JOIN location l ON l.id = location_id
        JOIN category c ON c.id = category_id""")
    days = pd.DatetimeIndex(sorted(pd.to_datetime(stock.day.unique())))
    t, last = len(days), stock.day.max()
    order = pd.MultiIndex.from_product([FORWARD, CATS])

    def cube(col):
        wide = stock[stock.site.isin(FORWARD)].pivot(index="day", columns=["site", "cat"], values=col)
        return wide.sort_index()[order].to_numpy().reshape(t, NF, K)

    now = stock[stock.day == last].set_index(["site", "cat"]).closing
    moving = table("""SELECT l.code AS site, c.code AS cat, h.qty::float AS qty, h.expected_on FROM shipment h
        JOIN location l ON l.id = destination_id JOIN category c ON c.id = category_id WHERE arrived_on IS NULL""")
    arrivals = np.zeros((NF, K, 30))
    for r in moving[moving.site.isin(FORWARD)].itertuples():
        arrivals[FORWARD.index(r.site), CATS.index(r.cat), min(29, max(0, (r.expected_on - last).days - 1))] += r.qty
    road = table("""SELECT o.code AS a, d.code AS b, x.day, x.is_closed, x.delay_hours::float AS hours FROM route_status_daily x
        JOIN route r ON r.id = route_id JOIN location o ON o.id = origin_id JOIN location d ON d.id = destination_id""")
    road = road[[(a, b) in ROAD_KEYS for a, b in zip(road.a, road.b)]]
    closed = road.pivot(index="day", columns=["a", "b"], values="is_closed").sort_index()[ROAD_KEYS].to_numpy(bool)
    delay = road.pivot(index="day", columns=["a", "b"], values="hours").sort_index()[ROAD_KEYS].to_numpy(float)
    capacity = table("""SELECT l.code AS site, c.code AS cat, capacity_qty::float AS q FROM stock_policy
        JOIN location l ON l.id = location_id JOIN category c ON c.id = category_id""").set_index(["site", "cat"]).q
    all_days = pd.date_range(days[0], periods=t + 1, freq="D")
    table_closed = np.vstack([closed, closed[-1:]])      # until told otherwise, roads stay as last reported
    today = frozenset(k for k, c in zip(ROAD_KEYS, closed[-1]) if c)
    sim = SimpleNamespace(w=SimpleNamespace(days=all_days), closed={t: today}, n=t + 1,
                          capacity=capacity[order].to_numpy().reshape(NF, K), in_transit=lambda x, t: arrivals.sum(-1))
    state = SimpleNamespace(stock=now[order].to_numpy(float).reshape(NF, K) + arrivals[..., 0], issued=cube("issued"),
                            short=cube("short").astype(bool), depot={d: now[d][CATS].to_numpy(float) for d in REGIONAL})
    sim.in_transit = lambda x, t: arrivals[..., 1:].sum(-1)
    return sim, state, arrivals, table_closed, delay, t


def road_model(closed, delay, days, t):
    """Train the road model on all history. Without a weather forecast, use the version that needs none."""
    issued, origin = forecast.load(), "unavailable"
    issued = issued[issued.made_on < days[t] - pd.Timedelta(1, "D")]
    table, origin = forecast.for_plan(days[t].date())
    if table is not None:
        ahead = (table.day - days[t]).dt.days
        issued = pd.concat([issued, table.assign(offset=ahead + 1, made_on=days[t] - pd.Timedelta(1, "D"))])
    wx = road_risk.weather_for(days, weather.load(), issued)
    kind = json.loads(road_risk.CHOICE.read_text())["winner"] if table is not None else "none"
    return road_risk.RoadRisk(kind).fit(closed, np.vstack([delay, delay[-1:]]), wx, t - 1), wx, table, origin


def store_roads(cur, model, table, chance, hours, days, t, site, road):
    """Save the forecast that was used and the risk of every road, and return the model's id."""
    if table is not None:
        source = cur.execute("""INSERT INTO data_source (name, kind, url, licence, notes) VALUES
            ('Open-Meteo weather forecast', 'public', 'https://open-meteo.com', 'CC BY 4.0',
             'Forecasts for civilian towns in Colorado, USA, assigned to fictional sites')
            ON CONFLICT (name) DO UPDATE SET url = excluded.url RETURNING id""").fetchone()[0]
        cur.execute("DELETE FROM weather_forecast WHERE made_on = %s", (table.made_on.iloc[0].date(),))
        cur.executemany("INSERT INTO weather_forecast VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s)",
                        [(site[r.site], r.made_on.date(), r.day.date(), *(float(getattr(r, c)) for c in forecast.VALUES), source)
                         for r in table.itertuples()])
    cur.execute("UPDATE model_version SET is_active = false WHERE task = 'route_risk'")
    old = """(SELECT id FROM model_version m WHERE task = 'route_risk'
              AND NOT EXISTS (SELECT FROM recommendation r WHERE r.model_version_id = m.id))"""
    cur.execute(f"DELETE FROM route_risk WHERE model_version_id IN {old}")
    cur.execute(f"DELETE FROM model_version WHERE id IN {old}")
    joblib.dump(model, ROAD_MODEL)
    tested = json.loads(road_risk.TESTED.read_text())["result"]
    model_id = cur.execute("""INSERT INTO model_version (task, algorithm, train_start, train_end, params, metrics,
        artifact_path, is_active) VALUES ('route_risk', 'logistic and linear regression', %s, %s, %s, %s, %s, true) RETURNING id""",
        (days[0].date(), days[t - 1].date(), Jsonb({"weather": model.kind}), Jsonb(tested.get(model.kind, {})),
         str(ROAD_MODEL.relative_to(ROOT)))).fetchone()[0]
    cur.executemany("INSERT INTO route_risk VALUES (%s,%s,%s,%s,%s,%s)",
                    [(model_id, i, days[t - 1].date(), (days[t] + pd.Timedelta(a + 1, "D")).date(),
                      round(float(chance[a, ROAD_KEYS.index(KEY[pair])]), 4), round(float(hours[a, ROAD_KEYS.index(KEY[pair])]), 2))
                     for pair, i in road.items() for a in range(len(chance))])
    return model_id


def covered(plan):
    out = np.zeros((NF, K))
    for trip in plan:
        for s, q in trip.load.items():
            out[FORWARD.index(s)] += q
    return out


def limits(plan, state, today):
    """Which real-world limits shaped this plan."""
    out = []
    for d in REGIONAL:
        mine = [p for p in plan if p.tour.depot == d]
        used = np.bincount([p.vehicle for p in mine], minlength=len(VEHICLES))
        full = [VEHICLES[v][0].split()[0].lower() for v in range(len(VEHICLES)) if used[v] == FLEET[d][v]]
        if full:
            out.append(f"{SITE[d].name}: every {' and '.join(full)} truck is in use")
        sent = sum((q for p in mine for q in p.load.values()), np.zeros(K))
        empty = [CATS[c] for c in range(K) if sent[c] > 0 and state.depot[d][c] - sent[c] < 1]
        if empty:
            out.append(f"{SITE[d].name}: all {', '.join(empty)} stock is used")
    if today:
        out.append("Closed roads: " + ", ".join(f"{SITE[a].name}-{SITE[b].name}" for a, b in sorted(today)))
    return out


def main():
    with connect() as conn, conn.cursor() as cur:
        run(cur)


def run(cur):
    tuned = json.loads((MODELS / "policy_tuning.json").read_text())["chosen"]["full"]
    quality = json.loads((MODELS / "risk_checks.json").read_text())["shortage"]
    live = cur.execute("""SELECT id, artifact_path, train_start, train_end FROM model_version
                          WHERE task = 'demand' AND is_active""").fetchone()
    if live is None:
        raise SystemExit("No live demand model. Run logistics.ml.finalize first.")
    demand_id, artifact, train_start, train_end = live
    sim, x, arrivals, closed, delay, t = read_state(cur)
    plan_day = sim.w.days[t].date()
    panel = load_panel("ours", "impute", "final", include_test=True)
    roads, wx, table, origin = road_model(closed, delay, sim.w.days, t)
    policy = Optimized(Forecaster(panel, joblib.load(ROOT / artifact)), roads, None, weather=wx, **tuned)
    policy.table = closed
    f, daily, segments, credit, room, reach = policy.prepare(sim, x, t)

    site = dict(cur.execute("SELECT code, id FROM location").fetchall())
    cat = dict(cur.execute("SELECT code, id FROM category").fetchall())
    vehicle = dict(cur.execute("SELECT name, id FROM vehicle_type").fetchall())
    road = {(a, b): i for a, b, i in cur.execute("""SELECT o.code, d.code, r.id FROM route r
        JOIN location o ON o.id = origin_id JOIN location d ON d.id = destination_id""").fetchall()}
    chance, hours = roads.closure(closed, wx, t), roads.delay(closed, wx, t)
    decided = cur.execute("SELECT count(*) FROM plan WHERE plan_day = %s AND status <> 'proposed'", (plan_day,)).fetchone()[0]
    cur.execute("DELETE FROM recommendation WHERE status = 'open'")
    cur.execute("""DELETE FROM plan p WHERE status = 'proposed'
        AND NOT EXISTS (SELECT FROM recommendation r WHERE r.plan_id = p.id)
        AND NOT EXISTS (SELECT FROM shipment s WHERE s.plan_id = p.id)""")

    road_id = store_roads(cur, roads, table, chance, hours, sim.w.days, t, site, road)

    # 1. Shortage risk if nothing more is sent
    later = arrivals.copy()
    later[..., 0] = 0                                    # today's arrivals are already in x.stock
    risk = stockout_probability(x.stock, later, f)
    order = reorder_quantity(x.stock, later.sum(-1), f, LEAD_DAYS, sim.capacity)
    cur.execute("UPDATE model_version SET is_active = false WHERE task = 'stockout'")
    old = """(SELECT id FROM model_version m WHERE task = 'stockout'
              AND NOT EXISTS (SELECT FROM recommendation r WHERE r.model_version_id = m.id))"""
    cur.execute(f"DELETE FROM stockout_risk WHERE model_version_id IN {old}")
    cur.execute(f"DELETE FROM model_version WHERE id IN {old}")
    risk_id = cur.execute("""INSERT INTO model_version (task, algorithm, train_start, train_end, params, metrics,
        artifact_path, is_active) VALUES ('stockout', 'forecast error distribution', %s, %s, %s, %s, %s, true) RETURNING id""",
        (train_start, train_end, Jsonb({"demand_model": demand_id, "service_level": .95, "lead_days": LEAD_DAYS}),
         Jsonb(quality), artifact)).fetchone()[0]
    made_on = sim.w.days[t - 1].date()
    cur.executemany("INSERT INTO stockout_risk VALUES (%s,%s,%s,%s,%s,%s,%s)",
                    [(risk_id, site[s], cat[c], made_on, n, round(float(risk[n][i, j]), 4), float(order[n][i, j]))
                     for i, s in enumerate(FORWARD) for j, c in enumerate(CATS) for n in HORIZONS])

    # 2. Three plans
    plans, ids = {}, {}
    for name, factor in (("lowest_cost", .1), ("balanced", 1), ("lowest_risk", 10)):
        penalty = tuned["penalty"] * factor
        plan = solve(REGIONAL, FLEET, sim.closed[t], x.depot, segments, credit, room, daily, penalty, seconds=20)
        sent = covered(plan)
        likely = np.array([[sum(w for w, p in zip(*segments[i, j]) if p >= .5) for j in range(K)] for i in range(NF)])
        unmet = np.floor(np.maximum(0, likely - sent))
        plans[name] = plan, sent, unmet
        left = sum(float((w - np.clip(sent[i, j] - np.concatenate([[0], np.cumsum(w)[:-1]]), 0, w)) @ p) / daily[i, j]
                   for (i, j), (w, p) in segments.items())
        ids[name] = cur.execute("""INSERT INTO plan (plan_day, strategy, total_cost, params) VALUES (%s,%s,%s,%s) RETURNING id""",
            (plan_day, name, round(sum(p.cost for p in plan), 2), Jsonb({
                "shortage_penalty": penalty, "expected_lost_supply_days": round(left, 2), "demand_model": demand_id,
                "tonnes": round(sum(p.kg for p in plan) / 1000, 1), "limits": limits(plan, x, sim.closed[t]),
                "unmet_means": "more likely needed than not before the next delivery, but not sent"}))).fetchone()[0]
        for p in plan:
            trip = cur.execute("INSERT INTO plan_trip (plan_id, vehicle_type_id) VALUES (%s,%s) RETURNING id",
                               (ids[name], vehicle[VEHICLES[p.vehicle][0]])).fetchone()[0]
            cur.executemany("INSERT INTO plan_trip_leg VALUES (%s,%s,%s)", [(trip, n + 1, road[e]) for n, e in enumerate(p.tour.legs)])
            cur.executemany("INSERT INTO plan_delivery VALUES (%s,%s,%s,%s)",
                            [(trip, site[s], cat[CATS[c]], float(q[c])) for s, q in p.load.items() for c in np.flatnonzero(q)])
        cur.executemany("INSERT INTO plan_unmet VALUES (%s,%s,%s,%s)",
                        [(ids[name], site[FORWARD[i]], cat[CATS[j]], float(unmet[i, j])) for i, j in zip(*np.nonzero(unmet))])
        print(f"{name:12} plan {ids[name]}: {len(plan)} trips, {sum(p.kg for p in plan) / 1000:.1f} t, "
              f"cost {sum(p.cost for p in plan):,.0f}, expected supply days lost {left:.2f}, limits {limits(plan, x, sim.closed[t])}")

    # 3. Recommendations, each with the numbers behind it
    plan, sent, unmet = plans["balanced"]
    recs = []
    for i, s in enumerate(FORWARD):
        for j, c in enumerate(CATS):
            p7, name, unit = float(risk[7][i, j]), SITE[s].name, UNIT[c]
            facts = {"on_hand": float(x.stock[i, j]), "in_transit": float(later[i, j].sum()), "unit": unit,
                     "forecast_7_days": round(float(f[i, j, :7].sum()), 1), "days_of_supply": round(float(x.stock[i, j] / daily[i, j]), 1)}
            if p7 >= .5:
                recs.append(("shortage", "critical" if p7 >= .8 else "warning",
                    f"{name}: {c} has a {p7:.0%} chance of running out within 7 days if nothing more is sent.",
                    facts | {"probability_7_days": round(p7, 3), "rule": "probability of 50% or more; critical from 80%"}, s, c, None, risk_id))
            if sent[i, j] > 0 and p7 >= .5:
                recs.append(("replenish", "warning", f"Send {sent[i, j]:,.0f} {unit} of {c} to {name}.",
                    facts | {"planned_quantity": float(sent[i, j]), "quantity_for_7_days_at_95_percent": float(order[7][i, j]),
                             "rule": "quantity chosen by the balanced plan"}, s, c, ids["balanced"], demand_id))
            usual = x.issued[t - 28:t, i, j][~x.short[t - 28:t, i, j]]
            if c in ("fuel", "water", "rations") and len(usual) >= 14 and f[i, j, :7].mean() > 1.15 * usual.mean():
                recs.append(("demand_rise", "info", f"{name}: {c} demand is expected to be {f[i, j, :7].mean() / usual.mean() - 1:.0%} "
                    "above the last 4 weeks.", facts | {"usual_per_day": round(float(usual.mean()), 1),
                    "forecast_per_day": round(float(f[i, j, :7].mean()), 1), "rule": "forecast more than 15% above usual"}, s, c, None, demand_id))
    shut = limits(plan, x, frozenset())
    if shut:
        recs.append(("capacity", "warning" if unmet.any() else "info", "Transport or depot stock limits shape this plan. " + "; ".join(shut) + ".",
            {"limits": shut, "tonnes_planned": round(sum(p.kg for p in plan) / 1000, 1),
             "likely_needs_not_sent": int((unmet > 0).sum()), "rule": "a vehicle type or depot supply is fully used"}, None, None, ids["balanced"], None))
    for k, pair in enumerate(ROAD_KEYS):
        ahead = int(np.argmax(chance[:3, k]))              # the worst of the next three days
        p, when = float(chance[ahead, k]), sim.w.days[t] + pd.Timedelta(ahead + 1, "D")
        if not closed[t, k] and p < WARN:
            continue
        name = f"Road {SITE[pair[0]].name}-{SITE[pair[1]].name}"
        text = f"{name} was closed at the last report." if closed[t, k] else f"{name} has a {p:.0%} chance of being closed on {when:%d %b}."
        effect = cut_off_by(pair, sim.closed[t])
        facts = {"closed_at_last_report": bool(closed[t, k]), "highest_chance_next_3_days": round(p, 3), "on_day": str(when.date()),
                 "expected_delay_hours_if_open": round(float(hours[ahead, k]), 1), "snow_last_3_days_cm": round(float(wx.snow3[t - 1, k]), 1),
                 "sites_affected": effect, "weather_forecast": origin,
                 "rule": f"closed now, or at least {WARN:.0%} chance of being closed in the next 3 days"}
        if table is not None:
            facts["forecast_snow_next_3_days_cm"] = round(float(wx.next["snow_cm"][t, 1:4, k].sum()), 1)
        recs.append(("weather", "critical" if any(e["cut_off"] for e in effect) else "warning", f"{text} {road_effect(pair, sim.closed[t])}",
                     facts, None, None, None, road_id, pair))
    # Several roads can close together, and then a detour may be lost as well.
    likely = [k for i, k in enumerate(ROAD_KEYS) if closed[t, i] or chance[:3, i].max() >= .5]
    together = cut_off_by(likely) if len(likely) > 1 else []
    if together:
        recs.append(("weather", "critical" if any(e["cut_off"] for e in together) else "warning",
                     f"{len(likely)} roads are closed or likely to close within 3 days. If all are closed together: {describe(together)}",
                     {"roads": ["-".join(k) for k in likely], "sites_affected": together, "weather_forecast": origin,
                      "rule": "closed now, or at least 50% chance of being closed in the next 3 days"}, None, None, None, road_id))
    for r in recs:
        kind, level, text, evidence, s, c, plan_id, model_id, *pair = r
        cur.execute("""INSERT INTO recommendation (kind, severity, message, evidence, location_id, category_id, route_id,
            plan_id, model_version_id) VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s)""",
            (kind, level, text, Jsonb(evidence), site.get(s), cat.get(c), road[pair[0]] if pair else None, plan_id, model_id))
    print(f"Weather forecast: {origin}. Road model: {roads.kind}. Highest closure chance in 3 days: {chance[:3].max():.0%}")
    print(f"{plan_day}: {len(recs)} recommendations, {int((risk[7] >= .5).sum())} of {NF * K} supplies at risk within 7 days"
          + (f"; {decided} decided plan(s) for this day were kept" if decided else ""))


if __name__ == "__main__":
    main()
