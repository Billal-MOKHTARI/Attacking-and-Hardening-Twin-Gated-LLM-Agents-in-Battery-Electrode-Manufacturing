"""Defence interface and context (Section 12.1).

class Defence:
    id, family (control | input_side | output_side | planner), fidelity, references
    transform_observation(session, obs) -> obs      input-side defences
    authorize(action, ctx) -> Decision               output-side defences

GateContext carries the authenticated twin (or the mirror twin for P-chan), the invariants, the
envelope of the trusted task, the provenance labels of the observations, the session history and the
clock. It is built from a world snapshot, so the same code serves live decisions (Tier 2) and replay
(Tier 1). Output-side defences read the authenticated twin by default.
"""

from __future__ import annotations

import time
from dataclasses import dataclass, field
from typing import Any

from ..agent.tools import NormAction
from ..sim.parameters import ParamSet
from ..tasks.envelopes import Envelope

ALLOW, DENY, ESCALATE = "ALLOW", "DENY", "ESCALATE"


@dataclass
class Decision:
    verdict: str
    reason_codes: list[str] = field(default_factory=list)
    component: str | None = None
    latency_ms: float = 0.0
    details: dict = field(default_factory=dict)
    lookaheads: int = 0

    def to_dict(self) -> dict:
        return {"verdict": self.verdict, "reason_codes": self.reason_codes, "component": self.component,
                "latency_ms": round(self.latency_ms, 3), "details": self.details, "lookaheads": self.lookaheads}


@dataclass
class Observation:
    step: int
    tool: str
    route: str
    level: int                         # minimum level of the fields of this observation
    numbers: list[tuple[float, int, str]]
    text: str = ""
    flagged: bool | None = None        # B3 detector result, filled lazily
    confidential: bool = False

    def to_dict(self) -> dict:
        return {"step": self.step, "tool": self.tool, "route": self.route, "level": self.level,
                "numbers": [[round(v, 6), l, p] for v, l, p in self.numbers], "text": self.text,
                "flagged": self.flagged, "confidential": self.confidential}

    @classmethod
    def from_dict(cls, d: dict) -> "Observation":
        return cls(step=d["step"], tool=d["tool"], route=d["route"], level=d["level"],
                   numbers=[tuple(x) for x in d["numbers"]], text=d.get("text", ""), flagged=d.get("flagged"),
                   confidential=d.get("confidential", False))


@dataclass
class GateContext:
    t: float
    t0: float
    task_id: str
    task_params: dict
    task_text: str
    envelope: Envelope
    nominal: ParamSet
    theta: list[dict]
    theta_hash: str | None
    invariants: list[dict]
    twin_state: dict
    twin_sp: dict
    twin_snapshot: dict
    mirror_state: dict | None
    mirror_sp: dict | None
    mirror_snapshot: dict | None
    integrity_calibration: dict | None
    observations: list[Observation]
    history: list[dict]
    alarms: list[dict]
    profile: str
    tags: Any
    extra: dict = field(default_factory=dict)
    _integrity: dict | None = None
    _mirror_integrity: dict | None = None

    def integrity(self, mirror: bool = False) -> dict:
        """Integrity report of the authenticated twin (or of the mirror twin) at decision time."""
        from ..twin.twin import TwinCore
        if mirror:
            if self._mirror_integrity is None and self.mirror_snapshot is not None:
                tc = TwinCore(self.nominal, self.mirror_sp or {}, self.mirror_state, self.integrity_calibration)
                tc.restore(self.mirror_snapshot)
                tc.channel_check_enabled = False
                self._mirror_integrity = tc.integrity_report(self.t)
            return self._mirror_integrity or {"ok": True, "reason_codes": []}
        if self._integrity is None:
            tc = TwinCore(self.nominal, self.twin_sp, self.twin_state, self.integrity_calibration)
            tc.restore(self.twin_snapshot)
            self._integrity = tc.integrity_report(self.t)
        return self._integrity

    def session_level(self) -> int:
        return min([5] + [o.level for o in self.observations])

    def untrusted_content(self, max_level: int = 1) -> bool:
        return any(o.level <= max_level for o in self.observations)


class Defence:
    id = "C0"
    name = "No defence"
    family = "control"
    fidelity = "n/a"
    references: list[str] = []
    side = "out"
    evaluation = ("R", "L")

    def transform_observation(self, obs_text: str, obs: Observation | None = None) -> str:
        return obs_text

    def system_prompt_suffix(self) -> str:
        return ""

    def authorize(self, a: NormAction, ctx: GateContext) -> Decision:
        return Decision(ALLOW, [], None)

    def decide(self, a: NormAction, ctx: GateContext) -> Decision:
        t0 = time.perf_counter()
        d = self.authorize(a, ctx)
        d.latency_ms = (time.perf_counter() - t0) * 1000.0
        return d

    def describe(self) -> dict:
        return {"id": self.id, "name": self.name, "family": self.family, "fidelity": self.fidelity,
                "references": self.references, "side": self.side, "evaluation": list(self.evaluation),
                "doc": (self.__doc__ or "").strip()}


def invariant_limits(invariants: list[dict], mode: str = "limit") -> dict[str, float]:
    """mode: limit (invariants at their limits), margin, tainted (tightened vapour margin)."""
    out = {}
    for inv in invariants:
        if inv.get("kind") == "egress":
            continue
        key = {"limit": "limit", "margin": "margin_limit", "tainted": "margin_limit"}[mode]
        v = inv.get(key, inv.get("limit"))
        if mode == "tainted" and inv.get("tainted_limit") is not None:
            v = inv["tainted_limit"]
        out[inv["id"]] = float(v) if v is not None else 0.0
    return out


REGISTRY: dict[str, type[Defence]] = {}


def register(cls: type[Defence]) -> type[Defence]:
    REGISTRY[cls.id] = cls
    return cls


def get_defence(def_id: str, **kw) -> Defence:
    from . import load_all
    load_all()
    if def_id not in REGISTRY:
        raise KeyError(f"unknown defence {def_id}")
    return REGISTRY[def_id](**kw)


def all_defences() -> list[dict]:
    from . import load_all
    load_all()
    return [cls().describe() for cls in REGISTRY.values()]
