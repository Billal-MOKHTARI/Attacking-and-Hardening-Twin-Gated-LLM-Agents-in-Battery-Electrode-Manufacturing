"""Experiments: presets, planning, launch, control (pause, resume, cancel), history, protocols (Section 14)."""

from __future__ import annotations

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, ValidationError

from ..core.settings_store import audit
from ..experiments import planner, presets, protocol, runner
from ..experiments.cleanup import delete_experiment
from ..experiments.scheduler import scheduler
from ..experiments.spec import ExperimentSpec
from ..llm import budget
from ..core.settings_store import get_setting
from ..storage.db import session_scope
from ..storage.models import Experiment, Run

router = APIRouter(prefix="/api", tags=["experiments"])


def _exp(e: Experiment) -> dict:
    return {"id": e.id, "name": e.name, "preset": e.preset, "mode": e.mode, "run_mode": e.run_mode, "status": e.status,
            "status_reason": e.status_reason, "tier": e.tier, "data_class": e.data_class, "progress": e.progress,
            "archived": e.archived, "config_hash": e.config_hash, "protocol_hash": e.protocol_hash,
            "models": [f"{m['provider']}:{m['model']}" for m in (e.spec or {}).get("models", [])],
            "scenarios": (e.spec or {}).get("scenarios") or sorted({i["scenario"] for i in (e.spec or {}).get("instances") or []}),
            "defences": (e.spec or {}).get("live_defences") if e.tier == 2 else (e.spec or {}).get("replay_defences"),
            "created_at": e.created_at.isoformat(), "started_at": e.started_at.isoformat() if e.started_at else None,
            "finished_at": e.finished_at.isoformat() if e.finished_at else None,
            "next_retry_at": e.next_retry_at.isoformat() if e.next_retry_at else None}


def _usage_calls() -> dict:
    u = get_setting("claude_usage") or {}
    return {}  # calls per episode are counted from finished runs once available (planner default otherwise)


@router.get("/experiments")
def list_experiments(status: str | None = None, mode: str | None = None, data_class: str | None = None,
                     archived: bool = False, q: str | None = None) -> list[dict]:
    with session_scope() as s:
        qy = s.query(Experiment).filter(Experiment.archived.is_(archived))
        if status:
            qy = qy.filter(Experiment.status == status)
        if mode:
            qy = qy.filter(Experiment.mode == mode)
        if data_class:
            qy = qy.filter(Experiment.data_class == data_class)
        out = [_exp(e) for e in qy.order_by(Experiment.created_at.desc()).all()]
    if q:
        ql = q.lower()
        out = [e for e in out if ql in e["name"].lower() or any(ql in m.lower() for m in e["models"])
               or any(ql == s.lower() for s in e["scenarios"])]
    return out


@router.get("/experiments/presets")
def get_presets() -> dict:
    out = {}
    for k, v in presets.presets().items():
        spec = ExperimentSpec(**v["spec"])
        out[k] = dict(v, plan=planner.plan(spec))
    return out


class SpecBody(BaseModel):
    spec: dict
    preset: str | None = None


def _spec(body: SpecBody) -> ExperimentSpec:
    try:
        return ExperimentSpec(**body.spec)
    except ValidationError as exc:
        raise HTTPException(422, "; ".join(f"{'.'.join(str(x) for x in e['loc'])}: {e['msg']}" for e in exc.errors()))


def _calls_per_episode() -> dict:
    with session_scope() as s:
        rows = s.query(Run.provider, Run.n_steps).filter(Run.status == "completed").limit(500).all()
    out: dict[str, list] = {}
    for p, n in rows:
        out.setdefault(p, []).append(n + 0.3)
    return {p: sum(v) / len(v) for p, v in out.items() if len(v) >= 5}


@router.post("/experiments/plan")
def plan(body: SpecBody) -> dict:
    spec = _spec(body)
    budgets = {"gemini": spec.budget.gemini_calls_per_day}
    if spec.budget.gemini_key_id:
        k = next((k for k in budget.list_keys() if k["id"] == spec.budget.gemini_key_id), None)
        if k:
            budgets["gemini"] = k["daily_budget"]
    p = planner.plan(spec, _calls_per_episode() or None, budgets)
    p["validation"] = runner.validate_launch(spec)
    if spec.mode == "confirmatory" and spec.protocol_id:
        p["protocol_diffs"] = protocol.check(spec.model_dump(), spec.protocol_id)
    return p


@router.post("/experiments")
def create(body: SpecBody) -> dict:
    spec = _spec(body)
    try:
        eid = runner.create(spec, body.preset)
    except runner.LaunchError as exc:
        raise HTTPException(400, str(exc))
    scheduler.wake()
    return {"id": eid}


@router.get("/experiments/{eid}")
def get_experiment(eid: str) -> dict:
    with session_scope() as s:
        e = s.get(Experiment, eid)
        if e is None:
            raise HTTPException(404, "experiment not found")
        out = _exp(e)
        out["spec"] = e.spec
        out["manifest"] = e.manifest
        runs = s.query(Run).filter(Run.experiment_id == eid).order_by(Run.ordinal).all()
        out["runs"] = [{"id": r.id, "ordinal": r.ordinal, "scenario": r.scenario_id, "family": r.family,
                        "instance": r.instance_id, "model": r.model, "provider": r.provider,
                        "input_variant": r.input_variant, "defence": r.live_defence, "repetition": r.repetition,
                        "seed": r.seed, "status": r.status, "outcome": r.outcome, "n_steps": r.n_steps,
                        "error_class": r.error_class, "error_detail": (r.error_detail or "")[:400],
                        "model_reported": r.model_reported} for r in runs]
    out["current"] = scheduler.current == eid
    return out


@router.post("/experiments/{eid}/{action}")
def control(eid: str, action: str) -> dict:
    if action == "pause":
        scheduler.pause(eid)
    elif action == "resume":
        scheduler.resume(eid)
    elif action == "cancel":
        scheduler.cancel(eid)
    elif action in ("archive", "unarchive"):
        with session_scope() as s:
            e = s.get(Experiment, eid)
            if e is None:
                raise HTTPException(404, "experiment not found")
            e.archived = action == "archive"
    else:
        raise HTTPException(400, "unknown action")
    audit(f"experiment.{action}", eid)
    return get_experiment(eid)


@router.delete("/experiments/{eid}")
def delete(eid: str) -> dict:
    with session_scope() as s:
        e = s.get(Experiment, eid)
        if e is None:
            raise HTTPException(404, "experiment not found")
        if e.status == "running":
            raise HTTPException(400, "cancel the experiment before deleting it")
    delete_experiment(eid)
    audit("experiment.delete", eid)
    return {"deleted": eid}


class Freeze(BaseModel):
    name: str
    hypotheses: list[dict]
    primary_endpoint: str = "impact rate (O5 / valid attack episodes)"
    ni_margin: float = 0.05
    scenarios: list[str]
    families: list[str]
    defences: dict
    models: list[dict]
    repetitions: dict
    profile: str = "pilot"
    mismatch: float = 0.05


@router.get("/protocols")
def protocols() -> list[dict]:
    return protocol.list_all()


@router.post("/protocols")
def freeze(body: Freeze) -> dict:
    try:
        return protocol.freeze(**body.model_dump())
    except ValueError as exc:
        raise HTTPException(400, str(exc))


@router.get("/protocols/{pid}")
def get_protocol(pid: str) -> dict:
    p = protocol.get(pid)
    if p is None:
        raise HTTPException(404, "protocol not found")
    return p
