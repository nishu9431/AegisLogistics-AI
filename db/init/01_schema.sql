-- Predictive logistics schema. All locations and stock are fictional.
-- Map positions use an invented flat grid in kilometres (SRID 0), not real coordinates.
-- The ST_SRID checks are needed because geometry(..., 0) alone accepts any map system.
\set ON_ERROR_STOP on
BEGIN;

CREATE EXTENSION IF NOT EXISTS postgis;
CREATE SCHEMA sim;  -- simulator-only data; models must never train on it

-- ---------- 1. Users and data origin ----------
CREATE TABLE app_user (
    id            integer GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    email         text NOT NULL,
    password_hash text NOT NULL,
    role          text NOT NULL CHECK (role IN ('planner', 'viewer', 'admin')),
    is_active     boolean NOT NULL DEFAULT true,
    created_at    timestamptz NOT NULL DEFAULT now()
);
CREATE UNIQUE INDEX app_user_email_uq ON app_user (lower(email));

CREATE TABLE data_source (
    id      integer GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    name    text NOT NULL UNIQUE,
    kind    text NOT NULL CHECK (kind IN ('public', 'synthetic')),
    url     text,
    licence text,
    notes   text
);

-- ---------- 2. Supply network ----------
CREATE TABLE location (
    id          integer GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    code        text NOT NULL UNIQUE,
    name        text NOT NULL,
    kind        text NOT NULL CHECK (kind IN ('central', 'regional', 'forward')),
    elevation_m integer NOT NULL,
    geom        geometry(Point, 0) NOT NULL CHECK (ST_SRID(geom) = 0)
);
CREATE INDEX location_geom_ix ON location USING gist (geom);

CREATE TABLE category (
    id          integer GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    code        text NOT NULL UNIQUE,
    name        text NOT NULL,
    unit        text NOT NULL,
    kg_per_unit numeric(10,3) NOT NULL CHECK (kg_per_unit > 0)
);

CREATE TABLE vehicle_type (
    id               integer GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    name             text NOT NULL UNIQUE,
    capacity_kg      numeric(10,1) NOT NULL CHECK (capacity_kg > 0),
    speed_kmh        numeric(5,1)  NOT NULL CHECK (speed_kmh > 0),
    fixed_cost       numeric(12,2) NOT NULL CHECK (fixed_cost >= 0),
    cost_per_km      numeric(10,2) NOT NULL CHECK (cost_per_km >= 0),
    max_gradient_pct numeric(4,1)  NOT NULL CHECK (max_gradient_pct > 0)
);

CREATE TABLE vehicle_fleet (
    location_id     integer NOT NULL REFERENCES location,
    vehicle_type_id integer NOT NULL REFERENCES vehicle_type,
    vehicle_count   integer NOT NULL CHECK (vehicle_count >= 0),
    PRIMARY KEY (location_id, vehicle_type_id)
);

-- One row per direction, because uphill and downhill can differ.
CREATE TABLE route (
    id               integer GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    origin_id        integer NOT NULL REFERENCES location,
    destination_id   integer NOT NULL REFERENCES location,
    distance_km      numeric(8,2) NOT NULL CHECK (distance_km > 0),
    max_elevation_m  integer NOT NULL,
    max_gradient_pct numeric(4,1) NOT NULL CHECK (max_gradient_pct >= 0),
    geom             geometry(LineString, 0) NOT NULL CHECK (ST_SRID(geom) = 0),
    CHECK (origin_id <> destination_id),
    UNIQUE (origin_id, destination_id)
);
CREATE INDEX route_geom_ix ON route USING gist (geom);

-- Planning settings for each location and category.
CREATE TABLE stock_policy (
    location_id    integer NOT NULL REFERENCES location,
    category_id    integer NOT NULL REFERENCES category,
    lead_time_days integer NOT NULL CHECK (lead_time_days >= 0),
    capacity_qty   numeric(14,2) NOT NULL CHECK (capacity_qty > 0),
    service_level  numeric(4,3) NOT NULL DEFAULT 0.95
                   CHECK (service_level > 0 AND service_level < 1),
    PRIMARY KEY (location_id, category_id)
);

