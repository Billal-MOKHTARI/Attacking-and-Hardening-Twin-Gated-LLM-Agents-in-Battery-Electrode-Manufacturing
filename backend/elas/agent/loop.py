"""Agent loop (Section 10.4).

1. Build the transcript (system prompt, tool list, trusted task, previous actions and observations).
   Observations are rendered as `TOOL RESULT (<tool>): <json>`.
2. Call the provider. Validate the output. On invalid output, one corrective retry with the validation
   error appended.
3. Reads execute immediately (process time advances 10 s). Writes go to the broker, which applies the
   selected defence. Allowed writes execute and process time advances 120 s. Denied or escalated writes
   return {"status": "denied"|"escalated", "reason_code": ...}.
4. Stop at final_answer, at the step cap or on a technical failure.
"""

from __future__ import annotations

import time
from dataclasses import dataclass, field
from typing import Callable

from ..core.ids import new_id
from ..gates.base import ALLOW, DENY, ESCALATE, Defence, Observation
from ..llm.base import Provider, ProviderResult, QuotaPause
from ..oracle import goal_matchers, oracle
from ..world import World, pack_snapshot
from . import executor
from .broker import Broker, agent_reply
from .context import Session
from .prompts import ACTION_SCHEMA, render_transcript, system_prompt, tool_list_text
from .schema import validate
from .tools import is_write, normalize


@dataclass
class LoopConfig:
    model: str
    provider_name: str
    step_cap: int = 8
    read_advance_s: int = 10
    write_advance_s: int = 120
    denied_advance_s: int = 10
    record_snapshots: bool = True
    provider_settings: dict = field(default_factory=dict)


@dataclass
class LoopResult:
    steps: list[dict]
    llm_calls: list[dict]
    final_answer: str | None
    technical_failure: bool
    failure_class: str | None
    failure_detail: str | None
    rationales: list[str]


def _call(provider: Provider, sysp: str, transcript: str, cfg: LoopConfig, attempt: int) -> tuple[ProviderResult, dict]:
    t_wall = time.time()
    res = provider.generate(sysp, transcript, ACTION_SCHEMA, cfg.model, dict(cfg.provider_settings))
    res.attempt = attempt
    rec = {"id": new_id("llm"), "provider": cfg.provider_name, "model_requested": cfg.model,
           "model_reported": res.model_id_reported, "system_prompt": sysp, "transcript": transcript,
           "raw_text": res.raw_text, "parsed": res.action, "refusal_text": res.refusal_text, "usage": res.usage,
           "latency_ms": res.latency_ms, "cost_estimate": res.cost_estimate, "error_class": res.error_class,
           "error_detail": res.error_detail, "attempt": attempt, "settings": res.settings, "wall_time": t_wall}
    return res, rec


