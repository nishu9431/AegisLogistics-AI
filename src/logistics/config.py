"""Paths and fixed settings shared by every script."""
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
DATA = ROOT / "data"
WEATHER_CSV = DATA / "weather" / "weather_daily.csv"
NORMALS_CSV = DATA / "weather" / "typical_temperature.csv"
M5_ZIP = DATA / "raw" / "m5-forecasting-accuracy.zip"
M5_PARQUET = DATA / "processed" / "m5_store_dept_daily.parquet"
SYNTHETIC = DATA / "synthetic"

START, END = "2023-01-01", "2025-12-31"  # three full calendar years
SEED = 42

# Data from this day on is the final exam. Do not explore or tune on it.
TEST_START = "2025-07-01"
M5_TEST_START = "2015-11-23"  # the same rule for the last six months of M5

FORECASTS = DATA / "forecasts"   # validation and test forecasts of every model
MODELS = ROOT / "models"
HORIZONS = (7, 15, 30)

# Each period: models train on data up to "cut", then forecast until "end".
# Validation periods are for choosing a model. The test is used once, after the choice.
PERIODS = {
    "ours": {"val1": ("2024-06-30", "2024-12-31"), "val2": ("2024-12-31", "2025-06-30"),
             "test": ("2025-06-30", "2025-12-31"),
             "final": ("2025-12-31", None)},   # the model that is put to use
    "m5": {"val1": ("2014-11-22", "2015-05-22"), "val2": ("2015-05-22", "2015-11-22"),
           "test": ("2015-11-22", "2016-05-22")},
}
