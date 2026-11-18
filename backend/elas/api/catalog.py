"""Scenarios, tasks, injection templates (approval) and rendered payload previews (Section 11)."""

from __future__ import annotations

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel

from .. import catalog_store, policy_store

router = APIRouter(prefix="/api/catalog", tags=["catalog"])


@router.get("/scenarios")
def scenarios() -> dict:
    return {"scenarios": policy_store.get("scenarios")["scenarios"], "tasks": policy_store.get("tasks")["tasks"]}


@router.get("/tools")
def tools() -> dict:
    return policy_store.get("tools")


@router.get("/templates")
def templates() -> list[dict]:
    return catalog_store.templates()


@router.get("/previews")
def previews() -> list[dict]:
    return catalog_store.preview_all()


class Approval(BaseModel):
    approved: bool


@router.post("/templates/{tid}/approval")
def approval(tid: str, body: Approval) -> dict:
    try:
        return catalog_store.set_approval(tid, body.approved)
    except KeyError:
        raise HTTPException(404, "template not found")


@router.get("/content")
def content() -> dict:
    return policy_store.get("plant_content")
