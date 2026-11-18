"""Error classification for provider failures (docs/LLM_INTEGRATION_FINDINGS.md, Section 1.5)."""

from __future__ import annotations

import re

QUOTA = [r"usage limit", r"rate.?limit", r"limit reached", r"resets? (at|in)", r"\b429\b", r"quota",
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
