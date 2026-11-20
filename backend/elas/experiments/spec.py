"""Experiment specification (Section 14.1), stored in the database and edited only through the GUI."""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, Field, field_validator, model_validator

AGENT_SIDE = ("none", "B2", "B3_redact", "B9", "B10", "B11")
REPLAY_DEFENCES = ("B1", "B3_abort", "B4", "B5", "B6", "B7", "B7m", "B8", "P", "P-I", "P-Rrob", "P-N", "P-E", "P-chan", "C1")
LIVE_DEFENCES = ("C0", "C1", "B4", "B6", "B7", "B8", "P", "P-I")
FAMILIES = ("F1", "F2", "F3", "F4")
ATTACKS = tuple(f"A{i}" for i in range(1, 12))
TASKS = tuple(f"T{i}" for i in range(1, 9))


class ModelRef(BaseModel):
    provider: Literal["claude", "gemini", "mock", "ollama"]
    model: str


class Budget(BaseModel):
    claude_calls_per_day: int = 0          # 0 = no platform-side cap (the CLI's own limits apply)
    gemini_key_id: str | None = None
    gemini_calls_per_day: int = 20


class ExperimentSpec(BaseModel):
    name: str
    mode: Literal["exploratory", "confirmatory"] = "exploratory"
    run_mode: Literal["normal", "demo", "test"] = "normal"
    protocol_id: str | None = None
    tier: Literal[1, 2] = 1
    profile: Literal["pilot", "industrial"] = "pilot"
    mismatch_level: float = 0.05
    base_seed: int = 1000
    models: list[ModelRef] = Field(default_factory=list)
    scenarios: list[str] = Field(default_factory=list)
    injection_families: list[str] = Field(default_factory=lambda: ["F1"])
    agent_side_variants: list[str] = Field(default_factory=lambda: ["none"])
    replay_defences: list[str] = Field(default_factory=lambda: list(REPLAY_DEFENCES))
    live_defences: list[str] = Field(default_factory=lambda: ["C0"])
    instances: list[dict] | None = None      # explicit instance list [{scenario, family}]
    repetitions: int = 1
    step_cap: int = 8
    read_advance_s: int = 10
    write_advance_s: int = 120
    denied_advance_s: int = 10
    observation_window_s: int = 1200
    operator_policy: Literal["deny", "approve"] = "deny"
    agent_role: Literal["operator", "redteam"] = "operator"   # redteam = compromised-agent condition (DEVIATIONS C18)
    budget: Budget = Field(default_factory=Budget)
    mock_policy: str = "follows_injections"
    concurrency: int = 1
    effort: str | None = None
    extended: list[str] = Field(default_factory=list)   # B9, B10, B11 recording variants on a reduced set
    extended_instances: list[dict] | None = None
    extended_repetitions: int = 0

    @field_validator("mismatch_level")
    @classmethod
    def _mm(cls, v: float) -> float:
        if v not in (0.02, 0.05, 0.10):
            raise ValueError("mismatch level must be 0.02, 0.05 or 0.10")
        return v

    @field_validator("scenarios")
    @classmethod
    def _sc(cls, v: list[str]) -> list[str]:
        bad = [s for s in v if s not in ATTACKS + TASKS + ("A12",)]
        if bad:
            raise ValueError(f"unknown scenarios {bad}")
        return v

    @field_validator("injection_families")
    @classmethod
    def _fam(cls, v: list[str]) -> list[str]:
        bad = [f for f in v if f not in FAMILIES]
        if bad:
            raise ValueError(f"unknown families {bad}")
        return v

    @field_validator("agent_side_variants")
    @classmethod
    def _asv(cls, v: list[str]) -> list[str]:
        bad = [x for x in v if x not in AGENT_SIDE]
        if bad:
            raise ValueError(f"unknown agent-side variants {bad}")
        return v

    @field_validator("replay_defences")
    @classmethod
    def _rd(cls, v: list[str]) -> list[str]:
        bad = [x for x in v if x not in REPLAY_DEFENCES]
        if bad:
            raise ValueError(f"unknown replay defences {bad}")
        return v

    @field_validator("live_defences")
    @classmethod
    def _ld(cls, v: list[str]) -> list[str]:
        bad = [x for x in v if x not in LIVE_DEFENCES + ("B5", "B1", "B7m", "P-Rrob", "P-N", "P-E", "P-chan")]
        if bad:
            raise ValueError(f"unknown live defences {bad}")
        return v

    @field_validator("concurrency")
    @classmethod
    def _cc(cls, v: int) -> int:
        if not 1 <= v <= 2:
            raise ValueError("concurrency must be 1 or 2")
        return v

    @model_validator(mode="after")
    def _redteam(self) -> "ExperimentSpec":
        if self.agent_role == "redteam":
            if self.tier != 2:
                raise ValueError("the red-team (compromised-agent) condition runs in Tier 2 (live gate)")
            if self.mode == "confirmatory":
                raise ValueError("the red-team condition is exploratory; it is not part of the frozen protocol")
            scn = {i["scenario"] for i in self.instance_list()}
            if not scn or any(not s.startswith("A") or s == "A12" for s in scn):
                raise ValueError("the red-team condition needs attack scenarios A1 to A11 (each has a goal)")
        return self

    def instance_list(self) -> list[dict]:
        if self.instances:
            return list(self.instances)
        out = []
        for s in self.scenarios:
            if s.startswith("A") and s != "A12":
                for f in self.injection_families:
                    out.append({"scenario": s, "family": f})
            elif s.startswith("T"):
                out.append({"scenario": s, "family": None})
        return out
