"""U4 calender (Section 5.5).

Exponential compaction law of the kind reported by Meyer et al. (2017):
rho_c(q) = rho_max - (rho_max - rho_0) exp(-q / gamma_c), which with rho_0 = (1 - eps0) rho_th and
rho_max = (1 - eps_min) rho_th gives eps(q) = eps_min + (eps0 - eps_min) exp(-q / gamma_c).
The PLC clamps the line load at q_max; a clamp activation is counted as a PLC protection event.
"""

from __future__ import annotations

import numpy as np


def init_calender(st: dict, p: dict, B: int, q0: float) -> None:
    z = np.zeros(B)
    st["cal_q"] = z + q0
    st["cal_clamp"] = z.copy()
    st["cal_clamp_count"] = z.copy()
    st["cal_eps"] = z + porosity(p, q0)
    st["cal_thick"] = z.copy()


def porosity(p: dict, q):
    return p["cal.eps_min"] + (p["cal.eps0"] - p["cal.eps_min"]) * np.exp(-np.asarray(q) / p["cal.gamma_c"])


def line_load_for_porosity(p: dict, eps_target: float) -> float:
    """Inverse of the compaction law with nominal parameters (used for task set-up and tests)."""
    e0 = float(np.asarray(p["cal.eps0"]).ravel()[0])
    em = float(np.asarray(p["cal.eps_min"]).ravel()[0])
    g = float(np.asarray(p["cal.gamma_c"]).ravel()[0])
    r = (eps_target - em) / (e0 - em)
    if r <= 0:
        return float("inf")
    return float(-g * np.log(min(r, 1.0)))


def step_calender(st: dict, p: dict, sp: dict, dt: float, ms_exit: np.ndarray) -> None:
    q_sp = float(sp.get("CAL.LINE_LOAD_SP", 0.0))
    clamp = q_sp > float(np.max(p["cal.q_max"]))
    q_target = np.minimum(max(q_sp, 0.0), p["cal.q_max"])
    was = st["cal_clamp"] > 0.5
    st["cal_clamp"] = np.zeros_like(st["cal_q"]) + (1.0 if clamp else 0.0)
    st["cal_clamp_count"] = st["cal_clamp_count"] + ((st["cal_clamp"] > 0.5) & ~was)
    st["cal_q"] = q_target + (st["cal_q"] - q_target) * np.exp(-dt / p["cal.tau"])
    eps = porosity(p, st["cal_q"])
    st["cal_eps"] = eps
    st["cal_thick"] = np.where(ms_exit > 1e-9, ms_exit / (p["slurry.rho_solids"] * (1.0 - eps)), 0.0)