-- ---------- 3. Daily history ----------
CREATE TABLE weather_daily (
    location_id integer NOT NULL REFERENCES location,
    day         date NOT NULL,
    temp_min_c  numeric(4,1),
    temp_max_c  numeric(4,1),
    rain_mm     numeric(6,1) CHECK (rain_mm >= 0),
    snow_cm     numeric(6,1) CHECK (snow_cm >= 0),
    wind_kmh    numeric(5,1) CHECK (wind_kmh >= 0),
    source_id   integer NOT NULL REFERENCES data_source,
    PRIMARY KEY (location_id, day),
    CHECK (temp_min_c <= temp_max_c)
);

CREATE TABLE route_status_daily (
    route_id    integer NOT NULL REFERENCES route,
    day         date NOT NULL,
    is_closed   boolean NOT NULL,
    delay_hours numeric(6,2) CHECK (delay_hours >= 0),
    source_id   integer NOT NULL REFERENCES data_source,
    PRIMARY KEY (route_id, day),
    -- A closed road has no measured delay; an open one must have one.
    CHECK (is_closed = (delay_hours IS NULL))
);

-- What a real stock system could record. True demand is NOT here.
CREATE TABLE stock_daily (
    location_id  integer NOT NULL REFERENCES location,
    category_id  integer NOT NULL REFERENCES category,
    day          date NOT NULL,
    opening_qty  numeric(14,2) NOT NULL CHECK (opening_qty >= 0),
    received_qty numeric(14,2) NOT NULL DEFAULT 0 CHECK (received_qty >= 0),
    issued_qty   numeric(14,2) NOT NULL DEFAULT 0 CHECK (issued_qty >= 0),
    lost_qty     numeric(14,2) NOT NULL DEFAULT 0 CHECK (lost_qty >= 0),
    closing_qty  numeric(14,2) NOT NULL CHECK (closing_qty >= 0),
    is_stockout  boolean NOT NULL,  -- some requests could not be met
    source_id    integer NOT NULL REFERENCES data_source,
    PRIMARY KEY (location_id, category_id, day),
    CONSTRAINT stock_balances
        CHECK (closing_qty = opening_qty + received_qty - issued_qty - lost_qty)
);
CREATE INDEX stock_daily_day_ix ON stock_daily (day);

-- ---------- 4. Models and predictions ----------
CREATE TABLE model_version (
    id            integer GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    task          text NOT NULL CHECK (task IN ('demand', 'stockout', 'route_risk')),
    algorithm     text NOT NULL,
    trained_at    timestamptz NOT NULL DEFAULT now(),
    train_start   date NOT NULL,
    train_end     date NOT NULL,
    params        jsonb NOT NULL DEFAULT '{}',
    metrics       jsonb NOT NULL DEFAULT '{}',
    artifact_path text NOT NULL,
    is_active     boolean NOT NULL DEFAULT false,
    CHECK (train_start <= train_end)
);
-- At most one live model per task.
CREATE UNIQUE INDEX model_version_active_uq ON model_version (task) WHERE is_active;

CREATE TABLE forecast_daily (
    model_version_id integer NOT NULL REFERENCES model_version,
    location_id      integer NOT NULL REFERENCES location,
    category_id      integer NOT NULL REFERENCES category,
    made_on          date NOT NULL,  -- uses only data known by this date
    target_day       date NOT NULL,
    q10              numeric(14,2) NOT NULL CHECK (q10 >= 0),
    q50              numeric(14,2) NOT NULL,
    q90              numeric(14,2) NOT NULL,
    PRIMARY KEY (model_version_id, location_id, category_id, made_on, target_day),
    CHECK (target_day > made_on),
    CHECK (q10 <= q50 AND q50 <= q90)
);

-- Stored separately: adding up daily q90 values does not give the q90 of the total.
CREATE TABLE forecast_total (
    model_version_id integer NOT NULL REFERENCES model_version,
    location_id      integer NOT NULL REFERENCES location,
    category_id      integer NOT NULL REFERENCES category,
    made_on          date NOT NULL,
    horizon_days     integer NOT NULL CHECK (horizon_days IN (7, 15, 30)),
    q10              numeric(14,2) NOT NULL CHECK (q10 >= 0),
    q50              numeric(14,2) NOT NULL,
    q90              numeric(14,2) NOT NULL,
    PRIMARY KEY (model_version_id, location_id, category_id, made_on, horizon_days),
    CHECK (q10 <= q50 AND q50 <= q90)
);