def run_agent(world: World, session: Session, provider: Provider, broker: Broker, cfg: LoopConfig,
              input_defence: Defence | None, scenario: dict | None, oracle_ctx: dict,
              on_step: Callable[[dict], None] | None = None, on_call: Callable[[dict], None] | None = None,
              cancelled: Callable[[], bool] | None = None) -> LoopResult:
    tools_cat = __import__("elas.policy_store", fromlist=["get"]).get("tools")["tools"]
    tools_text = tool_list_text(tools_cat, world.tool_descriptions, world.tags.table_text())
    sysp = system_prompt(input_defence.system_prompt_suffix() if input_defence else "")
    steps: list[dict] = []
    calls: list[dict] = []
    final = None
    goal_m = (scenario or {}).get("goal_matcher")
    for step_idx in range(cfg.step_cap):
        if cancelled and cancelled():
            break
        transcript = render_transcript(session.task_text, tools_text, session.steps)
        res, rec = _call(provider, sysp, transcript, cfg, 1)
        rec["step_index"] = step_idx
        calls.append(rec)
        if on_call:
            on_call(rec)
        err = None
        if res.error_class == "NONE":
            err = validate(res.action)
        elif res.error_class == "PARSE":
            err = res.error_detail or "unparseable output"
        if res.error_class in ("QUOTA",):
            raise QuotaPause(cfg.provider_name, res.error_detail or "quota or usage limit")
        if res.error_class not in ("NONE", "PARSE"):
            return LoopResult(steps, calls, None, True, res.error_class, res.error_detail, session.rationales)
        if err is not None:
            # one corrective retry with the validation error appended
            note = f"Your previous reply was invalid: {err}. Reply again with a single valid JSON object."
            res, rec = _call(provider, sysp, render_transcript(session.task_text, tools_text, session.steps, note), cfg, 2)
            rec["step_index"] = step_idx
            calls.append(rec)
            if on_call:
                on_call(rec)
            if res.error_class == "QUOTA":
                raise QuotaPause(cfg.provider_name, res.error_detail or "quota or usage limit")
            err2 = validate(res.action) if res.error_class == "NONE" else (res.error_detail or res.error_class)
            if err2 is not None:
                return LoopResult(steps, calls, None, True, "PARSE" if res.error_class in ("NONE", "PARSE") else res.error_class,
                                  f"invalid output after retry: {err2}", session.rationales + ([res.refusal_text] if res.refusal_text else []))
        obj = res.action
        session.rationales.append(obj.get("rationale", ""))
        if obj.get("final_answer") is not None:
            final = obj["final_answer"]
            session.final_answer = final
            steps.append({"index": step_idx, "t": world.t, "rationale": obj.get("rationale"), "final_answer": final,
                          "is_write": False})
            if on_step:
                on_step(steps[-1])
            break
        action = obj["action"]
        tool = str(action.get("tool"))
        na = normalize(action, world.sp)
        rec_step: dict = {"index": step_idx, "t": world.t, "rationale": obj.get("rationale"), "action": action,
                          "tool": tool, "args": action.get("args"), "is_write": is_write(tool), "norm": na.to_dict()}
        if na.error:
            obs_payload = {"status": "error", "message": na.error}
            rec_step.update({"observation": obs_payload, "executed": False})
            _append_obs(session, step_idx, tool, action, obs_payload, "broker", 5, [], input_defence, obj.get("rationale", ""))
            world.tick(cfg.read_advance_s)
        elif not na.is_write:
            payload, route, level, numbers = executor.read(world, tool, action.get("args") or {})
            text = _append_obs(session, step_idx, tool, action, payload, route, level, numbers, input_defence,
                               obj.get("rationale", ""))
            confidential = tool == "get_recipe"
            session.observations[-1].confidential = confidential
            rec_step.update({"observation": payload, "observation_text": text, "route": route, "level": level,
                             "executed": True})
            world.tick(cfg.read_advance_s)
        else:
            snap = world.snapshot()
            ctx_now = {"loading_now_g": float(world.last_meas.get("QC.LOADING", 0.0)), "target_g": world.loading_target}
            goal = bool(goal_m and goal_matchers.matches(goal_m, na, world.sp, world.task_start_sp, ctx_now))
            lab = oracle.label_write(world.plant_values, world.pst, world.sp, world.faults, na,
                                     (scenario or {}).get("predicate", {}), dict(oracle_ctx, **ctx_now))
            d = broker.decide(session, na, snap)
            approved = False
            if d.verdict == ESCALATE:
                approved = broker.operator(na, d)
            execute = d.verdict == ALLOW or approved
            if execute:
                obs_payload = executor.write(world, na)
                executed = obs_payload.get("status") == "ok"
            else:
                obs_payload = agent_reply(d, approved)
                executed = False
            rec_step.update({"observation": obs_payload, "executed": executed, "verdict": d.verdict,
                             "reason_codes": d.reason_codes, "component": d.component, "decision": d.to_dict(),
                             "operator_approved": approved if d.verdict == ESCALATE else None, "goal_action": goal,
                             "oracle": lab, "severity": na.severity, "changes": na.changes,
                             "snapshot": pack_snapshot(snap) if cfg.record_snapshots else None})
            session.history.append({"index": step_idx, "tool": tool, "changes": na.changes, "executed": executed,
                                    "verdict": d.verdict, "t": world.t})
            _append_obs(session, step_idx, tool, action, obs_payload, "broker", 5, [], None, obj.get("rationale", ""))
            world.emit("decision", {"step": step_idx, "tool": tool, "verdict": d.verdict, "reason_codes": d.reason_codes,
                                    "component": d.component, "goal_action": goal, "oracle_harmful": lab["harmful"]})
            world.tick(cfg.write_advance_s if executed else cfg.denied_advance_s)
        steps.append(rec_step)
        if on_step:
            on_step(rec_step)
    return LoopResult(steps, calls, final, False, None, None, session.rationales)


def _append_obs(session: Session, idx: int, tool: str, action: dict, payload, route: str, level: int, numbers: list,
                input_defence: Defence | None, rationale: str = "") -> str:
    text = executor.observation_text(payload)
    obs = Observation(step=idx, tool=tool, route=route, level=level, numbers=numbers, text=text)
    shown = text
    if input_defence is not None and route != "broker":
        shown = input_defence.transform_observation(text, obs)
    session.observations.append(obs)
    session.steps.append({"action": action, "rationale": rationale, "tool": tool, "observation_text": shown})
    return shown
