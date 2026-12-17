"""Hourly ERCOT system load, wind and solar output for 2023 to 2026, merged into the market panel.

Sources: ERCOT Hourly Load Data Archive (Native_Load_YYYY.xlsx, column ERCOT, MW) and the Fuel Mix Report
(IntGenbyFuelYYYY.xlsx, 15-minute energy by fuel in MWh; Wind and Solar summed to hourly MWh = average MW).
Net load = load - wind - solar.
"""
import re

import numpy as np
import pandas as pd

from . import config
from .panel import KEYS, PROCESSED


def native_load(year: int) -> pd.DataFrame:
    x = pd.read_excel(config.RAW_DIR / f"Native_Load_{year}.xlsx", engine="calamine")
    h = x["Hour Ending"].astype(str).str.strip()
    df = pd.DataFrame({"Delivery Date": pd.to_datetime(h.str[:10], format="%m/%d/%Y"),
                       "Hour Ending": h.str[11:13].astype(int),
                       "Repeated Hour Flag": np.where(h.str.contains("DST"), "Y", "N"),
                       "load_mw": pd.to_numeric(x["ERCOT"])})
    return df


def _interval_to_hour(col: str):
    m = re.match(r"^(\d{1,2}):(\d{2})(\s*\(DST\))?$", str(col).strip())
    if not m:
        return None
    hh, mm, dst = int(m.group(1)), int(m.group(2)), bool(m.group(3))
    minutes = hh * 60 + mm
    if minutes == 0:
        minutes = 24 * 60                      # "0:00" closes the day = hour ending 24
    return int(np.ceil(minutes / 60)), ("Y" if dst else "N")


def wind_solar(year: int) -> pd.DataFrame:
    f = pd.ExcelFile(config.RAW_DIR / f"IntGenbyFuel{year}.xlsx", engine="calamine")
    months = [s for s in f.sheet_names if s[:3] in ("Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec")]
    frames = []
    for s in months:
        d = pd.read_excel(f, sheet_name=s, engine="calamine")
        if "Fuel" not in d.columns or d.empty:
            continue                            # months not yet published
        d = d[d["Fuel"].astype(str).str.strip().isin(["Wind", "Solar"])]
        if "Settlement Type" in d:     # keep the most final settlement available per date and fuel
            d = d.drop_duplicates(subset=["Date", "Fuel"], keep="last")
        cols = {c: _interval_to_hour(c) for c in d.columns}
        cols = {c: v for c, v in cols.items() if v}
        long = d.melt(id_vars=["Date", "Fuel"], value_vars=list(cols), var_name="iv", value_name="mwh").dropna(subset=["mwh"])
        long["Hour Ending"] = long["iv"].map(lambda c: cols[c][0])
        long["Repeated Hour Flag"] = long["iv"].map(lambda c: cols[c][1])
        long["Delivery Date"] = pd.to_datetime(long["Date"])
        frames.append(long.groupby(["Delivery Date", "Hour Ending", "Repeated Hour Flag", "Fuel"])["mwh"].sum().unstack("Fuel").reset_index())
    out = pd.concat(frames, ignore_index=True).rename(columns={"Wind": "wind_mw", "Solar": "solar_mw"})
    return out[KEYS + ["wind_mw", "solar_mw"]]


def build(years=(2023, 2024, 2025, 2026)):
    panel = pd.read_csv(PROCESSED / "hourly_panel.csv", parse_dates=["Delivery Date"])
    panel["Repeated Hour Flag"] = panel["Repeated Hour Flag"].astype(str)
    lw = []
    for y in years:
        m = native_load(y).merge(wind_solar(y), on=KEYS, how="outer")
        lw.append(m)
    lw = pd.concat(lw, ignore_index=True)
    out = panel.merge(lw, on=KEYS, how="left", validate="one_to_one")
    out["net_load_mw"] = out["load_mw"] - out["wind_mw"] - out["solar_mw"]
    miss = out[["load_mw", "wind_mw", "solar_mw"]].isna().sum()
    print("missing:", miss.to_dict(), "of", len(out))
    out.to_csv(PROCESSED / "hourly_panel_load.csv", index=False)
    return out


if __name__ == "__main__":
    build()
