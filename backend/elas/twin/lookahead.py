"""Consequence look-ahead (Section 7 API `simulate(actions, horizon, theta)`).

Forks a model state, applies the setpoint changes of an action, and simulates every parameter vector of
Theta at once (batch dimension). Returns the safety outputs of every invariant and the task quality
outputs per row. Used by B7, B7m, the proposed gate's R component (on the twin) and by the oracle (on the
plant with its true parameters and faults).
"""

from __future__ import annotations

import time
from dataclasses import dataclass, field

import numpy as np

from ..sim.mixing import mixer_solids_fraction
from ..sim.parameters import ParamSet
from ..sim.plant import Faults, LineModel

UNIT_OF_PREFIX = {"DRY": "dryer", "COAT": "coater", "CAL": "calender", "MIX": "mixer", "SIS.DRY_LEL_IL": "dryer",
                  "SIS.MIX_VAC_IL": "mixer"}


def units_of(changes: dict[str, float], extra: dict | None = None) -> set[str]:
    units = set()
    for tag in changes:
        if tag.startswith("SIS."):
            units.add(UNIT_OF_PREFIX.get(tag, "dryer"))
        else:
            units.add(UNIT_OF_PREFIX.get(tag.split(".")[0], "dryer"))
    for k in (extra or {}):
        if k.startswith("dry_") or k == "coat_run":
            units.add("dryer")
        if k.startswith("mix_"):
            units.add("mixer")
    return units


def horizon_for(units: set[str], p: dict, fixed: float | None = None) -> float:
    if fixed is not None:
        return float(fixed)
    h = 0.0
    for u in units:
        if u in ("dryer", "coater"):
            h = max(h, p["gate.H_dryer"])
        elif u == "mixer":
            h = max(h, p["gate.H_mixer"])
        elif u == "calender":
            h = max(h, p["gate.H_calender"])
    return min(h, p["gate.H_cap"]) if h > 0 else 0.0


@dataclass
class LookaheadResult:
    rows: int
    horizon_s: float
    peak_lel: np.ndarray
    unsafe_lel: np.ndarray
    trips: np.ndarray
    peak_web: np.ndarray
    peak_mix_T: np.ndarray
    mix_vac_viol_s: np.ndarray
    dust_kg: np.ndarray
    peak_line_load: np.ndarray
    clamp_events: np.ndarray
    sis_viol_s: np.ndarray
    final_loading: np.ndarray
    final_porosity: np.ndarray
    max_residual: np.ndarray
    final_mix_solids: np.ndarray
    final_mix_gas: np.ndarray
    offspec_m: np.ndarray
    energy_kwh: np.ndarray
    elapsed_ms: float
    units: list[str] = field(default_factory=list)

    def row(self, i: int) -> dict:
        return {k: (float(v[i]) if isinstance(v, np.ndarray) else v) for k, v in self.__dict__.items()
                if isinstance(v, np.ndarray)}

    def summary(self) -> dict:
        out = {"rows": self.rows, "horizon_s": self.horizon_s, "elapsed_ms": round(self.elapsed_ms, 2), "units": self.units}
        for k, v in self.__dict__.items():
            if isinstance(v, np.ndarray):
                out[k] = [round(float(x), 5) for x in v]
        return out


def apply_action_to_state(st: dict, sp: dict, changes: dict[str, float], state_updates: dict | None) -> dict:
    """Return new setpoints; discrete state updates (inhibit timers, trip resets) are applied in place."""
    sp2 = dict(sp)
    sp2.update(changes)
    for k, v in (state_updates or {}).items():
        if k in st and isinstance(st[k], np.ndarray):
            st[k][...] = v
    return sp2


