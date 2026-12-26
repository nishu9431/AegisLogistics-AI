# Phase 1: Problem Analysis and Requirements

> All locations, stock, demand and routes in this project are fictional or simulated.
> Nothing here represents actual Indian Army data.

## 1. Problem in one sentence

Supply planners at remote locations find out about shortages too late, because demand,
stock, weather and transport information are looked at separately.

## 2. Users

| Role | Main question | Permissions |
|---|---|---|
| Planner | What should I send, where, and when? | View everything, run forecasts and plans, accept or reject recommendations |
| Viewer | Is anything at risk right now? | Read only |
| Admin | Is the system healthy? | Manage users, import data, trigger retraining |

## 3. Fictional scenario

- 1 central depot, 2 regional depots, 8 forward locations, on an invented map.
- 6 supply categories: rations, water, fuel, medical, clothing, spares.
- 3 years of daily history: 8 x 6 x 1,096 = 52,608 location-category-day rows.
- Vehicle types with different capacity, cost and terrain limits.
- Roads that can slow down or close because of snow or rain.

## 4. Functional requirements

| ID | Requirement | Accepted when |
|---|---|---|
| F1 | Forecast demand for 7, 15 and 30 days | Every location-category pair returns a median and a range from a saved model |
| F2 | Compare forecasting models | Baseline, Linear Regression, Random Forest, XGBoost, ARIMA and LSTM are scored on the same time-based splits |
| F3 | Track inventory | Stock, average daily use and days of supply are calculated from database records |
| F4 | Predict shortages | Each pair has a stockout probability per horizon, checked for calibration |
| F5 | Suggest reorder quantity | Quantity uses forecast, lead time, safety stock and stock in transit |
| F6 | Optimize transport | Plan never exceeds vehicle capacity or uses a closed road; unmet demand is reported |
| F7 | Offer alternative plans | At least three: lowest cost, lowest shortage risk, balanced |
| F8 | Show the network on a map | Locations, routes, stock status and disruptions come from the API |
| F9 | Estimate weather delay | Each route has a predicted delay and closure risk |
| F10 | Explain recommendations | Each one shows the numbers, model version and rule or constraint behind it |
| F11 | Control access | Login is required and role permissions are enforced by the backend |
| F12 | Monitor models | Past forecasts are compared with later actuals and drift is shown |
| F13 | Simulate policies | Our plan and simple policies run on the same simulated demand and weather, over several seeds |

## 5. Non-functional requirements

| ID | Requirement |
|---|---|
| N1 | Runs on an 8 GB laptop; heavy training happens outside Docker |
| N2 | The demo works without internet, using cached data |
| N3 | Data generation and training are repeatable using fixed seeds |
| N4 | Synthetic and public data are labelled in the database and the interface |
| N5 | Passwords are hashed and secrets stay out of Git |
| N6 | Core calculations have automated tests |

## 6. How success is measured

| Area | Measure | Compared with |
|---|---|---|
| Forecasting | MAE, RMSE, WAPE, MASE; MAPE only where demand is not near zero | Seasonal naive forecast |
| Forecast range | Coverage of the 80% interval, pinball loss | 80% nominal coverage |
| Shortage prediction | Precision, recall, PR-AUC, Brier score | Fixed days-of-supply threshold |
| Optimization | Cost, unmet demand, vehicle use | Simple greedy plan |
| Whole system | Stockout days and cost in simulation | Fixed reorder-point policy |

Results are reported as measured, including cases where a simple method wins.

## 7. Out of scope

- Real military locations, routes, units or stock figures.
- Ammunition and weapons.
- Automatic dispatch. A person approves every plan.
- Live vehicle tracking and mobile apps.

## 8. Assumptions and risks

| Risk | Response |
|---|---|
| Synthetic data makes models look better than they are | Test the same forecasting pipeline on a real public dataset |
| Future information leaks into training | Time-based splits; features use only what was known on the forecast date |
| Recorded issues understate demand during a stockout | Store demand and issued quantity separately; flag stockout days |
| Weather is not predictable day by day for 30 days | Use forecasts for near days and historical weather scenarios beyond that |
| Scope is too large | Build one complete path first, then add depth |
