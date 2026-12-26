# Phase 4: Data Guide

> Sites, stock, demand, roads and shipments are **synthetic**. They are not Indian Army
> data and do not estimate it. Only the weather and the M5 sales data are real public data.

## 1. Datasets

| Data | Kind | Rows | Period | Where |
|---|---|---|---|---|
| Weather | Public, Open-Meteo, CC BY 4.0 | 12,056 | 2023-2025, daily | `data/weather/weather_daily.csv`, `weather_daily` |
| Weather forecasts as issued | Public, Open-Meteo, CC BY 4.0 | 56,595 | 2024-2025, 1-7 days old | `data/weather/weather_forecasts.csv.gz` |
| M5 sales, 70 store-department series | Public, Walmart | 135,870 | 29 Jan 2011 - 22 May 2016 | `data/processed/m5_store_dept_daily.parquet` |
| Stock records, 8 sites and 2 depots | Synthetic | 65,760 | 2023-2025 | `stock_daily` |
| Road status, 38 one-way routes | Synthetic | 41,648 | 2023-2025 | `route_status_daily` |
| Shipments | Synthetic | 6,761 | 2023-2025 | `shipment` |
| True demand | Synthetic, evaluation only | 52,608 | 2023-2025 | `sim.true_demand` |

**Credit:** weather data by [Open-Meteo.com](https://open-meteo.com), CC BY 4.0; columns renamed.
It is modelled historical weather for civilian towns in Colorado, USA, assigned to fictional sites.
M5 comes from a [Zenodo copy](https://zenodo.org/records/12636070) that lists CC BY 4.0;
check Kaggle's competition terms before publishing it. The repository does not include M5.

## 2. Main columns

| Table | Column | Type | Meaning |
|---|---|---|---|
| `stock_daily` | `opening_qty`, `closing_qty` | number | Stock at the start and end of the day |
| | `received_qty`, `issued_qty`, `lost_qty` | number | Delivered, handed out, spoiled |
| | `is_stockout` | true/false | Some requests could not be met |
| `weather_daily` | `temp_min_c`, `temp_max_c` | number | Celsius |
| | `rain_mm`, `snow_cm`, `wind_kmh` | number | Daily totals; strongest wind |
| `route_status_daily` | `is_closed` | true/false | Road closed that day |
| | `delay_hours` | number | Extra travel time; empty when closed |
| M5 file | `store_id`, `dept_id`, `date` | text, date | Which series and day |
| | `units`, `has_event` | number, true/false | Units sold; a named calendar event |

Quantities use each category's own unit: kg, litre, kit, set or item.

## 3. How the synthetic data is made

1. **Demand** = headcount x need per person x weekday effect x random variation.
   Cold weather raises fuel use, hot weather raises water use, and autumn raises clothing use.
   Headcount drifts and has temporary surges that are not given to the models.
2. **Roads** close more often after heavy snow, rain and wind, and on high passes.
3. **Stock** follows a simple rule: reorder when stock is low, send on fixed days, wait if the road is closed.

All numbers in these rules are invented. The random seed is 42.

| Result | Value |
|---|---|
| Forward site-category days with a stockout | 3.97% |
| Route-days closed, whole year | 6.97% |
| Route-days closed, December to March | 11.96% |

The first version was too easy (about 0.6% stockouts and 0.5% closures). It was made harsher
once, before any model was trained. These settings are a design choice, not a finding.

## 4. Cleaning

Mistakes were added on purpose to the raw stock file, then repaired:

| Problem | Repair | Rows |
|---|---|---|
| Repeated record | Remove exact copies | 150 |
| Missing issued quantity | Opening + received - lost - closing | 250 |
| Extra zero typed in the issued quantity | Same balance | 112 |

- Real demand surges are kept. Unusual is not the same as wrong.
- Records that contradict each other stop the pipeline; it does not guess.
- The weather download had no missing days or empty values.
- Because we created the mistakes, exact repair proves the code works, not that real records would be this easy.

## 5. Rules for later phases

- Data from **1 July 2025** is the final test. Do not explore it or tune on it.
- Models train on `issued_qty` and `is_stockout`, never on `sim.true_demand`.
- Weather after the forecast date is not known. Do not use the recorded value as a forecast input.
- Report M5 and synthetic scores separately.

## 6. Known simplifications

- The central depot never runs out, and unmet requests are lost, not carried over.
- The history has no vehicle limit; the optimizer in Phase 7 adds one.
- A road's delay depends only on conditions on the departure day.

## 7. Commands

```bash
uv sync                                        # install Python 3.12 and packages
docker compose up -d --wait db
uv run python -m logistics.data.weather        # skips if already saved
uv run python -m logistics.data.benchmark      # downloads 48 MB the first time
uv run python -m logistics.data.load           # add --reset to replace existing data
uv run pytest
```

`--reset` clears every table except users, including any later forecasts and plans.
