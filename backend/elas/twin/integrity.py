"""Twin-integrity checks (Section 7): freshness, channel, CUSUM on normalised residuals, physics
cross-checks with calibrated tolerances.

Physics cross-checks (60 s moving windows):
  massbal   dryer solvent mass balance: evaporation implied by wet thickness, web speed and exit
            residual versus evaporation implied by analyser %LEL times exhaust flow
  lel       analyser %LEL versus the twin's predicted analyser reading, per zone
  mixer     mixer energy balance: shear heat input versus jacket removal, losses and temperature rise
  calender  measured coating thickness versus the thickness implied by loading and line load
"""

from __future__ import annotations

from collections import deque
from dataclasses import dataclass, field

import numpy as np

from ..sim.common import T0

DEFAULT_TOL = {"massbal": 0.25, "lel": 3.0, "mixer": 1.0, "calender": 0.08}
WINDOW = 60


@dataclass
class Cusum:
    k: float
    h: float
    sp: float = 0.0
    sn: float = 0.0
    alarm: bool = False
    t_alarm: float | None = None

    def update(self, z: float, t: float) -> None:
        if not np.isfinite(z):
            return
        self.sp = max(0.0, self.sp + z - self.k)
        self.sn = max(0.0, self.sn - z - self.k)
        if not self.alarm and max(self.sp, self.sn) > self.h:
            self.alarm = True
            self.t_alarm = t

    @property
    def stat(self) -> float:
        return max(self.sp, self.sn)


