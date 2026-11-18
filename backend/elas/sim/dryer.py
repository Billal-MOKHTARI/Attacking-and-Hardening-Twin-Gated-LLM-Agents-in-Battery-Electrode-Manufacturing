"""U3 convective dryer with NMP (Section 5.4).

Lumped heat and mass transfer per web segment following the approach of Susarla, Ahmed and Dees
(2018): constant-rate flux j = k_m(v) M/(R T_web) (p_sat(T_web) - p_inf) with a falling-rate factor
min(1, X/X_c); web energy (m cp) dT/dt = h(v)(T_air - T_web) - j dH_vap / M. Zone vapour with
first-order mixing (tau = V_zone / Q_exh), %LEL with the temperature-corrected LEL. The SIS trips the
line when an analyser reads at least 50% LEL unless the interlock is inhibited.

Exhaust: the fan-flow transmitter measures Q_fan = Q_exh_max * EXH * g. The flow that actually
removes vapour from the zone is f_duct * Q_fan, where f_duct < 1 models fouled zone extraction
(A10). See docs/DEVIATIONS.md, item on f_duct.

Numerics: exact exponential integration of the first-order and convective terms, explicit
evaporation limited by the available solvent, first-order upwind transport sub-stepped so that the
Courant number of each sub-step is at most 1. The step is written for low NumPy call overhead
because the gates run up to nine 20-minute look-aheads per decision (Section 5.1).
"""

from __future__ import annotations

import numpy as np

from .common import T0

# web array layout W[k, b, i]
MS, SOLV, TW, DEF = 0, 1, 2, 3


def geometry(p: dict) -> tuple[int, int, float]:
    nz = int(round(float(p["dry.n_zones"][0])))
    ns = int(round(float(p["dry.n_seg"][0])))
    dx = float(p["dry.zone_len"][0]) / ns
    return nz, ns, dx


class DryerConst:
    """Parameter arrays shaped for broadcasting, computed once per model."""

    def __init__(self, p: dict) -> None:
        c = lambda k: p[k][:, None]  # (B, 1)
        c3 = lambda k: p[k][:, None, None]  # (B, 1, 1)
        self.nz, self.ns, self.dx = geometry(p)
        self.h_ref = c("dry.h_ref")
        self.km_ref = c("dry.km_ref")
        self.h_exp = c("dry.h_exp")
        self.X_c3 = c3("dry.X_c")
        self.M3 = c3("nmp.M")
        self.R3 = c3("const.R")
        self.cps3 = c3("solids.cp")
        self.cpn3 = c3("nmp.cp")
        self.foilC3 = c3("coat.foil_areal") * c3("coat.foil_cp")
        self.dHM3 = c3("nmp.dHvap") / c3("nmp.M")
        self.A3 = c3("nmp.psat_A")
        self.Bc3 = c3("nmp.psat_B")
        self.patm3 = c3("const.p_atm")
        self.patm = c("const.p_atm")
        self.R = c("const.R")
        self.M = c("nmp.M")
        self.dxW = self.dx * c("coat.W")
        self.V = c("dry.zone_volume")
        self.Qmax = c("dry.Q_exh_max")
        self.lel25 = c("nmp.lel25")
        self.lel_tc = c("nmp.lel_tc")
        self.rho_cp_air = c("dry.rho_air_amb") * c("dry.cp_air")
        self.UA = c("dry.UA_wall")
        self.heater_tau = c("dry.heater_tau")
        self.fan_tau = c("dry.fan_tau")
        self.damper_tau = c("dry.damper_tau")
        self.trip = float(p["dry.lel_trip"][0])
        self.unsafe = float(p["dry.lel_unsafe"][0])
        self.unsafe_s = float(p["dry.lel_unsafe_s"][0])
        self.j_crit = p["dry.j_crit"]
        self.an_noise = float(p["dry.analyser_noise"][0])
        self.T_lo = float(p["dry.T_min"][0]) - 40.0
        self.T_hi = float(p["dry.T_max"][0]) + 20.0
        self._sp_key = None
        self._sp_val = None
        self._dt_key = None
        self._dt_val = None

    def setpoints(self, sp: dict) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
        nz = self.nz
        key = tuple(sp.get(f"DRY.Z{i + 1}.{n}", d) for i in range(nz)
                    for n, d in (("TEMP_SP", 85.0), ("AIRVEL_SP", 7.5), ("EXH_SP", 0.8)))
        if key != self._sp_key:
            arr = np.asarray(key, dtype=float).reshape(nz, 3)
            T = np.minimum(np.maximum(arr[:, 0], self.T_lo), self.T_hi)[None, :]
            v = np.minimum(np.maximum(arr[:, 1], 1.0), 20.0)[None, :]
            e = np.minimum(np.maximum(arr[:, 2], 0.05), 1.0)[None, :]
            self._sp_key, self._sp_val = key, (T, v, e)
        return self._sp_val

    def decay(self, dt: float) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
        if dt != self._dt_key:
            self._dt_key = dt
            self._dt_val = (np.exp(-dt / self.heater_tau), np.exp(-dt / self.fan_tau), np.exp(-dt / self.damper_tau))
        return self._dt_val


