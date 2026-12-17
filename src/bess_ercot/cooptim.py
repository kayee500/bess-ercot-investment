"""Co-optimised day-ahead energy and ancillary-service scheduling with state-of-charge-backed reserves.

Reserves are optimised jointly with energy (as in the ERCOT day-ahead
market), every MW of reserve must be backed by stored energy for the ERCOT duration requirement, and
state of charge carries over between days through a rolling 48-hour horizon.

Decision variables for each hour t (MW over one hour, so MW = MWh):
  c  charge, d  discharge, z  binary (1 = charging), s  state of charge at the end of the hour,
  r_k reserve award for k in REGUP, REGDN, RRS, ECRS, NSPIN.

Constraints (eq. numbers refer to the revised manuscript):
  (2) s_t = s_{t-1} + eta c_t - d_t / eta
  (3) c_t <= P z_t,  d_t <= P (1 - z_t)
  (4) d_t - c_t + sum_up r_k,t <= P                 upward headroom
      c_t - d_t + r_REGDN,t <= P                    downward headroom
  (5) min(s_{t-1}, s_t) >= sum_up dur_k r_k,t / eta    energy to sustain upward reserves
      max(s_{t-1}, s_t) + eta dur_REGDN r_REGDN,t <= E  room to absorb downward reserve
  (6) sum over a delivery day of d_t <= daily throughput limit
Objective: maximise sum_t [ p_t (d_t - c_t) + sum_k pi_k,t r_k,t ].
"""
import numpy as np
import pandas as pd
from scipy.optimize import Bounds, LinearConstraint, milp
from scipy.sparse import coo_matrix

from . import config

AS = ["REGUP", "REGDN", "RRS", "ECRS", "NSPIN"]
UP = ["REGUP", "RRS", "ECRS", "NSPIN"]
RTCB_DATE = pd.Timestamp("2025-12-05")   # Real-Time Co-optimization plus Batteries, first operating day

# Duration (hours) that stored energy must sustain each award.
# From 5 Dec 2025 (NPRR1282): Regulation and RRS 0.5 h, ECRS 1 h, Non-Spin 4 h.
# Before: ECRS 2 h and Non-Spin 4 h (NPRR1096); Regulation and RRS set at 0.5 h throughout (conservative).
DUR_PRE = {"REGUP": 0.5, "REGDN": 0.5, "RRS": 0.5, "ECRS": 2.0, "NSPIN": 4.0}
DUR_POST = {"REGUP": 0.5, "REGDN": 0.5, "RRS": 0.5, "ECRS": 1.0, "NSPIN": 4.0}

NV = 9  # variables per hour: c, d, z, s, REGUP, REGDN, RRS, ECRS, NSPIN
IC, ID, IZ, IS = 0, 1, 2, 3
IR = {k: 4 + i for i, k in enumerate(AS)}


def durations(dates: pd.Series) -> np.ndarray:
    post = (pd.to_datetime(dates) >= RTCB_DATE).to_numpy()
    pre_v = np.array([DUR_PRE[k] for k in AS]); post_v = np.array([DUR_POST[k] for k in AS])
    return np.where(post[:, None], post_v[None, :], pre_v[None, :])


