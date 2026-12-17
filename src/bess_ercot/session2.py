"""Regulation deployment energy and real-time revenue, 2023 to 2026.

Main case C2: co-optimised day-ahead schedule (rolling 48 h, persistence forecast) with expected Regulation
deployment of 10% of each award, followed by real-time re-dispatch with the day's real-time prices known
(hourly; an upper bound for the real-time stage). The 15-minute upper bound on real-time arbitrage is in
rt15.py. Regulation deployment is tested at 0%, 5%, 10% and 20%.
"""
import json
import pandas as pd

from . import config, cooptim as co, panel as pn, rt

OUT = config.RESULTS_DIR / "revision"
DELTAS = [0.0, 0.05, 0.10, 0.20]
CENTRAL = 0.10


def main():
    panel = pn.load()
    rows = []
    for y in sorted(panel["year"].unique()):
        yp = panel[panel["year"] == y]
        for dl in DELTAS:
            da = co.run(yp, mode="naive", reg_deploy=dl)
            r_da = rt.summarise(rt.run(da, "da_only"))
            r_pf = rt.summarise(rt.run(da, "perfect"))
            row = {"year": int(y), "reg_deploy": dl, "days": int(yp["Delivery Date"].nunique()),
                   "da_energy": r_da["da_energy"], "as_revenue": r_da["as_rev"], "reg_energy": r_da["reg_energy_rt"],
                   "total_da_only": r_da["total_rev"], "rt_uplift_hourly_pf": r_pf["rt_imbalance"],
                   "total_with_rt_hourly_pf": r_pf["total_rev"], "cycles": r_pf["cycles"]}
            if dl == CENTRAL:
                da.to_csv(OUT / f"schedule_C2_{y}.csv.gz", index=False, compression="gzip")
            rows.append(row)
            print({k: (round(v) if isinstance(v, float) and abs(v) > 5 else v) for k, v in row.items()})
    df = pd.DataFrame(rows)
    b = pd.read_csv(OUT / "rt_arbitrage_bounds.csv")
    df = df.merge(b[["year", "da_hourly", "rt_15min"]], on="year", how="left")
    df["rt15_uplift_bound"] = df["rt_15min"] - df["da_hourly"]
    df["total_upper"] = df["total_da_only"] + df["rt15_uplift_bound"]
    df.to_csv(OUT / "session2_revenue.csv", index=False)
    return df


if __name__ == "__main__":
    main()