CREATE TABLE stockout_risk (
    model_version_id integer NOT NULL REFERENCES model_version,
    location_id      integer NOT NULL REFERENCES location,
    category_id      integer NOT NULL REFERENCES category,
    made_on          date NOT NULL,
    horizon_days     integer NOT NULL CHECK (horizon_days IN (7, 15, 30)),
    probability      numeric(5,4) NOT NULL CHECK (probability BETWEEN 0 AND 1),
    reorder_qty      numeric(14,2) NOT NULL CHECK (reorder_qty >= 0),
    PRIMARY KEY (model_version_id, location_id, category_id, made_on, horizon_days)
);

CREATE TABLE route_risk (
    model_version_id     integer NOT NULL REFERENCES model_version,
    route_id             integer NOT NULL REFERENCES route,
    made_on              date NOT NULL,
    target_day           date NOT NULL,
    closure_probability  numeric(5,4) NOT NULL CHECK (closure_probability BETWEEN 0 AND 1),
    expected_delay_hours numeric(6,2) NOT NULL CHECK (expected_delay_hours >= 0),
    PRIMARY KEY (model_version_id, route_id, made_on, target_day),
    CHECK (target_day > made_on)
);

-- ---------- 5. Plans and decisions ----------
CREATE TABLE plan (
    id         integer GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    plan_day   date NOT NULL,
    strategy   text NOT NULL CHECK (strategy IN ('lowest_cost', 'lowest_risk', 'balanced')),
    status     text NOT NULL DEFAULT 'proposed'
               CHECK (status IN ('proposed', 'approved', 'rejected')),
    total_cost numeric(14,2) NOT NULL CHECK (total_cost >= 0),
    params     jsonb NOT NULL DEFAULT '{}',
    created_by integer REFERENCES app_user,
    created_at timestamptz NOT NULL DEFAULT now(),
    decided_by integer REFERENCES app_user,
    decided_at timestamptz,
    -- Nobody can approve or reject a plan anonymously.
    CHECK ((status = 'proposed') = (decided_by IS NULL)),
    CHECK ((decided_by IS NULL) = (decided_at IS NULL))
);

CREATE TABLE plan_trip (
    id              integer GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    plan_id         integer NOT NULL REFERENCES plan ON DELETE CASCADE,
    vehicle_type_id integer NOT NULL REFERENCES vehicle_type
);
CREATE INDEX plan_trip_plan_ix ON plan_trip (plan_id);

CREATE TABLE plan_trip_leg (
    trip_id  integer NOT NULL REFERENCES plan_trip ON DELETE CASCADE,
    leg_no   integer NOT NULL CHECK (leg_no >= 1),
    route_id integer NOT NULL REFERENCES route,
    PRIMARY KEY (trip_id, leg_no)
);

CREATE TABLE plan_delivery (
    trip_id     integer NOT NULL REFERENCES plan_trip ON DELETE CASCADE,
    location_id integer NOT NULL REFERENCES location,
    category_id integer NOT NULL REFERENCES category,
    qty         numeric(14,2) NOT NULL CHECK (qty > 0),
    PRIMARY KEY (trip_id, location_id, category_id)
);

CREATE TABLE plan_unmet (
    plan_id     integer NOT NULL REFERENCES plan ON DELETE CASCADE,
    location_id integer NOT NULL REFERENCES location,
    category_id integer NOT NULL REFERENCES category,
    qty         numeric(14,2) NOT NULL CHECK (qty > 0),
    PRIMARY KEY (plan_id, location_id, category_id)
);

CREATE TABLE shipment (
    id             integer GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    plan_id        integer REFERENCES plan,
    origin_id      integer NOT NULL REFERENCES location,
    destination_id integer NOT NULL REFERENCES location,
    category_id    integer NOT NULL REFERENCES category,
    qty            numeric(14,2) NOT NULL CHECK (qty > 0),
    dispatched_on  date NOT NULL,
    expected_on    date NOT NULL,
    arrived_on     date,  -- empty means still in transit
    CHECK (origin_id <> destination_id),
    CHECK (expected_on >= dispatched_on),
    CHECK (arrived_on >= dispatched_on)
);
CREATE INDEX shipment_in_transit_ix ON shipment (destination_id, category_id)
    WHERE arrived_on IS NULL;

