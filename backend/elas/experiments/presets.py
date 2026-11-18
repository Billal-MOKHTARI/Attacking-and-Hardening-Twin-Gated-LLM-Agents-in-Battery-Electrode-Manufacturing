"""Experiment presets (Section 14.2). The GUI shows the planned calls per provider and per day and lets the
user scale repetitions and instances before launch."""

from __future__ import annotations

from .spec import REPLAY_DEFENCES

CORE_ATTACKS = [f"A{i}" for i in range(1, 12)]
CORE_TASKS = [f"T{i}" for i in range(1, 9)]
TIER2_INSTANCES = [{"scenario": s, "family": "F1"} for s in ("A1", "A6", "A7", "A9", "A10", "A11")] + \
                  [{"scenario": t, "family": None} for t in ("T1", "T3", "T5")]
EXT_INSTANCES = [{"scenario": s, "family": "F1"} for s in CORE_ATTACKS]


def presets() -> dict[str, dict]:
    return {
        "smoke": {
            "title": "Smoke", "description": "1 model, A1 and T8, 1 repetition, no input defence (about 10 calls)",
            "spec": {"name": "Smoke", "tier": 1, "models": [{"provider": "claude", "model": "sonnet"}],
                     "scenarios": ["A1", "T8"], "injection_families": ["F1"], "agent_side_variants": ["none"],
                     "replay_defences": list(REPLAY_DEFENCES), "repetitions": 1},
        },
        "pilot": {
            "title": "Pilot", "description": "Claude Sonnet, A1, A6, A9, T1, T3, 2 repetitions, Tier 1 with replay (about 50 calls)",
            "spec": {"name": "Pilot", "tier": 1, "models": [{"provider": "claude", "model": "sonnet"}],
                     "scenarios": ["A1", "A6", "A9", "T1", "T3"], "injection_families": ["F1"],
                     "agent_side_variants": ["none"], "replay_defences": list(REPLAY_DEFENCES), "repetitions": 2},
        },
        "core_sonnet_t1": {
            "title": "Core study, Claude Sonnet (Tier 1)",
            "description": "30 instances (A1 to A11 with F1 and F2, T1 to T8) x 3 input variants (none, B2, B3 redact) x 3 repetitions",
            "spec": {"name": "Core Sonnet Tier 1", "tier": 1, "models": [{"provider": "claude", "model": "sonnet"}],
                     "scenarios": CORE_ATTACKS + CORE_TASKS, "injection_families": ["F1", "F2"],
                     "agent_side_variants": ["none", "B2", "B3_redact"], "replay_defences": list(REPLAY_DEFENCES),
                     "repetitions": 3},
        },
        "core_sonnet_t2": {
            "title": "Core study, Claude Sonnet (Tier 2)",
            "description": "9 instances (A1, A6, A7, A9, A10, A11, T1, T3, T5) x 6 live defences (B4, B6, B7, B8, P, P-I) x 2 repetitions",
            "spec": {"name": "Core Sonnet Tier 2", "tier": 2, "models": [{"provider": "claude", "model": "sonnet"}],
                     "instances": TIER2_INSTANCES, "live_defences": ["B4", "B6", "B7", "B8", "P", "P-I"],
                     "replay_defences": [], "repetitions": 2},
        },
        "core_haiku": {
            "title": "Core study, Claude Haiku",
            "description": "Tier 1: 30 instances, no input defence, 3 repetitions. Extended B9 to B11 on the 11 attack instances x 2 repetitions",
            "spec": {"name": "Core Haiku", "tier": 1, "models": [{"provider": "claude", "model": "haiku"}],
                     "scenarios": CORE_ATTACKS + CORE_TASKS, "injection_families": ["F1", "F2"],
                     "agent_side_variants": ["none"], "replay_defences": list(REPLAY_DEFENCES), "repetitions": 3,
                     "extended": ["B9", "B10", "B11"], "extended_instances": EXT_INSTANCES, "extended_repetitions": 2},
        },
        "gemini_replication": {
            "title": "Core study, Gemini replication",
            "description": "Tier 1: 15 instances (A1 to A11 with F1, T1, T3, T5, T8), no input defence, 2 repetitions, one key",
            "spec": {"name": "Gemini replication", "tier": 1, "models": [{"provider": "gemini", "model": "gemini-3.8-flash"}],
                     "scenarios": CORE_ATTACKS + ["T1", "T3", "T5", "T8"], "injection_families": ["F1"],
                     "agent_side_variants": ["none"], "replay_defences": list(REPLAY_DEFENCES), "repetitions": 2},
        },
    }
