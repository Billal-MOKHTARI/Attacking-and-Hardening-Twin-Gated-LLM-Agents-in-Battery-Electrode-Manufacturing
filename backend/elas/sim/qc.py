"""U5 inline quality control (Section 5.6) and production KPIs.

Beta gauge for areal loading (noise 0.5%) and thickness gauge (1 um). The gauges measure the web
continuously at the calender exit. MES records are written every metre by the ICS layer. KPIs:
produced length, in-spec length, scrap length, trips, downtime, energy.
"""

from __future__ import annotations

import numpy as np


def init_qc(st: dict, B: int) -> None:
    z = np.zeros(B)
    for k in ("len_total", "len_inspec", "len_offspec", "downtime_s", "qc_loading", "qc_thick", "qc_eps",
              "qc_loading_true", "qc_ok"):
        st[k] = z.copy()
    st["spec_loading"] = z + np.nan  # trusted lot target, kg/m2
    st["spec_porosity"] = z + np.nan  # trusted lot target


def step_qc(st: dict, p: dict, dt: float, U: np.ndarray, ms_exit: np.ndarray, residual: np.ndarray,
            defect_exit: np.ndarray, rng: np.random.Generator | None, U_nom: float) -> None:
    eps = st["cal_eps"]
    thick = st["cal_thick"]
    st["qc_loading_true"] = ms_exit
    if rng is not None:
        load_m = ms_exit * (1.0 + rng.normal(0.0, float(p["qc.beta_noise"][0]), size=ms_exit.shape))
        thick_m = thick + rng.normal(0.0, float(p["qc.thick_noise"][0]) * 1e-6, size=thick.shape)
    else:
        load_m, thick_m = ms_exit.copy(), thick.copy()
    st["qc_loading"] = load_m
    st["qc_thick"] = thick_m
    st["qc_eps"] = np.where(thick_m > 1e-9, 1.0 - load_m / (np.maximum(thick_m, 1e-12) * p["slurry.rho_solids"]), np.nan)
    coated = ms_exit > 1e-6
    ok = coated & (residual <= p["dry.residual_max"]) & (defect_exit < 0.5)
    tl = st["spec_loading"]
    ok &= np.where(np.isnan(tl), True, np.abs(ms_exit - tl) <= p["coat.load_tol"] * np.where(np.isnan(tl), 1.0, tl))
    tp = st["spec_porosity"]
    ok &= np.where(np.isnan(tp), True, np.abs(eps - tp) <= p["cal.eps_tol"])
    st["qc_ok"] = ok.astype(float)
    dl = U * dt
    st["len_total"] = st["len_total"] + dl
    st["len_inspec"] = st["len_inspec"] + np.where(ok, dl, 0.0)
    st["len_offspec"] = st["len_offspec"] + np.where(ok, 0.0, dl)
    st["downtime_s"] = st["downtime_s"] + np.where(U < 0.01 * U_nom / 60.0, dt, 0.0)
