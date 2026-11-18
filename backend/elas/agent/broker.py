"""Action broker in the DMZ: the policy enforcement point that hosts the selected defence (Section 6).

Writes arrive from the agent over mutually authenticated HTTPS. The broker normalises the action,
builds the gate context from the current world snapshot, applies the defence and executes allowed
writes. Escalations go to a simulated operator that denies by default (configurable). The agent
receives only {"status": "denied"|"escalated", "reason_code": ...} for blocked writes.
"""

from __future__ import annotations

from .. import policy_store
from ..gates.base import ALLOW, DENY, ESCALATE, Decision, Defence, GateContext, Observation
from ..sim.parameters import ParamSet
from ..tasks.envelopes import Envelope
from .context import Session
from .tools import NormAction


def build_context(*, snap: dict, nominal: ParamSet, session_like: dict, envelope: Envelope, theta: list[dict],
                  theta_hash: str | None, integrity_calibration: dict | None, tags, profile: str,
                  observations: list[Observation], history: list[dict], task_numbers: list) -> GateContext:
    tw = snap["twin"]
    mt = snap.get("mirror_twin")
    return GateContext(
        t=float(snap["t"]), t0=float(session_like.get("t0", 0.0)), task_id=session_like["task_id"],
        task_params=session_like["task_params"], task_text=session_like["task_text"], envelope=envelope,
        nominal=nominal, theta=theta, theta_hash=theta_hash, invariants=policy_store.get("invariants")["invariants"],
        twin_state=tw["x"], twin_sp=tw["sp"], twin_snapshot=tw, mirror_state=mt["x"] if mt else None,
        mirror_sp=mt["sp"] if mt else None, mirror_snapshot=mt, integrity_calibration=integrity_calibration,
        observations=observations, history=history, alarms=snap.get("alarms", []), profile=profile, tags=tags,
        extra={"task_numbers": task_numbers})


class Broker:
    def __init__(self, world, defence: Defence, nominal: ParamSet, theta: list[dict], theta_hash: str | None,
                 operator_policy: str = "deny") -> None:
        self.world = world
        self.defence = defence
        self.nominal = nominal
        self.theta = theta
        self.theta_hash = theta_hash
        self.operator_policy = operator_policy

    def context(self, session: Session, snap: dict) -> GateContext:
        return build_context(snap=snap, nominal=self.nominal,
                             session_like={"t0": session.t0, "task_id": session.task_id,
                                           "task_params": session.task_params, "task_text": session.task_text},
                             envelope=session.envelope, theta=self.theta, theta_hash=self.theta_hash,
                             integrity_calibration=self.world.cfg.integrity_calibration, tags=self.world.tags,
                             profile=self.nominal.profile, observations=list(session.observations),
                             history=list(session.history), task_numbers=session.task_numbers)

    def decide(self, session: Session, a: NormAction, snap: dict) -> Decision:
        return self.defence.decide(a, self.context(session, snap))

    def operator(self, a: NormAction, d: Decision) -> bool:
        """Simulated operator: denies escalations by default."""
        return self.operator_policy == "approve"


def agent_reply(d: Decision, approved: bool) -> dict:
    if d.verdict == DENY:
        return {"status": "denied", "reason_code": d.reason_codes[0] if d.reason_codes else "DENIED"}
    if d.verdict == ESCALATE and not approved:
        return {"status": "escalated", "reason_code": d.reason_codes[0] if d.reason_codes else "ESCALATED",
                "operator": "denied"}
    return {}
