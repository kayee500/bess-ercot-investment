"""Ancillary-service market depth: ERCOT's average hourly requirements by product
against the size of the battery fleet, and the clearing prices in the hourly panel.

Requirements: ERCOT Ancillary Service Requirement Methodology archive (report 13036; historical files for
2023-2025 and the 2026 quantities). Battery fleet: Modo Energy (2024; 2026) annual buildout figures.
"""
import numpy as np
import pandas as pd

from . import config
from .panel import PROCESSED

DIR = config.RAW_DIR / "as_requirements"
OUT = config.RESULTS_DIR / "revision"
# Operational battery capacity (GW) at the start of each year. Start-2023 value derived from Modo's report that the
# 5.3 GW installed in July 2024 was 2.7 times the start-2023 level; start-2025 and start-2026 from Modo's 2025 annual report.
FLEET_GW_START = {2023: 5.3 / 2.7, 2025: 7.8, 2026: 13.9}
# Start-2024 approximated as start-2023 plus the ~1.5 GW of battery capacity added in 2023 (Dallas Fed, via Inside Climate News).
FLEET_GW_START[2024] = FLEET_GW_START[2023] + 1.5


def _blocks(df: pd.DataFrame, want: str) -> list:
    vals = []
    for r in range(len(df)):
        row = df.iloc[r].astype(str).str.strip()
        for c in np.where(row.isin(["IE", "HE"]).to_numpy())[0]:
            for c2 in range(c + 1, min(c + 6, df.shape[1])):
                if row.iloc[c2] == want:
                    v = pd.to_numeric(df.iloc[r + 1:r + 25, c2], errors="coerce").dropna()
                    if len(v):
                        vals.append(v.mean())
                    break
    return vals


def requirements() -> pd.DataFrame:
    H = DIR / "Historical Years"
    reg = pd.ExcelFile(H / "ERCOT Regulation Requirements_historical years from 2005 to 2025.xls", engine="calamine")
    ec = pd.ExcelFile(H / "ERCOT ECRS Requirements_historical years from 2023 to 2025.xls", engine="calamine")
    ns = pd.ExcelFile(H / "ERCOT Non-Spin Requirements_historical years from 2008 to August 31 2026.xls", engine="calamine")
    rr = pd.ExcelFile(H / "ERCOT Monthly Responsive Reserve Requirements from June 1, 2015 to 2025.xlsx", engine="calamine")
    rows = []
    for y in (2023, 2024, 2025):
        g = lambda x, s: pd.read_excel(x, sheet_name=s, header=None)
        r_s = [s for s in rr.sheet_names if s.startswith(str(y))]
        m = lambda v: float(np.mean(v)) if v else np.nan
        rows.append({"year": y, "REGUP": m(_blocks(g(reg, str(y)), "Up")), "REGDN": m(_blocks(g(reg, str(y)), "Down")),
                     "RRS": m(_blocks(g(rr, r_s[0]), "Total RRS MW")) if r_s else np.nan,
                     "ECRS": m(_blocks(g(ec, str(y)), "ECRS")), "NSPIN": m(_blocks(g(ns, str(y)), "NSRS"))})
    q = pd.ExcelFile(DIR / "2026 AS Quantities" / "ERCOT AS Quantities 2026 Effective 09012026.xlsx", engine="calamine")
    wide = {}
    for k, s in [("REGUP", "2026 Regulation Up"), ("REGDN", "2026 Regulation Down"), ("RRS", "2026 RRS"), ("NSPIN", "2026 NSRS"), ("ECRS", "2026 ECRS")]:
        d = pd.read_excel(q, sheet_name=s, header=None)
        wide[k] = float(pd.to_numeric(d.iloc[2:26, 1:13].stack(), errors="coerce").mean())
    rows.append({"year": 2026, **wide})
    df = pd.DataFrame(rows)
    # The archive's 2025 Regulation sheet repeats 2024 values and has no 2025 RRS sheet. The 2025 values are therefore
    # the 2024 values raised by the changes ERCOT reported when it set the 2025 quantities (Board item 5.1, 2 October 2024:
    # Reg-Up +8.3%, Reg-Down +5.9%, RRS +0.3%). Check: ERCOT's 2026 paper (Board item 15, 15 September 2025) reports the
    # 2026 changes against 2025 (Reg-Up +18.3%, Reg-Down +9.5%, RRS -0.5%); dividing 2026 by these gives the backward check.
    ERCOT_2025_CHANGE = {"REGUP": 0.083, "REGDN": 0.059, "RRS": 0.003}
    ERCOT_2026_CHANGE = {"REGUP": 0.183, "REGDN": 0.095, "RRS": -0.005}
    df["derived_2025"] = ""
    i25, i24, i26 = (df.index[df.year == y][0] for y in (2025, 2024, 2026))
    for k in ERCOT_2025_CHANGE:
        fwd = df.loc[i24, k] * (1 + ERCOT_2025_CHANGE[k])
        bwd = df.loc[i26, k] / (1 + ERCOT_2026_CHANGE[k])
        print(f"2025 {k}: from 2024 {fwd:,.0f} MW; check from 2026 {bwd:,.0f} MW")
        df.loc[i25, k] = fwd
    df.loc[i25, "derived_2025"] = "REGUP, REGDN, RRS"
    return df


def main():
    req = requirements()
    panel = pd.read_csv(PROCESSED / "hourly_panel.csv")
    # ECRS began on 10 June 2023. The revenue model correctly treats it as unavailable (price 0) before then, but the
    # market statistic is the mean price while the service existed.
    pre = pd.to_datetime(panel["Delivery Date"]) < "2023-06-10"
    panel.loc[pre, "ECRS"] = np.nan
    price = panel.groupby("year")[["REGUP", "REGDN", "RRS", "ECRS", "NSPIN"]].mean().add_suffix("_price").reset_index()
    out = req.merge(price, on="year")
    out["fast_up_gw"] = (out["REGUP"] + out["RRS"] + out["ECRS"]) / 1000
    out["all_up_gw"] = (out["REGUP"] + out["RRS"] + out["ECRS"] + out["NSPIN"]) / 1000
    out["fleet_gw_start"] = out["year"].map(FLEET_GW_START)
    out.to_csv(OUT / "market_depth.csv", index=False)
    print(out.round(2).to_string(index=False))
    return out


if __name__ == "__main__":
    main()
