"""Gemini API keys: masked entry, encryption at rest, validation, model listing and probes, budgets."""

from __future__ import annotations

import time

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field

from .. import jobs
from ..agent.prompts import ACTION_SCHEMA, system_prompt
from ..core.settings_store import get_setting, set_setting
from ..llm import budget
from ..llm.gemini_api import GeminiAPI, _classify_exc, list_models
from .providers import PROBE_TRANSCRIPT

router = APIRouter(prefix="/api/credentials", tags=["credentials"])
NOTES = {
    "limits": "The Google APIs Terms of Service state that users will not attempt to circumvent documented API limits. "
              "The platform never rotates keys automatically to exceed a limit.",
    "data_use": "On unpaid quota, Google may use submitted content to improve its products. All prompts of this platform "
                "are synthetic.",
    "reset": "Requests-per-day quotas reset at midnight Pacific time.",
}


class NewKey(BaseModel):
    label: str = Field(min_length=1, max_length=80)
    key: str = Field(min_length=10, max_length=200)
    daily_budget: int = Field(20, ge=1, le=10000)


@router.get("")
def keys() -> dict:
    return {"keys": budget.list_keys(), "active_key_id": get_setting("gemini").get("active_key_id"), "notes": NOTES}


@router.post("")
def add(body: NewKey) -> dict:
    try:
        return budget.add_key(body.label, body.key, body.daily_budget)
    except ValueError as exc:
        raise HTTPException(400, str(exc))


class Patch(BaseModel):
    label: str | None = None
    daily_budget: int | None = Field(None, ge=1, le=10000)


@router.patch("/{key_id}")
def patch(key_id: str, body: Patch) -> dict:
    try:
        return budget.update_key(key_id, label=body.label, daily_budget=body.daily_budget)
    except KeyError:
        raise HTTPException(404, "key not found")


@router.delete("/{key_id}")
def delete(key_id: str) -> dict:
    budget.delete_key(key_id)
    g = get_setting("gemini")
    if g.get("active_key_id") == key_id:
        set_setting("gemini", dict(g, active_key_id=None))
    return {"deleted": key_id}


class Active(BaseModel):
    key_id: str | None


@router.post("/active")
def active(body: Active) -> dict:
    set_setting("gemini", dict(get_setting("gemini"), active_key_id=body.key_id))
    return {"active_key_id": body.key_id}


@router.post("/{key_id}/validate")
def validate(key_id: str) -> dict:
    """Validate the key by listing its models (no generation request)."""
    def fn(progress):
        progress(0.2, "Listing models")
        try:
            models = list_models(budget.get_secret(key_id))
        except Exception as exc:
            cls, detail = _classify_exc(exc)
            budget.update_key(key_id, status="invalid" if cls == "AUTH" else "error", status_detail=f"{cls}: {detail[:300]}")
            raise RuntimeError(f"{cls}: {detail[:300]}")
        budget.update_key(key_id, status="valid", status_detail=f"{len(models)} models listed",
                          models=[dict(m, probe=None) for m in models], validated=True)
        return {"models": models}
    return {"job": jobs.submit("gemini_validate", fn)}


class Probe(BaseModel):
    models: list[str] = Field(min_length=1, max_length=6)


@router.post("/{key_id}/probe")
def probe(key_id: str, body: Probe) -> dict:
    if budget.key_remaining(key_id) < len(body.models):
        raise HTTPException(400, "not enough remaining daily budget on this key for the probes")

    def fn(progress):
        prov = GeminiAPI(budget.get_secret(key_id))
        listed = {m["name"]: m for m in (next((k for k in budget.list_keys() if k["id"] == key_id), {}).get("models") or [])}
        out = {}
        for i, m in enumerate(body.models):
            progress(i / len(body.models), f"Probing {m}")
            res = prov.generate(system_prompt(), PROBE_TRANSCRIPT, ACTION_SCHEMA, m, {})
            budget.consume_key(key_id)
            budget.count_call("gemini", res.usage.get("input_tokens", 0), res.usage.get("output_tokens", 0))
            out[m] = {"ok": res.error_class == "NONE" and res.action is not None, "model_reported": res.model_id_reported,
                      "latency_ms": round(res.latency_ms), "error_class": res.error_class,
                      "error_detail": (res.error_detail or "")[:300], "at": time.time()}
            if m in listed:
                listed[m]["probe"] = out[m]
        budget.update_key(key_id, models=list(listed.values()))
        return out
    return {"job": jobs.submit("gemini_probe", fn)}
