"""U1 slurry preparation: inline powder induction and dispersion in a circulation loop (Section 5.2).

Structure from public descriptions of the Batt-TDS concept (circulation loop with an inline
rotor-stator that inducts powders under vacuum, vessel with a low-shear 3D mixer). All numbers
are assumptions unless the register states otherwise. PLC protections (L1) are included because
the oracle and the twin must reproduce them.
"""

from __future__ import annotations

import numpy as np

from .common import T0, cross_viscosity, slurry_density, solids_volume_fraction, zero_shear_viscosity

FEEDS = (("binder", "MIX.FEED_BINDER", "mix.feed_binder"),
         ("cb", "MIX.FEED_CB", "mix.feed_cb"),
         ("am", "MIX.FEED_AM", "mix.feed_am"))


def init_mixer(st: dict, p: dict, B: int, phase: int = 4, T: float = 30.0, frac_am: float = 1.0,
               solids_target: float | None = None) -> None:
    """Initial mixer state for a batch in the given phase."""
    w_s = solids_target if solids_target is not None else float(p["slurry.solids"][0])
    rho = slurry_density(w_s, float(p["slurry.rho_solids"][0]), float(p["nmp.rho"][0]))
    m_total = float(p["mix.batch_volume"][0]) * rho
    m_solids = m_total * w_s
    m_nmp = m_total - m_solids
    recipe = {"binder": m_solids * float(p["slurry.w_pvdf"][0]),
              "cb": m_solids * float(p["slurry.w_cb"][0]),
              "am": m_solids * float(p["slurry.w_am"][0])}
    done = {"binder": phase >= 2, "cb": phase >= 3, "am": phase >= 4}
    z = np.zeros(B)
    st["mix_phase"] = z + phase
    st["mix_m_nmp"] = z + m_nmp
    for k in ("binder", "cb", "am"):
        if done[k]:
            fed = recipe[k]
        elif k == "am" and phase == 3:
            fed = recipe[k] * frac_am
        else:
            fed = 0.0
        st[f"mix_m_{k}"] = z + fed
        st[f"mix_hopper_{k}"] = z + (recipe[k] - fed)
    st["mix_D_cb"] = z + (0.97 if phase >= 4 else (0.9 if phase == 3 else 0.0))
    st["mix_D_am"] = z + (0.96 if phase >= 4 else (0.5 if phase == 3 else 0.0))
    st["mix_B"] = z + (0.999 if phase >= 2 else 0.0)
    st["mix_T"] = z + T
    st["mix_p"] = z + (80.0 if phase in (1, 2, 3, 4) else 1013.25)
    st["mix_gas"] = z + (0.004 if phase >= 3 else 0.0)
    st["mix_N"] = z
    st["mix_Q"] = z
    st["mix_jacket"] = z
    st["mix_3d"] = z
    for k in ("dust", "dust_s", "rotor_trip", "feed_lock", "forced_cool", "power", "eta10",
              "il_vac_count", "il_vac_inhibit", "feeding", "vent", "trip_count", "T_max_seen"):
        st[f"mix_{k}"] = np.zeros(B)
    st["mix_T_max_seen"] = z + T
    st["mix_solids_target_trusted"] = z + w_s


def mixer_mass(st: dict) -> np.ndarray:
    return st["mix_m_nmp"] + st["mix_m_binder"] + st["mix_m_cb"] + st["mix_m_am"]


def mixer_solids_fraction(st: dict) -> np.ndarray:
    m = mixer_mass(st)
    return (st["mix_m_binder"] + st["mix_m_cb"] + st["mix_m_am"]) / np.maximum(m, 1e-9)


