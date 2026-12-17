"""Hourly market panel for 2023 to 2026: day-ahead and real-time HB_NORTH prices and day-ahead
ancillary-service clearing prices, matched by delivery date, hour and repeated-hour flag.

Sources (ERCOT public archives, see data/README.md):
  13060 DAMLZHBSPP  day-ahead settlement point prices (hourly)
  13061 RTMLZHBSPP  real-time settlement point prices (15-minute)
  13091 DAMASMCPC   day-ahead ancillary-service market clearing prices for capacity (hourly)
"""
from pathlib import Path

import numpy as np
import pandas as pd

from . import config

KEYS = ["Delivery Date", "Hour Ending", "Repeated Hour Flag"]
AS = ["REGUP", "REGDN", "RRS", "ECRS", "NSPIN"]
PROCESSED = config.ROOT / "data" / "processed"


def _find(pattern: str) -> Path:
    files = sorted(config.RAW_DIR.glob(pattern))
    if not files:
        raise FileNotFoundError(f"No file matching {pattern} in {config.RAW_DIR}; see data/README.md")
    return files[-1]


def _read(path: Path) -> pd.DataFrame:
    """Read an ERCOT CSV or Excel report (all sheets), locating the header row."""
    if path.suffix.lower() == ".csv":
        df = pd.read_csv(path)
    else:
        sheets = pd.read_excel(path, sheet_name=None, header=None, engine="calamine")
        frames = []
        for raw in sheets.values():
            first = raw.iloc[:, 0].astype(str).str.strip()
            hdr = raw.index[first == "Delivery Date"][0]
            df = raw.iloc[hdr + 1:].copy()
            df.columns = [str(c).strip() for c in raw.iloc[hdr]]
            frames.append(df.dropna(subset=["Delivery Date"]))
        df = pd.concat(frames, ignore_index=True)
    df.columns = [str(c).strip() for c in df.columns]
    return df


def _norm_keys(df: pd.DataFrame, hour_col: str) -> pd.DataFrame:
    df = df.copy()
    df["Delivery Date"] = pd.to_datetime(df["Delivery Date"].astype(str).str.strip(), format="%m/%d/%Y")
    hour = df[hour_col].astype(str).str.strip()
    df["Hour Ending"] = hour.str.split(":").str[0].astype(int)       # "01:00" or 1 -> 1
    df["Repeated Hour Flag"] = df["Repeated Hour Flag"].astype(str).str.strip()
    return df


def day_ahead_energy(year: int, point: str = config.SETTLEMENT_POINT) -> pd.DataFrame:
    df = _read(_find(f"*DAMLZHBSPP_{year}*"))
    df = df[df["Settlement Point"].astype(str).str.strip() == point]
    df = _norm_keys(df, "Hour Ending")
    df["da_price"] = pd.to_numeric(df["Settlement Point Price"])
    return df[KEYS + ["da_price"]]


def real_time_energy(year: int, point: str = config.SETTLEMENT_POINT) -> tuple[pd.DataFrame, pd.DataFrame]:
    """Returns (15-minute prices, hourly mean prices)."""
    df = _read(_find(f"*RTMLZHBSPP_{year}*"))
    df = df[df["Settlement Point Name"].astype(str).str.strip() == point]
    df = _norm_keys(df, "Delivery Hour")
    df["interval"] = pd.to_numeric(df["Delivery Interval"]).astype(int)
    df["rt_price"] = pd.to_numeric(df["Settlement Point Price"])
    q = df[KEYS + ["interval", "rt_price"]].sort_values(KEYS + ["interval"], kind="stable")
    hourly = q.groupby(KEYS, sort=False)["rt_price"].agg(rt_price="mean", rt_max="max", rt_min="min").reset_index()
    return q, hourly


def ancillary(year: int) -> pd.DataFrame:
    df = _read(_find(f"*DAMASMCPC_{year}*"))
    df = _norm_keys(df, "Hour Ending")
    for c in AS:
        df[c] = pd.to_numeric(df[c], errors="coerce")
    # ECRS began on 10 June 2023; before that it has no price and is treated as unavailable (0).
    df["ECRS"] = df["ECRS"].fillna(0.0)
    return df[KEYS + AS]


def build(years=(2023, 2024, 2025, 2026), save: bool = True) -> pd.DataFrame:
    PROCESSED.mkdir(parents=True, exist_ok=True)
    frames, quarter = [], []
    for y in years:
        da, (rt15, rt), asp = day_ahead_energy(y), real_time_energy(y), ancillary(y)
        m = da.merge(asp, on=KEYS, how="inner", validate="one_to_one").merge(rt, on=KEYS, how="inner", validate="one_to_one")
        if not (len(m) == len(da) == len(asp)):
            raise ValueError(f"{y}: day-ahead energy and ancillary records do not match one-to-one")
        missing_rt = len(da) - len(m)
        m["year"] = y
        frames.append(m)
        rt15["year"] = y
        quarter.append(rt15)
        print(f"{y}: {len(m)} hours, {m['Delivery Date'].nunique()} days, "
              f"{m['Delivery Date'].min().date()} to {m['Delivery Date'].max().date()}, real-time hours missing {missing_rt}")
    panel = pd.concat(frames, ignore_index=True).sort_values(KEYS, kind="stable").reset_index(drop=True)
    rt15 = pd.concat(quarter, ignore_index=True)
    if panel[["da_price", "rt_price"] + AS].isna().any().any():
        raise ValueError("missing prices in panel")
    if save:
        panel.to_csv(PROCESSED / "hourly_panel.csv", index=False)
        rt15.to_csv(PROCESSED / "rt_15min.csv.gz", index=False, compression="gzip")
    return panel


def load() -> pd.DataFrame:
    p = pd.read_csv(PROCESSED / "hourly_panel.csv", parse_dates=["Delivery Date"])
    p["Repeated Hour Flag"] = p["Repeated Hour Flag"].astype(str)
    return p


if __name__ == "__main__":
    build()
