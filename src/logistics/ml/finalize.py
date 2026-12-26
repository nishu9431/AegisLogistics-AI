"""Train the chosen model on all data, save it and store its forecasts in the database.

Run: uv run python -m logistics.ml.finalize
Two models are registered:
  1. the tested model, with its test-period forecasts, for comparing forecasts with actuals;
  2. the live model, trained on everything, with a forecast for the next 30 days.
Running it again replaces earlier demand models and their forecasts, and clears open
recommendations (run logistics.plan.live next). Models behind a planner's decision are kept.
"""
import json
from datetime import timedelta

import joblib
import numpy as np
from psycopg.types.json import Jsonb

from logistics.config import HORIZONS, MODELS, PERIODS, ROOT, START
from logistics.db import connect
from logistics.ml.backtest import path
from logistics.ml.features import H
from logistics.ml.intervals import apply_factors
from logistics.ml.models import predict, train
from logistics.ml.panel import load_panel
from logistics.ml.score import origins_for


def store(cur, p, model_id, origins, forecast, groups, factors):
    location = dict(cur.execute("SELECT code, id FROM location").fetchall())
    category = dict(cur.execute("SELECT code, id FROM category").fetchall())
    ids = [(location[s], category[g]) for s, g in zip(p.series.site, p.series.group)]
    day, total = apply_factors(forecast, groups, factors)
    first = p.days[0].date()
    with cur.copy("COPY forecast_daily FROM STDIN") as out:
        for i, o in enumerate(origins):
            for s, key in enumerate(ids):
                for h in range(H):
                    q = np.round(day[:, i, s, h], 2).tolist()
                    out.write_row((model_id, *key, first + timedelta(int(o)), first + timedelta(int(o) + h + 1), *q))
    with cur.copy("COPY forecast_total FROM STDIN") as out:
        for i, o in enumerate(origins):
            for s, key in enumerate(ids):
                for n in HORIZONS:
                    out.write_row((model_id, *key, first + timedelta(int(o)), n, *np.round(total[n][:, i, s], 2).tolist()))


def main():
    choice = json.loads((MODELS / "selection_ours.json").read_text())
    test = json.loads((MODELS / "test_ours.json").read_text())
    kind, factors = choice["winner"], choice["factors"]
    settings = choice["validation"][kind]["settings"]
    metrics = {"measure": "WAPE of 7/15/30-day totals", "validation": choice["validation"][kind]["mean"],
               "test": test["test"][kind], "test_baseline_average28": test["test"]["average28"],
               "test_daily": test["daily"][kind]}
    with connect() as conn, conn.cursor() as cur:
        # Keep models that a planner's decision refers to; replace the rest.
        cur.execute("DELETE FROM recommendation WHERE status = 'open'")
        cur.execute("UPDATE model_version SET is_active = false WHERE task = 'demand'")
        old = """(SELECT id FROM model_version m WHERE task = 'demand'
                  AND NOT EXISTS (SELECT FROM recommendation r WHERE r.model_version_id = m.id))"""
        for table in ("forecast_daily", "forecast_total"):
            cur.execute(f"DELETE FROM {table} WHERE model_version_id IN {old}")
        cur.execute(f"DELETE FROM model_version WHERE id IN {old}")
        for period, live in (("test", False), ("final", True)):
            p = load_panel("ours", "impute", period, include_test=True)
            cut_day = PERIODS["ours"][period][0]
            cut, groups = p.position(cut_day), p.series.group.to_numpy()
            saved = train(p, cut, "ours", kind, settings) | {"factors": factors, "trained_to": cut_day}
            origins = np.array([cut]) if live else origins_for(p, "ours", "test")
            file = MODELS / f"demand_{kind}_{cut_day}.joblib"
            joblib.dump(saved, file)
            forecast = predict(joblib.load(file), p, origins)     # use the saved copy, to prove it works
            if not live:                                          # must match the forecasts that were scored
                np.testing.assert_allclose(forecast, np.load(path("ours", "test", kind)), rtol=1e-4, atol=1e-3)
            note = {} if live else {"role": "test-period model, kept for monitoring"}
            model_id = cur.execute("""INSERT INTO model_version
                (task, algorithm, train_start, train_end, params, metrics, artifact_path, is_active)
                VALUES ('demand', %s, %s, %s, %s, %s, %s, %s) RETURNING id""",
                (kind, START, cut_day, Jsonb(settings | note), Jsonb(metrics), str(file.relative_to(ROOT)), live)).fetchone()[0]
            store(cur, p, model_id, origins, forecast, groups, factors)
            print(f"Model {model_id} ({kind}, trained to {cut_day}{', live' if live else ''}): stored {len(origins)} forecast date(s)")


if __name__ == "__main__":
    main()