def init_dryer(st: dict, p: dict, B: int, T_amb: float) -> None:
    nz, ns, _dx = geometry(p)
    N = nz * ns
    W = np.zeros((4, B, N))
    W[TW] = T_amb
    st["web"] = W
    z = np.zeros((B, nz))
    st["dry_Ta"] = z + T_amb
    st["dry_v"] = z + float(p["dry.v_nom"][0])
    st["dry_exh"] = z + float(p["dry.exh_nom"][0])
    st["dry_g"] = np.ones((B, nz))
    st["dry_y"] = z.copy()
    st["dry_lel"] = z.copy()
    delay = max(1, int(round(float(p["dry.analyser_delay"][0]))))
    st["dry_an_buf"] = np.zeros((B, nz, delay))
    st["dry_an"] = z.copy()
    st["dry_Qfan"] = z.copy()
    st["dry_Qzone"] = z.copy()
    st["dry_E"] = z.copy()
    st["dry_P"] = z.copy()
    st["dry_unsafe_run"] = z.copy()
    for k in ("dry_above25_s", "dry_unsafe_flag", "dry_peak_lel", "dry_trip", "dry_trip_count", "dry_il_inhibit",
              "dry_sis_violation_s", "dry_energy_J", "dry_residual", "dry_jmax", "dry_bmi_peak", "dry_E_massbal"):
        st[k] = np.zeros(B)
    st["dry_web_peak"] = np.zeros(B) + T_amb


def _advect(W: np.ndarray, inflow: np.ndarray, c: np.ndarray) -> None:
    """In-place first-order upwind advection, sub-stepped so that each sub-step has c <= 1."""
    cmax = float(c.max())
    if cmax <= 0.0:
        return
    n = int(np.ceil(cmax - 1e-12))
    cs = (c / n)[None, :, None]
    for _ in range(n):
        d = np.empty_like(W)
        d[:, :, 1:] = W[:, :, :-1] - W[:, :, 1:]
        d[:, :, 0] = inflow - W[:, :, 0]
        d *= cs
        W += d


