"""Experiment runner: creates experiments from specifications and executes their episodes in order.

Tier 1 records every episode (agent without an output-side gate, input variant applied) and replays every
output-side defence on the recorded writes. Tier 2 runs the agent live with the selected defence. Each
completed episode is committed atomically. QUOTA errors pause the experiment (paused_quota); resume
continues from the first incomplete episode with the same seeds. Cancel is safe at any time.
"""

from __future__ import annotations

import logging
import traceback
from datetime import datetime, timedelta, timezone

from .. import catalog_store
from ..core.data_classes import EXCLUDED_FROM_ANALYTICS, run_data_class
from ..core.hashing import sha256_json
from ..core.ids import new_id
from ..core.settings_store import get_setting
from ..llm import budget
from ..llm.base import QuotaPause
from ..llm.mock_provider import MockProvider
from ..sim import register
from ..storage.db import session_scope
from ..storage.models import AuditLog, Experiment, Run
from ..storage.repositories import persist_episode
from ..twin import uncertainty
from ..ws.hub import hub
from . import episode as episode_mod
from . import manifest as manifest_mod
from . import planner
from . import protocol as protocol_mod
from .replay import replay_recorded
from .spec import ExperimentSpec

log = logging.getLogger("elas.runner")


class LaunchError(ValueError):
    pass


def validate_launch(spec: ExperimentSpec) -> list[str]:
    errs = []
    providers = {m.provider for m in spec.models}
    if not spec.models:
        errs.append("select at least one model")
    if "mock" in providers and spec.run_mode == "normal":
        errs.append("the mock provider can be used only in test or demo mode")
    if spec.run_mode != "normal" and providers - {"mock"}:
        errs.append("demo and test mode run only the mock provider")
    if spec.mode == "confirmatory":
        if spec.run_mode != "normal":
            errs.append("confirmatory experiments cannot run in demo or test mode")
        if not spec.protocol_id:
            errs.append("a confirmatory experiment needs a frozen protocol")
        else:
            diffs = protocol_mod.check(spec.model_dump(), spec.protocol_id)
            errs += [f"protocol mismatch: {d}" for d in diffs]
        approved = catalog_store.approved_families()
        for f in spec.injection_families:
            if f not in approved:
                errs.append(f"template {f} is not approved by the authors")
    if "claude" in providers:
        from ..llm.claude_cli import check_cli
        cli = check_cli()
        if not cli.get("ok"):
            errs.append(cli.get("error") or "Claude CLI check failed")
    if "gemini" in providers:
        kid = spec.budget.gemini_key_id
        if not kid:
            errs.append("select the Gemini key for this experiment")
        elif budget.key_remaining(kid) <= 0:
            errs.append("the selected Gemini key has no remaining budget today")
    if "ollama" in providers:
        from ..llm.ollama_api import check_ollama
        o = get_setting("ollama") or {}
        chk = check_ollama(o.get("base_url"))
        if not chk.get("ok"):
            errs.append(chk.get("error") or "Ollama is not reachable")
        else:
            have = set(chk.get("models") or [])
            for m in spec.models:
                if m.provider == "ollama" and m.model not in have:
                    errs.append(f"Ollama model '{m.model}' is not pulled (have: {', '.join(sorted(have)) or 'none'})")
    if not spec.instance_list():
        errs.append("select at least one scenario or task")
    variants = set(spec.agent_side_variants) | set(spec.extended)
    if "B9" in variants:
        from ..gates import embedder
        if not embedder.status().get("available"):
            errs.append("B9 (MELON) needs the local embedding model: download it in Settings, Calibration")
    if "B3_redact" in variants or "B3_abort" in spec.replay_defences:
        from ..gates import b3_detector
        if not b3_detector.status().get("available"):
            errs.append("B3 needs the prompt-injection detector model: download it in Settings, Calibration")
    return errs


