"""Run the full revised analysis (2023 to 2026) in order.

Each step reads the outputs of the previous one. Raw ERCOT files must be in data/raw/ (see data/README.md).
Run time is several hours on two cores, most of it in session1 and session2 (one MILP per day and case).
"""
import runpy

STEPS = [
    "bess_ercot.panel",          # hourly DA, RT and AS price panel; 15-minute RT prices
    "bess_ercot.load_panel",     # ERCOT load, wind, solar and net load
    "bess_ercot.session1",       # residual-capacity benchmark and co-optimised models A to E (Table 3)
    "bess_ercot.rt15",           # 15-minute perfect-foresight real-time bound
    "bess_ercot.session2",       # Regulation deployment shares and real-time stage (Table 4)
    "bess_ercot.scenarios",      # data-centre load scenarios (Table 5, Fig. 3)
    "bess_ercot.market_depth",   # requirements, fleet and prices (Table 1, Fig. 1)
    "bess_ercot.session3",       # investment by vintage, business models, Monte Carlo (Tables 6 and 7)
    "bess_ercot.figures_v2",     # figures
]

if __name__ == "__main__":
    import sys
    sys.path.insert(0, "src")
    for s in STEPS:
        print(f"\n=== {s} ===", flush=True)
        runpy.run_module(s, run_name="__main__")
