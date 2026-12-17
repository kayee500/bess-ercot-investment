"""How much did the original model's simplifications bias the result?

For each year 2023 to 2026 (2026 to 12 December):
  A  original model: daily energy arbitrage, then residual power valued at the highest ancillary price (100%)
  A* the part of A's ancillary value that is physically deliverable given the schedule's state of charge
  B  co-optimised energy and reserves, state-of-charge backed, each day starting and ending empty
  C  as B with a rolling 48-hour horizon and a persistence forecast of the next day (main case)
  D  as C with perfect foresight of the next day (upper bound)
  E  energy only, rolling as C (isolates the value of carrying charge between days)
"""
import json

import numpy as np
import pandas as pd

from . import config, cooptim as co, dispatch, panel as pn

OUT = config.RESULTS_DIR / "revision"


def original(year_panel: pd.DataFrame) -> dict:
    m = year_panel.rename(columns={"da_price": "price"}).copy()
    sched = dispatch.add_ancillary_value(dispatch.run_dispatch(m))
    # state of charge at start and end of each hour, from the original schedule (empty at each day start)
    sched["soc_end"] = sched.groupby("Delivery Date")[["charge", "discharge"]].transform("cumsum").pipe(
        lambda c: config.ETA * c["charge"] - c["discharge"] / config.ETA)
    sched["soc_start"] = sched["soc_end"] - (config.ETA * sched["charge"] - sched["discharge"] / config.ETA)
    dur = co.durations(sched["Delivery Date"])
    prices = sched[co.AS].to_numpy(float)
    top = prices.max(axis=1)
    resid = sched["as_residual_mw"].to_numpy()
    tied = np.isclose(prices, top[:, None], rtol=0.0, atol=1e-9)
    share = tied / tied.sum(axis=1, keepdims=True)
    avail_up = np.minimum(sched["soc_start"], sched["soc_end"]).clip(lower=0).to_numpy()
    room_dn = (config.USABLE_MWH - np.maximum(sched["soc_start"], sched["soc_end"])).clip(lower=0).to_numpy()
    feasible_value = np.zeros(len(sched))
    for i, k in enumerate(co.AS):
        if k == "REGDN":
            cap = room_dn / (config.ETA * dur[:, i])
        else:
            cap = avail_up * config.ETA / dur[:, i]
        feasible_value += share[:, i] * np.minimum(resid, cap) * top
    zero_soc_hours = int(((avail_up <= 1e-9) & (resid > 1e-9) & (sched[co.UP].max(axis=1).to_numpy() >= sched["REGDN"].to_numpy())).sum())
    return {"energy_margin": float(sched["energy_margin"].sum()),
            "as_value_claimed": float(sched["as_value"].sum()),
            "as_value_deliverable": float(feasible_value.sum()),
            "hours_up_reserve_claimed_at_zero_soc": zero_soc_hours,
            "cycles": float(sched["discharge"].sum() / config.USABLE_MWH)}


def main(years=(2023, 2024, 2025, 2026)):
    OUT.mkdir(parents=True, exist_ok=True)
    panel = pn.load()
    rows, detail = [], {}
    for y in years:
        yp = panel[panel["year"] == y]
        a = original(yp)
        res = {"A": a}
        for key, mode, with_as in [("B", "reset", True), ("C", "naive", True), ("D", "perfect", True), ("E", "naive", False)]:
            sched = co.run(yp, mode=mode, with_as=with_as)
            res[key] = co.summarise(sched)
            if key == "C":
                sched.to_csv(OUT / f"schedule_C_{y}.csv.gz", index=False, compression="gzip")
        detail[y] = res
        rows.append({"year": y, "days": res["B"]["days"],
                     "A_energy": a["energy_margin"], "A_as_claimed": a["as_value_claimed"], "A_as_deliverable": a["as_value_deliverable"],
                     "A_total_claimed": a["energy_margin"] + a["as_value_claimed"],
                     "A_zero_soc_hours": a["hours_up_reserve_claimed_at_zero_soc"],
                     "B_energy": res["B"]["energy_margin"], "B_as": res["B"]["as_revenue"], "B_total": res["B"]["total"],
                     "C_energy": res["C"]["energy_margin"], "C_as": res["C"]["as_revenue"], "C_total": res["C"]["total"],
                     "D_total": res["D"]["total"], "E_energy": res["E"]["energy_margin"],
                     "C_cycles": res["C"]["cycles"], "A_cycles": a["cycles"]})
        r = rows[-1]
        print(f"{y}: A {r['A_total_claimed']:,.0f} (AS claimed {r['A_as_claimed']:,.0f}, deliverable {r['A_as_deliverable']:,.0f}) | "
              f"B {r['B_total']:,.0f} | C {r['C_total']:,.0f} (energy {r['C_energy']:,.0f}, AS {r['C_as']:,.0f}) | D {r['D_total']:,.0f} | E {r['E_energy']:,.0f}")
    df = pd.DataFrame(rows)
    df.to_csv(OUT / "session1_decomposition.csv", index=False)
    json.dump({str(k): v for k, v in detail.items()}, open(OUT / "session1_detail.json", "w"), indent=1)
    return df


if __name__ == "__main__":
    main()