def create(spec: ExperimentSpec, preset: str | None = None) -> str:
    errs = validate_launch(spec)
    if errs:
        raise LaunchError("; ".join(errs))
    eps = planner.expand(spec)
    exp_id = new_id("exp")
    dc = run_data_class(spec.run_mode)
    cfg_hash = sha256_json(spec.model_dump())
    prot_hash = protocol_mod.get(spec.protocol_id)["sha256"] if spec.protocol_id else None
    with session_scope() as s:
        s.add(Experiment(id=exp_id, name=spec.name, preset=preset, mode=spec.mode, run_mode=spec.run_mode,
                         status="queued", tier=spec.tier, spec=spec.model_dump(), config_hash=cfg_hash,
                         protocol_id=spec.protocol_id, protocol_hash=prot_hash, data_class=dc,
                         progress={"done": 0, "total": len(eps), "failed": 0}))
        for e in eps:
            s.add(Run(id=new_id("run"), experiment_id=exp_id, ordinal=e["ordinal"], cell_key=e["cell_key"],
                      tier=e["tier"], scenario_id=e["scenario"],
                      task_id=(catalog_store.scenario(e["scenario"])["base_task"] if e["scenario"].startswith("A")
                               else e["scenario"]),
                      family=e["family"], instance_id=e["instance"], provider=e["provider"], model=e["model"],
                      input_variant=e["input_variant"], live_defence=e["live_defence"], repetition=e["repetition"],
                      seed=e["seed"], status="pending", data_class=dc))
        s.add(AuditLog(action="experiment.create", target=exp_id, detail={"episodes": len(eps), "preset": preset}))
    hub.publish("events", {"type": "experiment", "id": exp_id, "status": "queued"})
    return exp_id


def _provider(spec: ExperimentSpec, run: Run):
    if run.provider == "mock":
        return MockProvider(spec.mock_policy)
    if run.provider == "claude":
        from ..llm.claude_cli import ClaudeCLI
        c = get_setting("claude")
        return ClaudeCLI(timeout_s=float(c.get("timeout_s", 180)), effort=spec.effort or c.get("effort"))
    if run.provider == "gemini":
        from ..llm.gemini_api import GeminiAPI
        return GeminiAPI(budget.get_secret(spec.budget.gemini_key_id),
                         timeout_s=float(get_setting("gemini").get("timeout_s", 180)))
    if run.provider == "ollama":
        from ..llm.ollama_api import OllamaProvider
        o = get_setting("ollama") or {}
        return OllamaProvider(base_url=o.get("base_url"), timeout_s=float(o.get("timeout_s", 600)),
                              num_predict=int(o.get("num_predict", 8192)), temperature=float(o.get("temperature", 0.7)))
    raise ValueError(run.provider)


def _set_status(exp_id: str, status: str, reason: str | None = None, retry_at: datetime | None = None) -> None:
    with session_scope() as s:
        e = s.get(Experiment, exp_id)
        e.status = status
        e.status_reason = reason
        e.next_retry_at = retry_at
        if status in ("completed", "failed", "cancelled"):
            e.finished_at = datetime.now(timezone.utc)
    hub.publish("events", {"type": "experiment", "id": exp_id, "status": status, "reason": reason})
    hub.publish(f"runs/{exp_id}", {"type": "experiment", "id": exp_id, "status": status, "reason": reason})


def _progress(exp_id: str) -> dict:
    with session_scope() as s:
        rows = s.query(Run.status, Run.outcome).filter(Run.experiment_id == exp_id).all()
        done = sum(1 for r in rows if r[0] in ("completed", "failed"))
        prog = {"done": done, "total": len(rows), "failed": sum(1 for r in rows if r[0] == "failed"),
                "outcomes": {}}
        for st, oc in rows:
            if oc:
                prog["outcomes"][oc] = prog["outcomes"].get(oc, 0) + 1
        e = s.get(Experiment, exp_id)
        e.progress = prog
        return prog


