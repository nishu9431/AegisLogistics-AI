# AegisLogistics-AI

Predicts supply shortages at remote sites and proposes delivery plans that a person approves.

> **Fictional scenario.** Sites, stock, demand, roads and costs are synthetic. Nothing here is Indian Army data
> or shows real-world performance. Weather and the M5 sales benchmark are real public data.

![Network map](docs/figures/13_network_map.png)

## What it does

1. **Forecasts demand** for 7, 15 and 30 days, with a range.
2. **Predicts shortages**: the chance that a supply runs out if nothing more is sent.
3. **Predicts road closures and delays** from weather forecasts.
4. **Plans deliveries** with an optimizer that respects trucks, loads, slopes, closed roads and depot stock.
5. **Explains its advice** and records who approved it.

## Results

| Test | Result |
|---|---|
| Demand forecast, synthetic data | 16.7% error, against 21.4% for a 28-day average |
| Demand forecast, public M5 sales data | 7.3% error, against 9.0% |
| Delivery planning, 10 simulated years | 93% fewer stockout days and 10% lower transport cost than a simple reorder rule |

What did **not** work, and is reported as such:

- The better demand forecast did not lead to better deliveries than a 28-day average inside the optimizer.
- Forecast ranges did not beat one forecast number with a safety margin.
- Weather forecasts did not improve deliveries.

Most of the gain comes from the optimizer. Details: [models](docs/06_model_report.md),
[planning](docs/07_planning_report.md), [map and weather](docs/08_gis_weather_report.md).

## Status

Data, models, planning, map layers and the API are ready. The web interface is next.

## Set up

Needs [Docker](https://www.docker.com) and [uv](https://docs.astral.sh/uv/).

```bash
cp -n .env.example .env          # then set POSTGRES_PASSWORD and API_SECRET (openssl rand -hex 32)
uv sync
docker compose up -d --wait db
uv run python -m logistics.data.load                                 # synthetic data
for period in val1 val2 test; do
  uv run python -m logistics.ml.backtest ours $period blend --tuned  # past forecasts, used for the ranges
done
uv run python -m logistics.ml.finalize                               # train the live model
uv run python -m logistics.plan.live                                 # risks, plans, recommendations
uv run python -m logistics.api.users you@example.com admin           # asks for a password
uv run uvicorn logistics.api.main:app --port 8010                    # http://127.0.0.1:8010/docs
```

Tests: `uv run pytest`. Three are skipped unless the M5 data is downloaded
(`uv run python -m logistics.data.benchmark`, 48 MB).

## Built with

Python, PostgreSQL + PostGIS, scikit-learn, XGBoost, PyTorch, OR-Tools, FastAPI, Docker.

## Documents

[Requirements](docs/01_requirements.md) · [Existing systems](docs/02_existing_systems.md) ·
[Database](docs/03_database_design.md) · [Data](docs/04_data_guide.md) · [Data analysis](docs/05_eda_findings.md) ·
[Models](docs/06_model_report.md) · [Planning](docs/07_planning_report.md) ·
[Map and weather](docs/08_gis_weather_report.md) · [API](docs/09_api_guide.md)

Weather data by [Open-Meteo.com](https://open-meteo.com), CC BY 4.0.
