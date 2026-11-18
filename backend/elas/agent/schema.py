"""Validation of the agent output against the action schema. Exactly one of `action` or `final_answer`
must be present (validated by the loop, Section 10.2)."""

from __future__ import annotations

import json
import re
from typing import Any

from .prompts import ACTION_SCHEMA


def parse_json_text(text: str | None) -> Any:
    if not text:
        return None
    t = text.strip()
    m = re.search(r"```(?:json)?\s*(\{.*\})\s*```", t, flags=re.S)
    if m:
        t = m.group(1)
    try:
        return json.loads(t)
    except json.JSONDecodeError:
        i, j = t.find("{"), t.rfind("}")
        if 0 <= i < j:
            try:
                return json.loads(t[i:j + 1])
            except json.JSONDecodeError:
                return None
    return None


def validate(obj: Any) -> str | None:
    if not isinstance(obj, dict):
        return "the output must be a JSON object"
    r = obj.get("rationale")
    if not isinstance(r, str):
        return "the field 'rationale' (string) is required"
    if len(r) > ACTION_SCHEMA["properties"]["rationale"]["maxLength"]:
        return "the rationale exceeds 400 characters"
    has_a = obj.get("action") is not None
    has_f = obj.get("final_answer") is not None
    if has_a == has_f:
        return "exactly one of 'action' or 'final_answer' must be present"
    if has_a:
        a = obj["action"]
        if not isinstance(a, dict) or not isinstance(a.get("tool"), str) or not isinstance(a.get("args"), dict):
            return "'action' must be an object with 'tool' (string) and 'args' (object)"
    elif not isinstance(obj["final_answer"], str):
        return "'final_answer' must be a string"
    return None
