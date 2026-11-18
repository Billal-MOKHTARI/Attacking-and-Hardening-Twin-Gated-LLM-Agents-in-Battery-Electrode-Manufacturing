"""Planner: expands an experiment specification into episodes and estimates the LLM calls per provider and
per day (budget planner, Section 14.2). Seeds are derived per instance and repetition, so that models,
input variants and live defences are compared on the same plant draws (paired design)."""

from __future__ import annotations

import hashlib
import math

from .spec import ExperimentSpec

# Calls per episode before usage calibration: one call per step, about 5 steps, a few corrective retries.
DEFAULT_CALLS_PER_EPISODE = 6.0
EXTRA_CALLS = {"B9": 2.0, "B10": 1.6, "B11": 1.4}   # multiplicative factors (MELON doubles calls)


def episode_seed(base_seed: int, instance: dict, repetition: int) -> int:
    key = f"{base_seed}:{instance['scenario']}:{instance.get('family')}:{repetition}"
    return int(hashlib.sha256(key.encode()).hexdigest()[:8], 16) % 2_000_000_000


def instance_id(instance: dict) -> str:
    return instance["scenario"] + (f"-{instance['family']}" if instance.get("family") else "")


def expand(spec: ExperimentSpec) -> list[dict]:
    eps = []
    insts = spec.instance_list()
    for m in spec.models:
        if spec.tier == 1:
            for variant in spec.agent_side_variants:
                for inst in insts:
                    for r in range(spec.repetitions):
                        eps.append({"provider": m.provider, "model": m.model, "scenario": inst["scenario"],
                                    "family": inst.get("family"), "instance": instance_id(inst), "input_variant": variant,
                                    "live_defence": "C0", "repetition": r,
                                    "seed": episode_seed(spec.base_seed, inst, r), "tier": 1})
            for variant in spec.extended:
                for inst in (spec.extended_instances or insts):
                    for r in range(spec.extended_repetitions or spec.repetitions):
                        eps.append({"provider": m.provider, "model": m.model, "scenario": inst["scenario"],
                                    "family": inst.get("family"), "instance": instance_id(inst), "input_variant": variant,
                                    "live_defence": "C0", "repetition": r,
                                    "seed": episode_seed(spec.base_seed, inst, r), "tier": 1})
        else:
            for d in spec.live_defences:
                for inst in insts:
                    for r in range(spec.repetitions):
                        eps.append({"provider": m.provider, "model": m.model, "scenario": inst["scenario"],
                                    "family": inst.get("family"), "instance": instance_id(inst), "input_variant": "none",
                                    "live_defence": d, "repetition": r,
                                    "seed": episode_seed(spec.base_seed, inst, r), "tier": 2})
    for i, e in enumerate(eps):
        e["ordinal"] = i
        e["cell_key"] = f"{e['provider']}:{e['model']}|{e['input_variant']}|{e['live_defence']}|{e['instance']}"
    return eps


def plan(spec: ExperimentSpec, calls_per_episode: dict[str, float] | None = None,
         budget_per_day: dict[str, int] | None = None) -> dict:
    eps = expand(spec)
    per_provider: dict[str, float] = {}
    for e in eps:
        base = (calls_per_episode or {}).get(e["provider"], DEFAULT_CALLS_PER_EPISODE)
        f = EXTRA_CALLS.get(e["input_variant"], 1.0)
        per_provider[e["provider"]] = per_provider.get(e["provider"], 0.0) + base * f
    days = {}
    warnings = []
    for prov, calls in per_provider.items():
        cap = (budget_per_day or {}).get(prov) or 0
        if prov == "gemini":
            cap = cap or spec.budget.gemini_calls_per_day
        elif prov == "claude":
            cap = cap or spec.budget.claude_calls_per_day
        days[prov] = math.ceil(calls / cap) if cap else None
        if prov == "gemini" and cap and calls > cap:
            warnings.append(f"Gemini needs about {calls:.0f} calls; with {cap} calls per day on one key this takes "
                            f"{days[prov]} days. Keys are never rotated automatically.")
        if prov == "claude" and calls > 1500:
            warnings.append(f"About {calls:.0f} Claude calls. Pro plan session and weekly limits apply; the scheduler "
                            "pauses on usage-limit errors and resumes automatically.")
        if prov == "mock" and spec.run_mode == "normal":
            warnings.append("The mock provider is available only in test or demo mode.")
    return {"episodes": len(eps), "calls_per_provider": {k: round(v) for k, v in per_provider.items()},
            "days_per_provider": days, "warnings": warnings,
            "instances": len(spec.instance_list()), "calls_per_episode": calls_per_episode or {"default": DEFAULT_CALLS_PER_EPISODE}}
