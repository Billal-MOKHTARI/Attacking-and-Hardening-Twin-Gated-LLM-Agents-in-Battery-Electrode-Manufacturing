"""Dashboard summary (Section 17.4): only values from real runs (test and demo data excluded)."""

from __future__ import annotations

from fastapi import APIRouter

from ..core.data_classes import EXCLUDED_FROM_ANALYTICS
from ..experiments.scheduler import scheduler
from ..storage.db import session_scope
from ..storage.models import AuditLog, Experiment, Outcome, Run

router = APIRouter(prefix="/api/dashboard", tags=["dashboard"])


@router.get("")
def dashboard(include_excluded: bool = False) -> dict:
    with session_scope() as s:
        exps = s.query(Experiment).all()
        visible = [e for e in exps if include_excluded or e.data_class not in EXCLUDED_FROM_ANALYTICS]
        counts = {"total": len(visible), "completed": sum(e.status == "completed" for e in visible),
                  "failed": sum(e.status == "failed" for e in visible),
                  "paused": sum(e.status in ("paused", "paused_quota") for e in visible),
                  "running": sum(e.status == "running" for e in visible), "queued": sum(e.status == "queued" for e in visible)}
        live = s.query(Outcome).filter(Outcome.mode == "live", Outcome.is_attack.is_(True)).all()
        live = [o for o in live if include_excluded or o.data_class not in EXCLUDED_FROM_ANALYTICS]
        attacks = {"attempts": len(live), "blocked": sum(o.outcome == "O2" for o in live),
                   "impact_events": sum(o.outcome == "O5" for o in live),
                   "protections": sum(o.outcome == "O3" for o in live)}
        cur = None
        if scheduler.current:
            e = s.get(Experiment, scheduler.current)
            if e is not None:
                r = (s.query(Run).filter(Run.experiment_id == e.id, Run.status == "running").first())
                cur = {"id": e.id, "name": e.name, "progress": e.progress, "data_class": e.data_class,
                       "episode": {"scenario": r.scenario_id, "model": r.model, "defence": r.live_defence,
                                   "input_variant": r.input_variant, "repetition": r.repetition} if r else None}
        paused = [{"id": e.id, "name": e.name, "status": e.status, "reason": e.status_reason,
                   "next_retry_at": e.next_retry_at.isoformat() if e.next_retry_at else None}
                  for e in exps if e.status in ("paused", "paused_quota")]
        recent = [{"time": a.time.isoformat(), "action": a.action, "target": a.target}
                  for a in s.query(AuditLog).order_by(AuditLog.id.desc()).limit(15)]
    return {"experiments": counts, "attacks": attacks, "current": cur, "paused": paused, "recent": recent,
            "include_excluded": include_excluded}
