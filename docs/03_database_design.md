# Phase 3: Database Design

PostgreSQL 17 with PostGIS 3.5, in Docker. 24 main tables, 2 simulator tables, 2 views.
The schema is in `db/init/` (`02_weather_forecast.sql` was added in Phase 8) and its tests are in `db/tests/test_schema.sql`.

## 1. Main relationships

```mermaid
erDiagram
    location ||--o{ route : "starts or ends"
    location ||--o{ stock_daily : has
    category ||--o{ stock_daily : has
    location ||--o{ weather_daily : has
    route ||--o{ route_status_daily : has
    data_source ||--o{ stock_daily : labels
    data_source ||--o{ weather_daily : labels
    model_version ||--o{ forecast_daily : makes
    model_version ||--o{ forecast_total : makes
    model_version ||--o{ stockout_risk : makes
    model_version ||--o{ route_risk : makes
    app_user ||--o{ plan : decides
    plan ||--o{ plan_trip : contains
    plan ||--o{ plan_unmet : reports
    plan_trip ||--o{ plan_trip_leg : follows
    route ||--o{ plan_trip_leg : used_by
    plan_trip ||--o{ plan_delivery : carries
    plan ||--o{ shipment : creates
    plan ||--o{ recommendation : supports
```

## 2. Table groups

| Group | Tables | Purpose |
|---|---|---|
| Users and origin | `app_user`, `data_source` | Login, roles, public or synthetic label |
| Network | `location`, `category`, `vehicle_type`, `vehicle_fleet`, `route`, `stock_policy` | Sites, supplies, vehicles, roads, planning settings |
| History | `weather_daily`, `route_status_daily`, `stock_daily` | Training data |
| Weather forecasts | `weather_forecast` | Forecast used for the latest plan, with the day it was issued |
| Predictions | `model_version`, `forecast_daily`, `forecast_total`, `stockout_risk`, `route_risk` | Model outputs, linked to the model that made them |
| Decisions | `plan`, `plan_trip`, `plan_trip_leg`, `plan_delivery`, `plan_unmet`, `shipment`, `recommendation` | Plans, deliveries and explanations |
| Simulator | `sim.true_demand`, `sim.policy_run` | Hidden truth and policy test results |

Views: `v_stock_status` gives stock, stock in transit and days of supply.
`v_trip_load` finds overloaded trips.

## 3. Design decisions

| Decision | Reason |
|---|---|
| True demand is in a separate `sim` schema | A real system records only what was issued. Keeping them apart makes accidental training on the answer less likely |
| `is_stockout` is stored each day | Shows which days understate demand |
| Average use skips stockout days | Counting them would make supplies appear to last longer |
| Predictions store `made_on` and `target_day` | Lets us compare forecasts with later actuals (F12) |
| 7, 15 and 30 day totals have their own table | Adding daily q90 values does not give the q90 of the total |
| Predictions reference `model_version` | Every number can be traced to a model |
| Recommendations need non-empty evidence | Enforces F10 in the database |
| Plans need a named user to be approved or rejected | Enforces human approval |
| The map uses an invented grid in km | Real coordinates cannot be stored by accident unless their map system is removed |

## 4. What the database does not check

- Vehicle capacity: `v_trip_load` shows overloads, and the optimizer must prevent them.
- One day's opening stock matching the previous day's closing stock: checked when data is loaded in Phase 4.
- Whether a plan uses a closed road: checked by the optimizer.
- Role permissions: enforced by the API in Phase 9.

## 5. Commands

```bash
cp -n .env.example .env          # first time only; then set a password
docker compose up -d --wait db   # start
docker compose exec db sh -c 'psql -U $POSTGRES_USER -d $POSTGRES_DB'   # open SQL prompt
docker compose exec -T db sh -c 'psql -X -U $POSTGRES_USER -d $POSTGRES_DB -f /tests/test_schema.sql'
docker compose stop              # stop and keep data
```

`01_schema.sql` runs only when the database is first created. During early development,
apply a schema change with `docker compose down -v`, then start again.
**This deletes all data in this project's database.**
