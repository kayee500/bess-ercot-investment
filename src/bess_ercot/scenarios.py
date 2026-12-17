"""Data-centre load scenarios.

Instead of uniform price multipliers, new data-centre load is added to ERCOT's hourly net load and prices
respond along an empirical supply curve, so the battery's dispatch changes.

Price response. For each calendar quarter, a monotone (isotonic) supply curve F of day-ahead HB_NORTH price
on ERCOT net load (load - wind - solar) is fitted. Each hour's counterfactual price keeps its residual:
    p'_t = p_t + F(NL_t + dL_t) - F(NL_t),
with linear extrapolation beyond the observed range using the slope of the top decile. Ancillary-service
prices are held at observed values (a conservative choice for batteries, since added load would, if
anything, raise reserve requirements).

Scenarios on the 2025 reference year:
  load size  dL = 5, 10, 20 GW (5.9 GW of large loads was energised by April 2026; ERCOT's TSP-submitted
             data-centre forecasts run far higher and ERCOT treats them as not yet credible)
  load shape flat (100% load factor) or flexible (load curtailed in each quarter's 1% highest-price hours)
  supply     none (short run), or new solar sized to supply half or all of the added energy (solar dominates the queue)
"""
import json

import numpy as np
import pandas as pd
from sklearn.isotonic import IsotonicRegression

from . import config, cooptim as co, rt
from .panel import PROCESSED

OUT = config.RESULTS_DIR / "revision"


def fit_curves(p: pd.DataFrame) -> dict:
    curves = {}
    for q, g in p.groupby(p["Delivery Date"].dt.to_period("Q")):
        x, y = g["net_load_mw"].to_numpy(float), g["da_price"].to_numpy(float)
        iso = IsotonicRegression(out_of_bounds="clip").fit(x, y)
        xs = np.sort(x); top = xs[int(0.9 * len(xs)):]
        slope = max(np.polyfit(top, iso.predict(top), 1)[0], 0.0) if len(top) > 5 else 0.0
        curves[q] = (iso, xs.min(), xs.max(), slope)
    return curves


def F(curve, x):
    iso, lo, hi, slope = curve
    return iso.predict(np.clip(x, lo, hi)) + slope * np.maximum(x - hi, 0)


def counterfactual(p: pd.DataFrame, curves: dict, dL: np.ndarray) -> np.ndarray:
    out = p["da_price"].to_numpy(float).copy()
    qs = p["Delivery Date"].dt.to_period("Q")
    for q, idx in p.groupby(qs).indices.items():
        nl = p["net_load_mw"].to_numpy(float)[idx]
        out[idx] = out[idx] + F(curves[q], nl + dL[idx]) - F(curves[q], nl)
    return out


def added_load(p: pd.DataFrame, gw: float, shape: str, supply: str) -> np.ndarray:
    dl = np.full(len(p), gw * 1000.0)
    if shape == "flexible":
        thr = p.groupby(p["Delivery Date"].dt.to_period("Q"))["da_price"].transform(lambda s: s.quantile(0.99))
        dl[p["da_price"].to_numpy() >= thr.to_numpy()] = 0.0
    if supply.startswith("solar"):
        share = 0.5 if supply == "solar half" else 1.0
        sol = p["solar_mw"].to_numpy(float)
        dl = dl - sol * (share * dl.sum() / sol.sum())
    return dl


def stats(p: pd.DataFrame, price: np.ndarray) -> dict:
    d = pd.DataFrame({"date": p["Delivery Date"].to_numpy(), "p": price})
    daily = d.groupby("date")["p"]
    return {"mean_price": float(price.mean()), "mean_daily_spread": float((daily.max() - daily.min()).mean()),
            "mean_top4_minus_bottom4": float(daily.apply(lambda s: np.sort(s.to_numpy())[-4:].mean() - np.sort(s.to_numpy())[:4].mean()).mean())}


def main(year: int = 2025, delta: float = 0.10):
    panel = pd.read_csv(PROCESSED / "hourly_panel_load.csv", parse_dates=["Delivery Date"])
    panel["Repeated Hour Flag"] = panel["Repeated Hour Flag"].astype(str)
    p = panel[(panel["year"] == year) & panel["net_load_mw"].notna()].reset_index(drop=True)
    curves = fit_curves(p)
    rows = []
    cases = [("Observed 2025", 0, "flat", "none")] + [
        (f"+{gw} GW {shape}, {supply}", gw, shape, supply)
        for gw in (5, 10, 20) for shape in ("flat", "flexible") for supply in ("none", "solar half", "solar full")]
    for name, gw, shape, supply in cases:
        dl = added_load(p, gw, shape, supply) if gw else np.zeros(len(p))
        price = counterfactual(p, curves, dl) if gw else p["da_price"].to_numpy(float)
        q = p.copy(); q["da_price"] = price
        sched = co.run(q, mode="naive", reg_deploy=delta)
        r = rt.summarise(rt.run(sched, "da_only"))
        energy_only = co.summarise(co.run(q, mode="naive", with_as=False))
        row = {"case": name, "added_gw": gw, "shape": shape, "supply": supply, **stats(p, price),
               "energy_margin": r["da_energy"], "as_revenue": r["as_rev"], "reg_energy": r["reg_energy_rt"],
               "total": r["total_rev"], "energy_only_arbitrage": energy_only["energy_margin"]}
        rows.append(row)
        print({k: (round(v, 1) if isinstance(v, float) else v) for k, v in row.items()})
    df = pd.DataFrame(rows)
    df.to_csv(OUT / "session2_scenarios.csv", index=False)
    return df


if __name__ == "__main__":
    main()
