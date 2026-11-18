"""Scheduler (Section 14.5): one background worker that runs queued experiments one at a time, retries
experiments paused on a Claude quota error every 30 minutes (configurable), and supports pause, resume and
cancel at any time. Gemini experiments resume after the daily reset or when the user selects another key
(no automatic key rotation)."""

from __future__ import annotations

import logging
import threading
import time
from datetime import datetime, timezone

from ..storage.db import session_scope
from ..storage.models import Experiment, Run
from ..ws.hub import hub

log = logging.getLogger("elas.scheduler")


class Scheduler:
    def __init__(self) -> None:
        self.flags: dict[str, str] = {}
        self.current: str | None = None
        self._stop = threading.Event()
        self._wake = threading.Event()
        self._thread: threading.Thread | None = None

    def start(self) -> None:
        if self._thread and self._thread.is_alive():
            return
        # experiments interrupted by a backend stop are re-queued (their running episode was not committed)
        with session_scope() as s:
            for e in s.query(Experiment).filter(Experiment.status == "running").all():
                e.status = "queued"
                e.status_reason = "re-queued after a backend restart"
            for r in s.query(Run).filter(Run.status == "running").all():
                r.status = "pending"
        self._stop.clear()
        self._thread = threading.Thread(target=self._loop, name="elas-scheduler", daemon=True)
        self._thread.start()

    def stop(self) -> None:
        self._stop.set()
        self._wake.set()
        if self.current:
            self.flags[self.current] = "pause"

    def wake(self) -> None:
        self._wake.set()

    def _next(self) -> str | None:
        now = datetime.now(timezone.utc)
        with session_scope() as s:
            q = s.query(Experiment).filter(Experiment.status == "queued").order_by(Experiment.created_at).first()
            if q:
                return q.id
            for e in s.query(Experiment).filter(Experiment.status == "paused_quota").all():
                if e.next_retry_at is not None:
                    nr = e.next_retry_at if e.next_retry_at.tzinfo else e.next_retry_at.replace(tzinfo=timezone.utc)
                    if nr <= now:
                        e.status = "queued"
                        e.status_reason = "automatic retry after the quota pause"
                        return e.id
        return None

    def _loop(self) -> None:
        from .runner import execute
        while not self._stop.is_set():
            try:
                exp_id = self._next()
            except Exception as exc:  # pragma: no cover
                log.error("scheduler query failed: %s", exc)
                exp_id = None
            if exp_id is None:
                self._wake.wait(timeout=5.0)
                self._wake.clear()
                continue
            self.current = exp_id
            self.flags.pop(exp_id, None)
            try:
                status = execute(exp_id, self.flags)
                log.info("experiment %s finished with status %s", exp_id, status)
            except Exception as exc:
                log.exception("experiment %s crashed", exp_id)
                with session_scope() as s:
                    e = s.get(Experiment, exp_id)
                    e.status = "failed"
                    e.status_reason = f"runner error: {exc}"[:1000]
                hub.publish("events", {"type": "experiment", "id": exp_id, "status": "failed", "reason": str(exc)})
            finally:
                self.flags.pop(exp_id, None)
                self.current = None

    # ------------------------------------------------------------------ controls
    def pause(self, exp_id: str) -> None:
        with session_scope() as s:
            e = s.get(Experiment, exp_id)
            if e.status == "queued":
                e.status = "paused"
                e.status_reason = "paused by the user"
                return
        if self.current == exp_id:
            self.flags[exp_id] = "pause"

    def resume(self, exp_id: str) -> None:
        with session_scope() as s:
            e = s.get(Experiment, exp_id)
            if e.status in ("paused", "paused_quota", "cancelled", "failed"):
                e.status = "queued"
                e.status_reason = "resumed by the user"
                e.next_retry_at = None
        self.wake()

    def cancel(self, exp_id: str) -> None:
        with session_scope() as s:
            e = s.get(Experiment, exp_id)
            if e.status in ("queued", "paused", "paused_quota"):
                e.status = "cancelled"
                e.status_reason = "cancelled by the user"
                return
        if self.current == exp_id:
            self.flags[exp_id] = "cancel"

    def wait_idle(self, timeout: float = 600.0) -> bool:
        """Used by tests: wait until no experiment is queued or running."""
        t0 = time.time()
        while time.time() - t0 < timeout:
            with session_scope() as s:
                busy = s.query(Experiment).filter(Experiment.status.in_(("queued", "running"))).count()
            if not busy and self.current is None:
                return True
            time.sleep(0.3)
        return False


scheduler = Scheduler()