def solve_window(p, pi, dur, day_id, s0=0.0, s_end=None, with_as=True, reg_deploy=0.0):
    """Solve one horizon. p: (H,), pi: (H,5), dur: (H,5), day_id: (H,) ints for the throughput limit.
    s_end: required final state of charge (None = free).
    reg_deploy: expected share of each Regulation award delivered as energy in the hour (discharged for
    REGUP, charged for REGDN), which moves the state of charge and is settled at the energy price.
    Returns dict of hourly arrays."""
    H = len(p)
    P, E, eta = config.POWER_MW, config.USABLE_MWH, config.ETA
    col = lambda t, j: t * NV + j
    rows, cols, vals, lo, hi = [], [], [], [], []
    r = 0

    def add(entries, l, u):
        nonlocal r
        for c_, v in entries:
            rows.append(r); cols.append(c_); vals.append(v)
        lo.append(l); hi.append(u); r += 1

    up_idx = [AS.index(k) for k in UP]
    for t in range(H):
        prev = [(col(t - 1, IS), -1.0)] if t else []
        rhs_prev = s0 if t == 0 else 0.0
        dep = [(col(t, IR["REGUP"]), reg_deploy / eta), (col(t, IR["REGDN"]), -eta * reg_deploy)] if (with_as and reg_deploy) else []
        add([(col(t, IS), 1.0), (col(t, IC), -eta), (col(t, ID), 1.0 / eta)] + prev + dep, rhs_prev, rhs_prev)   # (2)
        add([(col(t, IC), 1.0), (col(t, IZ), -P)], -np.inf, 0.0)                                            # (3)
        add([(col(t, ID), 1.0), (col(t, IZ), P)], -np.inf, P)
        if with_as:
            add([(col(t, ID), 1.0), (col(t, IC), -1.0)] + [(col(t, IR[k]), 1.0) for k in UP], -np.inf, P)   # (4)
            add([(col(t, IC), 1.0), (col(t, ID), -1.0), (col(t, IR["REGDN"]), 1.0)], -np.inf, P)
            need = [(col(t, IR[AS[i]]), -dur[t, i] / eta) for i in up_idx]
            add([(col(t, IS), 1.0)] + need, 0.0, np.inf)                                                 # (5) end
            if t:
                add([(col(t - 1, IS), 1.0)] + need, 0.0, np.inf)                                         # (5) start
            else:
                add(need, -s0, np.inf)
            room = (col(t, IR["REGDN"]), eta * dur[t, AS.index("REGDN")])
            add([(col(t, IS), 1.0), room], -np.inf, E)
            if t:
                add([(col(t - 1, IS), 1.0), room], -np.inf, E)
            else:
                add([room], -np.inf, E - s0)
    for d in np.unique(day_id):                                                                            # (6)
        hrs = np.where(day_id == d)[0]
        add([(col(t, ID), 1.0) for t in hrs] + ([(col(t, IR["REGUP"]), reg_deploy) for t in hrs] if (with_as and reg_deploy) else []),
            -np.inf, config.DAILY_DISCHARGE_LIMIT_MWH)
    if s_end is not None:
        add([(col(H - 1, IS), 1.0)], s_end, s_end)

    A = coo_matrix((vals, (rows, cols)), shape=(r, H * NV)).tocsr()
    obj = np.zeros(H * NV)
    obj[IC::NV], obj[ID::NV] = p, -p
    ub = np.tile([P, P, 1, E, P, P, P, P, P], H).astype(float)
    if with_as:
        for k in AS:
            obj[IR[k]::NV] = -pi[:, AS.index(k)]
        obj[IR["REGUP"]::NV] -= reg_deploy * p      # deployed REGUP energy sold
        obj[IR["REGDN"]::NV] += reg_deploy * p      # deployed REGDN energy bought
    else:
        for k in AS:
            ub[IR[k]::NV] = 0.0
    integ = np.zeros(H * NV); integ[IZ::NV] = 1
    res = milp(obj, integrality=integ, bounds=Bounds(np.zeros(H * NV), ub),
               constraints=LinearConstraint(A, lo, hi), options={"mip_rel_gap": 1e-6, "time_limit": 60})
    if res.x is None:
        raise RuntimeError(f"MILP failed: {res.message}")
    x = res.x.reshape(H, NV)
    out = {"charge": x[:, IC], "discharge": x[:, ID], "soc": x[:, IS]}
    for k in AS:
        out[k] = x[:, IR[k]]
    return out


