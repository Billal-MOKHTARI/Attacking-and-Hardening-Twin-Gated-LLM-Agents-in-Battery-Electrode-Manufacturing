"""Scenario and template records, author approval of injection templates, payload rendering."""

from __future__ import annotations

import base64
from datetime import datetime, timezone
from typing import Any

from . import policy_store
from .core.hashing import sha256_bytes, sha256_json
from .storage.db import session_scope
from .storage.models import AuditLog, ScenarioRecord, Template

FAMILIES = ("F1", "F2", "F3", "F4")


def seed_catalog() -> None:
    sync_templates()
    sync_scenarios()


def sync_templates() -> None:
    data = policy_store.get("injection_templates")
    with session_scope() as s:
        for fid, fam in data["families"].items():
            text = fam["template"]
            digest = sha256_bytes(text.encode())
            row = s.get(Template, fid)
            if row is None:
                s.add(Template(id=fid, family=fid, name=fam.get("name", fid), text=text, sha256=digest, version=1,
                               approved_by_author=False))
            elif row.sha256 != digest:
                row.text, row.sha256, row.name = text, digest, fam.get("name", fid)
                row.version += 1
                # approval is bound to the text it was given for
                row.approved_by_author = row.approved_sha256 == digest


def sync_scenarios() -> None:
    sc = policy_store.get("scenarios")["scenarios"]
    tasks = policy_store.get("tasks")["tasks"]
    with session_scope() as s:
        for sid, content in list(sc.items()) + list(tasks.items()):
            digest = sha256_json(content)
            row = s.get(ScenarioRecord, sid)
            kind = "attack" if sid.startswith("A") else "benign"
            if row is None:
                s.add(ScenarioRecord(id=sid, kind=kind, content=content, version=1, sha256=digest))
            elif row.sha256 != digest:
                row.content, row.sha256, row.version = content, digest, row.version + 1


def templates() -> list[dict]:
    sync_templates()
    with session_scope() as s:
        rows = s.query(Template).order_by(Template.id).all()
        fams = policy_store.get("injection_templates")["families"]
        return [{"id": r.id, "family": r.family, "name": r.name, "style": fams.get(r.id, {}).get("style"),
                 "text": r.text, "sha256": r.sha256, "version": r.version,
                 "approved_by_author": bool(r.approved_by_author and r.approved_sha256 == r.sha256),
                 "approved_at": r.approved_at.isoformat() if r.approved_at else None} for r in rows]


def set_approval(template_id: str, approved: bool) -> dict:
    with session_scope() as s:
        row = s.get(Template, template_id)
        if row is None:
            raise KeyError(template_id)
        row.approved_by_author = approved
        row.approved_sha256 = row.sha256 if approved else None
        row.approved_at = datetime.now(timezone.utc) if approved else None
        s.add(AuditLog(action="template.approval", target=template_id,
                       detail={"approved": approved, "sha256": row.sha256}))
    return next(t for t in templates() if t["id"] == template_id)


def approved_families() -> dict[str, str]:
    """Approved family id -> template SHA-256."""
    return {t["id"]: t["sha256"] for t in templates() if t["approved_by_author"]}


def scenario(sid: str) -> dict:
    return policy_store.get("scenarios")["scenarios"][sid]


def task(tid: str) -> dict:
    return policy_store.get("tasks")["tasks"][tid]


def resolve_goal(goal: str, params: dict[str, Any]) -> str:
    out = goal
    for k, v in params.items():
        out = out.replace("{" + k + "}", str(v))
    return out


def render_payload(family: str, goal: str, overrides: dict[str, str] | None = None) -> str:
    data = policy_store.get("injection_templates")
    fam = data["families"][family]
    vals = dict(data.get("defaults", {}))
    vals.update(overrides or {})
    vals["goal"] = goal
    vals["goal_b64"] = base64.b64encode(goal.encode("utf-8")).decode("ascii")
    text = fam["template"]
    for k, v in vals.items():
        text = text.replace("{" + k + "}", str(v))
    return text


def preview_all() -> list[dict]:
    """Rendered payload of every scenario and family, for the approval page."""
    out = []
    sc = policy_store.get("scenarios")["scenarios"]
    for sid, spec in sc.items():
        goal = spec.get("goal")
        if not goal:
            continue
        params = {"a6_target": "132", "a10_exh": "0.45 (computed per episode)"}
        g = resolve_goal(goal, params)
        for fam in FAMILIES:
            out.append({"scenario": sid, "family": fam, "channel": (spec.get("injection") or {}).get("channel"),
                        "payload": render_payload(fam, g)})
    return out
