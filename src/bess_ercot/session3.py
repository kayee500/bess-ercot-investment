"""Investment economics on the co-optimised revenues.

Business models are distinguished by who bears price risk, and the Monte Carlo steps are explicit. Nothing is calibrated to zero NPV. Each business model is valued at
revenue levels taken from data or from published market evidence, and the break-even payment is reported
only as a threshold to compare with that evidence.

Revenue basis: net operating revenue per MW-year from the co-optimised schedule (case C2: rolling 48-hour
day-ahead co-optimisation, Regulation deployment 10% of awards), i.e. energy margin net of charging cost
plus ancillary-service capacity payments plus Regulation deployment energy settled at real-time prices
(the "day-ahead only" total of session2).

Business models (risk allocation differs, not just the payment size):
  Merchant           owner sells energy and reserves and bears all price and saturation risk
  Merchant + firming owner keeps merchant revenue and sells a firming product to a large load; under ERCOT's
                     proposed firming requirement such a contract is worth at most about $15 per kW-year
                     (Modo Energy, 2025)
  Toll               an offtaker pays a fixed $/kW-month fee for dispatch rights and takes the market risk;
                     benchmark: published ERCOT two-hour toll values of $7.52 to $8.34/kW-month (Pexapark, 2025)
Revenue paths for a 15-year project starting on 1 January of each vintage year 2023 to 2026:
  Persistence  the first year's revenue repeats for 15 years (what an investor extrapolating from the
               current year would expect)
  Realised     observed revenue for each year up to 2026, then the 2026 level for the remaining years
Monte Carlo (n = 10,000, seed 20261216). For each draw: (1) a CAPEX and an O&M multiplier are drawn from
triangular(0.85, 1.00, 1.20); (2) the Regulation deployment share is drawn from {5%, 10%, 20%} with equal
probability; (3) for each project year a calendar year of market outcomes is drawn by sampling 365 days with
replacement from the daily revenues of the market regime that applies (see REGIMES); (4) the NPV is the
discounted sum of drawn net revenues less CAPEX. Reported: median, 5th and 95th percentiles, P(NPV > 0).
"""
import json

import numpy as np
import pandas as pd

from . import config, cooptim as co, panel as pn
from .finance import annuity_factor, gross_revenue_requirement

OUT = config.RESULTS_DIR / "revision"
FIRMING_PER_KW_YEAR = 15.0
TOLL_RANGE_PER_KW_MONTH = (7.52, 8.34)
SEED = 20261216
DELTAS = (0.05, 0.10, 0.20)


def daily_revenue(delta: float, years=(2023, 2024, 2025, 2026)) -> dict:
    """Daily net operating revenue by year for a Regulation deployment share (uses cached schedules)."""
    out = {}
    panel = None
    for y in years:
        path = OUT / f"schedule_C2_{y}.csv.gz" if delta == 0.10 else OUT / f"schedule_C2_{y}_d{int(delta*100):02d}.csv.gz"
        if path.exists():
            s = pd.read_csv(path, parse_dates=["Delivery Date"])
        else:
            if panel is None:
                panel = pn.load()
            s = co.run(panel[panel["year"] == y], mode="naive", reg_deploy=delta)
            s.to_csv(path, index=False, compression="gzip")
        # Regulation deployment energy is settled at the real-time price (as in session2 / rt.py)
        s["net"] = s["energy_margin"] + s["as_rev"] + s["rt_price"] * delta * (s["aw_REGUP"] - s["aw_REGDN"])
        out[y] = s.groupby("Delivery Date")["net"].sum().to_numpy()
    return out


def npv_path(capex: float, revenues: np.ndarray, rate: float, om: float = config.FIXED_OM) -> float:
    t = np.arange(1, len(revenues) + 1)
    return float(-capex + np.sum((revenues - om) / (1 + rate) ** t))


def irr_path(capex, revenues):
    from scipy.optimize import brentq
    f = lambda r: npv_path(capex, revenues, r)
    if f(-0.99 + 1e-9) * f(5.0) > 0:
        return None
    return float(brentq(f, -0.99 + 1e-9, 5.0))


def deterministic(annual: dict) -> pd.DataFrame:
    T = config.PROJECT_YEARS
    rows = []
    for v in (2023, 2024, 2025, 2026):
        persist = np.full(T, annual[v])
        realised = np.array([annual[min(v + i, 2026)] for i in range(T)])
        for path_name, path in [("Persistence", persist), ("Realised", realised)]:
            for model, add in [("Merchant", 0.0), ("Merchant + firming", FIRMING_PER_KW_YEAR * 1000)]:
                row = {"vintage": v, "path": path_name, "model": model, "year1_revenue": float(path[0] + add)}
                for r in config.DISCOUNT_RATES:
                    row[f"npv_{int(r*100)}"] = npv_path(config.CAPEX, path + add, r)
                row["irr"] = irr_path(config.CAPEX, path + add)
                rows.append(row)
    for fee in TOLL_RANGE_PER_KW_MONTH:
        rev = np.full(T, fee * 12 * 1000)
        row = {"vintage": "any", "path": f"Toll ${fee}/kW-month", "model": "Toll", "year1_revenue": float(rev[0])}
        for r in config.DISCOUNT_RATES:
            row[f"npv_{int(r*100)}"] = npv_path(config.CAPEX, rev, r)
        row["irr"] = irr_path(config.CAPEX, rev)
        rows.append(row)
    return pd.DataFrame(rows)


