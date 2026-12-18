# Demand growth, market saturation and battery investment in ERCOT, 2023 to 2026

[![DOI](https://zenodo.org/badge/DOI/10.5281/zenodo.24020591.svg)](https://doi.org/10.5281/zenodo.24020591)

Code and processed results for the manuscript:

> John, K. S., John, S. A., Ezealigo, C., Oreoluwa, A. S., & Agboyi, O. (2026). *Demand growth, market
> saturation and the investment case for grid-scale batteries: Evidence from ERCOT, 2023 to 2026.*
> Manuscript under review.

The code reproduces every number, table and figure in the manuscript from public ERCOT market data.
The processed data are included, so the whole analysis runs with one command and nothing needs to be downloaded.

## Quick start

```bash
git clone https://github.com/kayee500/bess-ercot-investment.git
cd bess-ercot-investment
python -m venv .venv
source .venv/bin/activate          # Windows: .venv\Scripts\activate
pip install -r requirements.txt
python run_revision.py
```

Results are written to `results/revision/` and figures to `figures/revision/`. If the raw ERCOT files are placed in
`data/raw/` (see `data/README.md`), the same command first rebuilds the data panels from them.

## What the analysis does

A 1 MW / 4 MWh lithium iron phosphate battery is valued at the ERCOT North hub from 2023 to 2026.

- **Co-optimisation with energy-backed reserves** (`cooptim.py`). Energy and five ancillary services are co-optimised hour by
  hour; every upward award must be sustained by stored energy for ERCOT's duration requirement (pre- and post-RTC+B rules),
  and downward awards need headroom. Charge carries over between days on a rolling 48-hour horizon.
- **Residual-capacity benchmark** (`session1.py`). The common approach of assigning unused capacity to the highest-priced
  reserve is reproduced and compared with the co-optimised model, including the reserve value that the schedule's state of
  charge could actually deliver.
- **Regulation deployment and real-time value** (`session2.py`, `rt.py`, `rt15.py`). Deployment shares of 0% to 20%, a
  two-settlement real-time stage, and a 15-minute perfect-foresight real-time bound.
- **Data-centre scenarios from load** (`scenarios.py`). 5, 10 and 20 GW added to ERCOT net load, flat or flexible, with and
  without new solar, priced through quarterly isotonic supply curves.
- **Ancillary-service market depth** (`market_depth.py`). Requirements, battery fleet and clearing prices, 2023 to 2026.
- **Investment by vintage and business model** (`session3.py`). Merchant, merchant plus firming and tolls valued at published
  market levels, with a Monte Carlo simulation (10,000 draws, seed `20261216`).

## Where each table and figure comes from

| Manuscript item | Produced by | Output file |
|---|---|---|
| Table 1, Fig. 1 | `bess_ercot.market_depth`, `bess_ercot.figures_v2` | `results/revision/market_depth.csv`, `figures/revision/fig2_saturation.pdf` |
| Table 2 | data sources, see `data/README.md` | |
| Table 3 | `bess_ercot.session1` | `results/revision/session1_decomposition.csv` |
| Table 4, Fig. 2 | `bess_ercot.session2`, `bess_ercot.rt15`, `bess_ercot.figures_v2` | `results/revision/session2_revenue.csv`, `rt_arbitrage_bounds.csv`, `figures/revision/fig1_revenue_by_year.pdf` |
| Table 5, Fig. 3 | `bess_ercot.scenarios`, `bess_ercot.figures_v2` | `results/revision/session2_scenarios.csv`, `figures/revision/fig3_scenarios.pdf` |
| Tables 6 and 7 | `bess_ercot.session3` | `results/revision/session3_deterministic.csv`, `session3_montecarlo.csv`, `session3_summary.json` |
| Every number in the text | read from the result files above | |

Software: Python 3.13 with the pinned packages in `requirements.txt`; the optimisation uses the HiGHS solver through SciPy
(`scipy.optimize.milp`). Every assumption lives in `src/bess_ercot/config.py` or at the top of the module that uses it.

## Repository structure

```
bess-ercot-investment/
├── run_revision.py            # runs the full analysis, in order
├── requirements.txt           # exact package versions used
├── src/bess_ercot/
│   ├── panel.py, load_panel.py      # build the hourly price and load panels
│   ├── market_depth.py              # reserve requirements, battery fleet, clearing prices
│   ├── cooptim.py                   # co-optimised energy and reserves with state-of-charge backing
│   ├── session1.py                  # residual-capacity benchmark against co-optimisation
│   ├── session2.py, rt.py, rt15.py  # revenue by year, Regulation deployment, real-time value
│   ├── scenarios.py                 # data-centre load scenarios
│   ├── session3.py                  # investment by vintage, business models, Monte Carlo
│   ├── figures_v2.py                # Figures 1-3
│   └── config.py                    # shared assumptions
├── data/processed/            # processed panels used by the analysis
├── data/README.md             # sources and how to download the raw ERCOT files
├── results/revision/          # CSV and JSON outputs
└── figures/revision/          # PNG and PDF figures
```

## Version 1.0.0 (earlier model, kept for comparison)

Version 1.0.0 (DOI 10.5281/zenodo.24020592) valued the same battery on 2025 day-ahead prices with a daily energy-arbitrage
programme and assigned unused capacity to the highest-priced ancillary service. Its code (`run_all.py`, `dispatch.py`,
`finance.py`, `analysis.py`, `montecarlo.py`, `figures.py`) and results (`results/`, `figures/`) remain in the repository
so that the comparison in the current manuscript can be checked. It needs the raw ERCOT files in `data/raw/` and runs with
`python run_all.py`.

| Version 1.0.0 result | Output file |
|---|---|
| Section 2.2 data checks | `results/summary.json` → `data_2025` |
| Section 3.1, LCOS, ancillary value by service | `results/summary.json` → `benchmark_2025` |
| Break-even contract payments, Table 1 | `results/summary.json` → `thresholds` |
| Ancillary realisation tests (40%, 75%, 100%) | `results/as_realisation_tests.csv` |
| Section 3.2 scenarios, Section 3.3, Figure 4 | `results/deterministic_grid.csv` |
| Intraday spread sensitivity, Figure 3 | `results/spread_sensitivity.csv` |
| Contract-payment sensitivity | `results/contract_sensitivity.csv` |
| Declining-revenue sensitivity | `results/declining_revenue.csv` |
| Section 3.5, Table 3, Figure 5 | `results/montecarlo_grid.csv` |
| Hybrid recalibrated at 75% realisation (Section 3.5) | `results/montecarlo_hybrid_central.csv` |
| Monte Carlo robustness checks | `results/montecarlo_robustness.csv` |
| Section 3.6 2026 check | `results/summary.json` → `check_2026` |
| Paired daily inputs to the Monte Carlo | `results/daily_margins_2025.csv` |

Version 1.0.0 key results (2025, North hub, 8% discount rate):

| Result | Value |
|---|---|
| Energy delivered per year | 1,142.28 MWh (356.96 equivalent full cycles, delivered energy / 3.2 MWh) |
| Merchant arbitrage gross margin | $52,540.75 |
| Indicative ancillary-service value (100%) | $18,614.76 |
| LCOS | $166.01/MWh |
| Merchant arbitrage NPV | −$961,644 |
| Break-even contract: availability / hybrid / data-centre-linked | $164,889 / $93,734 / $112,348 per year |
| P(NPV > 0), data-centre-linked, high-price scenario | 70.91% |


## Data licence and citation

ERCOT market data are public and remain subject to ERCOT's terms of use. Code is released under the MIT licence.

## How to cite the code

> John, K. S., John, S. A., Ezealigo, C., Oreoluwa, A. S., & Agboyi, O. (2026). *Demand growth, market
> saturation and battery investment in ERCOT, 2023 to 2026: code and processed results* (Version 2.0.1)
> [Computer software]. Zenodo. https://doi.org/10.5281/zenodo.25333306

The DOI 10.5281/zenodo.24020591 always resolves to the latest version.

Please also cite the manuscript if you use this code.

## Contact

Kayode Solomon John (corresponding author), Department of Economics, Umeå School of Business,
Economics and Statistics (USBE), Umeå University, Sweden. ORCID: 0009-0002-6413-8554.
