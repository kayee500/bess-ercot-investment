"""Run the full revised analysis (2023 to 2026) in order.

Each step reads the outputs of the previous one. The processed data (data/processed/) and the market-depth table are included
in the repository, so the analysis runs from them directly. If the raw ERCOT files are present in data/raw/ (see
data/README.md), the panels and the market-depth table are rebuilt from them first.
Run time is several hours on two cores, most of it in session1 and session2 (one MILP per day and case).
"""
import runpy
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent
RAW = ROOT / "data" / "raw"

BUILD = [
    "bess_ercot.panel",          # hourly DA, RT and AS price panel; 15-minute RT prices      (needs data/raw)
    "bess_ercot.load_panel",     # ERCOT load, wind, solar and net load                        (needs data/raw)
    "bess_ercot.market_depth",   # requirements, fleet and prices (Table 1, Fig. 1)          (needs data/raw)
]
ANALYSIS = [
    "bess_ercot.session1",       # residual-capacity benchmark and co-optimised models A to E (Table 3)
    "bess_ercot.rt15",           # 15-minute perfect-foresight real-time bound
    "bess_ercot.session2",       # Regulation deployment shares and real-time stage (Table 4)
    "bess_ercot.scenarios",      # data-centre load scenarios (Table 5, Fig. 3)
    "bess_ercot.session3",       # investment by vintage, business models, Monte Carlo (Tables 6 and 7)
    "bess_ercot.figures_v2",     # figures
]


def raw_available() -> bool:
    return RAW.exists() and any(p.name != ".gitkeep" for p in RAW.iterdir())


def steps() -> list:
    if raw_available():
        return BUILD + ANALYSIS
    print("data/raw is empty: using the processed data and market-depth table included in the repository.")
    return ANALYSIS


if __name__ == "__main__":
    sys.path.insert(0, str(ROOT / "src"))
    for s in steps():
        print(f"\n=== {s} ===", flush=True)
        runpy.run_module(s, run_name="__main__")
