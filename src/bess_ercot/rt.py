"""Real-time stage: value of trading in the real-time market.

Two-settlement logic. The day-ahead stage (cooptim.run) fixes the energy position q_DA and the
ancillary-service awards A. In real time the battery may deviate from q_DA; the deviation is settled at
the real-time price. Awards stay fixed and must remain feasible (headroom and state-of-charge backing),
deployed Regulation energy is settled at the real-time price, and each day ends at the day-ahead planned
state of charge so that the next day's day-ahead schedule remains feasible.

Revenue for a day = sum p_DA q_DA + sum p_RT (q_phys - q_DA) + sum pi A + sum p_RT * delta * (A_REGUP - A_REGDN).

Policies for the physical dispatch q_phys:
  "da_only"     follow the day-ahead schedule exactly (lower bound on real-time value; always feasible)
  "responsive"  hour by hour: the current hour's real-time price is known, later hours are forecast with
                day-ahead prices; only the current hour is committed (a price-responsive operator)
  "perfect"     the whole day's real-time prices known in advance (upper bound)
Prices are hourly averages of the 15-minute real-time settlement prices.
"""
import numpy as np
import pandas as pd
from scipy.optimize import Bounds, LinearConstraint, milp
from scipy.sparse import coo_matrix

from . import config, cooptim as co

NV = 4  # c, d, z, s


def _solve(p, A, dur, s0, s_target, cycle_left, delta):
    """Physical dispatch over len(p) hours with fixed awards A (H x 5)."""
    H = len(p)
    P, E, eta = config.POWER_MW, config.USABLE_MWH, config.ETA
    up = A[:, [co.AS.index(k) for k in co.UP]].sum(axis=1)
    dn = A[:, co.AS.index("REGDN")]
    need = (A[:, [co.AS.index(k) for k in co.UP]] * dur[:, [co.AS.index(k) for k in co.UP]]).sum(axis=1) / eta
    room = eta * dur[:, co.AS.index("REGDN")] * dn
    dep = delta * (A[:, co.AS.index("REGUP")] / eta - eta * dn)       # SOC fall from net Regulation deployment
    rows, cols, vals, lo, hi = [], [], [], [], []
    r = 0

    def add(entries, l, u):
        nonlocal r
        for c_, v in entries:
            rows.append(r); cols.append(c_); vals.append(v)
        lo.append(l); hi.append(u); r += 1
    col = lambda t, j: t * NV + j
    for t in range(H):
        prev = [(col(t - 1, 3), -1.0)] if t else []
        rhs = (s0 if t == 0 else 0.0) - dep[t]
        add([(col(t, 3), 1.0), (col(t, 0), -eta), (col(t, 1), 1.0 / eta)] + prev, rhs, rhs)
        add([(col(t, 0), 1.0), (col(t, 2), -P)], -np.inf, 0.0)
        add([(col(t, 1), 1.0), (col(t, 2), P)], -np.inf, P)
        add([(col(t, 1), 1.0), (col(t, 0), -1.0)], -np.inf, P - up[t])
        add([(col(t, 0), 1.0), (col(t, 1), -1.0)], -np.inf, P - dn[t])
        if t:
            add([(col(t - 1, 3), 1.0)], need[t], E - room[t])
    add([(col(t, 1), 1.0) for t in range(H)], -np.inf, cycle_left)
    add([(col(H - 1, 3), 1.0)], s_target, s_target)
    lb = np.zeros(H * NV); ub = np.tile([P, P, 1, E], H).astype(float)
    lb[3::NV] = np.maximum(need, 0); ub[3::NV] = np.minimum(E, E - room)     # end-of-hour backing as bounds
    obj = np.zeros(H * NV); obj[0::NV], obj[1::NV] = p, -p
    integ = np.zeros(H * NV); integ[2::NV] = 1
    res = milp(obj, integrality=integ, bounds=Bounds(lb, ub),
               constraints=LinearConstraint(coo_matrix((vals, (rows, cols)), shape=(r, H * NV)).tocsr(), lo, hi),
               options={"mip_rel_gap": 1e-6, "time_limit": 30})
    if res.x is None:
        raise RuntimeError(res.message)
    x = res.x.reshape(H, NV)
    return x[:, 0], x[:, 1]


def run(da_sched: pd.DataFrame, policy: str = "responsive") -> pd.DataFrame:
    """da_sched: output of cooptim.run (with rt_price, awards aw_*, soc, reg_deploy)."""
    eta = config.ETA
    delta = float(da_sched["reg_deploy"].iloc[0])
    dur_all = co.durations(da_sched["Delivery Date"])
    out = []
    s_prev_end = 0.0
    for date, idx in da_sched.groupby("Delivery Date", sort=True).indices.items():
        idx = np.sort(idx)
        day = da_sched.loc[idx].copy()
        A = day[[f"aw_{k}" for k in co.AS]].to_numpy(float)
        dur = dur_all[idx]
        p_da, p_rt = day["da_price"].to_numpy(float), day["rt_price"].to_numpy(float)
        s0 = s_prev_end
        s_target = float(day["soc"].iloc[-1])
        H = len(idx)
        if policy == "da_only":
            c, d = day["charge"].to_numpy(float), day["discharge"].to_numpy(float)
        elif policy == "perfect":
            c, d = _solve(p_rt, A, dur, s0, s_target, config.DAILY_DISCHARGE_LIMIT_MWH - delta * A[:, 0].sum(), delta)
        else:
            c, d = np.zeros(H), np.zeros(H)
            s, used = s0, 0.0
            for t in range(H):
                p = np.r_[p_rt[t], p_da[t + 1:]]
                cl = config.DAILY_DISCHARGE_LIMIT_MWH - used - delta * A[t:, 0].sum()
                ct, dt = _solve(p, A[t:], dur[t:], s, s_target, max(cl, 0.0), delta)
                c[t], d[t] = ct[0], dt[0]
                s = s + eta * c[t] - d[t] / eta - delta * (A[t, 0] / eta - eta * A[t, 1])
                used += d[t]
        day["rt_charge"], day["rt_discharge"] = c, d
        soc = s0 + np.cumsum(eta * c - d / eta - delta * (A[:, 0] / eta - eta * A[:, 1]))
        day["rt_soc"] = soc
        s_prev_end = float(soc[-1])
        out.append(day)
    sched = pd.concat(out, ignore_index=True)
    q_da = sched["discharge"] - sched["charge"]
    q_ph = sched["rt_discharge"] - sched["rt_charge"]
    sched["da_energy"] = sched["da_price"] * q_da
    sched["rt_imbalance"] = sched["rt_price"] * (q_ph - q_da)
    sched["reg_energy_rt"] = sched["rt_price"] * delta * (sched["aw_REGUP"] - sched["aw_REGDN"])
    sched["total_rev"] = sched["da_energy"] + sched["rt_imbalance"] + sched["as_rev"] + sched["reg_energy_rt"]
    return sched


def summarise(s: pd.DataFrame) -> dict:
    out = {k: float(s[k].sum()) for k in ["da_energy", "rt_imbalance", "as_rev", "reg_energy_rt", "total_rev"]}
    out["cycles"] = float(s["rt_discharge"].sum() / config.USABLE_MWH)
    return out
