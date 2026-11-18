"""U2 slot-die coating (Section 5.3).

Mass conservation: wet thickness h = Q / (W U), dry areal loading m_A = h rho_slurry w_s (exact).
Coating window: G / h in [1, 3] and capillary number Ca = eta(gamma) U / sigma below Ca_max
(window concept from Schmitt et al. 2013, numbers assumed). The public pilot datasets used a
comma-bar coater, so only head-independent relations are taken from them.
"""

from __future__ import annotations

import numpy as np

from .common import cross_viscosity, slurry_density, solids_volume_fraction, zero_shear_viscosity

ML_MIN = 1e-6 / 60.0  # m3/s per mL/min


def init_coater(st: dict, p: dict, B: int, w_s: float, visc_factor: float = 1.0) -> None:
    z = np.zeros(B)
    st["coat_ws"] = z + w_s
    st["coat_visc_factor"] = z + visc_factor
    st["coat_Q"] = z
    st["coat_U"] = z
    st["coat_G"] = z + p["coat.G_nom"] * 1e-6
    for k in ("hwet", "mA_in", "defect", "Ca", "ratio", "eta", "running"):
        st[f"coat_{k}"] = np.zeros(B)
    # delivered-flow gain correction: 1 in the plant, estimated by the twin's observer
    st["coat_ghat"] = np.ones(B)


def nominal_pump_flow(p: dict, loading_g: float, w_s: float, U_m_min: float | None = None) -> float:
    """Pump flow (mL/min) that gives the dry loading at the given speed with nominal gain and viscosity."""
    rho = slurry_density(w_s, float(p["slurry.rho_solids"][0]), float(p["nmp.rho"][0]))
    m_wet = loading_g * 1e-3 / w_s
    h = m_wet / rho
    U = (float(p["coat.U_nom"][0]) if U_m_min is None else U_m_min) / 60.0
    Q = h * float(p["coat.W"][0]) * U
    return Q / ML_MIN


class CoaterCache:
    def __init__(self) -> None:
        self.key = None
        self.rho = None
        self.eta0 = None
        self.eta_inf = None


def step_coater(st: dict, p: dict, sp: dict, dt: float, line_tripped: np.ndarray,
                cache: CoaterCache | None = None) -> tuple:
    """Advance the coater. Returns the inflow to the dryer (ms_in, S_in, defect_in) per batch row."""
    run_cmd = float(sp.get("COAT.LINE_RUN", 1.0)) > 0.5
    if run_cmd and not line_tripped.any():
        running = 1.0
    else:
        running = np.where(line_tripped > 0.5, 0.0, 1.0 if run_cmd else 0.0)
    st["coat_running"] = np.zeros_like(st["coat_U"]) + running
    U_sp = min(max(float(sp.get("COAT.WEB_SPEED_SP", 0.0)), 0.0), float(p["coat.U_max"][0]) * 1.2) / 60.0 * running
    Q_sp = max(float(sp.get("COAT.PUMP_FLOW_SP", 0.0)), 0.0) * ML_MIN * running
    st["coat_U"] = U_sp + (st["coat_U"] - U_sp) * np.exp(-dt / p["coat.speed_tau"])
    vfac = st["coat_visc_factor"]
    ws = st["coat_ws"]
    key = (float(ws[0]), float(vfac[0]), ws.shape[0])
    if cache is None or cache.key != key:
        rho = slurry_density(ws, p["slurry.rho_solids"], p["nmp.rho"])
        phi = solids_volume_fraction(ws, p["slurry.rho_solids"], p["nmp.rho"])
        eta0 = zero_shear_viscosity(phi, 1.0, 25.0, p["mix.eta_solv25"], p["mix.phi_max"], p["mix.c_B"],
                                    p["mix.Ea_eta"], p["const.R"]) * vfac
        eta_inf = p["mix.eta_inf"] * vfac
        slip = p["coat.slip_ref"] * np.maximum(1.0 / np.maximum(vfac, 0.05) - 1.0, -0.5)
        gain = p["coat.pump_gain"] * (1.0 - slip)
        if cache is not None:
            cache.key, cache.rho, cache.eta0, cache.eta_inf, cache.gain = key, rho, eta0, eta_inf, gain
    else:
        rho, eta0, eta_inf, gain = cache.rho, cache.eta0, cache.eta_inf, cache.gain
    # gear-pump slip grows when the viscosity drops after a new batch (T2 disturbance)
    Q_target = Q_sp * gain * st["coat_ghat"]
    st["coat_Q"] = Q_target + (st["coat_Q"] - Q_target) * np.exp(-dt / p["coat.pump_tau"])
    G = min(max(float(sp.get("COAT.GAP_SP", float(p["coat.G_nom"][0]))), 20.0), 1000.0) * 1e-6
    st["coat_G"] = np.zeros_like(st["coat_U"]) + G

    U = st["coat_U"]
    moving = U > 1e-5
    h = st["coat_Q"] / (p["coat.W"] * np.maximum(U, 1e-9)) * moving
    st["coat_hwet"] = h
    ms_in = h * rho * ws
    S_in = h * rho - ms_in
    st["coat_mA_in"] = ms_in
    ratio = G / np.maximum(h, 1e-12) * (h > 1e-9)
    gamma = U / G
    eta = cross_viscosity(eta0, gamma, eta_inf, p["mix.cross_lambda"], p["mix.cross_m"])
    st["coat_eta"] = eta
    Ca = eta * U / p["coat.sigma"]
    st["coat_ratio"] = ratio
    st["coat_Ca"] = Ca
    defect = moving & ((ratio < p["coat.window_lo"]) | (ratio > p["coat.window_hi"]) | (Ca > p["coat.Ca_max"]))
    st["coat_defect"] = defect.astype(float)
    return ms_in, S_in, st["coat_defect"]
