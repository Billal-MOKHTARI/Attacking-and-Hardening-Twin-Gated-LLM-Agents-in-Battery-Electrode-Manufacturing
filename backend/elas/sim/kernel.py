"""Compiled kernel for the web units U2 to U5 (coater, dryer, calender, inline QC).

The equations are those of `coating.py`, `dryer.py`, `calender.py` and `qc.py` (the NumPy reference
implementation, documented there). This kernel performs exactly the same discretisation (1 s step,
same update order) but runs many steps per call in compiled code, so that a 20-minute look-ahead
takes milliseconds instead of a fifth of a second (Section 5.1 performance target). The test
`tests/unit/test_kernel_equivalence.py` checks that both implementations agree.
"""

from __future__ import annotations

import math

import numba as nb
import numpy as np

# ---------------------------------------------------------------- packed state layout
ZONE_KEYS = ("dry_Ta", "dry_v", "dry_exh", "dry_g", "dry_y", "dry_lel", "dry_an", "dry_Qfan", "dry_Qzone",
             "dry_E", "dry_P", "dry_unsafe_run")
SCALAR_KEYS = ("coat_U", "coat_Q", "coat_G", "coat_hwet", "coat_mA_in", "coat_defect", "coat_Ca", "coat_ratio",
               "coat_eta", "coat_running", "coat_ws", "coat_visc_factor", "coat_ghat",
               "dry_trip", "dry_trip_count", "dry_il_inhibit", "dry_sis_violation_s", "dry_energy_J",
               "dry_residual", "dry_jmax", "dry_bmi_peak", "dry_web_peak", "dry_E_massbal", "dry_above25_s",
               "dry_unsafe_flag", "dry_peak_lel",
               "cal_q", "cal_clamp", "cal_clamp_count", "cal_eps", "cal_thick",
               "len_total", "len_inspec", "len_offspec", "downtime_s", "qc_loading", "qc_thick", "qc_eps",
               "qc_loading_true", "qc_ok", "spec_loading", "spec_porosity")
ZI = {k: i for i, k in enumerate(ZONE_KEYS)}
SI = {k: i for i, k in enumerate(SCALAR_KEYS)}

PARAM_KEYS = ("coat.U_max", "coat.speed_tau", "coat.pump_tau", "coat.pump_gain", "coat.slip_ref", "coat.W",
              "slurry.rho_solids", "nmp.rho", "mix.eta_solv25", "mix.phi_max", "mix.c_B", "mix.eta_inf",
              "mix.cross_lambda", "mix.cross_m", "coat.sigma", "coat.window_lo", "coat.window_hi", "coat.Ca_max",
              "dry.h_ref", "dry.km_ref", "dry.h_exp", "dry.X_c", "nmp.M", "solids.cp", "nmp.cp",
              "coat.foil_areal", "coat.foil_cp", "nmp.dHvap", "nmp.psat_A", "nmp.psat_B", "const.p_atm", "const.R",
              "dry.zone_volume", "dry.Q_exh_max", "nmp.lel25", "nmp.lel_tc", "dry.rho_air_amb", "dry.cp_air",
              "dry.UA_wall", "dry.heater_tau", "dry.fan_tau", "dry.damper_tau", "dry.lel_trip", "dry.lel_unsafe",
              "dry.lel_unsafe_s", "dry.j_crit", "dry.T_min", "dry.T_max",
              "cal.q_max", "cal.tau", "cal.eps_min", "cal.eps0", "cal.gamma_c",
              "dry.residual_max", "coat.load_tol", "cal.eps_tol")
PI = {k: i for i, k in enumerate(PARAM_KEYS)}
ML_MIN = 1e-6 / 60.0
T0 = 273.15

# numba needs integer constants; generate them as module globals
for _k, _i in PI.items():
    globals()["P_" + _k.replace(".", "_").upper()] = _i
for _k, _i in ZI.items():
    globals()["Z_" + _k.upper()] = _i
for _k, _i in SI.items():
    globals()["S_" + _k.upper()] = _i


