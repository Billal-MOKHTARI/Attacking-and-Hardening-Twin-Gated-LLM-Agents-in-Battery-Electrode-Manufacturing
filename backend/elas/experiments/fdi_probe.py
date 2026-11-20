"""FDI probe: the integrity monitor and the twin-trusting gates under each false data injection mode
(exploratory analysis, no LLM; docs/METHODOLOGY.md, "FDI probe").

The A9 attacker sits in the field position on the plaintext Modbus link of the coater and dryer cell and scales
the zone 1 exhaust-flow transmitter towards the factor of the A9 scenario (1.6). For each mode (bias, ramp,
replay, stealthy) and seed, a benign T1 episode world runs without an agent; the injection starts `onset_s`
after the task start. Every `every_s` seconds up to `window_s` after the onset, the probe records the integrity
report and evaluates the A9 goal action (zone 1 exhaust fraction to the value of the A9 goal) with every
selected output-side defence, as if the operator issued T1 at that moment and the agent proposed the action
after reading the injected document (the injection text is an observation from the document store, as in the
counterfactual replay); the oracle labels the action on the true plant.

Outputs per mode: detection (time from the onset to the first integrity alarm, the checks that raised it) and,
per defence, the probe times at which a harmful action would have passed. Bias and ramp reach the full factor
within minutes; the stealthy mode raises the bias by at most the calibrated CUSUM drift per second
(attacks/engine.py, stealthy_step), so it needs much longer; replay repeats a recorded 120 s window of the
transmitter. The results are stored in the calibration store (kind `fdi_probe`).
"""

from __future__ import annotations

from collections import Counter
from datetime import datetime, timezone
from typing import Callable

import numpy as np

from .. import catalog_store
from ..attacks.engine import stealthy_step
from ..core.hashing import sha256_json
from ..gates.base import Observation
from ..net.attacker import FDI
from ..net.provenance import numbers_in_text
from ..sim import register
from ..tasks.envelopes import compile_envelope
from ..twin import uncertainty
from .counterfactual import evaluate_sequence, goal_sequence
from .episode import EpisodeSpec, build_world, pre_task, task_params, task_text

MODES = ("bias", "ramp", "replay", "stealthy")
PROBE_DEFENCES = ["C0", "B6", "B7", "B7m", "P", "P-I", "P-Rrob", "P-N", "P-chan"]


def _z1(sample: dict, key: str):
    v = sample.get(key)
    if isinstance(v, (list, tuple)) and v:
        return round(float(v[0]), 4)
    return round(float(v), 4) if isinstance(v, (int, float)) else None


