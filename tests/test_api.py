"""API tests on the project database. Everything runs in one transaction that is rolled back."""
import json
import time
from datetime import datetime, timedelta, timezone

import jwt
import pytest
from fastapi.encoders import jsonable_encoder
from fastapi.testclient import TestClient
from psycopg.rows import dict_row

from logistics.api import auth, data, decisions, deps, jobs, results
from logistics.api.main import app
from logistics.db import connect

PASSWORD = "correct horse battery"


@pytest.fixture
def db():
    conn = connect()
    conn.row_factory = dict_row
    yield conn
    conn.rollback()
    conn.close()


@pytest.fixture
def api(db):
    app.dependency_overrides[deps.database] = lambda: db
    auth.throttle.failed.clear()
    with TestClient(app) as client:
        client.ids = {r: auth.create(db, f"test-{r}@example.com", PASSWORD, r)["id"] for r in ("planner", "viewer", "admin")}
        yield client
    app.dependency_overrides.clear()


def login(api, role, password=PASSWORD):
    r = api.post("/api/auth/login", data={"username": f"Test-{role}@example.com", "password": password})
    assert r.status_code == 200, r.text
    return {"Authorization": f"Bearer {r.json()['access_token']}"}


# ---------- Access ----------
OPEN = {("/api/health", "get"), ("/api/auth/login", "post")}


def test_every_endpoint_needs_a_login(api):
    """Reads the endpoint list itself, so a new endpoint cannot be forgotten."""
    checked = 0
    for path, methods in app.openapi()["paths"].items():
        for method in methods:
            if (path, method) not in OPEN:
                url = path.replace("{site}", "F1").replace("{category}", "fuel").replace("{plan_id}", "1").replace("{advice_id}", "1").replace("{user_id}", "1")
                assert api.request(method, url).status_code == 401, path
                checked += 1
    assert checked >= 20


@pytest.mark.parametrize("role,allowed", [("viewer", set()), ("planner", {"decide", "plan"}), ("admin", {"users", "retrain"})])
def test_roles(api, monkeypatch, role, allowed):
    monkeypatch.setattr(jobs, "_start", lambda kind, user: jobs.Job(kind=kind, status="running", started_by="x", started_at=datetime.now(timezone.utc)))
    who = login(api, role)
    plan = api.get("/api/plans", headers=who).json()[0]["id"]
    advice = api.get("/api/recommendations", headers=who).json()[0]["id"]
    calls = {"decide": [("post", f"/api/plans/{plan}/decision", {"decision": "rejected"}), ("post", f"/api/recommendations/{advice}/decision", {"decision": "rejected"})],
             "plan": [("post", "/api/jobs/plan", None)], "retrain": [("post", "/api/jobs/retrain", None)],
             "users": [("get", "/api/users", None), ("post", "/api/users", {"email": "n@example.com", "password": PASSWORD, "role": "viewer"}),
                       ("patch", f"/api/users/{api.ids['viewer']}", {"is_active": True})]}
    for name, group in calls.items():
        for method, url, body in group:
            code = api.request(method, url, json=body, headers=who).status_code
            assert (code in (200, 201, 202)) if name in allowed else code == 403, (role, url, code)


def test_wrong_logins_look_the_same_and_are_limited(api):
    def attempt(name, password):
        r = api.post("/api/auth/login", data={"username": name, "password": password})
        return r.status_code, r.json()

    assert attempt("test-viewer@example.com", "wrong") == attempt("nobody@example.com", "wrong")
    codes = [attempt("test-viewer@example.com", "wrong")[0] for _ in range(5)]
    assert codes == [401, 401, 401, 401, 429]
    assert attempt("test-viewer@example.com", PASSWORD)[0] == 429       # even the right password must wait
    login(api, "planner")                                               # other users are not affected


def test_bad_tokens_are_refused(api):
    good = login(api, "admin")["Authorization"].split()[1]
    claims = jwt.decode(good, options={"verify_signature": False})
    old = {**claims, "exp": datetime.now(timezone.utc) - timedelta(seconds=5)}
    for token in (good[:-4] + "AAAA", jwt.encode(claims, "x" * 40, "HS256"), jwt.encode(claims, None, "none"),
                  jwt.encode(old, deps.secret(), "HS256"), jwt.encode({"sub": claims["sub"]}, deps.secret(), "HS256"), "rubbish"):
        assert api.get("/api/auth/me", headers={"Authorization": f"Bearer {token}"}).status_code == 401


def test_account_changes_apply_at_once(api):
    boss, planner, viewer = login(api, "admin"), login(api, "planner"), login(api, "viewer")
    ids = api.ids
    assert api.patch(f"/api/users/{ids['planner']}", json={"role": "viewer"}, headers=boss).json()["role"] == "viewer"
    assert api.post("/api/jobs/plan", headers=planner).status_code == 403
    api.patch(f"/api/users/{ids['viewer']}", json={"is_active": False}, headers=boss)
    assert api.get("/api/auth/me", headers=viewer).status_code == 401
    api.patch(f"/api/users/{ids['planner']}", json={"password": "another long one"}, headers=boss)
    assert api.get("/api/auth/me", headers=planner).status_code == 401  # a new password ends old sessions
    assert api.patch(f"/api/users/{ids['admin']}", json={"role": "viewer"}, headers=boss).status_code == 409


