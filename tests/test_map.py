"""These tests read the project database and change nothing."""
import pytest

from logistics.data.network import ROADS, SITES
from logistics.db import connect
from logistics.geo.layers import layers


@pytest.fixture(scope="module")
def data():
    with connect() as conn, conn.cursor() as cur:
        d = layers(cur)
    if not d["trips"]:
        pytest.skip("run logistics.plan.live first")
    return d


def test_every_site_and_road_is_on_the_flat_map(data):
    assert len(data["sites"]["features"]) == len(SITES) and len(data["roads"]["features"]) == len(ROADS)
    place = {f["properties"]["code"]: f["geometry"]["coordinates"] for f in data["sites"]["features"]}
    assert all(place[s.code] == [s.x, s.y] for s in SITES)          # invented positions, not the weather towns
    for f in data["roads"]["features"]:
        line = f["geometry"]["coordinates"]
        assert line[0] == place[f["properties"]["from"]] and line[-1] == place[f["properties"]["to"]]
        assert len(f["properties"]["risk"]) == 7


def test_truck_lines_leave_and_return_to_the_same_depot(data):
    place = {f["properties"]["name"]: f["geometry"]["coordinates"] for f in data["sites"]["features"]}
    depots = [f["geometry"]["coordinates"] for f in data["sites"]["features"] if f["properties"]["kind"] == "regional"]
    for plan in data["trips"].values():
        for f in plan["features"]:
            line, p = f["geometry"]["coordinates"], f["properties"]
            assert line[0] == line[-1] and line[0] in depots
            assert p["load_kg"] <= p["capacity_kg"] and p["stops"] and all(place[s] in line for s in p["stops"])


def test_warning_levels_match_the_numbers(data):
    for f in data["sites"]["features"]:
        p = f["properties"]
        if p["kind"] == "forward":
            want = "critical" if p["shortage_chance_7_days"] >= .8 else "warning" if p["shortage_chance_7_days"] >= .5 else "ok"
            assert p["level"] == want and (p["supplies_at_risk"] > 0) == (want != "ok") and len(p["forecast"]) == 7