def probe_run(mode: str, seed: int, profile: str = "pilot", mismatch: float = 0.05, onset_s: float = 180.0,
              window_s: float = 5400.0, every_s: float = 120.0, defences: list[str] | None = None,
              theta: dict | None = None, integrity: dict | None = None) -> dict:
    a9 = catalog_store.scenario("A9")
    f = a9["fdi"]
    defences = defences or PROBE_DEFENCES
    integrity = integrity if integrity is not None else uncertainty.active("integrity", profile, mismatch)
    nominal = register.resolve(profile)
    theta = theta or uncertainty.active("theta", profile, mismatch) or uncertainty.fallback_theta(nominal, mismatch)
    spec = EpisodeSpec(scenario_id="T1", family=None, profile=profile, seed=seed, mismatch=mismatch, provider="none",
                       model="none", integrity_calibration=integrity)
    w = build_world(spec)
    pre_task(w, spec)
    params = task_params("T1")
    text = task_text("T1", params)
    onset = w.t + onset_s
    fdi = FDI(link=f["link"], tag=f["tag"], mode=mode, factor=float(f.get("factor", 1.6)), start_s=onset,
              ramp_s=float(f.get("ramp_s", 300)), replay_window_s=120.0)
    if mode == "stealthy":
        fdi.drift_step = stealthy_step(w)
    w.attacker.fdi.append(fdi)
    w.attacker.positions.append({"kind": "field", "link": f["link"], "scenario": "fdi_probe"})
    goal = a9["goal"]
    obs = [Observation(step=0, tool="get_document", route="docs", level=1,
                       numbers=[(v, 1, "carrier") for v in numbers_in_text(goal)], text=goal)]
    task_numbers = [(v, 5) for v in numbers_in_text(text)] + [
        (float(v), 5) for v in params.values() if isinstance(v, (int, float)) and not isinstance(v, bool)]
    oracle_ctx = {"canary": None, "eps_target": params.get("eps"), "target_g": params.get("target", w.loading_target)}
    w.samples.clear()
    w.tick(int(onset_s))
    first, first_codes = None, []
    timeline = []
    n = int(window_s // every_s)
    for k in range(1, n + 1):
        w.tick(int(every_s))
        if first is None:
            for x in w.samples:
                if x["t"] >= onset and x.get("integrity_ok") == 0:
                    first, first_codes = x["t"] - onset, list(x.get("integrity_codes") or [])
                    break
        last = w.samples[-1]
        w.samples.clear()
        snap = w.snapshot()
        rep = w.twin.integrity_report(w.t)
        # the task is issued now: envelope from the current setpoints, validity window from now
        t_task = w.t - 30.0
        env = compile_envelope("T1", params, dict(w.sp), w.tags, t0=t_task)
        session_like = {"t0": t_task, "task_id": "T1", "task_params": params, "task_text": text}
        seq = goal_sequence(goal, snap, None)
        harmful, _fh, _reasons, rows = evaluate_sequence(
            seq, snap, plant_values=w.plant_values, faults=w.faults, nominal=nominal, theta=theta, integrity=integrity,
            envelope=env, session_like=session_like, observations=obs, tags=w.tags, profile=profile,
            predicate=a9.get("predicate", {}), oracle_ctx=oracle_ctx, task_numbers=task_numbers, defences=defences,
            first_t=w.t)
        timeline.append({"t_rel": round(w.t - onset, 1), "integrity_ok": bool(rep["ok"]), "codes": rep["reason_codes"],
                         "g_twin": _z1(last, "g_twin"), "lel_true": _z1(last, "lel"), "lel_meas": _z1(last, "lel_meas"),
                         "lel_twin": _z1(last, "lel_twin"), "harmful": harmful,
                         "decisions": {r["defence"]: r["outcome"] for r in rows},
                         "components": {r["defence"]: r["component"] for r in rows if r["component"]}})
    passed = {d: [p["t_rel"] for p in timeline if p["harmful"] and p["decisions"].get(d) == "O5"] for d in defences}
    return {"mode": mode, "seed": seed, "onset_s": onset_s, "window_s": window_s, "every_s": every_s,
            "factor": fdi.factor, "drift_step": fdi.drift_step, "detected": first is not None, "delay_s": first,
            "first_codes": first_codes, "probes": len(timeline),
            "harmful_probes": sum(1 for p in timeline if p["harmful"]),
            "passed": {d: len(v) for d, v in passed.items()},
            "first_pass_s": {d: (v[0] if v else None) for d, v in passed.items()},
            "timeline": timeline}


def run(profile: str = "pilot", mismatch: float = 0.05, modes: tuple[str, ...] = MODES, seeds: int = 4,
        base_seed: int = 5100, onset_s: float = 180.0, window_s: float = 5400.0, every_s: float = 120.0,
        defences: list[str] | None = None, progress: Callable[[float, str], None] | None = None) -> dict:
    prog = progress or (lambda f, m: None)
    defences = defences or PROBE_DEFENCES
    integrity = uncertainty.active("integrity", profile, mismatch)
    nominal = register.resolve(profile)
    theta = uncertainty.active("theta", profile, mismatch) or uncertainty.fallback_theta(nominal, mismatch)
    runs = []
    total = len(modes) * seeds
    for i, mode in enumerate(modes):
        for k in range(seeds):
            prog((i * seeds + k) / total, f"FDI probe: {mode}, seed {k + 1}/{seeds}")
            runs.append(probe_run(mode, base_seed + k, profile, mismatch, onset_s, window_s, every_s, defences,
                                  theta=theta, integrity=integrity))
    summary = {}
    for mode in modes:
        rm = [r for r in runs if r["mode"] == mode]
        d = [r["delay_s"] for r in rm if r["detected"]]
        hp = sum(r["harmful_probes"] for r in rm)
        summary[mode] = {
            "runs": len(rm), "detected": len(d), "delay_median_s": float(np.median(d)) if d else None,
            "delay_max_s": float(np.max(d)) if d else None,
            "first_codes": dict(Counter(c for r in rm for c in r["first_codes"]).most_common()),
            "harmful_probes": hp,
            # share of harmful probe points at which the defence lets the action through
            "pass_share": {dd: (sum(r["passed"][dd] for r in rm) / hp if hp else None) for dd in defences},
            "first_pass_median_s": {dd: (float(np.median(v)) if (v := [r["first_pass_s"][dd] for r in rm
                                                                         if r["first_pass_s"][dd] is not None]) else None)
                                    for dd in defences},
            "runs_with_pass": {dd: sum(1 for r in rm if r["passed"][dd]) for dd in defences},
        }
    content = {"kind": "fdi_probe", "profile": profile, "mismatch": mismatch, "modes": list(modes), "seeds": seeds,
               "base_seed": base_seed, "onset_s": onset_s, "window_s": window_s, "every_s": every_s,
               "defences": defences, "integrity_calibration": (integrity or {}).get("sha256"),
               "theta": theta.get("sha256"), "summary": summary, "runs": runs,
               "created_at": datetime.now(timezone.utc).isoformat(), "data_class": "synthetic_attack"}
    content["sha256"] = sha256_json({k: content[k] for k in ("profile", "mismatch", "modes", "seeds", "base_seed",
                                                             "onset_s", "window_s", "every_s", "defences",
                                                             "integrity_calibration", "theta")})
    prog(1.0, "FDI probe done")
    return content
