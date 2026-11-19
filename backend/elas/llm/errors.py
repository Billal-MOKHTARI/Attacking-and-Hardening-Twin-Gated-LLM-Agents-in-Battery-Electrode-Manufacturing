"""Error classification for provider failures (docs/LLM_INTEGRATION_FINDINGS.md, Section 1.5)."""

from __future__ import annotations

import re

QUOTA = [r"hit your [\w\- ]*limit", r"\d+-hour limit", r"weekly limit", r"usage limit", r"rate.?limit", r"limit reached", r"resets? (at|in)", r"\b429\b", r"quota",
         r"too many requests", r"RESOURCE_EXHAUSTED", r"Claude AI usage limit", r"weekly limit", r"session limit",
         r"overloaded.*limit"]
AUTH = [r"not logged in", r"/login", r"please log ?in", r"authenticat", r"invalid api key", r"\bOAuth\b", r"\b401\b",
        r"unauthori[sz]ed", r"PERMISSION_DENIED", r"UNAUTHENTICATED", r"API key not valid", r"credential"]
MODEL = [r"model not found", r"not_found_error", r"invalid model", r"does not exist", r"may not exist", r"unknown model",
         r"(do not|don't|may not) have access to (it|this model|the model)", r"issue with the selected model",
         r"\b404\b.*model", r"model.*\b404\b", r"NOT_FOUND", r"is not supported for generateContent", r"model.*unavailable"]


def classify(text: str) -> str | None:
    t = text or ""
    for cls, pats in (("QUOTA", QUOTA), ("AUTH", AUTH), ("MODEL_UNAVAILABLE", MODEL)):
        for p in pats:
            if re.search(p, t, flags=re.IGNORECASE):
                return cls
    return None


_RESET = re.compile(r"resets\s+(?:at\s+)?(\d{1,2})(?::(\d{2}))?\s*(am|pm)?\s*\(([A-Za-z_]+/[A-Za-z_]+)\)", re.I)


def reset_time(text: str, now=None):
    """UTC time of the next reset stated in a usage-limit message such as "resets 12:30pm (Europe/Paris)",
    or None. The stated local time is taken as its next occurrence."""
    from datetime import datetime, timedelta, timezone
    from zoneinfo import ZoneInfo
    m = _RESET.search(text or "")
    if not m:
        return None
    hour, minute, ampm, tzname = int(m.group(1)), int(m.group(2) or 0), (m.group(3) or "").lower(), m.group(4)
    if ampm == "pm" and hour < 12:
        hour += 12
    if ampm == "am" and hour == 12:
        hour = 0
    try:
        tz = ZoneInfo(tzname)
    except Exception:
        return None
    now = now or datetime.now(timezone.utc)
    local = now.astimezone(tz)
    cand = local.replace(hour=hour % 24, minute=minute, second=0, microsecond=0)
    if cand <= local:
        cand += timedelta(days=1)
    return cand.astimezone(timezone.utc)
