"""Figures for the revised manuscript. One y-axis per panel; colour-blind-safe palette; labels in text ink."""
import json

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import pandas as pd

from . import config

R = config.RESULTS_DIR / "revision"
FIG = config.FIGURES_DIR / "revision"
INK, GRID = "#222222", "#d9d9d9"
C_EN, C_AS, C_REG, C_REQ, C_FLEET = "#0072B2", "#E69F00", "#8c8c8c", "#222222", "#009E73"
plt.rcParams.update({"pdf.fonttype": 42, "ps.fonttype": 42, "font.family": "DejaVu Sans", "font.size": 9, "axes.edgecolor": INK, "axes.labelcolor": INK,
                     "xtick.color": INK, "ytick.color": INK, "axes.spines.top": False, "axes.spines.right": False})


def fig_revenue():
    r = pd.read_csv(R / "session2_revenue.csv")
    c = r[r["reg_deploy"] == 0.10].copy()
    c["scale"] = 365 / c["days"]
    s = json.load(open(R / "session3_summary.json"))
    req = s["revenue_requirement_8pct"] / 1000
    fig, ax = plt.subplots(figsize=(6.3, 3.6))
    x = range(len(c))
    en = c["da_energy"] * c["scale"] / 1000; asr = c["as_revenue"] * c["scale"] / 1000; reg = c["reg_energy"] * c["scale"] / 1000
    ax.bar(x, en, width=0.6, color=C_EN, label="Energy arbitrage margin", edgecolor="white", linewidth=1)
    ax.bar(x, asr, bottom=en, width=0.6, color=C_AS, label="Ancillary-service payments", edgecolor="white", linewidth=1)
    ax.bar(x, reg, width=0.6, color=C_REG, label="Regulation deployment energy", edgecolor="white", linewidth=1)
    for i, (e, a, g) in enumerate(zip(en, asr, reg)):
        ax.text(i, e + a + 8, f"{e + a + g:,.0f}", ha="center", va="bottom", fontsize=8, color=INK)
    ax.axhline(req, color=C_REQ, ls="--", lw=1)
    ax.text(len(c) - 0.55, req + 8, f"Revenue needed at 8%: {req:,.0f}", ha="right", fontsize=8, color=INK)
    fleet = {0: 193, 1: 56, 2: 29.4}   # Modo Energy (3 Feb 2026) fleet averages, $/kW-year = thousand $/MW-year
    ax.scatter(list(fleet), list(fleet.values()), marker="D", s=26, color=C_FLEET, zorder=5, label="ERCOT fleet average (Modo Energy)")
    ax.set_xticks(list(x)); ax.set_xticklabels([f"{y}" + (" (annualised)" if y == 2026 else "") for y in c["year"]])
    ax.set_ylabel("Net revenue, thousand USD per MW-year")
    ax.yaxis.grid(True, color=GRID, lw=0.6); ax.set_axisbelow(True)
    ax.legend(frameon=False, fontsize=8, loc="upper right", bbox_to_anchor=(1.0, 0.9))
    fig.tight_layout(); fig.savefig(FIG / "fig1_revenue_by_year.png", dpi=600); fig.savefig(FIG / "fig1_revenue_by_year.pdf"); plt.close(fig)


def fig_saturation():
    m = pd.read_csv(R / "market_depth.csv")
    fig, (a, b) = plt.subplots(1, 2, figsize=(6.6, 3.0))
    a.plot(m["year"], m["fleet_gw_start"], marker="o", color=C_FLEET, lw=2, label="Battery fleet, start of year")
    a.plot(m["year"], m["fast_up_gw"], marker="s", color=C_REQ, lw=2, label="Fast upward reserves procured\n(Reg-Up + RRS + ECRS, hourly mean)")
    a.set_ylabel("GW"); a.set_xticks(m["year"]); a.yaxis.grid(True, color=GRID, lw=0.6); a.set_axisbelow(True)
    a.legend(frameon=False, fontsize=7.5, loc="upper left"); a.set_title("(a) Fleet against reserve requirement", fontsize=9, loc="left")
    cols = {"REGUP_price": ("Reg-Up", "#0072B2"), "REGDN_price": ("Reg-Down", "#56B4E9"), "RRS_price": ("RRS", "#E69F00"),
            "ECRS_price": ("ECRS", "#D55E00"), "NSPIN_price": ("Non-Spin", "#CC79A7")}
    for k, (lab, col) in cols.items():
        b.plot(m["year"], m[k], marker="o", ms=3.5, lw=1.8, color=col, label=lab)
    b.set_ylabel("Mean clearing price, USD per MW-h"); b.set_xticks(m["year"])
    b.yaxis.grid(True, color=GRID, lw=0.6); b.set_axisbelow(True)
    b.legend(frameon=False, fontsize=7.5); b.set_title("(b) Ancillary-service prices", fontsize=9, loc="left")
    fig.tight_layout(); fig.savefig(FIG / "fig2_saturation.png", dpi=600); fig.savefig(FIG / "fig2_saturation.pdf"); plt.close(fig)


def fig_scenarios():
    s = pd.read_csv(R / "session2_scenarios.csv")
    req = json.load(open(R / "session3_summary.json"))["revenue_requirement_8pct"] / 1000
    obs = float(s.loc[s["added_gw"] == 0, "total"].iloc[0]) / 1000
    fig, ax = plt.subplots(figsize=(6.3, 3.4))
    lines = [("flat", "none", "Flat load, no new supply", "#0072B2", "-"),
             ("flat", "solar full", "Flat load, new solar meets added energy", "#009E73", "-"),
             ("flexible", "none", "Flexible load, no new supply", "#E69F00", "--")]
    for shape, sup, lab, col, ls in lines:
        d = s[(s["shape"] == shape) & (s["supply"] == sup)].sort_values("added_gw")
        ax.plot([0] + d["added_gw"].tolist(), [obs] + (d["total"] / 1000).tolist(), marker="o", ms=4, color=col, ls=ls, lw=2, label=lab)
    ax.axhline(req, color=C_REQ, ls=":", lw=1); ax.text(0.2, req + 6, f"Revenue needed at 8%: {req:,.0f}", fontsize=8, color=INK)
    ax.set_xlabel("Data-centre load added to 2025 ERCOT net load, GW"); ax.set_ylabel("Net revenue, thousand USD per MW-year")
    ax.set_xticks([0, 5, 10, 20]); ax.yaxis.grid(True, color=GRID, lw=0.6); ax.set_axisbelow(True)
    ax.legend(frameon=False, fontsize=8, loc="upper left", bbox_to_anchor=(0.0, 0.93))
    fig.tight_layout(); fig.savefig(FIG / "fig3_scenarios.png", dpi=600); fig.savefig(FIG / "fig3_scenarios.pdf"); plt.close(fig)


def main():
    FIG.mkdir(parents=True, exist_ok=True)
    fig_revenue(); fig_saturation(); fig_scenarios()


if __name__ == "__main__":
    main()