def test_passwords_are_never_shown_or_stored(api, db):
    boss = login(api, "admin")
    r = api.post("/api/users", json={"email": "x@example.com", "password": "short", "role": "viewer"}, headers=boss)
    assert r.status_code == 422 and "short" not in r.text.replace("too_short", "").replace("too short", "")
    assert api.post("/api/users", json={"email": "TEST-viewer@example.com", "password": PASSWORD, "role": "viewer"}, headers=boss).status_code == 409
    assert "hash" not in api.get("/api/users", headers=boss).text
    stored = db.execute("SELECT password_hash FROM app_user WHERE id = %s", (api.ids["viewer"],)).fetchone()["password_hash"]
    assert stored.startswith("$argon2id$") and PASSWORD not in stored


# ---------- Data ----------
def test_inventory_matches_the_database(api, db):
    who = login(api, "viewer")
    rows = api.get("/api/inventory", headers=who).json()
    assert len(rows) == 60 and {r["data_kind"] for r in rows} == {"synthetic"}
    r = next(r for r in rows if (r["site"], r["category"]) == ("F6", "fuel"))
    real = db.execute("""SELECT closing_qty::float AS q FROM stock_daily s JOIN location l ON l.id = location_id JOIN category c ON c.id = category_id
                         WHERE l.code = 'F6' AND c.code = 'fuel' ORDER BY day DESC LIMIT 1""").fetchone()["q"]
    assert r["on_hand"] == real and r["days_of_supply"] == pytest.approx(real / r["average_daily_use"], abs=.06)
    top = api.get("/api/summary", headers=who).json()
    assert top["supplies"] == 48 and top["supplies_critical"] == len(api.get("/api/inventory?level=critical", headers=who).json())
    assert len(api.get("/api/inventory?site=F1", headers=who).json()) == 6
    assert api.get("/api/inventory?level=bad", headers=who).status_code == 422


def test_forecast(api):
    who = login(api, "viewer")
    f = api.get("/api/forecasts/F6/fuel?history_days=10", headers=who).json()
    assert len(f["history"]) == 10 and f["history"][-1]["day"] == f["made_on"] < f["daily"][0]["day"]
    assert len(f["daily"]) == 30 and [t["days"] for t in f["totals"]] == [7, 15, 30]
    assert all(0 <= d["low"] <= d["middle"] <= d["high"] for d in f["daily"] + f["totals"])
    assert api.get("/api/forecasts/R1/fuel", headers=who).status_code == 404
    assert api.get("/api/forecasts/F6/gold", headers=who).status_code == 404


def test_map_weather_and_what_if(api):
    who = login(api, "viewer")
    m = api.get("/api/map", headers=who).json()
    assert len(m["sites"]["features"]) == 11 and len(m["roads"]["features"]) == 19 and [t["strategy"] for t in m["trips"]] == ["lowest_cost", "balanced", "lowest_risk"]
    w = api.get("/api/weather", headers=who).json()
    assert len(w["sites"]) == 11 * 7 and len(w["roads"]) == 19 * 7 and "Open-Meteo" in w["credit"]
    assert "Eskhollow needs a detour" in api.get("/api/what-if/roads?closed=R1-F2", headers=who).json()["message"]
    assert "Brackmoor" in api.get("/api/what-if/roads?closed=C0-R1", headers=who).json()["message"]
    assert api.get("/api/what-if/roads?closed=X-Y", headers=who).status_code == 422


def test_map_can_show_one_chosen_plan(api, db):
    """After new plans are calculated, an approved plan must still be reachable on the map."""
    who = login(api, "planner")
    old = api.get("/api/plans", headers=who).json()[0]
    api.post(f"/api/plans/{old['id']}/decision", json={"decision": "approved"}, headers=who)
    new = db.execute("INSERT INTO plan (plan_day, strategy, total_cost) VALUES (%s, %s, 1) RETURNING id", (old["plan_day"], old["strategy"])).fetchone()["id"]
    usual = {t["strategy"]: t["plan_id"] for t in api.get("/api/map", headers=who).json()["trips"]}
    assert usual[old["strategy"]] == new
    chosen = api.get(f"/api/map?plan_id={old['id']}", headers=who).json()
    assert [(t["plan_id"], t["status"], len(t["features"])) for t in chosen["trips"]] == [(old["id"], "approved", old["trips"])]
    assert len(chosen["sites"]["features"]) == 11
    assert api.get("/api/map?plan_id=999999999", headers=who).status_code == 404
    assert api.get("/api/map?plan_id=x", headers=who).status_code == 422