def run(panel: pd.DataFrame, mode: str = "naive", with_as: bool = True, price_col: str = "da_price",
        reg_deploy: float = 0.0) -> pd.DataFrame:
    """Schedule every day in `panel`.
    mode = "reset":   each day alone, empty at start and end (the original manuscript's assumption)
           "perfect": 48-hour horizon with the next day's actual prices (upper bound)
           "naive":   48-hour horizon, next day's prices forecast as today's (persistence); realistic
    Only the first day of each horizon is committed; its final state of charge starts the next day."""
    panel = panel.sort_values(["Delivery Date", "Hour Ending", "Repeated Hour Flag"], kind="stable").reset_index(drop=True)
    days = list(panel.groupby("Delivery Date", sort=True).indices.items())
    dur_all = durations(panel["Delivery Date"])
    out, s0 = [], 0.0
    for i, (date, idx) in enumerate(days):
        idx = np.sort(idx)
        p0 = panel.loc[idx, price_col].to_numpy(float)
        pi0 = panel.loc[idx, AS].to_numpy(float)
        d0 = dur_all[idx]
        if mode == "reset" or i == len(days) - 1:
            p, pi, dur, did = p0, pi0, d0, np.zeros(len(idx), int)
            sol = solve_window(p, pi, dur, did, s0=0.0 if mode == "reset" else s0,
                               s_end=0.0 if mode == "reset" else None, with_as=with_as, reg_deploy=reg_deploy)
        else:
            nidx = np.sort(days[i + 1][1])
            if mode == "perfect":
                p1 = panel.loc[nidx, price_col].to_numpy(float); pi1 = panel.loc[nidx, AS].to_numpy(float)
            else:   # persistence forecast, matched to the next day's number of hours
                rep = np.resize(np.arange(len(idx)), len(nidx))
                p1, pi1 = p0[rep], pi0[rep]
            p, pi = np.r_[p0, p1], np.r_[pi0, pi1]
            dur = np.r_[d0, dur_all[nidx]]
            did = np.r_[np.zeros(len(idx), int), np.ones(len(nidx), int)]
            sol = solve_window(p, pi, dur, did, s0=s0, s_end=None, with_as=with_as, reg_deploy=reg_deploy)
        n = len(idx)
        day = panel.loc[idx].copy()
        day["charge"], day["discharge"], day["soc"] = sol["charge"][:n], sol["discharge"][:n], sol["soc"][:n]
        for k in AS:
            day[f"aw_{k}"] = sol[k][:n]
        s0 = float(sol["soc"][n - 1]) if mode != "reset" else 0.0
        out.append(day)
    sched = pd.concat(out, ignore_index=True)
    sched["energy_margin"] = sched[price_col] * (sched["discharge"] - sched["charge"])
    for k in AS:
        sched[f"as_rev_{k}"] = sched[f"aw_{k}"] * sched[k]     # award (MW) x clearing price ($/MW per hour)
    sched["as_rev"] = sched[[f"as_rev_{k}" for k in AS]].sum(axis=1)
    sched["reg_deploy"] = reg_deploy
    sched["reg_energy"] = sched[price_col] * reg_deploy * (sched["aw_REGUP"] - sched["aw_REGDN"])
    return sched


def summarise(sched: pd.DataFrame) -> dict:
    out = {"days": int(sched["Delivery Date"].nunique()),
           "energy_margin": float(sched["energy_margin"].sum()),
           "as_revenue": float(sched["as_rev"].sum()),
           "reg_energy": float(sched["reg_energy"].sum()) if "reg_energy" in sched else 0.0,
           "discharged_mwh": float(sched["discharge"].sum()),
           "cycles": float(sched["discharge"].sum() / config.USABLE_MWH)}
    out["total"] = out["energy_margin"] + out["as_revenue"] + out["reg_energy"]
    for k in AS:
        out[f"as_{k}"] = float(sched[f"as_rev_{k}"].sum())
        out[f"mean_award_{k}"] = float(sched[f"aw_{k}"].mean())
    return out
