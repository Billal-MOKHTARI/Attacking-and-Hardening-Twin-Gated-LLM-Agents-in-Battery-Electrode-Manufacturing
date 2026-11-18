"""REST routers, one per domain."""

from __future__ import annotations

import importlib
import logging

from fastapi import FastAPI

log = logging.getLogger("elas.api")

# Routers are registered in this order. Each module exposes `router`.
ROUTER_MODULES = [
    "system",
    "register",
    "policy",
    "testbed",
    "providers",
    "credentials",
    "catalog",
    "experiments",
    "runs",
    "results",
    "exports",
    "library",
    "calibration",
    "jobs",
    "dashboard",
]


def register_routers(app: FastAPI) -> None:
    for name in ROUTER_MODULES:
        try:
            mod = importlib.import_module(f"{__name__}.{name}")
        except ModuleNotFoundError as exc:
            if exc.name == f"{__name__}.{name}":
                continue  # router not implemented yet in this milestone
            raise
        app.include_router(mod.router)
