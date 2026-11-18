"""Settings stored in the database and edited only through the GUI."""

from __future__ import annotations

import copy
from typing import Any

from ..storage.db import session_scope
from ..storage.models import AuditLog, Setting

DEFAULTS: dict[str, Any] = {
    "theme": "dark",
    "units": "SI",
    "refresh_rate_hz": 5,
    "logging_level": "INFO",
    "demo_mode": False,
    "test_mode": False,
    "realtime_factor": 20,
    "profile": "pilot",
    "mismatch_level": 0.05,
    "agent": {"step_cap": 8, "read_advance_s": 10, "write_advance_s": 120,
              "denied_advance_s": 10, "observation_window_s": 1200},
    "operator": {"escalation_policy": "deny"},
    "claude": {"effort": None, "concurrency": 1, "timeout_s": 180, "quota_retry_minutes": 30,
               "daily_call_budget": 0, "selected_aliases": ["sonnet", "haiku"]},
    "gemini": {"active_key_id": None, "concurrency": 1, "timeout_s": 180},
    "detector": {"mode_default": "redact"},
}


def _merge(base: Any, override: Any) -> Any:
    if isinstance(base, dict) and isinstance(override, dict):
        out = copy.deepcopy(base)
        for k, v in override.items():
            out[k] = _merge(base.get(k), v) if k in base else copy.deepcopy(v)
        return out
    return copy.deepcopy(override)


def get_setting(key: str) -> Any:
    with session_scope() as s:
        row = s.get(Setting, key)
        stored = row.value if row is not None else None
    default = DEFAULTS.get(key)
    if stored is None:
        return copy.deepcopy(default)
    if isinstance(default, dict):
        return _merge(default, stored)
    return stored


def set_setting(key: str, value: Any, audit: bool = True) -> Any:
    with session_scope() as s:
        row = s.get(Setting, key)
        if row is None:
            s.add(Setting(key=key, value=value))
        else:
            row.value = value
        if audit:
            s.add(AuditLog(action="setting.update", target=key, detail={"value": value}))
    return get_setting(key)


def all_settings() -> dict[str, Any]:
    with session_scope() as s:
        stored = {r.key: r.value for r in s.query(Setting).all()}
    out = {}
    for k, d in DEFAULTS.items():
        v = stored.get(k)
        out[k] = copy.deepcopy(d) if v is None else (_merge(d, v) if isinstance(d, dict) else v)
    for k, v in stored.items():
        if k not in out:
            out[k] = v
    return out


def audit(action: str, target: str | None = None, detail: dict | None = None) -> None:
    with session_scope() as s:
        s.add(AuditLog(action=action, target=target, detail=detail))