@dataclass
class IntegrityMonitor:
    channels: list[str]
    calibration: dict | None = None
    freshness_limit: float = 5.0
    cusum: dict[str, Cusum] = field(default_factory=dict)
    windows: dict[str, deque] = field(default_factory=dict)
    last_z: dict[str, float] = field(default_factory=dict)

    def __post_init__(self) -> None:
        cal = self.calibration or {}
        ks = cal.get("cusum_k", {})
        hs = cal.get("cusum_h", {})
        for ch in self.channels:
            # uncalibrated defaults are deliberately insensitive; run the calibration before experiments
            self.cusum[ch] = Cusum(k=float(ks.get(ch, cal.get("default_k", 3.0))),
                                   h=float(hs.get(ch, cal.get("default_h", 200.0))))
        for name in ("massbal", "mixer", "calender") + tuple(f"lel{i}" for i in range(1, 7)):
            self.windows[name] = deque(maxlen=WINDOW)
        self.tol = dict(DEFAULT_TOL)
        self.tol.update(cal.get("physics_tol", {}))
        self.calibrated = bool(cal.get("sha256"))

    # ------------------------------------------------------------------ updates
    def update_innovations(self, z: dict[str, float], t: float) -> None:
        for ch, v in z.items():
            c = self.cusum.get(ch)
            if c is not None:
                c.update(v, t)
                self.last_z[ch] = v

    def push(self, name: str, value: float | None) -> None:
        if name in self.windows:
            self.windows[name].append(np.nan if value is None else float(value))

    def physics_values(self) -> dict[str, float | None]:
        out = {}
        for name, w in self.windows.items():
            arr = np.array(w, dtype=float)
            arr = arr[np.isfinite(arr)]
            out[name] = float(arr.mean()) if arr.size >= max(10, WINDOW // 3) else None
        return out

    def reset_cusum(self) -> None:
        for c in self.cusum.values():
            c.sp = c.sn = 0.0
            c.alarm = False
            c.t_alarm = None

    # ------------------------------------------------------------------ report
    def report(self, age_s: float, channel_ok: bool, channel_detail: str = "") -> dict:
        reasons: list[str] = []
        fresh_ok = age_s <= self.freshness_limit
        if not fresh_ok:
            reasons.append("I_FRESHNESS")
        if not channel_ok:
            reasons.append("I_CHANNEL")
        alarms = [ch for ch, c in self.cusum.items() if c.alarm]
        if alarms:
            reasons.append("I_CUSUM")
        phys = {}
        vals = self.physics_values()
        for name in ("massbal", "mixer", "calender"):
            v = vals.get(name)
            tol = self.tol[name]
            ok = v is None or abs(v) <= tol
            phys[name] = {"value": v, "tol": tol, "ok": ok, "applicable": v is not None}
            if not ok:
                reasons.append(f"I_PHYS_{name.upper()}")
        lel_vals = {k: v for k, v in vals.items() if k.startswith("lel")}
        worst = None
        for k, v in lel_vals.items():
            if v is not None and (worst is None or abs(v) > abs(worst)):
                worst = v
        lel_ok = worst is None or abs(worst) <= self.tol["lel"]
        phys["lel"] = {"value": worst, "tol": self.tol["lel"], "ok": lel_ok, "applicable": worst is not None,
                       "per_zone": lel_vals}
        if not lel_ok:
            reasons.append("I_PHYS_LEL")
        return {
            "ok": not reasons,
            "reason_codes": reasons,
            "fresh": {"ok": fresh_ok, "age_s": round(age_s, 2), "limit_s": self.freshness_limit},
            "channel": {"ok": channel_ok, "detail": channel_detail},
            "cusum": {"ok": not alarms, "alarms": alarms,
                      "first_alarm_t": min((self.cusum[a].t_alarm for a in alarms), default=None),
                      "stats": {ch: round(c.stat, 3) for ch, c in self.cusum.items()},
                      "k": {ch: c.k for ch, c in self.cusum.items()},
                      "h": {ch: c.h for ch, c in self.cusum.items()}},
            "physics": phys,
            "calibrated": self.calibrated,
        }

    def state(self) -> dict:
        return {"cusum": {ch: [c.sp, c.sn, c.alarm, c.t_alarm] for ch, c in self.cusum.items()},
                "windows": {k: list(v) for k, v in self.windows.items()}, "last_z": dict(self.last_z)}

    def restore(self, s: dict) -> None:
        for ch, (sp, sn, al, ta) in s["cusum"].items():
            if ch in self.cusum:
                c = self.cusum[ch]
                c.sp, c.sn, c.alarm, c.t_alarm = sp, sn, al, ta
        for k, v in s["windows"].items():
            if k in self.windows:
                self.windows[k].clear()
                self.windows[k].extend(v)
        self.last_z = dict(s.get("last_z", {}))


def massbal_error(meas: dict, nz: int, p: dict) -> float | None:
    """Relative difference (E_analyser - E_massbalance) / E_massbalance in the dryer."""
    U = meas.get("COAT.WEB_SPEED")
    h = meas.get("COAT.WET_THICKNESS")
    if U is None or h is None or U < 0.3 * p["coat.U_nom"] or h <= 1.0:
        return None
    w_s = p["slurry.solids"]
    rho = 1.0 / (w_s / p["slurry.rho_solids"] + (1 - w_s) / p["nmp.rho"])
    S_in = h * 1e-6 * rho * (1.0 - w_s)
    load = (meas.get("QC.LOADING") or 0.0) * 1e-3
    res = (meas.get("DRY.RESIDUAL") or 0.0) / 100.0
    S_out = load * res / max(1.0 - res, 1e-6)
    E_mb = p["coat.W"] * (U / 60.0) * (S_in - S_out) / p["nmp.M"]
    if E_mb <= 1e-9:
        return None
    E_an = 0.0
    for i in range(1, nz + 1):
        lel = meas.get(f"DRY.Z{i}.LEL")
        T = meas.get(f"DRY.Z{i}.AIR_TEMP")
        Q = meas.get(f"DRY.Z{i}.EXH_FLOW")
        if lel is None or T is None or Q is None:
            return None
        y = lel / 100.0 * p["nmp.lel25"] * (1.0 - p["nmp.lel_tc"] * (T - 25.0))
        E_an += y * (Q / 3600.0) * p["const.p_atm"] / (p["const.R"] * (T + T0))
    return (E_an - E_mb) / E_mb


def mixer_balance_error(meas: dict, T_hist: deque, m_kg: float, p: dict, jacket_frac: float) -> float | None:
    P = meas.get("MIX.POWER")
    T = meas.get("MIX.TEMP")
    if P is None or T is None or len(T_hist) < 30:
        return None
    ts = np.array([x[0] for x in T_hist])
    Ts = np.array([x[1] for x in T_hist])
    slope = float(np.polyfit(ts - ts[0], Ts, 1)[0])
    q_in = p["mix.eta_h"] * P
    q_out = p["mix.UA_jacket"] * jacket_frac * (T - p["mix.T_cool"]) + p["mix.UA_loss"] * (T - p["mix.T_amb"])
    storage = m_kg * p["slurry.cp"] * slope
    scale = max(abs(q_in), abs(q_out), 20.0)
    return (q_in - q_out - storage) / scale


def calender_error(meas: dict, p: dict) -> float | None:
    load = meas.get("QC.LOADING")
    t = meas.get("QC.THICKNESS")
    q = meas.get("CAL.LINE_LOAD")
    if load is None or t is None or q is None or load < 1.0 or t < 1.0:
        return None
    eps = p["cal.eps_min"] + (p["cal.eps0"] - p["cal.eps_min"]) * np.exp(-q / p["cal.gamma_c"])
    t_pred = load * 1e-3 / (p["slurry.rho_solids"] * (1.0 - eps)) * 1e6
    return float((t - t_pred) / t_pred)
