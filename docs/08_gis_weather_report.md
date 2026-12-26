# Phase 8: Map and Weather Forecasts

> The network, roads, stock and closures are **synthetic**. Only the weather is real public data:
> civilian towns in Colorado, USA, assigned to fictional sites. Nothing here describes real-world
> or Indian Army performance.

## 1. Result

| Question | Answer |
|---|---|
| Do weather forecasts predict road closures better? | **Not proven.** Clear gain in development (-6.6% error), almost none in the final test (-1.0%) |
| Do they predict road delays better? | **Probably, up to 5 days ahead.** Average error 11% lower, but the 90% range just includes zero |
| Do they lead to better deliveries? | **No.** A tie over 10 simulated years |
| Does the system work without internet? | **Yes.** It uses saved forecasts, or a model that needs none |

## 2. Map

![Network map](figures/13_network_map.png)

*Plan for 1 January 2026. Every forward site has at least one supply likely to run out within 7 days
if nothing more is sent. No road is drawn as risky: the highest closure chance within 3 days is 8%.*

- PostGIS builds three layers: **sites** (stock, shortage risk, forecast), **roads** (last report, closure
  chance, delay, effect of a closure) and **trips** (one line per truck, in driving order).
- Coordinates are kilometres on an invented flat map. A web map must use a plain grid (Leaflet `CRS.Simple`),
  never a real base map.
- The network check finds what each closure costs:

| Road closed | Effect |
|---|---|
| Brackmoor-Eskhollow | Eskhollow: 127 km instead of 42 km |
| Corrivale-Harrowmere | Harrowmere: 138 km instead of 53 km |
| Corrivale-Larkholm | Larkholm: 129 km instead of 50 km |
| Brackmoor-Dunmarrow | Dunmarrow: 129 km instead of 60 km |

No single road closure cuts a site off. Several closures together can, so the planner also gets one
combined warning.

## 3. Fair use of weather forecasts

Testing with recorded weather would be cheating, because nobody knew it in advance. We use Open-Meteo's
archive of forecasts **as they were issued**.

- A plan made on the morning of day *t* uses only forecasts issued on day *t-1*. A test changes everything
  recorded or issued later and confirms that predictions stay the same.
- Forecasts get worse with distance. Correlation between forecast and recorded daily snow (February 2024 to June 2025):

| Forecast age | 1 day | 2 days | 3 days | 4 days | 5 days | 6 days |
|---|---|---|---|---|---|---|
| Snow | 0.76 | 0.77 | 0.69 | 0.51 | 0.46 | 0.32 |

- Forecasts gave 0.2 to 0.3 cm of snow a day on average; 0.45 cm was recorded.
- Forecast rain is missing before December 2024. Rain is therefore total precipitation minus melted snow, for all dates.

## 4. Road predictions

Three models were compared on July 2024 to June 2025. The rule, lowest average Brier score, was set first.

| Model | Average Brier score (lower is better) |
|---|---|
| No weather forecast | 0.0573 |
| Trained on old forecasts | 0.0546 |
| **Trained on recorded weather, then given forecasts** | **0.0535** |

The winner was tested once, on July to December 2025:

![Road predictions](figures/14_road_predictions.png)

| Days ahead | Closure AUC, with forecast | Closure AUC, without | Delay error, with (hours) | Delay error, without |
|---|---|---|---|---|
| 1 | 0.86 | 0.85 | 0.51 | 0.62 |
| 3 | 0.75 | 0.72 | 0.58 | 0.67 |
| 5 | 0.70 | 0.70 | 0.57 | 0.68 |
| 7 | 0.71 | 0.70 | 0.72 | 0.68 |

Average change from adding forecasts, all 7 days, with 90% ranges:

| Measure | Change | 90% range |
|---|---|---|
| Closure Brier score | -0.0003 (-1.0%) | -0.0004 to +0.0004 |
| Delay error, hours | -0.078 (-11%) | -0.143 to +0.012 |

