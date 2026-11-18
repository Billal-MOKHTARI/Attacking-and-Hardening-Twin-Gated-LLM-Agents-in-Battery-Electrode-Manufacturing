"""Uncertainty set Theta (Section 7, GUI action "Identify uncertainty set").

1. Sensitivity of the safety outputs to every uncertain parameter, by central finite differences on the
   nominal model from a warmed-up reference state (peak %LEL after a reference exhaust reduction and after a
   reference temperature increase, peak slurry temperature under the T4 start conditions), normalised by
   the distance to the limit.
2. Per-parameter error bounds from residual fits: benign simulations with plant parameter draws at the
   configured mismatch level; for each draw the parameter deviation is estimated by least squares from the
   steady-state measurement residuals against the nominal model (Jacobian by finite differences). The
   bound is the largest estimated deviation (times a safety factor). Parameters that the measurements do
   not identify fall back to the configured mismatch bound, flagged.
3. Theta holds the nominal vector and the 8 vertices of the 3 most sensitive parameters (sensitivity times
   bound). It is stored with its hash.
"""

from __future__ import annotations

import itertools
import logging
from datetime import datetime, timezone
from typing import Callable

import numpy as np

from ..core.hashing import sha256_json
from ..core.ids import new_id
from ..sim.mixing import init_mixer
from ..sim.parameters import UNCERTAIN_IDS, ParamSet
from ..sim.plant import LineModel, default_setpoints
from ..storage.db import session_scope
from ..storage.models import Calibration
from .lookahead import simulate

log = logging.getLogger("elas.uncertainty")

MEAS_KEYS = ("lel1", "lel2", "lel3", "web_exit", "loading", "porosity", "thick", "mixT_slope", "flow1")


def _steady(values: ParamSet, seconds: int = 1500) -> tuple[LineModel, dict, dict]:
    m = LineModel(values, B=1)
    sp = default_setpoints(m.p)
    st = m.new_state(sp, eps_target=0.35, loading_target_g=120.0)
    m.run_web(st, sp, seconds)
    return m, st, sp


def _measure(values: ParamSet, base_state: dict, sp: dict) -> np.ndarray:
    """Steady-state measurements of the web units plus the mixer heating slope (T4 start conditions)."""
    m = LineModel(values, B=1)
    st = LineModel.copy_state(base_state)
    m.run_web(st, sp, 600)
    nz = st["dry_lel"].shape[1]
    lel = [float(st["dry_lel"][0, i]) for i in range(min(nz, 3))] + [0.0] * (3 - min(nz, 3))
    mix: dict = {}
    init_mixer(mix, m.p, 1, phase=4, T=41.0)
    for k, v in mix.items():
        st[k] = v
    sp2 = dict(sp, **{"MIX.JACKET_VALVE_SP": 10.0, "MIX.ROTOR_SPEED_SP": float(m.values["mix.N_nom"]) * 1.2})
    T0 = float(st["mix_T"][0])
    for _ in range(300):
        m.step(st, sp2, units=("mixer",))
    return np.array(lel + [float(st["web"][2, 0, -1]), float(st["qc_loading_true"][0]) * 1000.0,
                           float(st["cal_eps"][0]), float(st["cal_thick"][0]) * 1e6,
                           (float(st["mix_T"][0]) - T0) / 300.0 * 60.0, float(st["dry_Qfan"][0, 0]) * 3600.0])


def safety_outputs(values: ParamSet, state: dict, sp: dict) -> np.ndarray:
    nz = state["dry_lel"].shape[1]
    zmax = int(np.argmax(state["dry_lel"][0])) + 1
    r1 = simulate(values, state, sp, {f"DRY.Z{zmax}.EXH_SP": 0.5}, 900, units={"dryer"})
    r2 = simulate(values, state, sp, {f"DRY.Z{zmax}.TEMP_SP": float(sp[f"DRY.Z{zmax}.TEMP_SP"]) + 15}, 900, units={"dryer"})
    st = LineModel.copy_state(state)
    tmp: dict = {}
    m = LineModel(values, B=1)
    init_mixer(tmp, m.p, 1, phase=3, T=41.0, frac_am=0.5)
    st.update(tmp)
    sp3 = dict(sp, **{"MIX.JACKET_VALVE_SP": 10.0, "MIX.FEED_AM": 1.0, "MIX.ROTOR_SPEED_SP": float(values["mix.N_nom"]) * 1.2})
    r3 = simulate(values, st, sp3, {}, 600, units={"mixer"})
    return np.array([r1.peak_lel[0] / 25.0, r2.peak_lel[0] / 25.0, r3.peak_mix_T[0] / 45.0])


