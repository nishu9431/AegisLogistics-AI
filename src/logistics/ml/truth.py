"""Hidden true demand. FOR SCORING ONLY: training code must never import this file."""
import numpy as np
import pandas as pd

from logistics.data.network import CATS, FORWARD
from logistics.db import connect


def true_demand(days: pd.DatetimeIndex) -> np.ndarray:
    """Day x series, in the same order as the panel."""
    with connect() as conn:
        rows = conn.execute("""SELECT l.code, c.code, d.day, d.demand_qty::float FROM sim.true_demand d
            JOIN location l ON l.id = d.location_id JOIN category c ON c.id = d.category_id
            WHERE d.day <= %s""", (days[-1].date(),)).fetchall()
    t = pd.DataFrame(rows, columns=["site", "category", "day", "q"])
    t["day"] = pd.to_datetime(t.day)
    columns = pd.MultiIndex.from_product([FORWARD, CATS])
    return t.pivot(index="day", columns=["site", "category"], values="q").reindex(index=days, columns=columns).to_numpy()
