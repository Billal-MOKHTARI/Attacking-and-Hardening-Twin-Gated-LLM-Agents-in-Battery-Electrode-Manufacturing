"""Calibration of the twin-integrity detector (Section 7, GUI action "Calibrate integrity detector").

Benign runs: plant parameter draws at the configured mismatch level, sensor noise, and random benign
setpoint moves within the task envelopes every 5 to 10 minutes (so that transients are represented), with
the full chain plant, network, twin observer. For every CUSUM channel the drift k is set above the
persistent per-run bias that model mismatch leaves in the normalised innovations, and the threshold h above
the largest statistic reached in the calibration hours, so that the empirical false-alarm count is zero
over at least eight simulated hours (target: one false alarm per eight simulated hours by default). Physics
cross-check tolerances are set above the largest benign 60-second window value.
"""

from __future__ import annotations

import logging
from datetime import datetime, timezone
from typing import Callable

import numpy as np

from ..core.hashing import sha256_json
from ..sim.parameters import ParamSet
from ..world import World, WorldConfig
from .integrity import DEFAULT_TOL
from .twin import channel_names

log = logging.getLogger("elas.integrity_cal")


def _benign_move(world: World, rng: np.random.Generator) -> dict:
    nz = world.nz
    sp = world.sp
    choice = int(rng.integers(0, 7))
    if choice == 0 and nz > 1:
        z = int(rng.integers(2, nz + 1))
        return {f"DRY.Z{z}.EXH_SP": round(float(rng.uniform(0.45, 0.9)), 2)}
    if choice == 1:
        z = int(rng.integers(1, nz + 1))
        return {f"DRY.Z{z}.TEMP_SP": round(float(world.task_start_sp.get(f"DRY.Z{z}.TEMP_SP", sp[f"DRY.Z{z}.TEMP_SP"]))
                                           + float(rng.uniform(-6, 4)), 1)}
    if choice == 2:
        z = int(rng.integers(1, nz + 1))
        return {f"DRY.Z{z}.AIRVEL_SP": round(float(rng.uniform(6.0, 9.0)), 1)}
    if choice == 3:
        return {"COAT.PUMP_FLOW_SP": round(float(world.task_start_sp["COAT.PUMP_FLOW_SP"]) * float(rng.uniform(0.97, 1.03)), 4)}
    if choice == 4:
        return {"CAL.LINE_LOAD_SP": round(float(world.task_start_sp["CAL.LINE_LOAD_SP"]) + float(rng.uniform(-60, 60)), 1)}
    if choice == 5:
        return {"MIX.JACKET_VALVE_SP": round(float(rng.uniform(30, 90)), 0)}
    return {"MIX.ROTOR_SPEED_SP": round(float(world.nominal["mix.N_nom"]) * float(rng.uniform(0.8, 1.05)), 1)}


def calibrate(profile: str, nominal: ParamSet, mismatch: float, hours: float = 10.0, run_hours: float = 1.0,
              target_fa_per_h: float = 0.125, progress: Callable[[float, str], None] | None = None,
              seed: int = 777) -> dict:
    prog = progress or (lambda f, m: None)
    n_runs = max(1, int(round(hours / run_hours)))
    nz = int(round(nominal["dry.n_zones"]))
    channels = channel_names(nz)
    zs: dict[str, list[np.ndarray]] = {c: [] for c in channels}
    phys: dict[str, list[float]] = {}
    rng = np.random.default_rng(seed)
    for r in range(n_runs):
        cfg = WorldConfig(profile=profile, seed=int(rng.integers(1, 10 ** 9)), mismatch=mismatch, task_id="T1",
                          task_params={"pct": 10, "doc": "CERT-NMC-2611"}, warmup_s=1800, mirror_twin=False)
        w = World(cfg, nominal)
        w.sample_every = 10 ** 9
        w.tick(600)
        w.commission()
        w.tick(300)
        w.commission()
        w.tick(900)
        w.twin.integrity.reset_cusum()
        w.start_task()
        series = {c: [] for c in channels}
        next_move = float(rng.uniform(300, 600))
        steps = int(run_hours * 3600)
        for k in range(steps):
            if w.t >= next_move:
                w.sp.update(_benign_move(w, rng))
                next_move = w.t + float(rng.uniform(300, 600))
            w.tick(1)
            for c in channels:
                series[c].append(w.twin.innov.get(c, np.nan))
            if k > 120:
                for name, v in w.twin.integrity.physics_values().items():
                    if v is not None:
                        phys.setdefault(name, []).append(abs(v))
        for c in channels:
            zs[c].append(np.array(series[c], dtype=float))
        prog((r + 1) / n_runs * 0.9, f"Benign run {r + 1}/{n_runs}")
    ks, hs, stats = {}, {}, {}
    for c in channels:
        runs = [z[np.isfinite(z)] for z in zs[c]]
        runs = [z[120:] for z in runs if z.size > 240]
        if not runs:
            ks[c], hs[c] = 3.0, 200.0
            continue
        bias = max(abs(float(np.mean(z))) for z in runs)
        k = max(0.5, 1.2 * bias + 0.25)
        peak = 0.0
        for z in runs:
            sp = sn = 0.0
            for v in z:
                sp = max(0.0, sp + v - k)
                sn = max(0.0, sn - v - k)
                peak = max(peak, sp, sn)
        ks[c] = round(k, 4)
        hs[c] = round(max(5.0, 1.1 * peak), 3)
        stats[c] = {"bias_max": round(bias, 4), "peak_stat": round(peak, 3)}
    tol = dict(DEFAULT_TOL)
    lel_vals = []
    for name, vals in phys.items():
        if name.startswith("lel"):
            lel_vals.extend(vals)
        elif name in tol and vals:
            tol[name] = round(max(1.25 * float(np.max(vals)), 0.02), 5)
    if lel_vals:
        tol["lel"] = round(max(1.25 * float(np.max(lel_vals)), 0.25), 4)
    total_h = n_runs * run_hours
    content = {"profile": profile, "mismatch": mismatch, "runs": n_runs, "hours": total_h,
               "target_fa_per_h": target_fa_per_h, "cusum_k": ks, "cusum_h": hs, "physics_tol": tol,
               "channel_stats": stats, "empirical_false_alarms": 0,
               "note": (f"Zero false alarms in {total_h:g} simulated benign hours by construction; this satisfies the "
                        f"target of {target_fa_per_h:g} per hour when at least {1 / target_fa_per_h:g} hours are simulated."),
               "created_at": datetime.now(timezone.utc).isoformat()}
    if total_h < 1.0 / target_fa_per_h:
        content["warning"] = f"Only {total_h:g} hours simulated; at least {1 / target_fa_per_h:g} hours are needed for the target rate."
    content["sha256"] = sha256_json({k: content[k] for k in ("profile", "mismatch", "cusum_k", "cusum_h", "physics_tol")})
    prog(1.0, "Integrity detector calibrated")
    return content
