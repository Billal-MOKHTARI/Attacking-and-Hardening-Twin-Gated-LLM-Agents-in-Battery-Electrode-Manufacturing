"""Policy documents (invariants, envelopes, severity, tags) and catalog documents, versioned GUI editing."""

from __future__ import annotations

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel

from .. import policy_store

router = APIRouter(prefix="/api/policy", tags=["policy"])


@router.get("")
def kinds() -> dict:
    return {"kinds": list(policy_store.FILES), "policy": list(policy_store.POLICY_KINDS),
            "catalog": list(policy_store.CATALOG_KINDS), "hashes": policy_store.hashes()}


@router.get("/{kind}")
def get_kind(kind: str) -> dict:
    if kind not in policy_store.FILES:
        raise HTTPException(404, "unknown kind")
    return {"active": policy_store.active_info(kind), "versions": policy_store.versions(kind),
            "parsed": policy_store.get(kind)}


@router.get("/{kind}/{version}")
def get_version(kind: str, version: int) -> dict:
    c = policy_store.version_content(kind, version)
    if c is None:
        raise HTTPException(404, "version not found")
    return {"kind": kind, "version": version, "content": c}


class Update(BaseModel):
    content: str
    note: str | None = None


@router.put("/{kind}")
def update(kind: str, body: Update) -> dict:
    try:
        return policy_store.update(kind, body.content, body.note)
    except policy_store.PolicyValidationError as exc:
        raise HTTPException(400, str(exc))


@router.post("/{kind}/activate/{version}")
def activate(kind: str, version: int) -> dict:
    try:
        return policy_store.activate(kind, version)
    except policy_store.PolicyValidationError as exc:
        raise HTTPException(400, str(exc))