def test_reply_types_lose_nothing(api, db):
    """Compare each typed reply with the raw answer of its function."""
    who, plan = login(api, "viewer"), db.execute("SELECT max(id) AS i FROM plan").fetchone()["i"]
    raw = {"/api/meta": data.meta({}, db), "/api/summary": data.summary({}, db), "/api/inventory": data.inventory({}, db),
           "/api/map": data.map_layers({}, db), "/api/weather": data.weather({}, db), "/api/plans": decisions.plans({}, db),
           "/api/what-if/roads?closed=R1-F2&closed=C0-R1": data.what_if({}, ["R1-F2", "C0-R1"]),
           f"/api/plans/{plan}": decisions.plan(plan, {}, db), "/api/recommendations": decisions.recommendations({}, db),
           "/api/models": results.versions({}, db), "/api/models/comparison": results.comparison({}),
           "/api/models/planning": results.planning({}), "/api/models/monitoring": results.monitoring({}, db)}
    for url, answer in raw.items():
        same_clock = json.dumps(jsonable_encoder(answer)).replace("+00:00", "Z")      # two spellings of UTC
        assert api.get(url, headers=who).json() == json.loads(same_clock), url


def test_every_reply_has_an_exact_type():
    """The web interface is generated from this description, so "some object" is not enough."""
    for path, methods in app.openapi()["paths"].items():
        for method, about in methods.items():
            good = next(v for k, v in about["responses"].items() if k.startswith("2"))
            assert "$ref" in str(good["content"]["application/json"]["schema"]), (method, path)


def test_model_pages(api):
    who = login(api, "viewer")
    c = api.get("/api/models/comparison", headers=who).json()
    assert {len(c[k]["models"]) for k in c} == {8} and (c["ours"]["data_kind"], c["m5"]["data_kind"]) == ("synthetic", "public")
    assert sum(v["is_active"] for v in api.get("/api/models", headers=who).json()) == 3
    p = api.get("/api/models/planning", headers=who).json()
    assert "synthetic" in p["note"] and p["policies"]["average"]["full"]["stockout_days"] < p["policies"]["average"]["rule"]["stockout_days"]
    months = api.get("/api/models/monitoring", headers=who).json()["months"]
    assert len(months) == 36 and all(0 < m["wape"] < 1 and 0 <= m["inside_range"] <= 1 for m in months)


# ---------- Decisions ----------
def test_only_one_plan_per_day_can_be_approved(api):
    who = login(api, "planner")
    first, second, third = (p["id"] for p in api.get("/api/plans", headers=who).json())

    def decide(i, d):
        return api.post(f"/api/plans/{i}/decision", json={"decision": d}, headers=who)

    done = decide(first, "approved").json()
    assert done["status"] == "approved" and done["decided_by"] == "test-planner@example.com" and done["decided_at"]
    assert decide(first, "rejected").status_code == 409 and decide(second, "approved").status_code == 409
    assert decide(third, "rejected").json()["status"] == "rejected"
    assert decide(10**9, "approved").status_code == 404 and decide(second, "maybe").status_code == 422
    assert api.get("/api/summary", headers=who).json()["plan_approved"] is True


def test_plan_detail_adds_up(api):
    who = login(api, "viewer")
    for p in api.get("/api/plans", headers=who).json():
        d = api.get(f"/api/plans/{p['id']}", headers=who).json()
        assert len(d["trips_detail"]) == p["trips"] and sum(t["load_kg"] for t in d["trips_detail"]) == pytest.approx(1000 * p["tonnes"])
        for t in d["trips_detail"]:
            assert t["route"][0] == t["route"][-1] and {x["site"] for x in t["deliveries"]} <= set(t["route"]) and t["load_kg"] <= t["capacity_kg"]


def test_recommendations(api):
    who = login(api, "planner")
    rows = api.get("/api/recommendations", headers=who).json()
    assert rows and all(r["evidence"].get("rule") for r in rows) and rows[0]["severity"] == "critical"
    url = f"/api/recommendations/{rows[0]['id']}/decision"
    assert api.post(url, json={"decision": "accepted"}, headers=who).json()["decided_by"] == "test-planner@example.com"
    assert api.post(url, json={"decision": "rejected"}, headers=who).status_code == 409
    assert len(api.get("/api/recommendations", headers=who).json()) == len(rows) - 1


# ---------- Jobs ----------
@pytest.mark.parametrize("code,status", [("print('all good')", "done"), ("raise SystemExit('secret detail')", "failed")])
def test_jobs_report_success_and_failure(monkeypatch, tmp_path, code, status):
    (tmp_path / "fakejob.py").write_text("import time; time.sleep(.5)\n" + code)
    monkeypatch.setitem(jobs.STEPS, "plan", ["fakejob"])
    monkeypatch.setattr(jobs, "ROOT", tmp_path)
    monkeypatch.setattr(jobs, "_latest", None)
    assert jobs._start("plan", {"email": "a@example.com"}).status == "running"
    with pytest.raises(jobs.HTTPException) as e:
        jobs._start("retrain", {"email": "b@example.com"})
    assert e.value.status_code == 409
    for _ in range(100):
        if jobs.latest({}).status != "running":
            break
        time.sleep(.1)
    end = jobs.latest({})
    assert end.status == status and end.finished_at and "secret" not in end.message