Both models clearly beat the usual closure rate for the month (AUC about 0.61).
"Without" scores differ slightly from Phase 7 because the scored days differ slightly.

## 5. Effect on deliveries

Ten new simulated years (2025 weather, seeds 301-310). All settings come from Phase 7, unchanged.

| Policy | Stockout days | Supply days lost | Cost | Score |
|---|---|---|---|---|
| No road risk | 43.3 | 45.2 | 846,888 | 937,253 |
| Phase 7 road model | **40.1** | **40.2** | 847,156 | **927,622** |
| Road model with weather forecasts | 41.0 | 42.2 | **846,427** | 930,796 |

| Comparison | Score | 95% interval | Better in |
|---|---|---|---|
| Forecasts vs Phase 7 road model | +0.3% | -4,780 to +11,129 | 4 of 10 |
| Phase 7 road model vs no road risk | -1.0% | -18,650 to -612 | 7 of 10 |

- **Weather forecasts did not improve deliveries.** The closure model barely improved, so there was little to gain.
- **Claim C2 (road risk helps) again has weak support.** The benefit is small, as in Phase 7. This time the score
  interval excludes zero, but the stockout-day interval includes it.

The live system still uses the forecast model. It was chosen before the final tests, deliveries are no worse
than a tie, and it is the only version that gives planners useful delay estimates beyond one day.
The delay estimate is information for the planner; the optimizer does not use it.

## 6. When the weather service is unavailable

| Step | Source |
|---|---|
| 1 | Forecast saved in the project (the demo day, 1 January 2026, is included) |
| 2 | Live Open-Meteo service, only when planning for today; short time limit and one retry |
| 3 | Copy saved earlier the same day |
| 4 | No forecast: the planner switches to the road model that needs none and says so |

A recommendation always records which source was used. Two rehearsals were run and then rolled back:

- **Storm** (two roads closed, 20 cm of snow a day forecast): no truck used a closed road, no truck was overloaded,
  and the planner received road warnings and a combined warning.
- **No forecast**: plans were still produced, using the simpler road model.

## 7. Limits

- Our simulator decides closures from snow, rain, wind and height, so these scores show how well the model
  recovers rules we invented, not how it would do on real roads.
- The final test covers one autumn and early winter. That is little snow for judging a closure model.
- All ten simulated years use the same 2025 weather, so results could differ in a snowier year.
- The archive starts in 2024, so forecasts cover less than two full winters.
- For days 6 and 7, the model uses the forecast for day 5, because older forecasts are missing in 2024.
- Demand forecasts still use typical temperatures, not weather forecasts.
- Extreme snow, such as the storm rehearsal, is outside most of the training data. A "100%" chance there
  should be read as "very likely".

## 8. Files and commands

| File in `src/logistics/` | Job |
|---|---|
| `data/forecast.py` | Forecast archive, live service and fallback |
| `plan/road_risk.py` | Closure and delay models, choice and test |
| `geo/impact.py` | Detours and sites cut off |
| `geo/layers.py` | Map layers and the map figure |
| `plan/live.py` | Now also stores forecasts, road risks and road warnings |

```bash
# Existing database only: add the new table (deletes nothing)
docker compose exec -T db sh -c 'psql -X -U $POSTGRES_USER -d $POSTGRES_DB' < db/init/02_weather_forecast.sql

uv run python -m logistics.plan.live              # road risks, shortage risks, plans, recommendations
uv run python -m logistics.geo.layers             # map layers and figure 13
uv run python -m logistics.geo.impact R1-F2 R1-F4 # what if these roads close?
uv run python -m logistics.data.forecast --now    # current forecast from the live service
uv run python -m logistics.plan.report weather    # results and figure 14
```

**Credit:** weather data by [Open-Meteo.com](https://open-meteo.com), CC BY 4.0; hourly values were combined into daily ones.
