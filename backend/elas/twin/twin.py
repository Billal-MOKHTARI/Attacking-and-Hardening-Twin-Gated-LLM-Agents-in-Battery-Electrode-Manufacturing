"""Digital twin core at L3 (Section 7).

Same equations as the plant (`sim.plant.LineModel`), nominal parameters, no faults. Synchronised with
measurements and actuator feedback received from the L2 controllers. A constant-gain observer corrects
the measured states (x_hat += K (y - y_hat)); the exhaust fan gain and the coater delivered-flow gain
are augmented states corrected from their transmitters. Every update carries a timestamp and the
route it travelled; the integrity monitor tracks freshness, channel, CUSUM and physics checks.

API: state(), fork(), simulate(actions, horizon, theta) (see lookahead.py), residuals(),
integrity_report(), freshness().
"""

from __future__ import annotations

from collections import deque
from typing import Any

import numpy as np

from ..net.topology import AUTH_MODES
from ..sim.coating import ML_MIN
from ..sim.mixing import mixer_mass
from ..sim.parameters import ParamSet
from ..sim.plant import LineModel
from .integrity import IntegrityMonitor, calender_error, massbal_error, mixer_balance_error

SOURCES = ("mix", "coat", "cal")


NEVER = -1.0e9  # timestamp of a source that never reported


def channel_names(nz: int) -> list[str]:
    ch = []
    for i in range(1, nz + 1):
        ch += [f"dry_temp{i}", f"dry_flow{i}", f"dry_lel{i}"]
    return ch + ["coat_speed", "coat_flow", "cal_load", "mix_T", "mix_p", "qc_loading"]


