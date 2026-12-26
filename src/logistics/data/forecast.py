"""Weather forecasts as they were issued at the time, plus the current forecast.

Recorded weather is not a fair input for planning: nobody knew it in advance. Open-Meteo keeps
old forecasts, so tests can use what a planner would really have seen.
  offset 1 = forecast issued one day before that hour, ... offset 7 = seven days before.
A plan made on the morning of day t uses only offset d+1 for day t+d. Every such value was issued
on day t-1. (Offset d would include runs from later on day t.)

Source: Open-Meteo (https://open-meteo.com), CC BY 4.0. Weather towns only; no other data is sent.
Run: uv run python -m logistics.data.forecast            (archive, skipped if already saved)
     uv run python -m logistics.data.forecast --now      (show the current forecast)
"""
import sys
import time
from datetime import date, datetime, timedelta
from zoneinfo import ZoneInfo

import numpy as np
import pandas as pd
import requests

from logistics.config import DATA, END
from logistics.data.network import SITES

ARCHIVE_URL = "https://previous-runs-api.open-meteo.com/v1/forecast"
NOW_URL = "https://api.open-meteo.com/v1/forecast"
ARCHIVE_CSV = DATA / "weather" / "weather_forecasts.csv.gz"
CACHE_CSV = DATA / "weather" / "cache" / "current_forecast.csv"
ZONE = "America/Denver"
OFFSETS = range(1, 8)
DAYS = 7                                       # a plan sees today (d=0) up to d=6
FIRST = "2024-01-01"                           # the archive starts here
VALUES = ["temp_min_c", "temp_max_c", "rain_mm", "snow_cm", "wind_kmh"]
HOURLY = {"temperature_2m": ("temp_min_c", "min"), "precipitation": ("water_mm", "sum"),
          "snowfall": ("snow_cm", "sum"), "wind_speed_10m": ("wind_kmh", "max")}


def rain_from(water_mm, snow_cm):
    """Rain = all precipitation minus melted snow (1 mm of water makes 0.7 cm of snow).

    The archive's own rain field starts in December 2024 and leaves out showers in some models.
    """
    return (water_mm - snow_cm / .7).clip(lower=0)


def _get(url, params, tries=5):
    """Short waits, several tries: a stalled connection must not hang the planner."""
    for i in range(tries):
        try:
            reply = requests.get(url, params=params, timeout=(5, 20))
            if reply.status_code != 429 or i == tries - 1:
                reply.raise_for_status()
                return reply.json()
            time.sleep(15)                     # the free service limits calls per minute
        except (requests.Timeout, requests.ConnectionError):
            if i == tries - 1:
                raise


def daily(hourly: dict, offset: int) -> pd.DataFrame:
    """Turn 24 hourly values into daily ones. A day with any missing hour stays empty."""
    day = pd.to_datetime(pd.Series(hourly["time"])).dt.normalize()
    out = {}
    for name, (col, how) in HOURLY.items():
        g = pd.Series(hourly[f"{name}_previous_day{offset}"], dtype=float).groupby(day)
        full = g.count() == g.size()
        out[col] = g.agg(how).where(full)
        if name == "temperature_2m":
            out["temp_max_c"] = g.max().where(full)
    out["rain_mm"] = rain_from(out["water_mm"], out["snow_cm"])
    return pd.DataFrame(out)[VALUES].round(1).rename_axis("day").reset_index().assign(offset=offset)


def download(start: str, end: str, pause: float = 11) -> pd.DataFrame:
    frames = []
    for s in SITES:
        block = _get(ARCHIVE_URL, {"latitude": s.lat, "longitude": s.lon, "start_date": start, "end_date": end,
                                   "timezone": ZONE, "hourly": ",".join(f"{v}_previous_day{o}" for v in HOURLY for o in OFFSETS)})
        frames += [daily(block["hourly"], o).assign(site=s.code) for o in OFFSETS]
        print(f"{s.code} done", flush=True)
        time.sleep(pause)
    f = pd.concat(frames, ignore_index=True)
    f["made_on"] = f.day - pd.to_timedelta(f.offset, unit="D")
    return f[["site", "made_on", "day", "offset", *VALUES]].sort_values(["site", "made_on", "day"]).reset_index(drop=True)


