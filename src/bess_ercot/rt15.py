"""Upper bound on real-time energy arbitrage at 15-minute resolution (perfect foresight within each day,
same battery, efficiency and daily throughput limit; empty at the start and end of each day), compared
with the same bound on hourly day-ahead prices. Measures how much value lies in intra-hour price spikes."""
import numpy as np
import pandas as pd
from scipy.optimize import Bounds, LinearConstraint, milp
from scipy.sparse import coo_matrix

from . import config
from .panel import PROCESSED


def arbitrage(prices: np.ndarray, dt: float) -> float:
    n = len(prices); P, E, eta = config.POWER_MW, config.USABLE_MWH, config.ETA
    # x = [c (MW), d (MW), s (MWh), z]
    rows, cols, vals, lo, hi = [], [], [], [], []
    r = 0
    for t in range(n):
        ent = [(2 * n + t, 1.0), (t, -eta * dt), (n + t, dt / eta)] + ([(2 * n + t - 1, -1.0)] if t else [])
        for c_, v in ent: rows.append(r); cols.append(c_); vals.append(v)
        lo.append(0); hi.append(0); r += 1
        for c_, v in [(t, 1.0), (3 * n + t, -P)]: rows.append(r); cols.append(c_); vals.append(v)
        lo.append(-np.inf); hi.append(0); r += 1
        for c_, v in [(n + t, 1.0), (3 * n + t, P)]: rows.append(r); cols.append(c_); vals.append(v)
        lo.append(-np.inf); hi.append(P); r += 1
    for t in range(n): rows.append(r); cols.append(n + t); vals.append(dt)
    lo.append(-np.inf); hi.append(config.DAILY_DISCHARGE_LIMIT_MWH); r += 1
    rows.append(r); cols.append(3 * n - 1); vals.append(1.0); lo.append(0); hi.append(0); r += 1
    obj = np.r_[prices * dt, -prices * dt, np.zeros(2 * n)]
    ub = np.r_[np.full(n, P), np.full(n, P), np.full(n, E), np.ones(n)]
    integ = np.r_[np.zeros(3 * n), np.ones(n)]
    res = milp(obj, integrality=integ, bounds=Bounds(np.zeros(4 * n), ub),
               constraints=LinearConstraint(coo_matrix((vals, (rows, cols)), shape=(r, 4 * n)).tocsr(), lo, hi),
               options={"mip_rel_gap": 1e-6})
    return -float(res.fun)


def main():
    q = pd.read_csv(PROCESSED / "rt_15min.csv.gz", parse_dates=["Delivery Date"])
    h = pd.read_csv(PROCESSED / "hourly_panel.csv", parse_dates=["Delivery Date"])
    rows = []
    for y in sorted(h["year"].unique()):
        qy, hy = q[q["year"] == y], h[h["year"] == y]
        rt15 = sum(arbitrage(g["rt_price"].to_numpy(float), 0.25) for _, g in qy.groupby("Delivery Date", sort=True))
        rth = sum(arbitrage(g["rt_price"].to_numpy(float), 1.0) for _, g in hy.groupby("Delivery Date", sort=True))
        da = sum(arbitrage(g["da_price"].to_numpy(float), 1.0) for _, g in hy.groupby("Delivery Date", sort=True))
        rows.append({"year": y, "days": hy["Delivery Date"].nunique(), "da_hourly": da, "rt_hourly": rth, "rt_15min": rt15})
        print(rows[-1])
    df = pd.DataFrame(rows)
    df.to_csv(config.RESULTS_DIR / "revision" / "rt_arbitrage_bounds.csv", index=False)
    return df


if __name__ == "__main__":
    main()
