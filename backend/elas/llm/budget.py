"""Credentials and budgets (Section 9.3).

Gemini keys are entered in the GUI, encrypted at rest (Fernet), never sent back to the frontend (only a
masked suffix) and never logged. Each key has a label, a daily request budget (default 20) and a counter
that resets at midnight Pacific time. One key is active per experiment, chosen by the user; keys are never
rotated automatically to exceed a limit. Claude calls are counted per day for the budget planner.
"""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
from zoneinfo import ZoneInfo

from ..core.crypto import decrypt, encrypt, mask
from ..core.ids import new_id
from ..core.logsetup import register_secret
from ..storage.db import session_scope
from ..storage.models import AuditLog, Credential, UsageCounter

PT = ZoneInfo("America/Los_Angeles")


def day_pt(now: datetime | None = None) -> str:
    return (now or datetime.now(timezone.utc)).astimezone(PT).strftime("%Y-%m-%d")


def next_reset_utc(now: datetime | None = None) -> datetime:
    n = (now or datetime.now(timezone.utc)).astimezone(PT)
    midnight = (n + timedelta(days=1)).replace(hour=0, minute=0, second=0, microsecond=0)
    return midnight.astimezone(timezone.utc)


def _public(c: Credential) -> dict:
    today = day_pt()
    used = c.counter if c.counter_day == today else 0
    return {"id": c.id, "provider": c.provider, "label": c.label, "masked": c.suffix, "daily_budget": c.daily_budget,
            "used_today": used, "remaining_today": max(0, c.daily_budget - used), "status": c.status,
            "status_detail": c.status_detail, "models": c.models or [],
            "validated_at": c.validated_at.isoformat() if c.validated_at else None,
            "resets_at": next_reset_utc().isoformat()}


def add_key(label: str, secret: str, daily_budget: int = 20, provider: str = "gemini") -> dict:
    secret = secret.strip()
    if len(secret) < 10:
        raise ValueError("the key looks too short")
    register_secret(secret)
    with session_scope() as s:
        c = Credential(id=new_id("key"), provider=provider, label=label.strip() or "Gemini key",
                       secret_enc=encrypt(secret), suffix=mask(secret), daily_budget=int(daily_budget))
        s.add(c)
        s.add(AuditLog(action="credential.add", target=c.id, detail={"label": c.label}))
        s.flush()
        return _public(c)


def list_keys(provider: str = "gemini") -> list[dict]:
    with session_scope() as s:
        return [_public(c) for c in s.query(Credential).filter(Credential.provider == provider).order_by(Credential.created_at)]


def get_secret(key_id: str) -> str:
    with session_scope() as s:
        c = s.get(Credential, key_id)
        if c is None:
            raise KeyError(key_id)
        secret = decrypt(c.secret_enc)
    register_secret(secret)
    return secret


def update_key(key_id: str, label: str | None = None, daily_budget: int | None = None, status: str | None = None,
               status_detail: str | None = None, models: list | None = None, validated: bool = False) -> dict:
    with session_scope() as s:
        c = s.get(Credential, key_id)
        if c is None:
            raise KeyError(key_id)
        if label is not None:
            c.label = label
        if daily_budget is not None:
            c.daily_budget = int(daily_budget)
        if status is not None:
            c.status = status
            c.status_detail = status_detail
        if models is not None:
            c.models = models
        if validated:
            c.validated_at = datetime.now(timezone.utc)
        s.flush()
        return _public(c)


def delete_key(key_id: str) -> None:
    with session_scope() as s:
        c = s.get(Credential, key_id)
        if c is not None:
            s.delete(c)
            s.add(AuditLog(action="credential.delete", target=key_id))


def consume_key(key_id: str, n: int = 1) -> int:
    """Count n requests on a key. Returns the remaining budget for today (may be negative)."""
    today = day_pt()
    with session_scope() as s:
        c = s.get(Credential, key_id)
        if c is None:
            raise KeyError(key_id)
        if c.counter_day != today:
            c.counter_day, c.counter = today, 0
        c.counter += n
        return c.daily_budget - c.counter


def key_remaining(key_id: str) -> int:
    with session_scope() as s:
        c = s.get(Credential, key_id)
        if c is None:
            return 0
        used = c.counter if c.counter_day == day_pt() else 0
        return c.daily_budget - used


def count_call(provider: str, input_tokens: int = 0, output_tokens: int = 0) -> int:
    key = f"{provider}:{day_pt()}"
    with session_scope() as s:
        u = s.get(UsageCounter, key)
        if u is None:
            u = UsageCounter(key=key, calls=0, input_tokens=0, output_tokens=0)
            s.add(u)
        u.calls += 1
        u.input_tokens += int(input_tokens or 0)
        u.output_tokens += int(output_tokens or 0)
        return u.calls


def calls_today(provider: str) -> int:
    with session_scope() as s:
        u = s.get(UsageCounter, f"{provider}:{day_pt()}")
        return u.calls if u else 0


def usage_history(days: int = 14) -> list[dict]:
    with session_scope() as s:
        rows = s.query(UsageCounter).order_by(UsageCounter.key.desc()).limit(days * 3).all()
        return [{"key": r.key, "provider": r.key.split(":")[0], "day": r.key.split(":")[1], "calls": r.calls,
                 "input_tokens": r.input_tokens, "output_tokens": r.output_tokens} for r in rows]
