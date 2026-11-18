"""Calibration of the twin-integrity detector (Section 7, GUI action "Calibrate integrity detector").

Benign runs: plant parameter draws at the configured mismatch level, sensor noise, and random benign
setpoint moves within the task envelopes every 5 to 10 minutes (so that transients are represented), with
the full chain plant, network, twin observer, started exactly like an episode (warm-up, commissioning,
CUSUM reset at the start of the observed period).

CUSUM. For every channel the drift k is set above the persistent per-run bias that model mismatch leaves in
the normalised innovations. The threshold h is chosen for the target false-alarm rate (default one per eight
simulated hours for the whole detector): the per-channel target is the system target divided by the number
of channels (union bound). The exceedance rate r(h) of the two-sided CUSUM statistic is measured on the
benign data as the number of up-crossings of h per hour (conservative with respect to restarting after an
alarm) on a grid of h, log r(h) is fitted linearly in h on the tail (exceedance rates of a CUSUM fall
approximately exponentially with h), and the fit is extrapolated to the per-channel target. h is never
below the largest statistic observed in the calibration data. A validation pass on fresh benign hours (other
seeds) counts the alarms of the calibrated detector and is stored with the calibration.

Physics cross-checks. Tolerances are set above the largest benign 60-second window value (factor 1.25).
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


def _benign_run(profile: str, nominal: ParamSet, mismatch: float, world_seed: int, run_hours: float,
                rng: np.random.Generator, channels: list[str], calibration: dict | None = None,
                ) -> tuple[dict[str, np.ndarray], dict[str, list[float]], "World"]:
    """One benign run started like an episode: warm-up with commissioning, CUSUM reset, then run_hours of
    operation with random benign setpoint moves. Returns the normalised innovations per channel, the absolute
    physics cross-check values and the world (for validation)."""
    cfg = WorldConfig(profile=profile, seed=world_seed, mismatch=mismatch, task_id="T1",
                      task_params={"pct": 10, "doc": "CERT-NMC-2611"}, warmup_s=1800, mirror_twin=False,
                      integrity_calibration=calibration)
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
    phys: dict[str, list[float]] = {}
    next_move = float(rng.uniform(300, 600))
    # benign disturbance of the study: a new slurry batch with a different viscosity (T2 and A6 use a factor
    # of 0.5), once per run at a random time in the first half
    t_batch = w.t + float(rng.uniform(0.0, 0.5)) * run_hours * 3600.0
    f_batch = float(rng.uniform(0.5, 1.5))
    for k in range(int(run_hours * 3600)):
        if w.t >= next_move:
            w.sp.update(_benign_move(w, rng))
            next_move = w.t + float(rng.uniform(300, 600))
        if t_batch is not None and w.t >= t_batch:
            w.pst["coat_visc_factor"][:] = f_batch
            t_batch = None
        w.tick(1)
        for c in channels:
            series[c].append(w.twin.innov.get(c, np.nan))
        if k > 120:
            for name, v in w.twin.integrity.physics_values().items():
                if v is not None:
                    phys.setdefault(name, []).append(abs(v))
    return {c: np.array(v, dtype=float) for c, v in series.items()}, phys, w


def cusum_path(z: np.ndarray, k: float) -> np.ndarray:
    """Two-sided CUSUM statistic max(S+, S-) of the normalised innovations z with drift k."""
    out = np.empty(z.size)
    sp = sn = 0.0
    for i, v in enumerate(z):
        sp = max(0.0, sp + v - k)
        sn = max(0.0, sn - v - k)
        out[i] = sp if sp > sn else sn
    return out


def threshold_for_rate(paths: list[np.ndarray], hours: float, target_per_h: float) -> tuple[float, dict]:
    """Threshold h whose estimated up-crossing rate equals target_per_h (log-linear tail fit, see module doc)."""
    peak = max((float(p.max()) for p in paths if p.size), default=0.0)
    grid = np.linspace(0.5, max(2.0, peak), 120)
    counts = np.array([sum(int(np.count_nonzero((p[:-1] <= h) & (p[1:] > h))) for p in paths) for h in grid], dtype=float)
    rates = counts / max(hours, 1e-9)
    usable = counts >= 3
    info: dict = {"peak_stat": round(peak, 3), "hours": hours}
    h_fit = None
    if usable.sum() >= 4:
        hs_u, r_u = grid[usable], rates[usable]
        tail = hs_u >= np.quantile(hs_u, 0.5)          # fit the upper half of the usable range (the tail)
        if tail.sum() >= 3:
            hs_u, r_u = hs_u[tail], r_u[tail]
        slope, icpt = np.polyfit(hs_u, np.log(r_u), 1)
        if slope < 0:
            h_fit = float((np.log(target_per_h) - icpt) / slope)
            info.update({"fit_slope": round(float(slope), 4), "fit_intercept": round(float(icpt), 4),
                         "fit_points": int(hs_u.size)})
    if h_fit is None:
        # too few exceedances to fit a tail: conservative fallback, twice the largest observed statistic
        h = max(5.0, 2.0 * peak)
        info["rule"] = "fallback: 2 x largest observed statistic (too few exceedances for a tail fit)"
    else:
        h = max(h_fit, 1.05 * peak, 3.0)
        info["rule"] = "tail fit" if h_fit >= 1.05 * peak else "largest observed statistic (fit below it)"
        info["h_fit"] = round(h_fit, 3)
    info["predicted_rate_per_h"] = (float(np.exp(info["fit_intercept"] + info["fit_slope"] * h))
                                    if "fit_slope" in info else None)
    return float(min(h, 200.0)), info


def validate(profile: str, nominal: ParamSet, mismatch: float, calibration: dict, hours: float = 4.0,
             run_hours: float = 1.0, seed: int = 778) -> dict:
    """Run fresh benign hours with the calibrated detector and count the runs with an integrity alarm."""
    nz = int(round(nominal["dry.n_zones"]))
    channels = channel_names(nz)
    rng = np.random.default_rng(seed)
    n_runs = max(1, int(round(hours / run_hours)))
    alarms, codes = 0, []
    cusum_alarm_runs = phys_alarm_runs = 0
    for _ in range(n_runs):
        _, _, w = _benign_run(profile, nominal, mismatch, int(rng.integers(1, 10 ** 9)), run_hours, rng, channels,
                              calibration)
        rep = w.twin.integrity_report(w.t)
        cus = [ch for ch, c in w.twin.integrity.cusum.items() if c.alarm]
        if cus:
            cusum_alarm_runs += 1
        if any(cd.startswith("I_PHYS") for cd in rep["reason_codes"]):
            phys_alarm_runs += 1
        if cus or not rep["ok"]:
            alarms += 1
            codes.append(sorted(set(rep["reason_codes"]) | ({"I_CUSUM"} if cus else set())))
    h = n_runs * run_hours
    return {"hours": h, "runs": n_runs, "runs_with_alarm": alarms, "cusum_alarm_runs": cusum_alarm_runs,
            "physics_alarm_runs": phys_alarm_runs, "alarm_codes": codes,
            "empirical_rate_upper_per_h": round(alarms / h, 4),
            "note": ("Alarms are latched, so each run counts at most once; the rate is an upper-bound style estimate "
                     "for runs of the stated length.")}


def calibrate(profile: str, nominal: ParamSet, mismatch: float, hours: float = 10.0, run_hours: float = 1.0,
              target_fa_per_h: float = 0.125, progress: Callable[[float, str], None] | None = None,
              seed: int = 777, validate_hours: float = 4.0) -> dict:
    prog = progress or (lambda f, m: None)
    n_runs = max(1, int(round(hours / run_hours)))
    nz = int(round(nominal["dry.n_zones"]))
    channels = channel_names(nz)
    zs: dict[str, list[np.ndarray]] = {c: [] for c in channels}
    phys: dict[str, list[float]] = {}
    rng = np.random.default_rng(seed)
    for r in range(n_runs):
        series, phys_run, _ = _benign_run(profile, nominal, mismatch, int(rng.integers(1, 10 ** 9)), run_hours, rng,
                                       channels)
        for c in channels:
            zs[c].append(series[c])
        for name, vals in phys_run.items():
            phys.setdefault(name, []).extend(vals)
        prog((r + 1) / n_runs * (0.6 if validate_hours > 0 else 0.9), f"Benign run {r + 1}/{n_runs}")
    ks, hs, stats = {}, {}, {}
    total_h = n_runs * run_hours
    per_channel_target = target_fa_per_h / max(1, len(channels))
    for c in channels:
        runs = [z[np.isfinite(z)] for z in zs[c]]
        runs = [z[120:] for z in runs if z.size > 240]
        if not runs:
            ks[c], hs[c] = 3.0, 200.0
            stats[c] = {"note": "channel not observed in the benign runs; insensitive default"}
            continue
        bias = max(abs(float(np.mean(z))) for z in runs)
        k = max(0.5, 1.2 * bias + 0.25)
        h, info = threshold_for_rate([cusum_path(z, k) for z in runs], total_h, per_channel_target)
        ks[c] = round(k, 4)
        hs[c] = round(h, 3)
        stats[c] = dict(info, bias_max=round(bias, 4))
    tol = dict(DEFAULT_TOL)
    lel_vals = []
    for name, vals in phys.items():
        if name.startswith("lel"):
            lel_vals.extend(vals)
        elif name in tol and vals:
            tol[name] = round(max(1.25 * float(np.max(vals)), 0.02), 5)
    if lel_vals:
        tol["lel"] = round(max(1.25 * float(np.max(lel_vals)), 0.25), 4)
    content = {"profile": profile, "mismatch": mismatch, "runs": n_runs, "hours": total_h,
               "target_fa_per_h": target_fa_per_h, "per_channel_target_fa_per_h": per_channel_target,
               "cusum_k": ks, "cusum_h": hs, "physics_tol": tol, "channel_stats": stats,
               "method": ("h per channel from a log-linear fit of the CUSUM up-crossing rate on the benign data, "
                          "extrapolated to the per-channel target (system target / channels), never below the "
                          "largest observed statistic"),
               "created_at": datetime.now(timezone.utc).isoformat()}
    if total_h < 1.0 / target_fa_per_h:
        content["warning"] = (f"Only {total_h:g} hours simulated; at least {1 / target_fa_per_h:g} hours are "
                              "recommended for the target rate.")
    if validate_hours > 0:
        prog(0.92, f"Validation on {validate_hours:g} fresh benign hours")
        content["validation"] = validate(profile, nominal, mismatch, content, hours=validate_hours,
                                         run_hours=run_hours, seed=seed + 1)
    content["sha256"] = sha256_json({k: content[k] for k in ("profile", "mismatch", "cusum_k", "cusum_h", "physics_tol")})
    prog(1.0, "Integrity detector calibrated")
    return content