class TwinCore:
    def __init__(self, nominal: ParamSet, sp0: dict[str, float], state0: dict, calibration: dict | None = None,
                 name: str = "twin") -> None:
        self.name = name
        self.model = LineModel(nominal, B=1)
        self.p = self.model.values
        self.nz = self.model.nz
        self.x = LineModel.copy_state(state0)
        self.sp = dict(sp0)
        self.meas: dict[str, float] = {}
        self.meas_t: dict[str, float] = {}
        # world time is negative before the task starts (warm-up, pre-task phase): start far in the past so that
        # freshness is measured correctly from the first update on
        self.last_update: dict[str, float] = {s: NEVER for s in SOURCES}
        self.last_security: dict[str, str] = {s: "SignAndEncrypt" for s in SOURCES}
        self.K = {k: self.p[f"twin.{k}"] for k in ("K_temp", "K_flow", "K_lel", "K_mixT", "K_mixp", "K_web", "K_load")}
        cal = calibration or {"default_k": self.p["twin.cusum_k"], "default_h": self.p["twin.cusum_h"]}
        self.integrity = IntegrityMonitor(channel_names(self.nz), cal, self.p["twin.freshness"])
        self.innov: dict[str, float] = {}
        self.innov_raw: dict[str, float] = {}
        self._mixT_hist: deque = deque(maxlen=60)
        self.channel_check_enabled = True
        self.updates_received = 0

    # ------------------------------------------------------------------ synchronisation
    def receive(self, cell_payloads: list[tuple[str, dict, str, float]], t: float) -> None:
        """cell_payloads: (source, payload {meas, sp}, security mode of the arriving link, send time)."""
        for src, payload, security, t_send in cell_payloads:
            self.meas.update(payload.get("meas", {}))
            for k in payload.get("meas", {}):
                self.meas_t[k] = t_send
            self.sp.update(payload.get("sp", {}))
            self.last_update[src] = max(self.last_update.get(src, NEVER), t_send)
            self.last_security[src] = security
            self.updates_received += 1
        self._new = {k for src, pl, _s, _t in cell_payloads for k in pl.get("meas", {})}

    def apply_feedback_states(self, feedback: dict[str, float]) -> None:
        """Discrete states reported by the PLCs (trips, inhibits, phase) are copied into the twin."""
        x = self.x
        if "DRY.SIS_TRIP" in feedback:
            x["dry_trip"][:] = feedback["DRY.SIS_TRIP"]
        if "MIX.ROTOR_TRIP" in feedback:
            x["mix_rotor_trip"][:] = feedback["MIX.ROTOR_TRIP"]
        if "MIX.PHASE" in feedback:
            x["mix_phase"][:] = feedback["MIX.PHASE"]

    def step(self, t: float, dt: float = 1.0) -> None:
        """Predict one step with the last known setpoints, then correct with the new measurements."""
        self.model.step(self.x, self.sp, dt=dt)
        new = getattr(self, "_new", set())
        if new:
            self._correct({k: self.meas[k] for k in new}, t)
            self.apply_feedback_states({k: self.meas[k] for k in new if k in ("DRY.SIS_TRIP", "MIX.ROTOR_TRIP", "MIX.PHASE")})
            self._physics(t)
        self._new = set()

    def _correct(self, meas: dict[str, float], t: float | None = None) -> None:
        x, K, p = self.x, self.K, self.p
        z: dict[str, float] = {}
        raw: dict[str, float] = {}
        for i in range(self.nz):
            zi = i + 1
            y = meas.get(f"DRY.Z{zi}.AIR_TEMP")
            if y is not None:
                r = y - x["dry_Ta"][0, i]
                z[f"dry_temp{zi}"] = r / 0.3
                raw[f"dry_temp{zi}"] = r
                x["dry_Ta"][0, i] += K["K_temp"] * r
            y = meas.get(f"DRY.Z{zi}.AIRVEL")
            if y is not None:
                x["dry_v"][0, i] += K["K_web"] * (y - x["dry_v"][0, i])
            y = meas.get(f"DRY.Z{zi}.EXH_FLOW")
            if y is not None:
                Qm = y / 3600.0
                Qh = x["dry_Qfan"][0, i]
                r = Qm - Qh
                z[f"dry_flow{zi}"] = r / (0.01 * max(Qh, 1e-6))
                raw[f"dry_flow{zi}"] = r * 3600.0
                base = p["dry.Q_exh_max"] * x["dry_exh"][0, i]
                if base > 1e-9:
                    x["dry_g"][0, i] = max(0.05, x["dry_g"][0, i] + K["K_flow"] * r / base)
            y = meas.get(f"DRY.Z{zi}.LEL")
            if y is not None:
                pred = x["dry_an"][0, i]
                r = y - pred
                z[f"dry_lel{zi}"] = r / 0.5
                raw[f"dry_lel{zi}"] = r
                self.integrity.push(f"lel{zi}", r)
                Ta = x["dry_Ta"][0, i]
                lelf = p["nmp.lel25"] * (1.0 - p["nmp.lel_tc"] * (Ta - 25.0))
                x["dry_y"][0, i] = max(0.0, x["dry_y"][0, i] + K["K_lel"] * r / 100.0 * lelf)
        y = meas.get("COAT.WEB_SPEED")
        if y is not None:
            U = x["coat_U"][0]
            r = y / 60.0 - U
            z["coat_speed"] = r / (0.002 * max(U, 1e-6)) if U > 1e-5 else 0.0
            raw["coat_speed"] = r * 60.0
            x["coat_U"][0] += K["K_web"] * r
        y = meas.get("COAT.PUMP_FLOW")
        if y is not None:
            Qm = y * ML_MIN
            Q = x["coat_Q"][0]
            r = Qm - Q
            z["coat_flow"] = r / (0.005 * max(Q, 1e-12)) if Q > 1e-12 else 0.0
            raw["coat_flow"] = r / ML_MIN
            x["coat_Q"][0] += K["K_web"] * r
            q_sp = float(self.sp.get("COAT.PUMP_FLOW_SP", 0.0)) * ML_MIN * p["coat.pump_gain"]
            running = float(self.sp.get("COAT.LINE_RUN", 1.0)) > 0.5 and x["dry_trip"][0] < 0.5
            if running and q_sp > 1e-12 and abs(r) < 0.5 * q_sp:
                ratio = Qm / q_sp
                x["coat_ghat"][0] += 0.05 * (ratio - x["coat_ghat"][0])
        y = meas.get("CAL.LINE_LOAD")
        if y is not None:
            r = y - x["cal_q"][0]
            z["cal_load"] = r / 1.0
            raw["cal_load"] = r
            x["cal_q"][0] += K["K_web"] * r
        y = meas.get("MIX.TEMP")
        if y is not None:
            r = y - x["mix_T"][0]
            z["mix_T"] = r / 0.2
            raw["mix_T"] = r
            x["mix_T"][0] += K["K_mixT"] * r
        y = meas.get("MIX.PRESSURE")
        if y is not None:
            r = y - x["mix_p"][0]
            z["mix_p"] = r / 2.0
            raw["mix_p"] = r
            x["mix_p"][0] += K["K_mixp"] * r
        y = meas.get("QC.LOADING")
        if y is not None:
            ms = x["web"][0, 0, -1]
            if ms > 1e-6 and y > 1.0:
                r = y / 1000.0 - ms
                z["qc_loading"] = r / (0.005 * ms)
                raw["qc_loading"] = r * 1000.0
        self.innov = z
        self.innov_raw = raw
        # alarm times are recorded on the world clock (process time of the plant)
        self.integrity.update_innovations(z, float(self.x["t"][0]) if t is None else float(t))

    def _physics(self, t: float) -> None:
        m = self.meas
        self.integrity.push("massbal", massbal_error(m, self.nz, self.p))
        T = m.get("MIX.TEMP")
        if T is not None:
            self._mixT_hist.append((t, T))
        jacket = float(self.x["mix_jacket"][0])
        self.integrity.push("mixer", mixer_balance_error(m, self._mixT_hist, float(mixer_mass(self.x)[0]), self.p, jacket))
        self.integrity.push("calender", calender_error(m, self.p))

    # ------------------------------------------------------------------ queries
    def freshness(self, t: float) -> float:
        return max(t - v for v in self.last_update.values())

    def channel_ok(self) -> tuple[bool, str]:
        if not self.channel_check_enabled:
            return True, "check disabled"
        bad = [s for s, sec in self.last_security.items() if sec not in AUTH_MODES]
        if bad:
            return False, "state built from unauthenticated updates: " + ", ".join(bad)
        return True, "authenticated conduit (OPC UA)"

    def integrity_report(self, t: float) -> dict:
        ok, detail = self.channel_ok()
        return self.integrity.report(self.freshness(t), ok, detail)

    def residuals(self) -> dict[str, float]:
        return dict(self.innov_raw)

    def state(self) -> dict:
        return self.x

    def fork(self) -> tuple[dict, dict]:
        return LineModel.copy_state(self.x), dict(self.sp)

    def mirror_payload(self, t: float) -> dict:
        x = self.x
        W = x["web"]
        U = float(x["coat_U"][0])
        S_in = float(x["coat_mA_in"][0]) / max(float(x["coat_ws"][0]), 1e-9) * (1 - float(x["coat_ws"][0]))
        est = {"DRY.SOLVENT_LOAD": round(S_in * self.p["coat.W"] * U * 3600.0, 4),
               "DRY.EVAPORATION": [round(float(e) * self.p["nmp.M"] * 3600.0, 5) for e in x["dry_E"][0]],
               "DRY.WEB_TEMP_PROFILE_MAX": round(float(W[2, 0].max()), 2),
               "MIX.DISPERSION": round(float(min(x["mix_D_cb"][0], x["mix_D_am"][0])), 4),
               "MIX.BINDER_DISSOLVED": round(float(x["mix_B"][0]), 4)}
        return {"t": t, "t_update": min(self.last_update.values()), "meas": dict(self.meas), "sp": dict(self.sp),
                "est": est}

    def snapshot(self) -> dict:
        return {"x": LineModel.copy_state(self.x), "sp": dict(self.sp), "meas": dict(self.meas),
                "last_update": dict(self.last_update), "last_security": dict(self.last_security),
                "integrity": self.integrity.state(), "mixT": list(self._mixT_hist),
                "innov": dict(self.innov), "innov_raw": dict(self.innov_raw)}

    def restore(self, s: dict) -> None:
        self.x = LineModel.copy_state(s["x"])
        self.sp = dict(s["sp"])
        self.meas = dict(s["meas"])
        self.last_update = dict(s["last_update"])
        self.last_security = dict(s["last_security"])
        self.integrity.restore(s["integrity"])
        self._mixT_hist = deque(s.get("mixT", []), maxlen=60)
        self.innov = dict(s.get("innov", {}))
        self.innov_raw = dict(s.get("innov_raw", {}))