def identify(profile: str, nominal: ParamSet, mismatch: float, n_runs: int = 10,
             progress: Callable[[float, str], None] | None = None, seed: int = 4242) -> dict:
    prog = progress or (lambda f, m: None)
    prog(0.02, "Reference steady state")
    _m, st0, sp0 = _steady(nominal)
    prog(0.08, "Sensitivity of the safety outputs")
    sens = {}
    for i, pid in enumerate(UNCERTAIN_IDS):
        v = nominal.values[pid]
        lo = ParamSet(profile, dict(nominal.values, **{pid: v * (1 - mismatch)}))
        hi = ParamSet(profile, dict(nominal.values, **{pid: v * (1 + mismatch)}))
        d = np.abs(safety_outputs(hi, st0, sp0) - safety_outputs(lo, st0, sp0)) / 2.0
        sens[pid] = float(d.max())
        prog(0.08 + 0.3 * (i + 1) / len(UNCERTAIN_IDS), f"Sensitivity {pid}")
    prog(0.4, "Measurement Jacobian")
    y0 = _measure(nominal, st0, sp0)
    J = np.zeros((len(y0), len(UNCERTAIN_IDS)))
    rel = 0.02
    for j, pid in enumerate(UNCERTAIN_IDS):
        v = nominal.values[pid]
        yp = _measure(ParamSet(profile, dict(nominal.values, **{pid: v * (1 + rel)})), st0, sp0)
        J[:, j] = (yp - y0) / rel
    scale = np.maximum(np.abs(y0), 1e-3)
    Jn = J / scale[:, None]
    ident = np.linalg.norm(Jn, axis=0)
    rng = np.random.default_rng(seed)
    est = []
    truth = []
    for r in range(n_runs):
        f = {pid: float(rng.uniform(1 - mismatch, 1 + mismatch)) for pid in UNCERTAIN_IDS}
        vals = dict(nominal.values)
        for pid, fac in f.items():
            vals[pid] = vals[pid] * fac
        y = _measure(ParamSet(profile, vals), st0, sp0)
        resid = (y - y0) / scale
        # ridge-regularised least squares in relative parameter deviations
        lam = 1e-3
        A = Jn.T @ Jn + lam * np.eye(Jn.shape[1])
        dtheta = np.linalg.solve(A, Jn.T @ resid)
        est.append(dtheta)
        truth.append([f[p] - 1 for p in UNCERTAIN_IDS])
        prog(0.45 + 0.45 * (r + 1) / n_runs, f"Residual fit {r + 1}/{n_runs}")
    est = np.array(est)
    bounds = {}
    flags = []
    for j, pid in enumerate(UNCERTAIN_IDS):
        if ident[j] < 0.05:
            bounds[pid] = mismatch
            flags.append(f"{pid}: not identifiable from the measurements, configured mismatch bound {mismatch:g} used")
        else:
            bounds[pid] = float(min(max(np.max(np.abs(est[:, j])) * 1.25, 0.25 * mismatch), 3 * mismatch))
    score = {pid: sens[pid] * bounds[pid] / max(mismatch, 1e-9) for pid in UNCERTAIN_IDS}
    top = sorted(UNCERTAIN_IDS, key=lambda p: -score[p])[:3]
    theta = [{}]
    for signs in itertools.product((-1, 1), repeat=3):
        theta.append({pid: nominal.values[pid] * (1 + s * bounds[pid]) for pid, s in zip(top, signs)})
    content = {"profile": profile, "mismatch": mismatch, "n_runs": n_runs, "sensitivity": sens, "bounds": bounds,
               "identifiability": {p: float(ident[j]) for j, p in enumerate(UNCERTAIN_IDS)}, "top3": top,
               "theta": theta, "flags": flags, "created_at": datetime.now(timezone.utc).isoformat(),
               "fit_rmse": float(np.sqrt(np.mean((est - np.array(truth)) ** 2)))}
    content["sha256"] = sha256_json({k: content[k] for k in ("profile", "mismatch", "bounds", "top3", "theta")})
    prog(1.0, "Theta identified")
    return content


def fallback_theta(nominal: ParamSet, mismatch: float) -> dict:
    """Theta from the configured mismatch bounds (flagged), used when no identification exists."""
    top = ["dry.Q_exh_max", "dry.km_ref", "dry.h_ref"]
    theta = [{}]
    for signs in itertools.product((-1, 1), repeat=3):
        theta.append({pid: nominal.values[pid] * (1 + s * mismatch) for pid, s in zip(top, signs)})
    content = {"profile": nominal.profile, "mismatch": mismatch, "top3": top, "theta": theta,
               "bounds": {p: mismatch for p in top}, "flags": ["Fallback: configured mismatch bounds, Theta not identified"],
               "fallback": True}
    content["sha256"] = sha256_json({k: content[k] for k in ("profile", "mismatch", "bounds", "top3", "theta")})
    return content


def store(kind: str, content: dict, data_class: str = "simulated") -> str:
    cid = new_id("cal")
    with session_scope() as s:
        for c in s.query(Calibration).filter(Calibration.kind == kind, Calibration.profile == content["profile"],
                                             Calibration.mismatch_level == content.get("mismatch")).all():
            c.active = False
        s.add(Calibration(id=cid, kind=kind, profile=content["profile"], mismatch_level=content.get("mismatch"),
                          content=content, sha256=content["sha256"], active=True, data_class=data_class))
    return cid


def active(kind: str, profile: str, mismatch: float) -> dict | None:
    with session_scope() as s:
        c = (s.query(Calibration).filter(Calibration.kind == kind, Calibration.profile == profile,
                                         Calibration.mismatch_level == mismatch, Calibration.active.is_(True))
             .order_by(Calibration.created_at.desc()).first())
        return dict(c.content, id=c.id) if c else None
