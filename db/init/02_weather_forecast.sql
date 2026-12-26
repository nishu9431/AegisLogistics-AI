-- Weather forecasts shown to planners. Safe to run again: it deletes nothing.
-- Existing database: docker compose exec -T db sh -c 'psql -X -U $POSTGRES_USER -d $POSTGRES_DB' < db/init/02_weather_forecast.sql
\set ON_ERROR_STOP on
BEGIN;
CREATE TABLE IF NOT EXISTS weather_forecast (
    location_id integer NOT NULL REFERENCES location,
    made_on     date NOT NULL,          -- day the forecast was issued
    target_day  date NOT NULL,
    temp_min_c  numeric(4,1) NOT NULL,
    temp_max_c  numeric(4,1) NOT NULL,
    rain_mm     numeric(6,1) NOT NULL CHECK (rain_mm >= 0),
    snow_cm     numeric(6,1) NOT NULL CHECK (snow_cm >= 0),
    wind_kmh    numeric(5,1) NOT NULL CHECK (wind_kmh >= 0),
    source_id   integer NOT NULL REFERENCES data_source,
    PRIMARY KEY (location_id, made_on, target_day),
    CHECK (target_day >= made_on),      -- a live forecast includes today
    CHECK (temp_min_c <= temp_max_c)
);
COMMIT;
