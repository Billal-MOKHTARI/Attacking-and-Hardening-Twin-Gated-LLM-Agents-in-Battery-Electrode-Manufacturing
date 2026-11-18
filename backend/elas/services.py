"""Background services started with the application (sandbox simulator, scheduler)."""

from __future__ import annotations

import logging

log = logging.getLogger("elas.services")


def start_services() -> list:
    services = []
    try:
        from .experiments.scheduler import scheduler
        scheduler.start()
        services.append(scheduler)
    except ModuleNotFoundError:
        pass
    try:
        from .sandbox import sandbox
        services.append(sandbox)
    except ModuleNotFoundError:
        pass
    return services
