# Phase 5: Findings from Data Exploration

Notebook: `notebooks/05_eda.ipynb`. Data before 1 July 2025 only (M5: before 23 November 2015).

> Stock, demand and road patterns come from **synthetic** data, so they mostly recover rules we
> wrote. They confirm the pipeline works. They are not discoveries about real logistics.
> Only the M5 results describe real behaviour, and that is retail, not remote-area supply.

## 1. Findings and what we do about them

| # | Finding | Evidence | Model decision |
|---|---|---|---|
| 1 | Demand is seasonal, differently for each category | Fuel is 1.5x average in January and 0.6x in summer; clothing is 2.3x in October | Use time-of-year features and let models learn per category |
| 2 | Cold raises fuel and medical demand | At -15 to -10 °C fuel is 1.56x average; at 10 to 15 °C it is 0.61x | Use temperature, but only values known on the forecast date |
| 3 | Bulk supplies depend on recent days | Lag-1 autocorrelation: fuel 0.87, rations 0.77, water 0.72 | Use recent lags and rolling averages |
| 4 | Small-count supplies are hard to predict | Lag-1: medical 0.18, clothing 0.24, spares 0.08; 12-27% zero days | Forecast ranges and 7/15/30-day totals; do not expect accurate daily numbers |
| 5 | Stockout days hide demand | Recorded issues fall to 23-28% of usual for bulk supplies and 55-77% for small counts | Do not treat these days as normal low demand (claim C3) |
| 6 | Snow closes roads | 3% closed with no recent snow, 45% at 10-20 cm, 95% above 20 cm (3-day total) | Use 3-day snow in the route risk model |
| 7 | Closures persist | 61% closed if closed yesterday, 3% if open yesterday | Use the current road status as a feature |
| 8 | Closures come before stockouts | 2% stockouts after 0 closed days, 26% after 4 or more; same pattern in winter only | Include road risk in shortage prediction (claim C2) |
| 9 | Real M5 data also has a weekly pattern | Similarity peaks at 7, 14, 21 and 28 days | Use the same weekday and weekly lag features on both datasets |

## 2. Figures

![Demand over time](figures/01_demand_over_time.png)
![Calendar patterns](figures/02_calendar_patterns.png)
![Temperature](figures/03_temperature.png)
![Autocorrelation](figures/04_autocorrelation.png)
![Hidden demand](figures/05_hidden_demand.png)
![Road closures](figures/06_road_closures.png)
![Closures and stockouts](figures/07_closures_and_stockouts.png)
![M5 comparison](figures/08_m5_comparison.png)

## 3. Traps to avoid

1. **Dropping stockout days is not a perfect fix.** Stockouts are more likely when demand is high,
   so removing those days also removes some of the highest demand. Phase 6 compares three options:
   use the records as they are, drop stockout days, or treat them as "at least this much".
2. **Recorded future weather is not available when forecasting.** Using it would leak the answer.
   Forecast features may use past weather and typical weather for that time of year.
3. **MAPE fails here.** It divides by actual demand, which is zero on 12-27% of small-count days.
   Main measures are MAE, RMSE, WAPE and MASE.
4. **Two and a half years is short.** Each autumn peak appears only twice, so yearly patterns are uncertain.
5. **Closures and stockouts are linked, not proven cause and effect by the chart.** Here we know
   closures cause delays because we wrote the simulator. Real records would need more care.
6. **Unusually high demand is kept.** Temporary surges are real events in the scenario.

## 4. Feature plan for Phase 6

For a forecast made on day `t` for day `t + h`, every feature must be known by the end of day `t`.

| Group | Features |
|---|---|
| Recent demand | Last value; same weekday in recent weeks; 7, 14 and 28-day averages and spread |
| Calendar of the target day | Weekday, time of year |
| Weather | Recent temperature; average temperature for the target time of year, from past years only |
| Series | Site, category, elevation |
| Forecast distance | `h`, from 1 to 30 days |
| Stock history | Share of recent days with a stockout |

## 5. Notes for each model

| Model | What the data suggests |
|---|---|
| Seasonal naive (baseline) | Must be beaten before any other model is worth using |
| Linear Regression | Seasonal curves and temperature need suitable features |
| Random Forest, XGBoost | Can learn category-specific and curved effects; cannot predict far above past values |
| ARIMA | Bulk series suit it; fuel needs differencing (only 1 of 8 fuel series passed the stability test) |
| LSTM | 48 series of about 900 days is little data, so it may not win |

These are expectations to test, not results.
