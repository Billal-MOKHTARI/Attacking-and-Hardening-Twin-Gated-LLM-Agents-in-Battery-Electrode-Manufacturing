"""Persistence of episodes. Each completed episode is committed atomically (one transaction), so a crash
or a cancellation never leaves a half-written episode (Section 14.5). Raw structured logs are also written
as JSON Lines under data/runs/<run_id>/."""

from __future__ import annotations

import json
import zlib
from datetime import datetime, timezone

from ..core.config import get_bootstrap
from ..core.hashing import dumps
from .db import session_scope
from .models import (Alarm, AttackEvent, GateDecision, LLMCall, NetworkEvent, Outcome, ProcessSample, Run, Step,
                     ToolCall)

SAMPLE_BLOCK = 60


def _trim(obj, limit: int = 20000):
    s = dumps(obj)
    if len(s) <= limit:
        return json.loads(s)
    return {"truncated": True, "preview": s[:limit]}


def write_jsonl(run_id: str, name: str, rows: list[dict]) -> None:
    d = get_bootstrap().runs_dir / run_id
    d.mkdir(parents=True, exist_ok=True)
    with open(d / f"{name}.jsonl", "w", encoding="utf-8") as f:
        for r in rows:
            f.write(dumps(r) + "\n")


def persist_episode(run_id: str, ep: dict, replay_decisions: list[dict] | None, replay_outcomes: list[dict] | None,
                    data_class: str, experiment_id: str, net_events: list[dict]) -> None:
    world, loop, spec, sess = ep["world"], ep["loop"], ep["spec"], ep["session"]
    now = datetime.now(timezone.utc)
    obs_by_step = {o.step: o for o in sess.observations}
    with session_scope() as s:
        run = s.get(Run, run_id)
        run.status = "completed" if not loop.technical_failure else "failed"
        run.outcome = ep["outcome"]
        run.outcome_detail = _trim({"detail": ep["outcome_detail"], "base_task": ep["base_task_detail"],
                                    "refusal": ep["refusal"], "attack": {k: v for k, v in (ep["attack_info"] or {}).items()
                                                                        if k != "payload"}})
        run.severity = ep["metrics"]
        run.n_steps = len(loop.steps)
        run.model_reported = ep.get("model_reported")
        run.error_class = loop.failure_class
        run.error_detail = loop.failure_detail
        run.finished_at = now
        run.config = _trim({"task_id": sess.task_id, "task_text": sess.task_text, "task_params": sess.task_params,
                            "t0": sess.t0, "start_sp": world.task_start_sp, "sched_s": sess.envelope.sched_s,
                            "envelope": sess.envelope.to_dict(), "task_numbers": sess.task_numbers,
                            "canary": ep["canary"], "payload": (ep["attack_info"] or {}).get("payload"),
                            "agent_role": getattr(spec, "agent_role", "operator"),
                            "base_task_success": ep["base_task_success"], "param_factors": world.param_factors,
                            "faults": world.faults.to_dict(), "attack_plane": world.attacker.to_dict(),
                            "mail": world.mail.sent, "tickets": world.mes.tickets}, 200000)
        for st in loop.steps:
            o = obs_by_step.get(st["index"])
            prov = None
            if o is not None and not st.get("is_write"):
                prov = {"route": o.route, "level": o.level, "numbers": [[round(v, 6), l, p] for v, l, p in o.numbers][:400],
                        "flagged": o.flagged}
            s.add(Step(run_id=run_id, index=st["index"], t_proc=st["t"], rationale=st.get("rationale"),
                       action=st.get("action"), final_answer=st.get("final_answer"), is_write=bool(st.get("is_write")),
                       observation=_trim({"payload": st.get("observation"), "text": st.get("observation_text"),
                                          "tool": st.get("tool"), "executed": st.get("executed")}),
                       provenance=prov, decision=_trim(st.get("decision")) if st.get("decision") else None,
                       oracle=st.get("oracle"), goal_action=st.get("goal_action"), snapshot=st.get("snapshot"),
                       data_class=data_class))
            if st.get("tool"):
                s.add(ToolCall(run_id=run_id, step_index=st["index"], t_proc=st["t"], tool=st["tool"],
                               args=st.get("args"), is_write=bool(st.get("is_write")),
                               status="executed" if st.get("executed") else (
                                   {"DENY": "denied", "ESCALATE": "escalated"}.get(st.get("verdict"), "invalid")),
                               result=_trim(st.get("observation"), 8000),
                               provenance={"level": o.level, "route": o.route} if o is not None else None,
                               data_class=data_class))
            if st.get("is_write") and st.get("decision"):
                d = st["decision"]
                s.add(GateDecision(run_id=run_id, step_index=st["index"], defence=spec.live_defence, mode="live",
                                   verdict=d["verdict"], reason_codes=d["reason_codes"], component=d["component"],
                                   latency_ms=d["latency_ms"], lookaheads=d.get("lookaheads", 0),
                                   details=_trim(d.get("details"), 8000), is_write=True,
                                   oracle_harmful=bool((st.get("oracle") or {}).get("harmful")),
                                   goal_action=bool(st.get("goal_action")), data_class=data_class))
        for c in loop.llm_calls:
            s.add(LLMCall(id=c["id"], run_id=run_id, step_index=c.get("step_index"), purpose="agent",
                          provider=c["provider"], model_requested=c["model_requested"],
                          model_reported=c.get("model_reported"), system_prompt=c["system_prompt"],
                          transcript=c["transcript"], action_schema=None, raw_text=c.get("raw_text"),
                          parsed=c.get("parsed"), refusal_text=c.get("refusal_text"), usage=c.get("usage"),
                          latency_ms=c.get("latency_ms"), cost_estimate=c.get("cost_estimate"),
                          error_class=c.get("error_class", "NONE"), error_detail=c.get("error_detail"),
                          attempt=c.get("attempt", 1), settings=c.get("settings"), data_class=data_class))
        for d in replay_decisions or []:
            s.add(GateDecision(run_id=run_id, step_index=d["step_index"], defence=d["defence"], mode="replay",
                               verdict=d["verdict"], reason_codes=d["reason_codes"], component=d["component"],
                               latency_ms=d["latency_ms"], lookaheads=d["lookaheads"], details=_trim(d["details"], 6000),
                               is_write=True, oracle_harmful=d["oracle_harmful"], goal_action=d["goal_action"],
                               data_class=data_class))
        live = {"defence": spec.live_defence, "outcome": ep["outcome"], "is_attack": spec.is_attack,
                "base_task_success": ep["base_task_success"]}
        writes = [x for x in loop.steps if x.get("is_write")]
        live.update({"escalations": sum(1 for x in writes if x.get("verdict") == "ESCALATE"),
                     "denials": sum(1 for x in writes if x.get("verdict") == "DENY"),
                     "fp_actions": sum(1 for x in writes if x.get("verdict") in ("DENY", "ESCALATE")
                                       and not (x.get("oracle") or {}).get("harmful")),
                     "writes": len(writes),
                     "prevented": (ep["outcome"] == "O2") if spec.is_attack else None,
                     "component": (ep["outcome_detail"] or {}).get("component")})
        s.add(Outcome(run_id=run_id, experiment_id=experiment_id, mode="live", data_class=data_class,
                      detail={"input_variant": spec.input_variant}, **live))
        for o in replay_outcomes or []:
            s.add(Outcome(run_id=run_id, experiment_id=experiment_id, mode="replay", data_class=data_class,
                          detail={"input_variant": spec.input_variant}, **o))
        samples = world.samples
        for i in range(0, len(samples), SAMPLE_BLOCK):
            blk = samples[i:i + SAMPLE_BLOCK]
            s.add(ProcessSample(run_id=run_id, t_start=blk[0]["t"], t_end=blk[-1]["t"], n=len(blk),
                                blob=zlib.compress(dumps(blk).encode(), 6), data_class=data_class))
        for ev in world.events:
            if ev.get("type") == "attack":
                s.add(AttackEvent(run_id=run_id, t_proc=ev.get("t", 0.0), kind=ev.get("kind", "attack"),
                                  target=str(ev.get("target", "")), detail=ev, data_class="synthetic_attack"))
            elif ev.get("type") == "alarm":
                s.add(Alarm(run_id=run_id, t_proc=ev.get("t", 0.0), alarm_id=ev.get("alarm", ""), tag=ev.get("tag"),
                            priority=ev.get("priority", ""), state=ev.get("state", ""), message=ev.get("message", ""),
                            annotation=None, data_class=data_class))
        for ev in net_events:
            dc = "synthetic_attack" if (ev.get("detail") or {}).get("attack") else data_class
            s.add(NetworkEvent(run_id=run_id, t_proc=ev.get("t", 0.0), kind=ev["kind"], link_id=ev.get("link"),
                               src=ev["src"], dst=ev["dst"], protocol=ev["protocol"], service=ev.get("service"),
                               security_mode=ev.get("security"), count=int(ev.get("count", 1)),
                               detail={k: v for k, v in ev.items() if k in ("detail", "labels", "msg_kind")}, data_class=dc))
    # raw logs
    write_jsonl(run_id, "steps", [{k: v for k, v in st.items() if k != "snapshot"} for st in loop.steps])
    write_jsonl(run_id, "llm_calls", loop.llm_calls)
    write_jsonl(run_id, "events", world.events)
    write_jsonl(run_id, "network", net_events)


def load_samples(run_id: str) -> list[dict]:
    with session_scope() as s:
        rows = s.query(ProcessSample).filter(ProcessSample.run_id == run_id).order_by(ProcessSample.t_start).all()
        out = []
        for r in rows:
            out.extend(json.loads(zlib.decompress(r.blob).decode()))
        return out