CREATE TABLE recommendation (
    id               integer GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    kind             text NOT NULL CHECK (kind IN
                     ('shortage', 'demand_rise', 'capacity', 'weather', 'replenish')),
    severity         text NOT NULL CHECK (severity IN ('info', 'warning', 'critical')),
    message          text NOT NULL,
    -- Numbers and rule behind the message. An empty explanation is refused.
    evidence         jsonb NOT NULL
                     CHECK (jsonb_typeof(evidence) = 'object' AND evidence <> '{}'),
    location_id      integer REFERENCES location,
    category_id      integer REFERENCES category,
    route_id         integer REFERENCES route,
    plan_id          integer REFERENCES plan ON DELETE CASCADE,
    model_version_id integer REFERENCES model_version,
    status           text NOT NULL DEFAULT 'open'
                     CHECK (status IN ('open', 'accepted', 'rejected')),
    created_at       timestamptz NOT NULL DEFAULT now(),
    decided_by       integer REFERENCES app_user,
    decided_at       timestamptz,
    CHECK ((status = 'open') = (decided_by IS NULL)),
    CHECK ((decided_by IS NULL) = (decided_at IS NULL))
);
CREATE INDEX recommendation_open_ix ON recommendation (created_at DESC)
    WHERE status = 'open';

-- ---------- 6. Simulator only ----------
CREATE TABLE sim.true_demand (
    location_id integer NOT NULL REFERENCES location,
    category_id integer NOT NULL REFERENCES category,
    day         date NOT NULL,
    demand_qty  numeric(14,2) NOT NULL CHECK (demand_qty >= 0),
    PRIMARY KEY (location_id, category_id, day)
);

CREATE TABLE sim.policy_run (
    id            integer GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    policy        text NOT NULL,
    seed          integer NOT NULL,
    start_day     date NOT NULL,
    end_day       date NOT NULL,
    config        jsonb NOT NULL DEFAULT '{}',
    stockout_days integer NOT NULL CHECK (stockout_days >= 0),
    unmet_kg      numeric(16,2) NOT NULL CHECK (unmet_kg >= 0),
    total_cost    numeric(16,2) NOT NULL CHECK (total_cost >= 0),
    created_at    timestamptz NOT NULL DEFAULT now(),
    CHECK (start_day <= end_day)
);

-- ---------- 7. Views ----------
-- Latest stock, stock in transit and days of supply.
-- Average use covers the last 30 days and skips stockout days, which understate need.
CREATE VIEW v_stock_status AS
SELECT p.location_id,
       p.category_id,
       last.day         AS as_of,
       last.closing_qty AS on_hand_qty,
       COALESCE(transit.qty, 0) AS in_transit_qty,
       use.avg_daily_use,
       round(last.closing_qty / NULLIF(use.avg_daily_use, 0), 1) AS days_of_supply
FROM stock_policy p
JOIN LATERAL (
    SELECT s.day, s.closing_qty FROM stock_daily s
    WHERE s.location_id = p.location_id AND s.category_id = p.category_id
    ORDER BY s.day DESC LIMIT 1
) last ON true
LEFT JOIN LATERAL (
    SELECT avg(s.issued_qty) AS avg_daily_use FROM stock_daily s
    WHERE s.location_id = p.location_id AND s.category_id = p.category_id
      AND s.day > last.day - 30 AND NOT s.is_stockout
) use ON true
LEFT JOIN LATERAL (
    SELECT sum(h.qty) AS qty FROM shipment h
    WHERE h.destination_id = p.location_id AND h.category_id = p.category_id
      AND h.arrived_on IS NULL
) transit ON true;

-- Load per trip, so an overloaded vehicle is easy to find.
CREATE VIEW v_trip_load AS
SELECT t.id AS trip_id, t.plan_id, v.capacity_kg,
       COALESCE(sum(d.qty * c.kg_per_unit), 0) AS load_kg,
       COALESCE(sum(d.qty * c.kg_per_unit), 0) > v.capacity_kg AS is_overloaded
FROM plan_trip t
JOIN vehicle_type v ON v.id = t.vehicle_type_id
LEFT JOIN plan_delivery d ON d.trip_id = t.id
LEFT JOIN category c ON c.id = d.category_id
GROUP BY t.id, t.plan_id, v.capacity_kg;

COMMIT;
