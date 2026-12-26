-- Checks that good data is accepted, bad data is refused and views are correct.
-- Everything is rolled back, so no test data stays in the database.
\set ON_ERROR_STOP on
\set QUIET on
BEGIN;

-- Runs a statement that must fail with the given error code.
CREATE FUNCTION pg_temp.must_fail(label text, stmt text, expected text) RETURNS void
LANGUAGE plpgsql AS $$
BEGIN
    BEGIN
        EXECUTE stmt;
    EXCEPTION WHEN OTHERS THEN
        IF SQLSTATE = expected THEN
            RAISE NOTICE 'PASS refused: %', label;
            RETURN;
        END IF;
        RAISE EXCEPTION 'FAIL %: got % (%)', label, SQLSTATE, SQLERRM;
    END;
    RAISE EXCEPTION 'FAIL %: bad data was accepted', label;
END $$;

CREATE FUNCTION pg_temp.must_be(label text, ok boolean) RETURNS void
LANGUAGE plpgsql AS $$
BEGIN
    IF ok IS NOT TRUE THEN RAISE EXCEPTION 'FAIL %', label; END IF;
    RAISE NOTICE 'PASS correct: %', label;
END $$;

\o /dev/null
-- The database may already have a live model; switch it off inside this rolled-back test.
UPDATE model_version SET is_active = false;
-- Small fictional network with fixed ids
INSERT INTO app_user OVERRIDING SYSTEM VALUE VALUES (901, 'Test@example.com', 'x', 'planner');
INSERT INTO data_source OVERRIDING SYSTEM VALUE VALUES (901, 'test', 'synthetic');
INSERT INTO location OVERRIDING SYSTEM VALUE VALUES
 (901, 'T-C', 'Test central', 'central', 500,  ST_MakePoint(0, 0)),
 (902, 'T-F', 'Test forward', 'forward', 3000, ST_MakePoint(30, 40));
INSERT INTO category OVERRIDING SYSTEM VALUE VALUES (901, 'T-FUEL', 'Test fuel', 'litre', 0.8);
INSERT INTO vehicle_type OVERRIDING SYSTEM VALUE VALUES (901, 'Test truck', 1000, 40, 100, 5, 15);
INSERT INTO route OVERRIDING SYSTEM VALUE VALUES
 (901, 901, 902, 62, 3200, 9, ST_MakeLine(ST_MakePoint(0, 0), ST_MakePoint(30, 40)));
INSERT INTO stock_policy VALUES (902, 901, 3, 100000);
INSERT INTO model_version (task, algorithm, train_start, train_end, artifact_path, is_active)
 VALUES ('demand', 'test', '2025-01-01', '2025-06-30', 'test', true);
-- 29 normal days issuing 10, then one stockout day issuing 0
INSERT INTO stock_daily
 SELECT 902, 901, date '2025-01-01' + i, 390 - 10*i, 0, 10, 0, 380 - 10*i, false, 901
 FROM generate_series(0, 28) i;
INSERT INTO stock_daily VALUES (902, 901, '2025-01-30', 100, 0, 0, 0, 100, true, 901);
INSERT INTO shipment (origin_id, destination_id, category_id, qty, dispatched_on, expected_on, arrived_on)
 VALUES (901, 902, 901, 50, '2025-01-29', '2025-02-01', NULL),
        (901, 902, 901, 70, '2025-01-01', '2025-01-04', '2025-01-05');
INSERT INTO plan OVERRIDING SYSTEM VALUE VALUES (901, '2025-02-01', 'balanced', DEFAULT, 500);
INSERT INTO plan_trip OVERRIDING SYSTEM VALUE VALUES (901, 901, 901), (902, 901, 901);
INSERT INTO plan_delivery VALUES (901, 902, 901, 1250), (902, 902, 901, 1251);

-- Correct results
SELECT pg_temp.must_be('days of supply skips stockout days (100 / 10 = 10)',
  (SELECT days_of_supply = 10 AND on_hand_qty = 100 FROM v_stock_status WHERE location_id = 902));
SELECT pg_temp.must_be('only unarrived shipments count as in transit',
  (SELECT in_transit_qty = 50 FROM v_stock_status WHERE location_id = 902));
SELECT pg_temp.must_be('exactly full truck is not overloaded, slightly over is',
  (SELECT NOT a.is_overloaded AND b.is_overloaded FROM v_trip_load a, v_trip_load b
   WHERE a.trip_id = 901 AND b.trip_id = 902));
