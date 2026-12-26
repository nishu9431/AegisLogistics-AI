# Phase 6: Model Report

> "Our data" is **synthetic**. Its scores show how the method behaves in our simulator, not in
> real military logistics. M5 is **real** retail data and tests the same method independently.
> The two sets of scores are never combined.

## 1. Result

| | Our data | M5 (real) |
|---|---|---|
| Chosen on validation | Linear Regression + XGBoost, averaged | XGBoost |
| Test error of 7/15/30-day totals (WAPE) | **16.7%** | **7.3%** |
| Same measure, 28-day average | 21.4% | 9.0% |
| Error reduction vs 28-day average | **21.8%** (90% interval 16.9 to 25.8) | **19.1%** (6.8 to 29.3) |
| Error reduction vs the validation runner-up | 2.3% (-0.4 to 4.0) | 1.8% (-1.8 to 5.5) |

The trained models clearly beat simple rules. The chosen model is **not** clearly better than the
runner-up: both of those intervals include zero.

![Model comparison](figures/09_model_comparison.png)

## 2. How the comparison was kept fair

| Step | Our data | M5 |
|---|---|---|
| Validation 1 | Jul - Dec 2024 | 23 Nov 2014 - 22 May 2015 |
| Validation 2 | Jan - Jun 2025 | 23 May - 22 Nov 2015 |
| Final test | Jul - Dec 2025 | 23 Nov 2015 - 22 May 2016 |

- Each model trains only on days before the period, then forecasts the next 30 days once a week.
- Settings and the winner were chosen on validation. The choice was saved before the test was scored.
- Tests corrupt all data after the forecast date and confirm that forecasts do not change.
- Main measure: WAPE of 7, 15 and 30-day totals, averaged equally over categories and horizons,
  so that water does not dominate because of its size.
- Stockout days are left out of the main scores because their real demand was not recorded.

## 3. All models (WAPE of totals, lower is better)

| Model | Ours: validation | Ours: test | M5: validation | M5: test |
|---|---|---|---|---|
| Linear + XGBoost | **0.171** | **0.167** | 0.072 | 0.074 |
| Linear Regression | 0.176 | 0.171 | 0.078 | 0.081 |
| ARIMA | 0.177 | 0.176 | 0.086 | 0.092 |
| XGBoost | 0.182 | 0.173 | **0.071** | **0.073** |
| Random Forest | 0.183 | 0.174 | 0.074 | 0.077 |
| LSTM | 0.191 | 0.175 | 0.075 | 0.080 |
| 28-day average | 0.213 | 0.214 | 0.087 | 0.090 |
| Same as last week | 0.236 | 0.229 | 0.100 | 0.110 |

Linear Regression does well on our data, probably because the simulator uses simple rules. On real
data, XGBoost is better. The LSTM never wins; the datasets are small for a neural network.

## 4. Chosen model on our test period

| Category | 7-day WAPE | 15-day | 30-day | Daily MAE | Daily RMSE | Daily MASE |
|---|---|---|---|---|---|---|
| Rations | 6.5% | 6.5% | 6.3% | 47.0 kg | 67.8 | 0.94 |
| Water | 6.8% | 6.8% | 6.8% | 272 litres | 399 | 1.01 |
| Fuel | 9.9% | 9.5% | 8.9% | 147 litres | 213 | 0.68 |
| Medical | 31.9% | 23.4% | 19.5% | 2.3 kits | 3.0 | 0.67 |
| Spares | 31.5% | 24.1% | 18.1% | 1.4 items | 1.9 | 0.75 |
| Clothing | 32.5% | 27.5% | 25.1% | 2.1 sets | 2.9 | 0.93 |

Daily MAPE, bulk supplies only: rations 9.7%, water 9.9%, fuel 14.6%.

- MASE divides by the error of a **one-week-ahead** "same as last week" rule. Our forecasts go up to
  30 days ahead, which is harder, so about 1 is acceptable but shows that daily water demand is
  close to its limit of predictability.
- Forecasts are slightly high overall: +10% for clothing and medical, +2 to +5% for the rest.

![Example forecasts](figures/10_forecast_examples.png)

The fuel example runs too high. It was picked by position before looking, and it is kept as it is.

## 5. Are the ranges honest?

The 80% range should contain about 80% of actual values.

| | Our data | M5 |
|---|---|---|
| Daily values | 87.9% | 79.4% |
| 7-day totals | 84.2% | 78.2% |
| 15-day totals | 83.7% | 76.9% |
| 30-day totals | 83.9% | 79.2% |

On our data the ranges are a little too wide, which is the cautious direction. Coverage of totals
uses only windows without a stockout.

## 6. Claim C3: does correcting hidden demand help?

Scored against hidden true demand, which only a simulator can provide.

| Model and handling | Validation WAPE | Test WAPE |
|---|---|---|
| Linear, records as they are | 0.183 | 0.170 |
| Linear, stockout days dropped | 0.175 | 0.168 |
| Linear, stockout days estimated | 0.175 | 0.169 |
| XGBoost, records as they are | 0.185 | 0.168 |
| XGBoost, stockout days dropped | 0.180 | 0.169 |
| XGBoost, stockout days estimated | 0.181 | 0.171 |

**C3 is not proven.** Correction helped on validation but made almost no difference on the test, and
for XGBoost it was slightly worse. The estimates also push forecasts a little high. We keep
"estimated" because it was chosen before the test; changing it now would mean tuning on the test.

## 7. Settings

| Model | Our data | M5 |
|---|---|---|
| Linear (ridge) | strength 1000 | strength 10000 |
| XGBoost | depth 5, rate 0.05, 250 trees | the same |
| Random Forest | 150 trees, leaf 30, 40% of inputs | the same |
| ARIMA | (1,0,1) | (1,1,1) |
| LSTM | 48 units, 20% dropout, 3 starts | the same |

Only 2 to 7 settings were tried per model, so a larger search could change close rankings.

## 8. Limits

- One test period of six months (July to December); January to June was tested only in validation.
- The live model is trained on data to 31 December 2025 and has not been scored yet, because no
  later data exists. Its expected error is that of the tested model.
- Headcount surges are not known to the models, so sudden jumps are missed.

## 9. Files and commands

| File in `src/logistics/ml/` | Job |
|---|---|
| `panel.py` | Loads demand and estimates stockout days |
| `features.py` | Builds inputs known on the forecast date |
| `models.py`, `arima.py`, `lstm.py` | The models |
| `tune.py`, `select.py`, `backtest.py`, `evaluate.py` | Tuning, choice, forecasts, test scores |
| `intervals.py` | Forecast ranges |
| `finalize.py` | Trains and stores the live model |
| `truth.py`, `stockouts.py` | Claim C3 only |

```bash
uv run python -m logistics.ml.finalize     # retrain and store the live model
uv run python -m logistics.ml.charts
uv run pytest
```