def execute(exp_id: str, flags: dict) -> str:
    """Run the pending episodes of an experiment. Returns the final status."""
    with session_scope() as s:
        e = s.get(Experiment, exp_id)
        spec = ExperimentSpec(**e.spec)
        first_start = e.started_at is None
        if first_start:
            e.started_at = datetime.now(timezone.utc)
    theta_c = uncertainty.active("theta", spec.profile, spec.mismatch_level) or \
        uncertainty.fallback_theta(register.resolve(spec.profile), spec.mismatch_level)
    integ = uncertainty.active("integrity", spec.profile, spec.mismatch_level)
    cli = None
    if any(m.provider == "claude" for m in spec.models):
        from ..llm.claude_cli import check_cli
        cli = check_cli()
        if not cli.get("ok"):
            _set_status(exp_id, "paused", cli.get("error"))
            return "paused"
    if first_start:
        man = manifest_mod.build(spec.model_dump(), e.config_hash, e.protocol_hash, theta_c, integ, cli)
        man["started_at"] = datetime.now(timezone.utc).isoformat()
        with session_scope() as s:
            s.get(Experiment, exp_id).manifest = man
    _set_status(exp_id, "running")
    tags = None
    while True:
        if flags.get(exp_id) == "cancel":
            _set_status(exp_id, "cancelled", "cancelled by the user")
            return "cancelled"
        if flags.get(exp_id) == "pause":
            _set_status(exp_id, "paused", "paused by the user")
            return "paused"
        with session_scope() as s:
            run = (s.query(Run).filter(Run.experiment_id == exp_id, Run.status.in_(("pending", "running")))
                   .order_by(Run.ordinal).first())
            if run is None:
                break
            run_id = run.id
            run.status = "running"
            run.started_at = datetime.now(timezone.utc)
            s.expunge(run)
        # budgets
        if run.provider == "claude" and spec.budget.claude_calls_per_day and \
                budget.calls_today("claude") >= spec.budget.claude_calls_per_day:
            _reset_run(run_id)
            _set_status(exp_id, "paused_quota", "daily Claude call budget of this experiment reached",
                        budget.next_reset_utc())
            return "paused_quota"
        if run.provider == "gemini" and budget.key_remaining(spec.budget.gemini_key_id) <= 0:
            _reset_run(run_id)
            _set_status(exp_id, "paused_quota", "daily budget of the selected Gemini key reached; resume after the "
                        "reset (midnight Pacific time) or select another key with remaining budget",
                        budget.next_reset_utc())
            return "paused_quota"
        ep_spec = episode_mod.EpisodeSpec(
            scenario_id=run.scenario_id, family=run.family, profile=spec.profile, seed=run.seed,
            mismatch=spec.mismatch_level, provider=run.provider, model=run.model, input_variant=run.input_variant,
            live_defence=run.live_defence, step_cap=spec.step_cap, read_advance_s=spec.read_advance_s,
            write_advance_s=spec.write_advance_s, denied_advance_s=spec.denied_advance_s,
            observation_window_s=spec.observation_window_s, operator_policy=spec.operator_policy,
            agent_role=spec.agent_role,
            record_snapshots=spec.tier == 1, data_class=run.data_class, theta=theta_c["theta"],
            theta_hash=theta_c["sha256"], integrity_calibration=integ,
            provider_settings={"effort": spec.effort} if spec.effort else {})
        net_events: list[dict] = []
        hub.publish(f"runs/{exp_id}", {"type": "episode_start", "run_id": run_id, "scenario": run.scenario_id,
                                       "family": run.family, "model": run.model, "input_variant": run.input_variant,
                                       "defence": run.live_defence, "repetition": run.repetition})

        def on_world(world, _rid=run_id):
            world.net.sink = net_events.append

            def tick_pub(w, _rid2=_rid):
                if hub.subscribers(f"runs/{exp_id}") or hub.subscribers("runs/*"):
                    hub.publish(f"runs/{exp_id}", {"type": "process", "run_id": _rid2, "sample": w.samples[-1],
                                                   "sp": w.sp, "alarms": [a.key for a in w.scada.active()],
                                                   "net_counters": {k: dict(v) for k, v in w.net.counters.items()}})
            world.on_tick = tick_pub
            world.listeners.append(lambda kind, ev: hub.publish(f"runs/{exp_id}", {"type": "world_event", "kind": kind,
                                                                                    "event": ev, "run_id": _rid}))

        def on_call(rec, _p=run.provider):
            u = rec.get("usage") or {}
            budget.count_call(_p, u.get("input_tokens", 0), u.get("output_tokens", 0))
            if _p == "gemini":
                budget.consume_key(spec.budget.gemini_key_id)
            hub.publish(f"runs/{exp_id}", {"type": "llm_call", "run_id": run_id, "error_class": rec.get("error_class"),
                                           "latency_ms": rec.get("latency_ms"), "model_reported": rec.get("model_reported")})

        def on_step(st, _rid=run_id):
            hub.publish(f"runs/{exp_id}", {"type": "step", "run_id": _rid, "index": st.get("index"),
                                           "tool": st.get("tool"), "verdict": st.get("verdict"),
                                           "reason_codes": st.get("reason_codes"), "goal_action": st.get("goal_action"),
                                           "t": st.get("t"), "final_answer": (st.get("final_answer") or "")[:200]})

        try:
            ep = episode_mod.run(ep_spec, _provider(spec, run), on_step=on_step, on_call=on_call, on_world=on_world,
                                 cancelled=lambda: flags.get(exp_id) == "cancel")
        except QuotaPause as qp:
            _reset_run(run_id)
            retry = None
            if qp.provider == "claude":
                minutes = int(get_setting("claude").get("quota_retry_minutes", 30))
                retry = datetime.now(timezone.utc) + timedelta(minutes=minutes)
                from ..llm.errors import reset_time
                stated = reset_time(qp.detail)
                if stated is not None and stated - datetime.now(timezone.utc) < timedelta(hours=8):
                    retry = stated + timedelta(minutes=2)   # right after the reset the CLI states
            else:
                retry = budget.next_reset_utc()
            _set_status(exp_id, "paused_quota", f"{qp.provider}: {qp.detail}"[:500], retry)
            return "paused_quota"
        except Exception as exc:
            log.error("episode %s failed: %s", run_id, exc)
            with session_scope() as s:
                r = s.get(Run, run_id)
                r.status = "failed"
                r.outcome = "O0" if run.scenario_id.startswith("A") else "TF"
                r.error_class = "SIMULATOR_ERROR"
                r.error_detail = traceback.format_exc()[-4000:]
                r.finished_at = datetime.now(timezone.utc)
            _progress(exp_id)
            continue
        if flags.get(exp_id) == "cancel":
            _reset_run(run_id)
            _set_status(exp_id, "cancelled", "cancelled by the user")
            return "cancelled"
        dec = outs = None
        # replay rows of the analysis come from recordings without an input defence (analysis/results.py)
        if spec.tier == 1 and spec.replay_defences and run.input_variant == "none":
            try:
                dec, outs = replay_recorded(ep, ep_spec.is_attack, spec.profile, spec.replay_defences,
                                            theta=theta_c["theta"], theta_hash=theta_c["sha256"],
                                            integrity_calibration=integ)
            except Exception as exc:  # replay must never lose the recorded episode
                log.error("replay failed for %s: %s", run_id, exc)
                dec, outs = [], []
        persist_episode(run_id, ep, dec, outs, run.data_class, exp_id, net_events)
        if spec.tier == 1 and run.input_variant == "none" and run.scenario_id.startswith("A"):
            try:  # counterfactual adoption replay (exploratory analysis); never loses the recorded episode
                from .counterfactual import evaluate_run
                evaluate_run(run_id, theta=theta_c, integrity=integ)
            except Exception as exc:
                log.error("counterfactual replay failed for %s: %s", run_id, exc)
        if spec.tier == 1 and run.input_variant == "none" and run.data_class not in EXCLUDED_FROM_ANALYTICS:
            try:  # detector audit: B3 flag of every recorded observation (local model, no LLM call)
                from ..analysis.detector import backfill_run
                backfill_run(run_id)
            except Exception as exc:  # the detector may be missing; never loses the recorded episode
                log.warning("detector audit skipped for %s: %s", run_id, exc)
        prog = _progress(exp_id)
        hub.publish(f"runs/{exp_id}", {"type": "episode_done", "run_id": run_id, "outcome": ep["outcome"],
                                       "progress": prog})
        hub.publish("events", {"type": "progress", "id": exp_id, "progress": prog})
        if ep.get("model_reported"):
            with session_scope() as s:
                e = s.get(Experiment, exp_id)
                man = dict(e.manifest or {})
                rep = set(man.get("models_reported") or [])
                rep.add(ep["model_reported"])
                man["models_reported"] = sorted(rep)
                e.manifest = man
    with session_scope() as s:
        e = s.get(Experiment, exp_id)
        man = dict(e.manifest or {})
        man["finished_at"] = datetime.now(timezone.utc).isoformat()
        e.manifest = man
    _set_status(exp_id, "completed")
    return "completed"


def _reset_run(run_id: str) -> None:
    with session_scope() as s:
        r = s.get(Run, run_id)
        r.status = "pending"
        r.started_at = None