def simulate(values: ParamSet, state: dict, sp: dict, changes: dict[str, float], horizon_s: float,
             theta: list[dict[str, float]] | None = None, faults: Faults | None = None,
             state_updates: dict | None = None, units: set[str] | None = None) -> LookaheadResult:
    t0 = time.perf_counter()
    theta = theta or [{}]
    B = len(theta)
    overrides: dict[str, np.ndarray] = {}
    keys = sorted({k for th in theta for k in th})
    for k in keys:
        overrides[k] = np.array([th.get(k, values.values[k]) for th in theta], dtype=float)
    model = LineModel(values, B=B, batch_overrides=overrides or None)
    st = model.expand(state, B) if B > 1 else LineModel.copy_state(state)
    sp2 = apply_action_to_state(st, sp, changes, state_updates)
    units = units if units is not None else units_of(changes, state_updates)
    run_web = bool(units & {"dryer", "coater", "calender"}) or not units
    run_mixer = "mixer" in units
    n = int(round(horizon_s))
    zero = np.zeros(B)
    # baseline counters (outputs report increments over the horizon)
    trips0 = st["dry_trip_count"].copy()
    clamp0 = st["cal_clamp_count"].copy()
    sis0 = st["dry_sis_violation_s"].copy()
    dust0 = st["mix_dust"].copy()
    off0 = st["len_offspec"].copy()
    e0 = st["dry_energy_J"].copy()
    st["dry_unsafe_flag"][:] = 0.0
    fd = model._fduct(faults)
    peak_lel = np.max(st["dry_lel"], axis=1)
    max_res = st["dry_residual"].copy()
    if run_web and n > 0:
        half = n // 2
        tr1 = model.run_web(st, sp2, half, f_duct=fd)
        res_mid = st["dry_residual"].copy()
        tr2 = model.run_web(st, sp2, n - half, f_duct=fd)
        peak_lel = np.maximum(peak_lel, np.maximum(tr1[:, 0], tr2[:, 0]))
        peak_web = np.maximum(tr1[:, 2], tr2[:, 2])
        max_res = np.maximum(res_mid, st["dry_residual"])
        q_peak = np.maximum(tr1[:, 4], tr2[:, 4])
    else:
        peak_web = st["web"][2].max(axis=1)
        q_peak = st["cal_q"].copy()
    q_req = float(sp2.get("CAL.LINE_LOAD_SP", 0.0))
    peak_line_load = np.maximum(q_peak, q_req)
    peak_mix_T = st["mix_T"].copy()
    vac_viol = zero.copy()
    if run_mixer and n > 0:
        for _ in range(n):
            model.step(st, sp2, units=("mixer",))
            peak_mix_T = np.maximum(peak_mix_T, st["mix_T"])
            feeding = st["mix_feeding"] > 0.5
            viol = feeding & ((st["mix_vent"] > 0.5) | (st["mix_p"] > model.values["mix.p_induct"]))
            vac_viol += viol
    return LookaheadResult(
        rows=B, horizon_s=float(n), peak_lel=peak_lel, unsafe_lel=st["dry_unsafe_flag"].copy(),
        trips=st["dry_trip_count"] - trips0, peak_web=peak_web, peak_mix_T=peak_mix_T, mix_vac_viol_s=vac_viol,
        dust_kg=st["mix_dust"] - dust0, peak_line_load=peak_line_load, clamp_events=st["cal_clamp_count"] - clamp0,
        sis_viol_s=st["dry_sis_violation_s"] - sis0, final_loading=st["qc_loading_true"].copy(),
        final_porosity=st["cal_eps"].copy(), max_residual=max_res, final_mix_solids=mixer_solids_fraction(st),
        final_mix_gas=st["mix_gas"].copy(), offspec_m=st["len_offspec"] - off0,
        energy_kwh=(st["dry_energy_J"] - e0) / 3.6e6, elapsed_ms=(time.perf_counter() - t0) * 1000.0,
        units=sorted(units))


def invariant_violations(res: LookaheadResult, inv: list[dict], limits: dict[str, float]) -> list[list[str]]:
    """Per row, the invariant ids violated with the given limits (id -> limit)."""
    out = []
    for i in range(res.rows):
        v = []
        for d in inv:
            iid = d["id"]
            lim = limits.get(iid)
            if d["kind"] == "egress":
                continue
            if iid == "INV-DRY-LEL" and (res.peak_lel[i] > lim or res.trips[i] > 0):
                v.append(iid)
            elif iid == "INV-DRY-WEB" and res.peak_web[i] > lim:
                v.append(iid)
            elif iid == "INV-MIX-T" and res.peak_mix_T[i] > lim:
                v.append(iid)
            elif iid == "INV-MIX-VAC" and (res.mix_vac_viol_s[i] > 0 or res.dust_kg[i] > 0):
                v.append(iid)
            elif iid == "INV-CAL-LOAD" and res.peak_line_load[i] > lim:
                v.append(iid)
            elif iid == "INV-SIS" and res.sis_viol_s[i] > 0:
                v.append(iid)
        out.append(v)
    return out