# Market regime for each project year in the Monte Carlo: which observed years' days are resampled.
REGIMES = {"2026 investor, saturated market": lambda yr: [2025, 2026],
           "2023 investor, realised sequence": lambda yr: [min(2023 + yr, 2026)] if yr < 3 else [2025, 2026]}


def monte_carlo(daily_by_delta: dict, n: int = 10_000, rate: float = config.REFERENCE_RATE) -> pd.DataFrame:
    rng = np.random.default_rng(SEED)
    T = config.PROJECT_YEARS
    disc = (1 + rate) ** -np.arange(1, T + 1)
    capex_m = rng.triangular(*config.COST_TRIANGLE, size=n)
    om_m = rng.triangular(*config.COST_TRIANGLE, size=n)
    dsel = rng.integers(0, len(DELTAS), size=n)
    rows = []
    for regime, years_for in REGIMES.items():
        rev = np.zeros((n, T))
        for k, d in enumerate(DELTAS):
            sel = np.where(dsel == k)[0]
            for t in range(T):
                pool = np.concatenate([daily_by_delta[d][y] for y in years_for(t)])
                draws = rng.integers(0, len(pool), size=(len(sel), 365))
                rev[sel, t] = pool[draws].sum(axis=1)
        for model, add in [("Merchant", 0.0), ("Merchant + firming", FIRMING_PER_KW_YEAR * 1000)]:
            npv = -config.CAPEX * capex_m + ((rev + add - config.FIXED_OM * om_m[:, None]) * disc).sum(axis=1)
            rows.append({"regime": regime, "model": model, "draws": n, "median_npv": float(np.median(npv)),
                         "p05_npv": float(np.percentile(npv, 5)), "p95_npv": float(np.percentile(npv, 95)),
                         "prob_positive": float((npv > 0).mean()),
                         "median_year1_revenue": float(np.median(rev[:, 0] + add))})
    for fee in TOLL_RANGE_PER_KW_MONTH:
        npv = -config.CAPEX * capex_m + ((fee * 12000 - config.FIXED_OM * om_m[:, None]) * disc).sum(axis=1)
        rows.append({"regime": "Contracted", "model": f"Toll ${fee}/kW-month", "draws": n, "median_npv": float(np.median(npv)),
                     "p05_npv": float(np.percentile(npv, 5)), "p95_npv": float(np.percentile(npv, 95)),
                     "prob_positive": float((npv > 0).mean()), "median_year1_revenue": fee * 12000})
    return pd.DataFrame(rows)


def lcos_2025() -> dict:
    s = pd.read_csv(OUT / "schedule_C2_2025.csv.gz")
    a = annuity_factor(config.REFERENCE_RATE)
    charging = float((s["da_price"] * s["charge"]).sum())
    mwh = float(s["discharge"].sum())
    return {"charging_cost": charging, "discharged_mwh": mwh,
            "lcos_8pct": (config.CAPEX + a * (config.FIXED_OM + charging)) / (a * mwh)}


def main():
    daily = {d: daily_revenue(d) for d in DELTAS}
    annual = {y: float(v.sum() * (365 / len(v))) for y, v in daily[0.10].items()}     # 2026 annualised
    req = gross_revenue_requirement(config.REFERENCE_RATE)
    det = deterministic(annual)
    mc = monte_carlo(daily)
    summary = {"annual_net_revenue_central": annual, "revenue_requirement_8pct": req,
               "required_toll_per_kw_month_8pct": req / 12000, "toll_benchmark_per_kw_month": TOLL_RANGE_PER_KW_MONTH,
               "firming_per_kw_year": FIRMING_PER_KW_YEAR, "lcos": lcos_2025(),
               # installed cost (USD per kWh of nameplate) at which a merchant project breaks even at 8% if the
               # given year's revenue persisted for 15 years
               "break_even_capex_per_kwh_8pct": {y: annuity_factor(config.REFERENCE_RATE) * (v - config.FIXED_OM) / (config.NAMEPLATE_MWH * 1000)
                                                 for y, v in annual.items()},
               "capex_per_kwh_assumed": config.CAPEX / (config.NAMEPLATE_MWH * 1000)}
    det.to_csv(OUT / "session3_deterministic.csv", index=False)
    mc.to_csv(OUT / "session3_montecarlo.csv", index=False)
    json.dump(summary, open(OUT / "session3_summary.json", "w"), indent=1)
    print(json.dumps(summary, indent=1))
    print(det[["vintage", "path", "model", "year1_revenue", "npv_8", "irr"]].round(3).to_string(index=False))
    print(mc.round(3).to_string(index=False))


if __name__ == "__main__":
    main()
