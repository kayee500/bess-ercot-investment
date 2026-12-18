# Data

The processed panels used by the analysis are included in `data/processed/`, so `python run_revision.py` runs without
downloading anything.

The raw ERCOT files are public and are not stored in this repository. To rebuild the panels from source, download them from
the ERCOT website and place them in `data/raw/` without renaming. On www.ercot.com, search for the ERCOT ID (for example
"NP4-180-ER"), open the data product page and download the yearly archive. Unzip each archive into `data/raw/`.

## Raw files for the current analysis (2023 to 2026)

| Report | ERCOT ID | Report Type | Years | File name contains |
|---|---|---|---|---|
| Historical DAM Load Zone and Hub Prices | NP4-180-ER | 13060 | 2023 to 2026 | `DAMLZHBSPP_<year>` |
| Historical RTM Load Zone and Hub Prices | NP6-785-ER | 13061 | 2023 to 2026 | `RTMLZHBSPP_<year>` |
| Historical DAM Clearing Prices for Capacity | NP4-181-ER | 13091 | 2023 to 2026 | `DAMASMCPC_<year>` |
| Hourly Load Data Archives | | | 2023 to 2026 | `Native_Load_<year>.xlsx` |
| Fuel Mix Report | | | 2023 to 2026 | `IntGenbyFuel<year>.xlsx` |
| Ancillary Service Requirements | NP3-783-M | 13036 | 2023 to 2026 | place in `data/raw/as_requirements/` with ERCOT's folder names `Historical Years/` and `2026 AS Quantities/` |

The 2026 files used in the manuscript were published on 13 December 2026 (prices to 12 December 2026); load and fuel-mix
data run to 30 November 2026. Only the `HB_NORTH` settlement point is used from the price files. The loader reads either
CSV or Excel versions and finds the header row automatically.

ERCOT's regulation-requirement archive repeats the 2024 values for 2025 and has no 2025 RRS sheet. `market_depth.py`
derives these three 2025 values from the 2024 values and the changes ERCOT reported when it set the 2025 quantities
(Board item 5.1, 2 October 2024), checks them against the 2026 values, and flags them.

## Raw files for version 1.0.0 (earlier model)

`run_all.py` uses 2025 and 2026 day-ahead files only:

- `rpt.00013060.0000000000000000.DAMLZHBSPP_2025.xlsx` (published 1 January 2026)
- `rpt.00013091.0000000000000000.20260101081728.DAMASMCPC_2025.csv` (published 1 January 2026)
- `rpt.00013060.0000000000000000.DAMLZHBSPP_2026.xlsx` (published 11 October 2026, data to 10 October 2026)
- `rpt.00013091.0000000000000000.20261011.080036.DAMASMCPC_2026.xlsx` (published 11 October 2026, data to 10 October 2026)
