"""Download daily weather once and keep it in the project, so the demo works offline.

Source: Open-Meteo historical API (https://open-meteo.com), CC BY 4.0.
Run: uv run python -m logistics.data.weather
"""
import sys

import pandas as pd
import requests

from logistics.config import END, START, WEATHER_CSV
from logistics.data.network import SITES

URL = "https://archive-api.open-meteo.com/v1/archive"
FIELDS = {
    "temperature_2m_min": "temp_min_c",
    "temperature_2m_max": "temp_max_c",
    "rain_sum": "rain_mm",
    "snowfall_sum": "snow_cm",
    "wind_speed_10m_max": "wind_kmh",
}


def download() -> pd.DataFrame:
    reply = requests.get(URL, timeout=120, params={
        "latitude": ",".join(str(s.lat) for s in SITES),
        "longitude": ",".join(str(s.lon) for s in SITES),
        "start_date": START, "end_date": END,
        "daily": ",".join(FIELDS), "timezone": "America/Denver",
    })
    reply.raise_for_status()
    frames = []
    for site, block in zip(SITES, reply.json(), strict=True):
        frame = pd.DataFrame(block["daily"]).rename(columns={"time": "day", **FIELDS})
        frame.insert(0, "site", site.code)
        frames.append(frame)
    return pd.concat(frames, ignore_index=True)


def check(w: pd.DataFrame) -> None:
    """Stop if days are missing or values are impossible."""
    days = len(pd.date_range(START, END))
    if len(w) != days * len(SITES) or w.duplicated(["site", "day"]).any():
        raise ValueError("weather has missing or repeated days")
    if w.isna().any().any():
        raise ValueError(f"weather has empty values: {w.isna().sum().to_dict()}")
    if (w.temp_min_c > w.temp_max_c).any() or (w[["rain_mm", "snow_cm", "wind_kmh"]] < 0).any().any():
        raise ValueError("weather has impossible values")


def load() -> pd.DataFrame:
    w = pd.read_csv(WEATHER_CSV, parse_dates=["day"])
    check(w)
    return w


if __name__ == "__main__":
    if WEATHER_CSV.exists() and "--force" not in sys.argv:
        print(f"Already downloaded: {WEATHER_CSV} (use --force to replace)")
    else:
        table = download()
        check(table)
        WEATHER_CSV.parent.mkdir(parents=True, exist_ok=True)
        table.to_csv(WEATHER_CSV, index=False)
        print(f"Saved {len(table):,} rows to {WEATHER_CSV}")
