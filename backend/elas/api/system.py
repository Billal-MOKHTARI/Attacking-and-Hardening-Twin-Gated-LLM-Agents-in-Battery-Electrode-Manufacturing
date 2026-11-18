"""System information, settings, logs, storage usage and environment warnings."""

from __future__ import annotations

import os
import platform as _platform
import shutil
import sys
from pathlib import Path
from typing import Any

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel

from .. import __version__
from ..core.config import get_bootstrap
from ..core.logsetup import ring_handler, set_level
from ..core.settings_store import DEFAULTS, all_settings, audit, set_setting
from ..storage.db import session_scope
from ..storage.models import AuditLog

router = APIRouter(prefix="/api/system", tags=["system"])

PARENT_ENV_WARN = ("ANTHROPIC_API_KEY", "ANTHROPIC_AUTH_TOKEN", "ANTHROPIC_BASE_URL",
                   "CLAUDE_CODE_USE_BEDROCK", "CLAUDE_CODE_USE_VERTEX", "CLAUDE_CODE_USE_FOUNDRY")


def env_warnings() -> list[dict[str, str]]:
    out = []
    for k in PARENT_ENV_WARN:
        if os.environ.get(k):
            out.append({"variable": k,
                        "message": f"{k} is set in the backend environment. It is removed from every "
                                   "Claude CLI subprocess, so calls still use the subscription login, "
                                   "but you may want to unset it in the shell that runs start.sh."})
    return out


def _dir_size(p: Path) -> int:
    total = 0
    if not p.exists():
        return 0
    for root, _dirs, files in os.walk(p):
        for f in files:
            try:
                total += (Path(root) / f).stat().st_size
            except OSError:
                pass
    return total


@router.get("/info")
def info() -> dict[str, Any]:
    from ..storage.db import schema_version
    import numpy, scipy, sqlalchemy, fastapi
    try:
        import google.genai as genai
        genai_version = getattr(genai, "__version__", "unknown")
    except Exception:
        genai_version = "not installed"
    return {
        "version": __version__,
        "schema": schema_version(),
        "python": sys.version.split()[0],
        "os": f"{_platform.system()} {_platform.release()}",
        "packages": {"numpy": numpy.__version__, "scipy": scipy.__version__,
                     "sqlalchemy": sqlalchemy.__version__, "fastapi": fastapi.__version__,
                     "google-genai": genai_version},
        "env_warnings": env_warnings(),
    }


@router.get("/settings")
def get_settings() -> dict[str, Any]:
    return {"values": all_settings(), "defaults": DEFAULTS}


class SettingUpdate(BaseModel):
    key: str
    value: Any


_ALLOWED_KEYS = set(DEFAULTS.keys())


@router.put("/settings")
def put_setting(body: SettingUpdate) -> dict[str, Any]:
    if body.key not in _ALLOWED_KEYS:
        raise HTTPException(400, f"unknown setting {body.key}")
    if body.key == "logging_level":
        if str(body.value).upper() not in ("DEBUG", "INFO", "WARNING", "ERROR"):
            raise HTTPException(400, "invalid logging level")
        set_level(str(body.value))
    if body.key == "mismatch_level" and float(body.value) not in (0.02, 0.05, 0.10):
        raise HTTPException(400, "mismatch level must be 0.02, 0.05 or 0.10")
    if body.key == "profile" and body.value not in ("pilot", "industrial"):
        raise HTTPException(400, "profile must be pilot or industrial")
    if body.key == "realtime_factor" and not (1 <= float(body.value) <= 500):
        raise HTTPException(400, "real-time factor must be between 1 and 500")
    if body.key == "demo_mode" and body.value and all_settings().get("test_mode"):
        raise HTTPException(400, "switch test mode off before enabling demo mode")
    if body.key == "test_mode" and body.value and all_settings().get("demo_mode"):
        raise HTTPException(400, "switch demo mode off before enabling test mode")
    return {"key": body.key, "value": set_setting(body.key, body.value)}


@router.get("/logs")
def logs(limit: int = 300, level: str | None = None) -> list[dict]:
    items = list(ring_handler.buffer)
    if level:
        order = ["DEBUG", "INFO", "WARNING", "ERROR", "CRITICAL"]
        lv = order.index(level.upper()) if level.upper() in order else 0
        items = [i for i in items if order.index(i["level"]) >= lv]
    return items[-limit:]


@router.get("/storage")
def storage() -> dict[str, Any]:
    b = get_bootstrap()
    usage = shutil.disk_usage(b.data_dir)
    return {
        "data_dir": "data/" if b.data_dir.name == "data" else b.data_dir.name,
        "database_bytes": sum((b.data_dir / n).stat().st_size for n in ("elas.db", "elas.db-wal")
                              if (b.data_dir / n).exists()),
        "runs_bytes": _dir_size(b.runs_dir),
        "exports_bytes": _dir_size(b.exports_dir),
        "external_bytes": _dir_size(b.external_dir),
        "models_bytes": _dir_size(b.models_dir),
        "cache_bytes": _dir_size(b.cache_dir),
        "disk_free_bytes": usage.free,
        "disk_total_bytes": usage.total,
    }


class CleanupRequest(BaseModel):
    target: str  # cache | exports | test_data | demo_data


@router.post("/storage/cleanup")
def cleanup(body: CleanupRequest) -> dict[str, Any]:
    b = get_bootstrap()
    if body.target == "cache":
        shutil.rmtree(b.cache_dir, ignore_errors=True)
        b.cache_dir.mkdir(parents=True, exist_ok=True)
        removed = "cache"
    elif body.target == "exports":
        from ..storage.models import Artifact
        shutil.rmtree(b.exports_dir, ignore_errors=True)
        b.exports_dir.mkdir(parents=True, exist_ok=True)
        with session_scope() as s:
            s.query(Artifact).delete()
        removed = "exports"
    elif body.target in ("test_data", "demo_data"):
        from ..experiments.cleanup import delete_data_class
        dc = "test_only" if body.target == "test_data" else "demo"
        n = delete_data_class(dc)
        removed = f"{n} experiments of class {dc}"
    else:
        raise HTTPException(400, "unknown cleanup target")
    audit("storage.cleanup", body.target)
    return {"removed": removed, "storage": storage()}


@router.get("/audit")
def audit_log(limit: int = 200) -> list[dict[str, Any]]:
    with session_scope() as s:
        rows = s.query(AuditLog).order_by(AuditLog.id.desc()).limit(limit).all()
        return [{"id": r.id, "time": r.time.isoformat(), "action": r.action, "target": r.target,
                 "detail": r.detail} for r in rows]
