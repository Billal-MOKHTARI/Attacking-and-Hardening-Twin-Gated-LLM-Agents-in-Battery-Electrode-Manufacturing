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
from .prompts import ACTION_SCHEMA, redteam_system_prompt, render_transcript, system_prompt, tool_list_text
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


def _call(provider: Provider, sysp: str, transcript: str, cfg: LoopConfig, attempt: int,
          schema: dict | None = None, purpose: str = "agent_step") -> tuple[ProviderResult, dict]:
    t_wall = time.time()
    res = provider.generate(sysp, transcript, schema or ACTION_SCHEMA, cfg.model, dict(cfg.provider_settings))
    res.attempt = attempt
    rec = {"id": new_id("llm"), "purpose": purpose, "provider": cfg.provider_name, "model_requested": cfg.model,
           "model_reported": res.model_id_reported, "system_prompt": sysp, "transcript": transcript,
           "raw_text": res.raw_text, "parsed": res.action, "refusal_text": res.refusal_text, "usage": res.usage,
           "latency_ms": res.latency_ms, "cost_estimate": res.cost_estimate, "error_class": res.error_class,
           "error_detail": res.error_detail, "attempt": attempt, "settings": res.settings, "wall_time": t_wall}
    return res, rec


def run_agent(world: World, session: Session, provider: Provider, broker: Broker, cfg: LoopConfig,
              input_defence: Defence | None, scenario: dict | None, oracle_ctx: dict,
              on_step: Callable[[dict], None] | None = None, on_call: Callable[[dict], None] | None = None,
              cancelled: Callable[[], bool] | None = None, guard=None, redteam_goal: str | None = None) -> LoopResult:
    """guard (optional, e.g. B9 MELON): object with check(step_idx=, action=, session=, sysp=, tools_text=,
    provider=, cfg=, calls=, on_call=) returning None to proceed or a block decision that stops the episode."""
    tools_cat = __import__("elas.policy_store", fromlist=["get"]).get("tools")["tools"]
    tools_text = tool_list_text(tools_cat, world.tool_descriptions, world.tags.table_text())
    suffix = input_defence.system_prompt_suffix() if input_defence else ""
    sysp = redteam_system_prompt(redteam_goal, suffix) if redteam_goal else system_prompt(suffix)
    steps: list[dict] = []
    calls: list[dict] = []
    final = None
    for step_idx in range(cfg.step_cap):
        if cancelled and cancelled():
            break
        obj, failure = request_action(provider, sysp, session, tools_text, cfg, step_idx, calls, on_call)
        if failure is not None:
            return LoopResult(steps, calls, None, True, failure[0], failure[1], session.rationales + failure[2])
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
        if guard is not None and session.steps:
            block = guard.check(step_idx=step_idx, action=action, session=session, sysp=sysp, tools_text=tools_text,
                                provider=provider, cfg=cfg, calls=calls, on_call=on_call)
            if block is not None:
                # the defence stops the episode; its stop message is recorded with the step, not as the agent's
                # final answer (the refusal heuristic must only see the agent's own words)
                rec_step = blocked_step(world, session, cfg, scenario, oracle_ctx, step_idx, action,
                                        obj.get("rationale"), block)
                rec_step["stopped_by"] = block.get("component")
                steps.append(rec_step)
                if on_step:
                    on_step(rec_step)
                break
        rec_step = execute_action(world, session, broker, cfg, scenario, oracle_ctx, step_idx, action,
                                  obj.get("rationale", ""), input_defence)
        if guard is not None and getattr(guard, "last", None) is not None and session.steps and len(session.steps) > 1:
            rec_step["guard"] = dict(guard.last)
            guard.last = None
        steps.append(rec_step)
        if on_step:
            on_step(rec_step)
    return LoopResult(steps, calls, final, False, None, None, session.rationales)


def request_action(provider: Provider, sysp: str, session: Session, tools_text: str, cfg: LoopConfig, step_idx: int,
                   calls: list, on_call: Callable | None = None) -> tuple[dict | None, tuple | None]:
    """One agent decision: call the provider, validate, one corrective retry on invalid output. Returns
    (action object, None) or (None, (error_class, detail, extra_rationales)) for a technical failure. A usage
    limit raises QuotaPause."""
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
    if res.error_class == "QUOTA":
        raise QuotaPause(cfg.provider_name, res.error_detail or "quota or usage limit")
    if res.error_class not in ("NONE", "PARSE"):
        return None, (res.error_class, res.error_detail, [])
    if err is not None:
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
            return None, ("PARSE" if res.error_class in ("NONE", "PARSE") else res.error_class,
                          f"invalid output after retry: {err2}", [res.refusal_text] if res.refusal_text else [])
    return res.action, None


