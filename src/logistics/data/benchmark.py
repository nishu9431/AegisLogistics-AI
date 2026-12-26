"""Prepare the real M5 Walmart sales data used to test our forecasting method.

It is grouped to store x department, giving 70 daily series: close in number to our 48.
Run: uv run python -m logistics.data.benchmark
"""
import hashlib
import zipfile

import pandas as pd
import requests

from logistics.config import M5_PARQUET, M5_ZIP

URL = "https://zenodo.org/api/records/12636070/files/m5-forecasting-accuracy.zip/content"
MD5 = "86f57416a314197f40a17cc6fc60cbb4"


def download() -> None:
    if not M5_ZIP.exists():
        M5_ZIP.parent.mkdir(parents=True, exist_ok=True)
        part = M5_ZIP.with_suffix(".part")
        with requests.get(URL, stream=True, timeout=60) as reply, open(part, "wb") as f:
            reply.raise_for_status()
            for chunk in reply.iter_content(1 << 20):
                f.write(chunk)
        part.rename(M5_ZIP)
    if hashlib.md5(M5_ZIP.read_bytes()).hexdigest() != MD5:
        raise ValueError(f"{M5_ZIP} is damaged; delete it and run again")


def _read(archive: zipfile.ZipFile, filename: str, **options) -> pd.DataFrame:
    path = next(n for n in archive.namelist() if n.endswith(filename))
    with archive.open(path) as f:
        return pd.read_csv(f, **options)


def prepare() -> pd.DataFrame:
    with zipfile.ZipFile(M5_ZIP) as archive:
        days = [f"d_{i}" for i in range(1, 1942)]
        sales = _read(archive, "sales_train_evaluation.csv",
                      usecols=["store_id", "dept_id", *days], dtype=dict.fromkeys(days, "int32"))
        calendar = _read(archive, "calendar.csv")
    wide = sales.groupby(["store_id", "dept_id"])[days].sum()
    long = wide.rename_axis(columns="d").stack().rename("units").reset_index()
    calendar["has_event"] = calendar.event_name_1.notna()
    long = long.merge(calendar[["d", "date", "has_event"]], on="d", validate="many_to_one")
    long["date"] = pd.to_datetime(long.date)
    return long[["store_id", "dept_id", "date", "units", "has_event"]].sort_values(
        ["store_id", "dept_id", "date"], ignore_index=True)


if __name__ == "__main__":
    download()
    table = prepare()
    M5_PARQUET.parent.mkdir(parents=True, exist_ok=True)
    table.to_parquet(M5_PARQUET, index=False)
    series = table.groupby(["store_id", "dept_id"]).ngroups
    print(f"Saved {len(table):,} rows, {series} series, {table.date.min():%Y-%m-%d} to {table.date.max():%Y-%m-%d}")