def load() -> pd.DataFrame:
    f = pd.read_csv(ARCHIVE_CSV, parse_dates=["made_on", "day"])
    if f.duplicated(["site", "made_on", "day"]).any() or (f.made_on >= f.day).any():
        raise ValueError("forecast archive has repeated rows or a forecast made after its day")
    if (f[["rain_mm", "snow_cm", "wind_kmh"]] < 0).any().any() or (f.temp_min_c > f.temp_max_c).any():
        raise ValueError("forecast archive has impossible values")
    return f


def cube(f: pd.DataFrame, days: pd.DatetimeIndex, col: str) -> np.ndarray:
    """Plan day x days ahead (0-6) x site. Row t holds only values issued on day t-1."""
    out = np.full((len(days), DAYS, len(SITES)), np.nan)
    t = days.get_indexer(f.made_on + pd.Timedelta(days=1))
    s = f.site.map({s.code: i for i, s in enumerate(SITES)}).to_numpy()
    ok = t >= 0
    out[t[ok], f.offset.to_numpy()[ok] - 1, s[ok]] = f[col].to_numpy()[ok]
    return out


def current() -> pd.DataFrame:
    """The newest forecast for today and the next six days."""
    names = dict(temperature_2m_min="temp_min_c", temperature_2m_max="temp_max_c", precipitation_sum="water_mm",
                 snowfall_sum="snow_cm", wind_speed_10m_max="wind_kmh")
    blocks = _get(NOW_URL, {"latitude": ",".join(str(s.lat) for s in SITES), "longitude": ",".join(str(s.lon) for s in SITES),
                            "daily": ",".join(names), "forecast_days": DAYS, "timezone": ZONE}, tries=2)
    f = pd.concat([pd.DataFrame(b["daily"]).rename(columns={"time": "day", **names}).assign(site=s.code)
                   for s, b in zip(SITES, blocks, strict=True)], ignore_index=True)
    f["day"] = pd.to_datetime(f.day)
    f["made_on"] = f.day.min()
    f["rain_mm"] = rain_from(f.water_mm, f.snow_cm).round(1)
    return f[["site", "made_on", "day", *VALUES]]


def today() -> date:
    return datetime.now(ZoneInfo(ZONE)).date()


def for_plan(plan_day: date):
    """Forecast for a plan made on `plan_day`: (table or None, where it came from).

    Order: saved archive, live service, last saved copy of the same day. If none works the answer
    is None, and the planner falls back to the road model that needs no forecast.
    """
    if ARCHIVE_CSV.exists():
        f = load()
        f = f[f.made_on == pd.Timestamp(plan_day) - timedelta(days=1)]
        if len(f) == len(SITES) * DAYS and f[VALUES].notna().all().all():
            return f.drop(columns="offset").reset_index(drop=True), "archive"
    if plan_day != today():
        return None, "unavailable"
    try:
        f = current()
        if f[VALUES].isna().any().any():
            raise ValueError("the service returned empty values")
        CACHE_CSV.parent.mkdir(parents=True, exist_ok=True)
        f.to_csv(CACHE_CSV, index=False)
        return f, "live"
    except (requests.RequestException, ValueError, KeyError) as problem:
        print(f"Live weather failed ({type(problem).__name__}).")
        if CACHE_CSV.exists():
            f = pd.read_csv(CACHE_CSV, parse_dates=["made_on", "day"])
            if f.made_on.max().date() == plan_day:
                return f, "cache"
        return None, "unavailable"


if __name__ == "__main__":
    if "--now" in sys.argv:
        table, origin = for_plan(today())
        print(f"Source: {origin}")
        if table is not None:
            print(table.pivot(index="site", columns="day", values="snow_cm").rename(columns=lambda d: f"{d:%d %b}").to_string())
    elif ARCHIVE_CSV.exists() and "--force" not in sys.argv:
        print(f"Already downloaded: {ARCHIVE_CSV} (use --force to replace)")
    else:
        # Seven extra days, so the plan for the day after the history ends has a full forecast.
        f = download(FIRST, str(date.fromisoformat(END) + timedelta(days=DAYS)))
        f = f[f.made_on <= END]
        ARCHIVE_CSV.parent.mkdir(parents=True, exist_ok=True)
        f.to_csv(ARCHIVE_CSV, index=False)
        print(f"Saved {len(f):,} rows to {ARCHIVE_CSV}")
