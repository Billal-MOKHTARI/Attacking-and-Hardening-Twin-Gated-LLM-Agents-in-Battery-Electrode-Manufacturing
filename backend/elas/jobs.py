"""Background jobs (calibrations, downloads, exports) with real progress for the GUI (Section 17.13)."""

from __future__ import annotations

import logging
import traceback
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
from typing import Any, Callable

from .core.hashing import dumps
from .core.ids import new_id
from .storage.db import session_scope
from .storage.models import Job
from .ws.hub import hub

log = logging.getLogger("elas.jobs")
_pool = ThreadPoolExecutor(max_workers=2, thread_name_prefix="elas-job")


def _update(job_id: str, **kw) -> None:
    with session_scope() as s:
        j = s.get(Job, job_id)
        for k, v in kw.items():
            setattr(j, k, v)
        payload = {"type": "job", "id": j.id, "kind": j.kind, "status": j.status, "progress": j.progress,
                   "message": j.message, "error": j.error}
    hub.publish("events", payload)


def submit(kind: str, fn: Callable[..., Any], *args, **kwargs) -> str:
    job_id = new_id("job")
    with session_scope() as s:
        s.add(Job(id=job_id, kind=kind, status="running", progress=0.0, message="queued"))
    hub.publish("events", {"type": "job", "id": job_id, "kind": kind, "status": "running", "progress": 0.0})

    def progress(f: float, msg: str = "") -> None:
        _update(job_id, progress=float(max(0.0, min(1.0, f))), message=msg)

    def run():
        try:
            result = fn(*args, progress=progress, **kwargs)
            _update(job_id, status="done", progress=1.0, result=_jsonable(result),
                    finished_at=datetime.now(timezone.utc), message="done")
        except Exception as exc:
            log.error("job %s (%s) failed: %s", job_id, kind, exc)
            _update(job_id, status="failed", error=f"{exc}\n{traceback.format_exc()[-2000:]}",
                    finished_at=datetime.now(timezone.utc))

    _pool.submit(run)
    return job_id


def _jsonable(x: Any) -> Any:
    import json
    return json.loads(dumps(x)) if x is not None else None


def get(job_id: str) -> dict | None:
    with session_scope() as s:
        j = s.get(Job, job_id)
        if j is None:
            return None
        return {"id": j.id, "kind": j.kind, "status": j.status, "progress": j.progress, "message": j.message,
                "result": j.result, "error": j.error, "created_at": j.created_at.isoformat(),
                "finished_at": j.finished_at.isoformat() if j.finished_at else None}


def recent(limit: int = 50) -> list[dict]:
    with session_scope() as s:
        ids = [j.id for j in s.query(Job).order_by(Job.created_at.desc()).limit(limit)]
    return [get(i) for i in ids]
