"""Add realistic record-keeping mistakes to the stock data, then find and repair them.

The mistakes are ours, so repairing them proves the code works. It does not prove that
the same rules would fix every problem in real records.
"""
import numpy as np
import pandas as pd

KEY = ["site", "category", "day"]


def add_mistakes(stock: pd.DataFrame, seed: int) -> pd.DataFrame:
    rng = np.random.default_rng([seed, 4])
    raw = stock.copy()
    pick = rng.permutation(len(raw))
    missing, typo, repeated = pick[:250], pick[250:400], pick[400:550]
    raw.loc[missing, "issued_qty"] = np.nan        # value not written down
    raw.loc[typo, "issued_qty"] *= 10              # extra zero typed
    raw = pd.concat([raw, raw.loc[repeated]])      # same record sent twice
    return raw.sample(frac=1, random_state=seed).reset_index(drop=True)


def clean(raw: pd.DataFrame) -> tuple[pd.DataFrame, dict]:
    """Repair records using the stock balance. Returns the data and a count of each fix."""
    table = raw.drop_duplicates()
    if table.duplicated(KEY).any():
        raise ValueError("two different records exist for the same site, category and day")
    table = table.sort_values(KEY, ignore_index=True)

    # The other columns tell us exactly what must have been issued.
    balance = table.opening_qty + table.received_qty - table.lost_qty - table.closing_qty
    missing = table.issued_qty.isna()
    wrong = ~missing & (table.issued_qty != balance)
    if (balance < 0).any():
        raise ValueError("stock increased without a receipt")
    table["issued_qty"] = balance

    same = table[["site", "category"]].eq(table[["site", "category"]].shift()).all(axis=1)
    if (same & (table.opening_qty != table.closing_qty.shift())).any():
        raise ValueError("opening stock does not match the previous day's closing stock")
    if (same & (table.day.diff().dt.days != 1)).any():
        raise ValueError("a day is missing")
    return table, {"repeated rows removed": len(raw) - len(table),
                   "missing issues filled": int(missing.sum()),
                   "wrong issues corrected": int(wrong.sum())}
