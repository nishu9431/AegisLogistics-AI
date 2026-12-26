"""Tune policies on development worlds, then compare them once on new worlds.

Run: uv run python -m logistics.plan.experiment tune     (Jul-Dec 2024, seeds 101-103)
     uv run python -m logistics.plan.experiment test     (all of 2025, seeds 201-210)
     uv run python -m logistics.plan.experiment weather  (Phase 8: do weather forecasts help? seeds 301-310)
"""
import json
import os
import sys
import time
from functools import lru_cache
from multiprocessing import get_context

import numpy as np

from logistics.config import MODELS

SCORE = 2000.0          # cost of losing one day of supply of one category at one site
STAGES = {
    # model trained up to, first day, last day, seeds
    "tune": ("val1", "2024-06-30", "2024-12-31", (101, 102, 103)),
    "test": ("val2", "2024-12-31", "2025-12-31", tuple(range(201, 211))),
    "weather": ("val2", "2024-12-31", "2025-12-31", tuple(range(301, 311))),
}
TUNED, RESULT = MODELS / "policy_tuning.json", MODELS / "policy_test.json"
WEATHER_RESULT = MODELS / "weather_policy_test.json"


@lru_cache(maxsize=1)
def tools(stage):
    """Models trained on the main world (seed 42), on days before the simulated period only."""
    from logistics.config import SEED
    from logistics.data import simulate, weather
    from logistics.ml.models import train
    from logistics.ml.panel import load_panel
    from logistics.ml.select import settings_for
    from logistics.plan import closures

    period, cut_day, end_day, _ = STAGES[stage]
    w = weather.load()
    p = load_panel("ours", "impute", period, include_test=True)
    cut = p.position(cut_day)
    blend = train(p, cut, "ours", "blend", settings_for("ours", "blend"), jobs=1)
    blend["parts"]["xgboost"].set_params(n_jobs=1)
    main, snow3 = simulate.make_world(w, SEED), closures.road_snow(w)
    roads = closures.train(closures.closed_table(main), snow3, main.days, cut)
    return w, p, blend, roads, snow3, cut + 1, p.position(end_day) + 1


@lru_cache(maxsize=1)
def weather_roads(stage):
    """The Phase 8 road model, trained on the main world up to the start of the simulated period."""
    from logistics.plan.road_risk import CHOICE, RoadRisk, main_world

    closed, delay, wx = main_world()
    winner = json.loads(CHOICE.read_text())["winner"]
    return RoadRisk(winner).fit(closed, delay, wx, tools(stage)[5] - 1), wx


@lru_cache(maxsize=1)
def world(stage, seed):
    """A new world, with its history up to the start already run under the simple rule."""
    from logistics.data import simulate
    from logistics.plan.policies import ReorderRule
    from logistics.plan.simulation import Simulation

    w, *_, begin, _ = tools(stage)
    sim = Simulation(simulate.make_world(w, seed), seed)
    return sim, sim.run(ReorderRule(), 0, begin, sim.start())[0]


def job(task):
    stage, seed, name, settings = task
    from logistics.plan.demand import Forecaster
    from logistics.plan.policies import Optimized, ReorderRule

    began = time.time()
    _, p, blend, roads, snow3, begin, end = tools(stage)
    sim, state = world(stage, seed)
    if name == "rule":
        policy = ReorderRule(**settings)
    else:
        model, extra = settings.get("model", "blend"), {}
        if name == "with_forecast":
            roads, extra["weather"] = weather_roads(stage)
        policy = Optimized(Forecaster(p, blend if model == "blend" else model), roads, snow3, **settings, **extra)
    _, r = sim.run(policy, begin, end, state)
    r["score"] = r["cost"] + SCORE * r["lost_supply_days"]
    return {"name": name, "seed": seed, "settings": settings, "seconds": round(time.time() - began), **r}


def run_all(tasks, workers=4):
    os.environ["OMP_NUM_THREADS"] = "1"
    out = []
    with get_context("spawn").Pool(workers) as pool:
        for r in pool.imap_unordered(job, sorted(tasks, key=lambda t: (t[1], t[2]))):
            out.append(r)
            print(f"{r['name']:12} seed {r['seed']} {r['settings']} score {r['score']:,.0f} cost {r['cost']:,.0f} "
                  f"stockouts {r['stockout_pct']:.2f}% lost {r['lost_supply_days']:.0f} ({r['seconds']}s)", flush=True)
    return out


def best_of(results, name):
    groups = {}
    for r in results:
        if r["name"] == name:
            groups.setdefault(json.dumps(r["settings"], sort_keys=True), []).append(r["score"])
    return json.loads(min(groups, key=lambda k: np.mean(groups[k])))


def tune():
    """Results already in the tuning file are reused, so the lists below can be widened later."""
    stage, seeds = "tune", STAGES["tune"][3]
    results = json.loads(TUNED.read_text())["results"] if TUNED.exists() else []

    def add(tasks):
        done = {(r["seed"], r["name"], json.dumps(r["settings"], sort_keys=True)) for r in results}
        todo = [t for t in tasks if (t[1], t[2], json.dumps(t[3], sort_keys=True)) not in done]
        if todo:
            results.extend(run_all(todo))

    rule = [(a, b) for a in (2, 4, 6, 8) for b in (4, 8, 12)] + [(8, 2), (10, 2), (10, 4), (12, 2), (12, 4)]
    full = [(a, b) for a in (2000, 4000) for b in (.5, .8, 1.0)] + [(a, b) for a in (8000, 16000) for b in (1.0, 1.5)]
    add([(stage, s, "rule", {"safety": a, "cover": b}) for s in seeds for a, b in rule]
        + [(stage, s, "full", {"penalty": a, "later": b}) for s in seeds for a, b in full])
    later = {"later": best_of(results, "full")["later"]}
    one = [(4000, m) for m in (1.0, 1.2, 1.4, 1.7, 2.0, 2.4)] + [(8000, m) for m in (1.7, 2.0, 2.4)]
    add([(stage, s, "one_number", later | {"ranges": False, "margin": m, "penalty": a}) for s in seeds for a, m in one]
        + [(stage, s, name, later | extra | {"penalty": a}) for s in seeds for a in (2000, 4000, 8000, 16000)
           for name, extra in (("no_road_risk", {"road_risk": False}), ("simple_forecast", {"model": "average28"}))])
    chosen = {n: best_of(results, n) for n in ("rule", "full", "one_number", "no_road_risk", "simple_forecast")}
    TUNED.write_text(json.dumps({"chosen": chosen, "results": results}, indent=1))
    print(json.dumps(chosen, indent=1))


def test():
    if RESULT.exists():
        sys.exit("The test has already been run. Settings may no longer be changed.")
    chosen = json.loads(TUNED.read_text())["chosen"]
    results = run_all([("test", s, n, c) for s in STAGES["test"][3] for n, c in chosen.items()])
    RESULT.write_text(json.dumps({"chosen": chosen, "results": results}, indent=1))


def weather():
    """Phase 7 settings, unchanged, on new worlds. Only the road model differs."""
    if WEATHER_RESULT.exists():
        sys.exit("This test has already been run.")
    chosen = json.loads(TUNED.read_text())["chosen"]
    runs = {"no_road_risk": chosen["no_road_risk"], "full": chosen["full"], "with_forecast": chosen["full"]}
    results = run_all([("weather", s, n, c) for s in STAGES["weather"][3] for n, c in runs.items()])
    WEATHER_RESULT.write_text(json.dumps({"results": results}, indent=1))


if __name__ == "__main__":
    {"tune": tune, "test": test, "weather": weather}[sys.argv[1]]()