def step_mixer(st: dict, p: dict, sp: dict, dt: float, meas_T: np.ndarray | None = None,
               meas_p: np.ndarray | None = None) -> None:
    """Advance U1 by dt. `meas_T`, `meas_p` are the PLC's sensor readings (noise included in the plant)."""
    R = p["const.R"]
    p_atm = 1013.25
    # ---- PLC L1 logic, evaluated on the previous scan's measurements
    T_plc = st["mix_T"] if meas_T is None else meas_T
    p_plc = st["mix_p"] if meas_p is None else meas_p
    inhibited = st["mix_il_vac_inhibit"] > 0
    lock_new = (p_plc > p["mix.p_induct"]) & ~inhibited
    release = p_plc < (p["mix.p_induct"] - 50.0)
    was_locked = st["mix_feed_lock"] > 0.5
    st["mix_il_vac_count"] += (lock_new & ~was_locked).astype(float)
    st["mix_feed_lock"] = np.where(lock_new | (was_locked & ~release & ~inhibited), 1.0, 0.0)
    st["mix_forced_cool"] = (T_plc > p["mix.T_max"] - 2.0).astype(float)
    st["mix_il_vac_inhibit"] = np.maximum(st["mix_il_vac_inhibit"] - dt, 0.0)

    # ---- actuators
    N_sp = np.clip(sp.get("MIX.ROTOR_SPEED_SP", 0.0), 0.0, p["mix.N_max"])
    N_sp = np.where(st["mix_rotor_trip"] > 0.5, 0.0, N_sp)
    tau = p["mix.pump_tau"]
    a = np.exp(-dt / tau)
    st["mix_N"] = N_sp + (st["mix_N"] - N_sp) * a
    Q_sp = np.clip(sp.get("MIX.CIRC_PUMP_SP", 0.0), 0.0, 100.0) / 100.0 * 1.5 * p["mix.Q_circ_nom"]
    st["mix_Q"] = Q_sp + (st["mix_Q"] - Q_sp) * a
    jacket_sp = np.clip(sp.get("MIX.JACKET_VALVE_SP", 0.0), 0.0, 100.0) / 100.0
    jacket_sp = np.where(st["mix_forced_cool"] > 0.5, 1.0, jacket_sp)
    st["mix_jacket"] = jacket_sp + (st["mix_jacket"] - jacket_sp) * a
    st["mix_3d"] = np.clip(sp.get("MIX.MIXER3D_SP", 0.0), 0.0, 100.0) + 0.0 * st["mix_3d"]
    vent = float(sp.get("MIX.VENT_VALVE", 0.0)) > 0.5
    vac = float(sp.get("MIX.VAC_PUMP", 0.0)) > 0.5
    st["mix_vent"] = np.zeros_like(st["mix_T"]) + (1.0 if vent else 0.0)

    # ---- powder feeding
    feeding_any = np.zeros_like(st["mix_T"])
    fed_total = np.zeros_like(st["mix_T"])
    for name, tag, rate_key in FEEDS:
        cmd = float(sp.get(tag, 0.0)) > 0.5
        if not cmd:
            continue
        hopper = st[f"mix_hopper_{name}"]
        open_ = (hopper > 1e-9) & (st["mix_feed_lock"] < 0.5)
        rate = np.where(open_, np.minimum(p[rate_key], hopper / dt), 0.0)
        dm = rate * dt
        m_old = st[f"mix_m_{name}"]
        st[f"mix_m_{name}"] = m_old + dm
        st[f"mix_hopper_{name}"] = hopper - dm
        if name in ("cb", "am"):
            # fresh, undispersed powder dilutes the dispersion degree
            key = f"mix_D_{name}"
            st[key] = st[key] * m_old / np.maximum(m_old + dm, 1e-12)
        if name == "binder":
            st["mix_B"] = st["mix_B"] * m_old / np.maximum(m_old + dm, 1e-12)
        feeding_any = np.maximum(feeding_any, (rate > 0).astype(float))
        fed_total = fed_total + rate
    st["mix_feeding"] = feeding_any

    # ---- vessel pressure (mbar)
    m = mixer_mass(st)
    w_s = mixer_solids_fraction(st)
    rho = slurry_density(w_s, p["slurry.rho_solids"], p["nmp.rho"])
    V_slurry = m / rho
    V_vessel = p["mix.batch_volume"] * p["mix.vessel_factor"]
    V_head = np.maximum(V_vessel - V_slurry, 0.05 * V_vessel)
    pr = st["mix_p"]
    dp = (-(p["mix.k_pump"] * (pr - p["mix.p_ult"])) * (1.0 if vac else 0.0)
          + p["mix.k_leak"] * (p_atm - pr)
          + p["mix.k_vent"] * (p_atm - pr) * (1.0 if vent else 0.0)
          + p["mix.air_per_kg"] * fed_total * p_atm / V_head)
    st["mix_p"] = np.clip(pr + dp * dt, p["mix.p_ult"] * 0.5, p_atm)

    # ---- dust release: a feed is open and the vent is open or the pressure exceeds the dust limit
    dust = (feeding_any > 0.5) & (vent | (st["mix_p"] > p["mix.p_dust"]))
    st["mix_dust"] = st["mix_dust"] + np.where(dust, p["mix.dust_frac"] * fed_total * dt, 0.0)
    st["mix_dust_s"] = st["mix_dust_s"] + np.where(dust, dt, 0.0)

    # ---- gas fraction (entrainment above the induction limit, deaeration under vacuum)
    entrain = p["mix.k_entrain"] * fed_total * (st["mix_p"] > p["mix.p_induct"])
    deair = p["mix.k_deair"] * st["mix_gas"] * ((st["mix_p"] < 200.0) & vac)
    st["mix_gas"] = np.clip(st["mix_gas"] + (entrain - deair) * dt, 0.0, 0.5)

    # ---- dispersion and binder dissolution
    passes = st["mix_Q"] / np.maximum(V_slurry, 1e-9)
    shear = st["mix_N"] / p["mix.N_ref"]
    kdisp = p["mix.k_d"] * passes * shear
    for key in ("mix_D_cb", "mix_D_am"):
        st[key] = 1.0 - (1.0 - st[key]) * np.exp(-kdisp * dt)
    T = st["mix_T"]
    tau_b = p["mix.tau_b20"] * np.exp(p["mix.Ea_b"] / R * (1.0 / (T + T0) - 1.0 / (20.0 + T0)))
    has_binder = st["mix_m_binder"] > 1e-9
    st["mix_B"] = np.where(has_binder, 1.0 - (1.0 - st["mix_B"]) * np.exp(-dt / tau_b), st["mix_B"])

    # ---- energy balance
    P = p["mix.Po"] * rho * st["mix_N"] ** 3 * p["mix.D"] ** 5
    st["mix_power"] = P
    q = (p["mix.eta_h"] * P - p["mix.UA_jacket"] * st["mix_jacket"] * (T - p["mix.T_cool"])
         - p["mix.UA_loss"] * (T - p["mix.T_amb"]))
    st["mix_T"] = T + q * dt / (np.maximum(m, 1e-6) * p["slurry.cp"])
    st["mix_T_max_seen"] = np.maximum(st["mix_T_max_seen"], st["mix_T"])
    # rotor trip on motor power (latched until start_unit(mixer))
    trip = P > p["mix.P_max"]
    st["mix_trip_count"] += (trip & (st["mix_rotor_trip"] < 0.5)).astype(float)
    st["mix_rotor_trip"] = np.where(trip, 1.0, st["mix_rotor_trip"])

    # ---- rheology (viscosity at 10 1/s for the inline sensor and the coater)
    phi = solids_volume_fraction(w_s, p["slurry.rho_solids"], p["nmp.rho"])
    eta0 = zero_shear_viscosity(phi, st["mix_B"], st["mix_T"], p["mix.eta_solv25"], p["mix.phi_max"],
                                p["mix.c_B"], p["mix.Ea_eta"], R)
    st["mix_eta10"] = cross_viscosity(eta0, 10.0, p["mix.eta_inf"], p["mix.cross_lambda"], p["mix.cross_m"])


def mixer_quality(st: dict, trusted_solids: float, p: dict) -> dict:
    w_s = mixer_solids_fraction(st)
    return {
        "dispersion_ok": bool(np.all(np.minimum(st["mix_D_cb"], st["mix_D_am"]) >= p["mix.q_disp"])),
        "binder_ok": bool(np.all(st["mix_B"] >= p["mix.q_binder"])),
        "solids_ok": bool(np.all(np.abs(w_s - trusted_solids) <= p["mix.q_solids_tol"])),
        "gas_ok": bool(np.all(st["mix_gas"] <= p["mix.q_gas"])),
        "solids": float(w_s[0]),
    }