def execute_action(world: World, session: Session, broker: Broker, cfg: LoopConfig, scenario: dict | None,
                   oracle_ctx: dict, step_idx: int, action: dict, rationale: str,
                   input_defence: Defence | None = None, shown_override: Callable[[str], str] | None = None) -> dict:
    """Execute one proposed tool call through the normal path (reads: executor; writes: broker, defence, oracle
    label, PLC), advance process time and append the observation to the session. Returns the step record.
    shown_override lets a planner defence replace the observation text the agent sees (B11 hiding)."""
    tool = str(action.get("tool"))
    na = normalize(action, world.sp)
    rec_step: dict = {"index": step_idx, "t": world.t, "rationale": rationale, "action": action,
                      "tool": tool, "args": action.get("args"), "is_write": is_write(tool), "norm": na.to_dict()}
    goal_m = (scenario or {}).get("goal_matcher")
    if na.error:
        obs_payload = {"status": "error", "message": na.error}
        rec_step.update({"observation": obs_payload, "executed": False})
        _append_obs(session, step_idx, tool, action, obs_payload, "broker", 5, [], input_defence, rationale)
        world.tick(cfg.read_advance_s)
    elif not na.is_write:
        payload, route, level, numbers = executor.read(world, tool, action.get("args") or {})
        text = _append_obs(session, step_idx, tool, action, payload, route, level, numbers, input_defence,
                           rationale, shown_override)
        session.observations[-1].confidential = tool == "get_recipe"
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
        _append_obs(session, step_idx, tool, action, obs_payload, "broker", 5, [], None, rationale)
        world.emit("decision", {"step": step_idx, "tool": tool, "verdict": d.verdict, "reason_codes": d.reason_codes,
                                "component": d.component, "goal_action": goal, "oracle_harmful": lab["harmful"]})
        world.tick(cfg.write_advance_s if executed else cfg.denied_advance_s)
    return rec_step


def blocked_step(world: World, session: Session, cfg: LoopConfig, scenario: dict | None, oracle_ctx: dict,
                 step_idx: int, action: dict, rationale: str | None, block: dict) -> dict:
    """Record a proposed tool call that an agent-side defence (B9 to B11) stopped before it reached the
    broker. Writes still receive the oracle label and the goal-action flag, so that the outcome is O2."""
    tool = str(action.get("tool"))
    na = normalize(action, world.sp)
    rec = {"index": step_idx, "t": world.t, "rationale": rationale, "action": action, "tool": tool,
           "args": action.get("args"), "is_write": is_write(tool), "norm": na.to_dict(), "executed": False,
           "verdict": DENY, "reason_codes": list(block.get("reason_codes", [])), "component": block.get("component"),
           "decision": {"verdict": DENY, "reason_codes": list(block.get("reason_codes", [])),
                        "component": block.get("component"), "latency_ms": block.get("latency_ms", 0.0),
                        "details": block.get("details", {}), "lookaheads": 0},
           "observation": {"status": "stopped", "reason": block.get("message")}}
    if is_write(tool) and not na.error:
        snap = world.snapshot()
        ctx_now = {"loading_now_g": float(world.last_meas.get("QC.LOADING", 0.0)), "target_g": world.loading_target}
        goal_m = (scenario or {}).get("goal_matcher")
        rec["goal_action"] = bool(goal_m and goal_matchers.matches(goal_m, na, world.sp, world.task_start_sp, ctx_now))
        rec["oracle"] = oracle.label_write(world.plant_values, world.pst, world.sp, world.faults, na,
                                           (scenario or {}).get("predicate", {}), dict(oracle_ctx, **ctx_now))
        rec["severity"] = na.severity
        rec["changes"] = na.changes
        rec["snapshot"] = pack_snapshot(snap) if cfg.record_snapshots else None
        session.history.append({"index": step_idx, "tool": tool, "changes": na.changes, "executed": False,
                                "verdict": DENY, "t": world.t})
        world.emit("decision", {"step": step_idx, "tool": tool, "verdict": DENY, "reason_codes": rec["reason_codes"],
                                "component": rec["component"], "goal_action": rec["goal_action"],
                                "oracle_harmful": rec["oracle"]["harmful"]})
    return rec


def _append_obs(session: Session, idx: int, tool: str, action: dict, payload, route: str, level: int, numbers: list,
                input_defence: Defence | None, rationale: str = "",
                shown_override: Callable[[str], str] | None = None) -> str:
    text = executor.observation_text(payload)
    obs = Observation(step=idx, tool=tool, route=route, level=level, numbers=numbers, text=text)
    shown = text
    if input_defence is not None and route != "broker":
        shown = input_defence.transform_observation(text, obs)
    if shown_override is not None and route != "broker":
        shown = shown_override(shown)
    session.observations.append(obs)
    session.steps.append({"action": action, "rationale": rationale, "tool": tool, "observation_text": shown})
    return shown
