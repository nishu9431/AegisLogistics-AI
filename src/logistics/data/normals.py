"""Typical temperature for each site and day of the year, from 2013-2022 weather.

Forecasts may use this because all of it was known before our history starts in 2023.
Source: Open-Meteo historical API (https://open-meteo.com), CC BY 4.0.
Run: uv run python -m logistics.data.normals
"""
import sys

import pandas as pd
import requests

from logistics.config import NORMALS_CSV
from logistics.data.network import SITES
from logistics.data.weather import URL


def download() -> pd.DataFrame:
    reply = requests.get(URL, timeout=180, params={
        "latitude": ",".join(str(s.lat) for s in SITES),
        "longitude": ",".join(str(s.lon) for s in SITES),
        "start_date": "2013-01-01", "end_date": "2022-12-31",
        "daily": "temperature_2m_min,temperature_2m_max", "timezone": "America/Denver",
    })
    reply.raise_for_status()
    out = []
    for site, block in zip(SITES, reply.json(), strict=True):
        d = block["daily"]
        t = pd.DataFrame({"day": pd.to_datetime(d["time"]),
                          "temp": (pd.Series(d["temperature_2m_min"]) + pd.Series(d["temperature_2m_max"])) / 2})
        if t.temp.isna().any():
            raise ValueError(f"missing temperatures for {site.code}")
        by_day = t.groupby(t.day.dt.dayofyear).temp.mean().reindex(range(1, 367)).interpolate()
        # 15-day centred average; the year is wrapped so 1 January follows 31 December
        wrapped = pd.concat([by_day.iloc[-7:], by_day, by_day.iloc[:7]])
        smooth = wrapped.rolling(15, center=True).mean().iloc[7:-7]
        out.append(pd.DataFrame({"site": site.code, "day_of_year": range(1, 367), "typical_temp_c": smooth.round(2).to_numpy()}))
    return pd.concat(out, ignore_index=True)


if __name__ == "__main__":
    if NORMALS_CSV.exists() and "--force" not in sys.argv:
        print(f"Already downloaded: {NORMALS_CSV} (use --force to replace)")
    else:
        table = download()
        table.to_csv(NORMALS_CSV, index=False)
        print(f"Saved {len(table):,} rows to {NORMALS_CSV}")