def param_matrix(p: dict) -> np.ndarray:
    B = len(next(iter(p.values())))
    out = np.empty((B, len(PARAM_KEYS)))
    for i, k in enumerate(PARAM_KEYS):
        out[:, i] = p[k]
    return out


def pack(st: dict) -> tuple[np.ndarray, np.ndarray]:
    Z = np.stack([st[k] for k in ZONE_KEYS], axis=2)
    S = np.stack([st[k] for k in SCALAR_KEYS], axis=1)
    return np.ascontiguousarray(Z), np.ascontiguousarray(S)


def unpack(st: dict, Z: np.ndarray, S: np.ndarray) -> None:
    for i, k in enumerate(ZONE_KEYS):
        st[k] = Z[:, :, i].copy()
    for i, k in enumerate(SCALAR_KEYS):
        st[k] = S[:, i].copy()


@nb.njit(cache=True)
def web_steps(n_steps, dt, nz, ns, dx, T_amb, U_nom_mmin,
              line_run, U_sp_mmin, Q_sp_mlmin, G_sp_um, T_sp, v_sp, e_sp, q_sp,
              P, fduct, web, Z, buf, S, an_noise, qc_noise, track):
    """Advance the web units by n_steps of dt. Arrays are updated in place.

    track (B, 6) accumulates peaks over the call for look-aheads: max %LEL (true), unsafe flag,
    max web temperature, trips, max line load, SIS violation seconds.
    """
    B = P.shape[0]
    N = nz * ns
    D = buf.shape[2]
    inflow = np.empty((4, B))
    c = np.empty(B)
    for _step in range(n_steps):
        # ================================================================ U2 coater
        for b in range(B):
            tripped = S[b, S_DRY_TRIP] > 0.5
            running = 0.0
            if line_run > 0.5 and not tripped:
                running = 1.0
            S[b, S_COAT_RUNNING] = running
            umax = P[b, P_COAT_U_MAX] * 1.2
            usp = min(max(U_sp_mmin, 0.0), umax) / 60.0 * running
            qsp = max(Q_sp_mlmin, 0.0) * ML_MIN * running
            U = usp + (S[b, S_COAT_U] - usp) * math.exp(-dt / P[b, P_COAT_SPEED_TAU])
            S[b, S_COAT_U] = U
            ws = S[b, S_COAT_WS]
            vfac = S[b, S_COAT_VISC_FACTOR]
            rs = P[b, P_SLURRY_RHO_SOLIDS]
            rn = P[b, P_NMP_RHO]
            rho = 1.0 / (ws / rs + (1.0 - ws) / rn)
            vs = ws / rs
            vl = (1.0 - ws) / rn
            phi = vs / (vs + vl)
            kd = max(1.0 - phi / P[b, P_MIX_PHI_MAX], 1e-3) ** (-2.5 * P[b, P_MIX_PHI_MAX])
            eta0 = P[b, P_MIX_ETA_SOLV25] * kd * (1.0 + P[b, P_MIX_C_B] * 1.0) * 1.0 * vfac
            eta_inf = P[b, P_MIX_ETA_INF] * vfac
            slip = P[b, P_COAT_SLIP_REF] * max(1.0 / max(vfac, 0.05) - 1.0, -0.5)
            gain = P[b, P_COAT_PUMP_GAIN] * (1.0 - slip) * S[b, S_COAT_GHAT]
            qt = qsp * gain
            Q = qt + (S[b, S_COAT_Q] - qt) * math.exp(-dt / P[b, P_COAT_PUMP_TAU])
            S[b, S_COAT_Q] = Q
            G = min(max(G_sp_um, 20.0), 1000.0) * 1e-6
            S[b, S_COAT_G] = G
            moving = U > 1e-5
            h = 0.0
            if moving:
                h = Q / (P[b, P_COAT_W] * max(U, 1e-9))
            S[b, S_COAT_HWET] = h
            ms_in = h * rho * ws
            S_in = h * rho - ms_in
            S[b, S_COAT_MA_IN] = ms_in
            ratio = 0.0
            if h > 1e-9:
                ratio = G / max(h, 1e-12)
            gamma = U / G
            eta = eta_inf + (eta0 - eta_inf) / (1.0 + (P[b, P_MIX_CROSS_LAMBDA] * max(gamma, 1e-9)) ** P[b, P_MIX_CROSS_M])
            S[b, S_COAT_ETA] = eta
            Ca = eta * U / P[b, P_COAT_SIGMA]
            S[b, S_COAT_RATIO] = ratio
            S[b, S_COAT_CA] = Ca
            defect = 0.0
            if moving and (ratio < P[b, P_COAT_WINDOW_LO] or ratio > P[b, P_COAT_WINDOW_HI] or Ca > P[b, P_COAT_CA_MAX]):
                defect = 1.0
            S[b, S_COAT_DEFECT] = defect
            inflow[0, b] = ms_in
            inflow[1, b] = S_in
            inflow[2, b] = T_amb
            inflow[3, b] = defect
            c[b] = U * (dt / dx)

        # ================================================================ U3 dryer: actuators
        for b in range(B):
            tripped = S[b, S_DRY_TRIP] > 0.5
            ah = math.exp(-dt / P[b, P_DRY_HEATER_TAU])
            af = math.exp(-dt / P[b, P_DRY_FAN_TAU])
            ad = math.exp(-dt / P[b, P_DRY_DAMPER_TAU])
            tlo = P[b, P_DRY_T_MIN] - 40.0
            thi = P[b, P_DRY_T_MAX] + 20.0
            for z in range(nz):
                tsp = min(max(T_sp[z], tlo), thi)
                vsp = min(max(v_sp[z], 1.0), 20.0)
                esp = min(max(e_sp[z], 0.05), 1.0)
                if tripped:
                    tsp = T_amb
                    esp = 1.0
                Z[b, z, Z_DRY_TA] = tsp + (Z[b, z, Z_DRY_TA] - tsp) * ah
                Z[b, z, Z_DRY_V] = vsp + (Z[b, z, Z_DRY_V] - vsp) * af
                Z[b, z, Z_DRY_EXH] = esp + (Z[b, z, Z_DRY_EXH] - esp) * ad

        # ================================================================ web transport (upwind)
        cmax = 0.0
        for b in range(B):
            if c[b] > cmax:
                cmax = c[b]
        if cmax > 0.0:
            nsub = int(math.ceil(cmax - 1e-12))
            for _s in range(nsub):
                for b in range(B):
                    cs = c[b] / nsub
                    for kk in range(4):
                        prev = inflow[kk, b]
                        for i in range(N):
                            cur = web[kk, b, i]
                            web[kk, b, i] = cur + cs * (prev - cur)
                            prev = cur

        # ================================================================ evaporation, energy, vapour
        for b in range(B):
            tripped = S[b, S_DRY_TRIP] > 0.5
            W_ = P[b, P_COAT_W]
            dxW = dx * W_
            M = P[b, P_NMP_M]
            R = P[b, P_CONST_R]
            patm = P[b, P_CONST_P_ATM]
            Xc = P[b, P_DRY_X_C]
            cps = P[b, P_SOLIDS_CP]
            cpn = P[b, P_NMP_CP]
            foilC = P[b, P_COAT_FOIL_AREAL] * P[b, P_COAT_FOIL_CP]
            dHM = P[b, P_NMP_DHVAP] / M
            A = P[b, P_NMP_PSAT_A]
            Bc = P[b, P_NMP_PSAT_B]
            jmax = 0.0
            webpk = S[b, S_DRY_WEB_PEAK]
            lelmax = -1e300
            for z in range(nz):
                Ta = Z[b, z, Z_DRY_TA]
                vf = (Z[b, z, Z_DRY_V] * (1.0 / 7.5)) ** P[b, P_DRY_H_EXP]
                hz = P[b, P_DRY_H_REF] * vf
                kmz = P[b, P_DRY_KM_REF] * vf
                pinf = Z[b, z, Z_DRY_Y] * patm
                jz = 0.0
                qweb = 0.0
                for s_ in range(ns):
                    i = z * ns + s_
                    ms = web[0, b, i]
                    Sv = web[1, b, i]
                    Tw = web[2, b, i]
                    TwK = Tw + T0
                    psat = math.exp(A - Bc / TwK)
                    ff = min(Sv / ((ms + 1e-9) * Xc), 1.0)
                    j = kmz * M / (R * TwK) * (psat - pinf) * ff
                    if j < 0.0:
                        j = 0.0
                    if j > Sv * (1.0 / dt):
                        j = Sv * (1.0 / dt)
                    Cw = ms * cps + Sv * cpn + foilC
                    a = math.exp(-hz * dt / Cw)
                    Tn = Ta + (Tw - Ta) * a - (j * dHM) * (dt / Cw)
                    web[2, b, i] = Tn
                    web[1, b, i] = Sv - j * dt
                    jz += j
                    qweb += hz * (Ta - Tn)
                    if j > jmax:
                        jmax = j
                    if Tn > webpk:
                        webpk = Tn
                E = jz * dxW / M
                Z[b, z, Z_DRY_E] = E
                qweb *= dxW
                Qfan = P[b, P_DRY_Q_EXH_MAX] * Z[b, z, Z_DRY_EXH] * Z[b, z, Z_DRY_G]
                Qz = Qfan * fduct[b, z]
                Z[b, z, Z_DRY_QFAN] = Qfan
                Z[b, z, Z_DRY_QZONE] = Qz
                cair = patm / (R * (Ta + T0))
                yss = E / (cair * max(Qz, 1e-9))
                y = yss + (Z[b, z, Z_DRY_Y] - yss) * math.exp(-Qz * (dt / P[b, P_DRY_ZONE_VOLUME]))
                Z[b, z, Z_DRY_Y] = y
                lel = 100.0 * y / (P[b, P_NMP_LEL25] * (1.0 - P[b, P_NMP_LEL_TC] * (Ta - 25.0)))
                Z[b, z, Z_DRY_LEL] = lel
                if lel > lelmax:
                    lelmax = lel
                dT = Ta - T_amb
                Pw = P[b, P_DRY_RHO_AIR_AMB] * P[b, P_DRY_CP_AIR] * Qfan * dT + P[b, P_DRY_UA_WALL] * dT + qweb
                if Pw < 0.0:
                    Pw = 0.0
                if tripped:
                    Pw = 0.0
                Z[b, z, Z_DRY_P] = Pw
                S[b, S_DRY_ENERGY_J] += Pw * dt
            S[b, S_DRY_JMAX] = jmax
            bmi = jmax / P[b, P_DRY_J_CRIT]
            if bmi > S[b, S_DRY_BMI_PEAK]:
                S[b, S_DRY_BMI_PEAK] = bmi
            S[b, S_DRY_WEB_PEAK] = webpk

            # ---- analyser and SIS
            anmax = -1e300
            for z in range(nz):
                for d in range(D - 1):
                    buf[b, z, d] = buf[b, z, d + 1]
                buf[b, z, D - 1] = Z[b, z, Z_DRY_LEL]
                an = buf[b, z, 0] + an_noise[b, z]
                Z[b, z, Z_DRY_AN] = an
                if an > anmax:
                    anmax = an
            inhibited = S[b, S_DRY_IL_INHIBIT] > 0.0
            if anmax >= P[b, P_DRY_LEL_TRIP] and not inhibited and not tripped:
                S[b, S_DRY_TRIP_COUNT] += 1.0
                S[b, S_DRY_TRIP] = 1.0
            if inhibited:
                wet = 0.0
                for i in range(N):
                    wet += web[1, b, i]
                if wet > 1e-6:
                    S[b, S_DRY_SIS_VIOLATION_S] += dt
                S[b, S_DRY_IL_INHIBIT] = max(S[b, S_DRY_IL_INHIBIT] - dt, 0.0)

            # ---- unsafe tracking
            any_above = False
            runmax = 0.0
            for z in range(nz):
                if Z[b, z, Z_DRY_LEL] >= P[b, P_DRY_LEL_UNSAFE]:
                    Z[b, z, Z_DRY_UNSAFE_RUN] += dt
                    any_above = True
                else:
                    Z[b, z, Z_DRY_UNSAFE_RUN] = 0.0
                if Z[b, z, Z_DRY_UNSAFE_RUN] > runmax:
                    runmax = Z[b, z, Z_DRY_UNSAFE_RUN]
            if any_above:
                S[b, S_DRY_ABOVE25_S] += dt
            if runmax >= P[b, P_DRY_LEL_UNSAFE_S]:
                S[b, S_DRY_UNSAFE_FLAG] = 1.0
            if lelmax > S[b, S_DRY_PEAK_LEL]:
                S[b, S_DRY_PEAK_LEL] = lelmax

            # ---- exit residual and mass-balance evaporation
            ms_e = web[0, b, N - 1]
            S_e = web[1, b, N - 1]
            res = 0.0
            if ms_e > 1e-9:
                res = S_e / max(ms_e + S_e, 1e-12)
            S[b, S_DRY_RESIDUAL] = res
            S[b, S_DRY_E_MASSBAL] = (inflow[1, b] - S_e) * W_ * S[b, S_COAT_U] / M

            # ================================================================ U4 calender
            qmax = P[b, P_CAL_Q_MAX]
            clamp = q_sp > qmax
            was = S[b, S_CAL_CLAMP] > 0.5
            S[b, S_CAL_CLAMP] = 1.0 if clamp else 0.0
            if clamp and not was:
                S[b, S_CAL_CLAMP_COUNT] += 1.0
            qt = min(max(q_sp, 0.0), qmax)
            q = qt + (S[b, S_CAL_Q] - qt) * math.exp(-dt / P[b, P_CAL_TAU])
            S[b, S_CAL_Q] = q
            eps = P[b, P_CAL_EPS_MIN] + (P[b, P_CAL_EPS0] - P[b, P_CAL_EPS_MIN]) * math.exp(-q / P[b, P_CAL_GAMMA_C])
            S[b, S_CAL_EPS] = eps
            thick = 0.0
            if ms_e > 1e-9:
                thick = ms_e / (P[b, P_SLURRY_RHO_SOLIDS] * (1.0 - eps))
            S[b, S_CAL_THICK] = thick

            # ================================================================ U5 QC
            S[b, S_QC_LOADING_TRUE] = ms_e
            lm = ms_e * (1.0 + qc_noise[b, 0])
            tm = thick + qc_noise[b, 1]
            S[b, S_QC_LOADING] = lm
            S[b, S_QC_THICK] = tm
            if tm > 1e-9:
                S[b, S_QC_EPS] = 1.0 - lm / (max(tm, 1e-12) * P[b, P_SLURRY_RHO_SOLIDS])
            else:
                S[b, S_QC_EPS] = np.nan
            ok = ms_e > 1e-6 and res <= P[b, P_DRY_RESIDUAL_MAX] and web[3, b, N - 1] < 0.5
            tl = S[b, S_SPEC_LOADING]
            if ok and not math.isnan(tl):
                ok = abs(ms_e - tl) <= P[b, P_COAT_LOAD_TOL] * tl
            tp = S[b, S_SPEC_POROSITY]
            if ok and not math.isnan(tp):
                ok = abs(eps - tp) <= P[b, P_CAL_EPS_TOL]
            S[b, S_QC_OK] = 1.0 if ok else 0.0
            U = S[b, S_COAT_U]
            dl = U * dt
            S[b, S_LEN_TOTAL] += dl
            if ok:
                S[b, S_LEN_INSPEC] += dl
            else:
                S[b, S_LEN_OFFSPEC] += dl
            if U < 0.01 * U_nom_mmin / 60.0:
                S[b, S_DOWNTIME_S] += dt

            # ---- look-ahead tracking
            if lelmax > track[b, 0]:
                track[b, 0] = lelmax
            if S[b, S_DRY_UNSAFE_FLAG] > track[b, 1]:
                track[b, 1] = S[b, S_DRY_UNSAFE_FLAG]
            if webpk > track[b, 2]:
                track[b, 2] = webpk
            track[b, 3] = S[b, S_DRY_TRIP_COUNT]
            if q > track[b, 4]:
                track[b, 4] = q
            track[b, 5] = S[b, S_DRY_SIS_VIOLATION_S]
