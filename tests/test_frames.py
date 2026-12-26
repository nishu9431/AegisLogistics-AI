"""Needs the database to be running and loaded, and the M5 file to be prepared."""
import pytest

from logistics.config import M5_PARQUET, M5_TEST_START, TEST_START
from logistics.data.frames import demand_history, m5_history, road_history
from logistics.db import connect


@pytest.fixture(scope="module", autouse=True)
def need_data():
    try:
        with connect() as conn:
            loaded = conn.execute("SELECT EXISTS (SELECT FROM stock_daily)").fetchone()[0]
    except Exception as error:
        pytest.skip(f"database not available: {error}")
    if not loaded or not M5_PARQUET.exists():
        pytest.skip("data not loaded")


def test_final_test_period_is_hidden_unless_asked_for():
    assert demand_history().day.max() < demand_history(include_test=True).day.max()
    assert str(demand_history().day.max().date()) < TEST_START
    assert str(road_history().day.max().date()) < TEST_START
    assert str(m5_history().date.max().date()) < M5_TEST_START


def test_true_demand_is_never_returned():
    assert not {"demand_qty", "true_demand"} & set(demand_history().columns)


def test_joins_keep_every_row_once():
    d, r = demand_history(include_test=True), road_history(include_test=True)
    assert len(d) == 8 * 6 * 1096 and not d.duplicated(["site", "category", "day"]).any()
    assert len(r) == 19 * 1096 and not r.duplicated(["origin", "destination", "day"]).any()
