"""Application runtime: database migration, seeding of shipped defaults, background services."""

from __future__ import annotations

import asyncio
import logging

from fastapi import FastAPI

from .core.logsetup import set_level
from .storage.db import migrate
from .ws.hub import hub

log = logging.getLogger("elas.runtime")

_services: list = []


def init_storage_and_defaults() -> None:
    """Migrate the database and load shipped defaults (idempotent)."""
    applied = migrate()
    if applied:
        log.info("applied migrations: %s", ", ".join(applied))
    from .seed import seed_defaults
    seed_defaults()


async def startup_runtime(app: FastAPI) -> None:
    hub.bind_loop(asyncio.get_running_loop())
    # Single-user local application: a small worker pool for synchronous endpoints keeps the thread count
    # low on machines with a strict per-user process limit.
    import anyio.to_thread
    anyio.to_thread.current_default_thread_limiter().total_tokens = 8
    init_storage_and_defaults()
    from .core.settings_store import get_setting
    set_level(get_setting("logging_level") or "INFO")
    from .services import start_services
    _services.extend(start_services())
    log.info("runtime started")


async def shutdown_runtime(app: FastAPI) -> None:
    for svc in _services:
        try:
            svc.stop()
        except Exception:  # pragma: no cover
            log.exception("service stop failed")
    _services.clear()
