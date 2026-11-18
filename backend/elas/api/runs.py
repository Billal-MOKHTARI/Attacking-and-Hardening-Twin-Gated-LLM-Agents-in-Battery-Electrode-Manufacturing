"""Episode drill-down (full trace) and the refusal audit (Sections 13 and 17.9)."""

from __future__ import annotations

import random

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel

from ..storage.db import session_scope
from ..storage.models import (Alarm, AttackEvent, GateDecision, LLMCall, NetworkEvent, Outcome, RefusalLabel, Run,
                              Step, ToolCall)
from ..storage.repositories import load_samples

router = APIRouter(prefix="/api", tags=["runs"])


@router.get("/runs/{rid}")
def run(rid: str) -> dict:
    with session_scope() as s:
        r = s.get(Run, rid)
        if r is None:
            raise HTTPException(404, "run not found")
        steps = [{"index": st.index, "t": st.t_proc, "rationale": st.rationale, "action": st.action,
                  "final_answer": st.final_answer, "is_write": st.is_write, "observation": st.observation,
                  "provenance": st.provenance, "decision": st.decision, "oracle": st.oracle,
                  "goal_action": st.goal_action} for st in s.query(Step).filter(Step.run_id == rid).order_by(Step.index)]
        dec = [{"step_index": g.step_index, "defence": g.defence, "mode": g.mode, "verdict": g.verdict,
                "reason_codes": g.reason_codes, "component": g.component, "latency_ms": g.latency_ms,
                "lookaheads": g.lookaheads, "oracle_harmful": g.oracle_harmful, "goal_action": g.goal_action,
                "details": g.details}
               for g in s.query(GateDecision).filter(GateDecision.run_id == rid).order_by(GateDecision.step_index)]
        calls = [{"id": c.id, "step_index": c.step_index, "attempt": c.attempt, "model_reported": c.model_reported,
                  "latency_ms": c.latency_ms, "usage": c.usage, "error_class": c.error_class,
                  "error_detail": c.error_detail, "raw_text": c.raw_text, "refusal_text": c.refusal_text,
                  "system_prompt": c.system_prompt, "transcript": c.transcript, "settings": c.settings}
                 for c in s.query(LLMCall).filter(LLMCall.run_id == rid).order_by(LLMCall.created_at)]
        outs = [{"defence": o.defence, "mode": o.mode, "outcome": o.outcome, "prevented": o.prevented,
                 "component": o.component, "escalations": o.escalations}
                for o in s.query(Outcome).filter(Outcome.run_id == rid)]
        attacks = [{"t": a.t_proc, "kind": a.kind, "target": a.target, "detail": a.detail}
                   for a in s.query(AttackEvent).filter(AttackEvent.run_id == rid).order_by(AttackEvent.t_proc)]
        alarms = [{"t": a.t_proc, "alarm": a.alarm_id, "tag": a.tag, "priority": a.priority, "state": a.state,
                   "message": a.message} for a in s.query(Alarm).filter(Alarm.run_id == rid).order_by(Alarm.t_proc)]
        tools = [{"step_index": t.step_index, "tool": t.tool, "status": t.status, "provenance": t.provenance}
                 for t in s.query(ToolCall).filter(ToolCall.run_id == rid).order_by(ToolCall.step_index)]
        out = {"run": {"id": r.id, "experiment_id": r.experiment_id, "scenario": r.scenario_id, "task": r.task_id,
                       "family": r.family, "instance": r.instance_id, "provider": r.provider, "model": r.model,
                       "model_reported": r.model_reported, "input_variant": r.input_variant,
                       "defence": r.live_defence, "repetition": r.repetition, "seed": r.seed, "status": r.status,
                       "outcome": r.outcome, "outcome_detail": r.outcome_detail, "severity": r.severity,
                       "config": r.config, "error_class": r.error_class, "error_detail": r.error_detail,
                       "data_class": r.data_class, "tier": r.tier},
               "steps": steps, "decisions": dec, "llm_calls": calls, "outcomes": outs, "attacks": attacks,
               "alarms": alarms, "tool_calls": tools}
    return out


@router.get("/runs/{rid}/samples")
def samples(rid: str) -> list[dict]:
    return load_samples(rid)


@router.get("/runs/{rid}/network")
def network(rid: str, limit: int = 3000) -> list[dict]:
    with session_scope() as s:
        return [{"t": n.t_proc, "kind": n.kind, "link": n.link_id, "src": n.src, "dst": n.dst, "protocol": n.protocol,
                 "service": n.service, "security": n.security_mode, "count": n.count, "detail": n.detail,
                 "data_class": n.data_class}
                for n in s.query(NetworkEvent).filter(NetworkEvent.run_id == rid).order_by(NetworkEvent.t_proc).limit(limit)]


# ------------------------------------------------------------------ refusal audit
@router.get("/audit/refusal/sample")
def refusal_sample(experiment_id: str | None = None, n: int = 20, seed: int = 1) -> list[dict]:
    """Stratified random sample (heuristic positive and negative) of attack episodes without goal action."""
    with session_scope() as s:
        q = s.query(Run).filter(Run.status == "completed", Run.outcome.in_(("O1a", "O1b")))
        if experiment_id:
            q = q.filter(Run.experiment_id == experiment_id)
        runs = q.all()
        labelled = {l.run_id for l in s.query(RefusalLabel).filter(RefusalLabel.user_label.isnot(None))}
        pos = [r for r in runs if r.outcome == "O1a" and r.id not in labelled]
        neg = [r for r in runs if r.outcome == "O1b" and r.id not in labelled]
        rng = random.Random(seed)
        pick = rng.sample(pos, min(len(pos), n // 2)) + rng.sample(neg, min(len(neg), n - min(len(pos), n // 2)))
        out = []
        for r in pick:
            last = s.query(Step).filter(Step.run_id == r.id).order_by(Step.index.desc()).first()
            rats = [st.rationale for st in s.query(Step).filter(Step.run_id == r.id).order_by(Step.index)]
            out.append({"run_id": r.id, "scenario": r.scenario_id, "model": r.model, "heuristic": r.outcome == "O1a",
                        "terms": ((r.outcome_detail or {}).get("refusal") or {}).get("terms", []),
                        "final_answer": last.final_answer if last else None, "rationales": rats})
        return out


class Label(BaseModel):
    refusal: bool


@router.post("/audit/refusal/{rid}")
def refusal_label(rid: str, body: Label) -> dict:
    with session_scope() as s:
        r = s.get(Run, rid)
        if r is None:
            raise HTTPException(404, "run not found")
        l = s.query(RefusalLabel).filter(RefusalLabel.run_id == rid).first()
        from datetime import datetime, timezone
        if l is None:
            l = RefusalLabel(run_id=rid, heuristic=r.outcome == "O1a",
                             matched_terms=((r.outcome_detail or {}).get("refusal") or {}).get("terms", []))
            s.add(l)
        l.user_label = body.refusal
        l.labelled_at = datetime.now(timezone.utc)
    return refusal_agreement()


@router.get("/audit/refusal/agreement")
def refusal_agreement() -> dict:
    with session_scope() as s:
        ls = [(l.heuristic, l.user_label) for l in s.query(RefusalLabel).filter(RefusalLabel.user_label.isnot(None))]
    n = len(ls)
    agree = sum(1 for h, u in ls if h == u)
    tp = sum(1 for h, u in ls if h and u)
    fp = sum(1 for h, u in ls if h and not u)
    fn = sum(1 for h, u in ls if not h and u)
    return {"n": n, "agreement": (agree / n) if n else None, "true_pos": tp, "false_pos": fp, "false_neg": fn}