SELECT pg_temp.must_be('map distance is in km (30-40-50 triangle)',
  (SELECT ST_Distance(a.geom, b.geom) = 50 FROM location a, location b
   WHERE a.id = 901 AND b.id = 902));

-- Bad data (23514 = check, 23505 = duplicate, 23503 = missing reference)
SELECT pg_temp.must_fail('stock that does not add up',
 $$INSERT INTO stock_daily VALUES (902,901,'2025-03-01',100,0,10,0,95,false,901)$$, '23514');
SELECT pg_temp.must_fail('negative stock',
 $$INSERT INTO stock_daily VALUES (902,901,'2025-03-01',5,0,10,0,-5,false,901)$$, '23514');
SELECT pg_temp.must_fail('two stock rows for one day',
 $$INSERT INTO stock_daily VALUES (902,901,'2025-01-30',1,0,0,0,1,false,901)$$, '23505');
SELECT pg_temp.must_fail('stock without a known data source',
 $$INSERT INTO stock_daily VALUES (902,901,'2025-03-01',1,0,0,0,1,false,999)$$, '23503');
SELECT pg_temp.must_fail('same email in different case',
 $$INSERT INTO app_user (email,password_hash,role) VALUES ('test@EXAMPLE.com','x','viewer')$$, '23505');
SELECT pg_temp.must_fail('unknown role',
 $$INSERT INTO app_user (email,password_hash,role) VALUES ('b@example.com','x','boss')$$, '23514');
SELECT pg_temp.must_fail('real-world GPS coordinates on the fictional map',
 $$INSERT INTO location (code,name,kind,elevation_m,geom)
   VALUES ('G','G','forward',1,ST_SetSRID(ST_MakePoint(1,1),4326))$$, '23514');
SELECT pg_temp.must_fail('forecast for a day already past',
 $$INSERT INTO forecast_daily SELECT id,902,901,'2025-07-10','2025-07-10',1,2,3
   FROM model_version WHERE algorithm='test'$$, '23514');
SELECT pg_temp.must_fail('forecast range in the wrong order',
 $$INSERT INTO forecast_daily SELECT id,902,901,'2025-07-10','2025-07-11',5,2,3
   FROM model_version WHERE algorithm='test'$$, '23514');
SELECT pg_temp.must_fail('unsupported 10-day horizon',
 $$INSERT INTO forecast_total SELECT id,902,901,'2025-07-10',10,1,2,3
   FROM model_version WHERE algorithm='test'$$, '23514');
SELECT pg_temp.must_fail('second active model for one task',
 $$INSERT INTO model_version (task,algorithm,train_start,train_end,artifact_path,is_active)
   VALUES ('demand','test2','2025-01-01','2025-06-30','x',true)$$, '23505');
SELECT pg_temp.must_fail('closed road with a measured delay',
 $$INSERT INTO route_status_daily VALUES (901,'2025-01-01',true,2,901)$$, '23514');
SELECT pg_temp.must_fail('open road with no delay value',
 $$INSERT INTO route_status_daily VALUES (901,'2025-01-01',false,NULL,901)$$, '23514');
SELECT pg_temp.must_fail('plan approved by nobody',
 $$UPDATE plan SET status='approved' WHERE id=901$$, '23514');
SELECT pg_temp.must_fail('recommendation with no evidence',
 $$INSERT INTO recommendation (kind,severity,message,evidence)
   VALUES ('shortage','info','x','{}')$$, '23514');
SELECT pg_temp.must_fail('recommendation accepted by nobody',
 $$INSERT INTO recommendation (kind,severity,message,evidence,status)
   VALUES ('shortage','info','x','{"a":1}','accepted')$$, '23514');
SELECT pg_temp.must_fail('weather forecast for a day before it was made',
 $$INSERT INTO weather_forecast VALUES (902,'2025-07-10','2025-07-09',-5,2,0,3,20,901)$$, '23514');
SELECT pg_temp.must_fail('weather forecast with negative snow',
 $$INSERT INTO weather_forecast VALUES (902,'2025-07-10','2025-07-11',-5,2,0,-3,20,901)$$, '23514');

-- A properly signed approval must work
UPDATE plan SET status='approved', decided_by=901, decided_at=now() WHERE id=901;
SELECT pg_temp.must_be('signed approval is accepted',
  (SELECT status = 'approved' FROM plan WHERE id = 901));
\o
ROLLBACK;
\echo ALL SCHEMA TESTS PASSED