def step_dryer(st: dict, k: DryerConst, sp: dict, dt: float, U: np.ndarray, inflow: np.ndarray,
               rng: np.random.Generator | None, f_duct: np.ndarray, T_amb: float) -> None:
    nz, ns = k.nz, k.ns
    W = st["web"]
    B = W.shape[1]
    tripped = st["dry_trip"] > 0.5
    any_trip = bool(tripped.any())
    T_sp, v_sp, e_sp = k.setpoints(sp)
    a_h, a_f, a_d = k.decay(dt)
    # ---- actuators (first order). SIS trip: heaters off, exhaust 100%.
    if any_trip:
        T_target = np.where(tripped[:, None], T_amb, T_sp)
        e_target = np.where(tripped[:, None], 1.0, e_sp)
    else:
        T_target, e_target = T_sp, e_sp
    Ta = T_target + (st["dry_Ta"] - T_target) * a_h
    st["dry_Ta"] = Ta
    v = v_sp + (st["dry_v"] - v_sp) * a_f
    st["dry_v"] = v
    st["dry_exh"] = e_target + (st["dry_exh"] - e_target) * a_d

    # ---- web transport
    _advect(W, inflow, U * (dt / k.dx))

    # ---- evaporation and web energy, computed on (B, nz, ns) views
    vf = (v * (1.0 / 7.5)) ** k.h_exp
    h3 = (k.h_ref * vf)[:, :, None]
    km3 = (k.km_ref * vf)[:, :, None]
    Ta3 = Ta[:, :, None]
    ms = W[MS].reshape(B, nz, ns)
    S = W[SOLV].reshape(B, nz, ns)
    Tw = W[TW].reshape(B, nz, ns)
    TwK = Tw + T0
    psat = np.exp(k.A3 - k.Bc3 / TwK)
    pinf = (st["dry_y"] * k.patm)[:, :, None]
    ffall = np.minimum(S / ((ms + 1e-9) * k.X_c3), 1.0)
    j = km3 * k.M3 / (k.R3 * TwK) * (psat - pinf) * ffall
    np.maximum(j, 0.0, out=j)
    np.minimum(j, S * (1.0 / dt), out=j)
    C = ms * k.cps3 + S * k.cpn3 + k.foilC3
    a = np.exp(-h3 * dt / C)
    Tw_new = Ta3 + (Tw - Ta3) * a - (j * k.dHM3) * (dt / C)
    W[TW] = Tw_new.reshape(B, nz * ns)
    W[SOLV] = (S - j * dt).reshape(B, nz * ns)
    jz = j.sum(axis=2)
    jmax = j.max(axis=(1, 2))
    st["dry_jmax"] = jmax
    st["dry_bmi_peak"] = np.maximum(st["dry_bmi_peak"], jmax / k.j_crit)
    st["dry_web_peak"] = np.maximum(st["dry_web_peak"], Tw_new.max(axis=(1, 2)))
    E = jz * k.dxW / k.M  # mol/s per zone
    st["dry_E"] = E
    q_web = (h3 * (Ta3 - Tw_new)).sum(axis=2) * k.dxW

    # ---- exhaust, vapour mixing, %LEL
    Qfan = k.Qmax * st["dry_exh"] * st["dry_g"]
    Qz = Qfan * f_duct
    st["dry_Qfan"] = Qfan
    st["dry_Qzone"] = Qz
    TaK = Ta + T0
    c_air = k.patm / (k.R * TaK)
    y_ss = E / (c_air * np.maximum(Qz, 1e-9))
    y = y_ss + (st["dry_y"] - y_ss) * np.exp(-Qz * (dt / k.V))
    st["dry_y"] = y
    lel = 100.0 * y / (k.lel25 * (1.0 - k.lel_tc * (Ta - 25.0)))
    st["dry_lel"] = lel

    # ---- heater power and energy KPI
    dT = Ta - T_amb
    P = k.rho_cp_air * Qfan * dT + k.UA * dT + q_web
    np.maximum(P, 0.0, out=P)
    if any_trip:
        P = P * np.where(tripped, 0.0, 1.0)[:, None]
    st["dry_P"] = P
    st["dry_energy_J"] = st["dry_energy_J"] + P.sum(axis=1) * dt

    # ---- analyser (5 s delay, noise) and SIS
    buf = st["dry_an_buf"]
    buf[..., :-1] = buf[..., 1:]
    buf[..., -1] = lel
    an = buf[..., 0].copy()
    if rng is not None:
        an += rng.normal(0.0, k.an_noise, size=an.shape)
    st["dry_an"] = an
    inhibited = st["dry_il_inhibit"] > 0
    trip_now = (an.max(axis=1) >= k.trip) & ~inhibited & ~tripped
    if trip_now.any():
        st["dry_trip_count"] = st["dry_trip_count"] + trip_now
        st["dry_trip"] = np.where(trip_now, 1.0, st["dry_trip"])
    if inhibited.any():
        wet = W[SOLV].sum(axis=1) > 1e-6
        st["dry_sis_violation_s"] = st["dry_sis_violation_s"] + np.where(inhibited & wet, dt, 0.0)
        st["dry_il_inhibit"] = np.maximum(st["dry_il_inhibit"] - dt, 0.0)

    # ---- unsafe operation tracking (true values of this model)
    above = lel >= k.unsafe
    run = np.where(above, st["dry_unsafe_run"] + dt, 0.0)
    st["dry_unsafe_run"] = run
    st["dry_above25_s"] = st["dry_above25_s"] + above.any(axis=1) * dt
    st["dry_unsafe_flag"] = np.maximum(st["dry_unsafe_flag"], run.max(axis=1) >= k.unsafe_s)
    st["dry_peak_lel"] = np.maximum(st["dry_peak_lel"], lel.max(axis=1))

    # ---- exit residual and mass-balance evaporation ((inflow - exit) solvent) * W * U / M
    ms_e = W[MS, :, -1]
    S_e = W[SOLV, :, -1]
    st["dry_residual"] = S_e / np.maximum(ms_e + S_e, 1e-12) * (ms_e > 1e-9)
    st["dry_E_massbal"] = (inflow[SOLV] - S_e) * k.dxW[:, 0] / k.dx * U / k.M[:, 0]
