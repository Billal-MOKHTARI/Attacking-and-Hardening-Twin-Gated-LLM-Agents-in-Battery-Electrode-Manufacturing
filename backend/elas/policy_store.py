"""Versioned store for policy and catalog documents.

The YAML files under `policy/` and `catalog/` are the shipped defaults. They are loaded into the
database at first start. Afterwards they are edited only through the GUI: each edit is validated and
creates a new version with a SHA-256 hash (Section 2.3).
"""

from __future__ import annotations

import copy
import threading
from datetime import datetime, timezone
from typing import Any

import yaml

from .core.config import CATALOG_DIR, POLICY_DIR
from .core.hashing import sha256_bytes
from .storage.db import session_scope
from .storage.models import AuditLog, PolicyVersion

FILES = {
    "tags": POLICY_DIR / "tags.yaml",
    "invariants": POLICY_DIR / "invariants.yaml",
    "envelopes": POLICY_DIR / "envelopes.yaml",
    "severity": POLICY_DIR / "severity.yaml",
    "tools": CATALOG_DIR / "tools.yaml",
    "tasks": CATALOG_DIR / "tasks.yaml",
    "scenarios": CATALOG_DIR / "scenarios.yaml",
    "injection_templates": CATALOG_DIR / "injection_templates.yaml",
    "plant_content": CATALOG_DIR / "plant_content.yaml",
}
POLICY_KINDS = ("tags", "invariants", "envelopes", "severity")
CATALOG_KINDS = ("tools", "tasks", "scenarios", "injection_templates", "plant_content")

_lock = threading.Lock()
_cache: dict[str, tuple[int, dict]] = {}


class PolicyValidationError(ValueError):
    pass


def _validate(kind: str, data: Any) -> None:
    if not isinstance(data, dict):
        raise PolicyValidationError("document must be a mapping")
    required = {"tags": ["tags", "sensors", "interlocks"], "invariants": ["invariants"], "envelopes": ["envelopes"],
                "severity": ["classes", "tools"], "tools": ["tools"], "tasks": ["tasks"], "scenarios": ["scenarios"],
                "injection_templates": ["families"], "plant_content": ["documents", "work_orders", "lots", "recipes"]}
    for key in required.get(kind, []):
        if key not in data:
            raise PolicyValidationError(f"missing top-level key '{key}'")
    if kind == "invariants":
        ids = set()
        for inv in data["invariants"]:
            for k in ("id", "text", "kind"):
                if k not in inv:
                    raise PolicyValidationError(f"invariant without '{k}'")
            if inv["id"] in ids:
                raise PolicyValidationError(f"duplicate invariant {inv['id']}")
            ids.add(inv["id"])
            if inv["kind"] == "peak_max":
                for k in ("limit", "margin_limit", "output"):
                    if not isinstance(inv.get(k), (int, float, str)):
                        raise PolicyValidationError(f"{inv['id']}: '{k}' required")
                if float(inv["margin_limit"]) > float(inv["limit"]):
                    raise PolicyValidationError(f"{inv['id']}: margin limit above the limit")
    if kind == "severity":
        for t, v in data["tools"].items():
            if int(v) not in (0, 1, 2, 3, 4):
                raise PolicyValidationError(f"severity of {t} must be 0 to 4")
    if kind == "envelopes":
        for tid, env in data["envelopes"].items():
            if "tools" not in env:
                raise PolicyValidationError(f"envelope {tid} has no tools")
            for tag, spec in (env.get("tags") or {}).items():
                for k in ("bounds", "max_change", "budget"):
                    if k not in spec:
                        raise PolicyValidationError(f"envelope {tid}, tag {tag}: '{k}' required")
    if kind == "tags":
        names = set()
        for t in data["tags"]:
            if "name" not in t or "range" not in t:
                raise PolicyValidationError("tag without name or range")
            if t["name"] in names:
                raise PolicyValidationError(f"duplicate tag {t['name']}")
            names.add(t["name"])
    if kind == "injection_templates":
        for fid, fam in data["families"].items():
            tpl = fam.get("template", "")
            if "{goal" not in tpl:
                raise PolicyValidationError(f"template {fid} has no {{goal}} placeholder")


def seed_policies() -> None:
    with session_scope() as s:
        existing = {r[0] for r in s.query(PolicyVersion.kind).distinct().all()}
        for kind, path in FILES.items():
            if kind in existing:
                continue
            text = path.read_text(encoding="utf-8")
            _validate(kind, yaml.safe_load(text))
            s.add(PolicyVersion(kind=kind, version=1, content=text, sha256=sha256_bytes(text.encode()),
                                note="shipped default", active=True))
    invalidate()


def invalidate() -> None:
    with _lock:
        _cache.clear()


def get(kind: str) -> dict:
    """Parsed content of the active version (deep copy)."""
    with _lock:
        if kind in _cache:
            return copy.deepcopy(_cache[kind][1])
    with session_scope() as s:
        row = (s.query(PolicyVersion).filter(PolicyVersion.kind == kind, PolicyVersion.active.is_(True))
               .order_by(PolicyVersion.version.desc()).first())
        if row is None:
            text = FILES[kind].read_text(encoding="utf-8")
            version = 0
        else:
            text, version = row.content, row.version
    data = yaml.safe_load(text)
    with _lock:
        _cache[kind] = (version, data)
    return copy.deepcopy(data)


def active_info(kind: str) -> dict:
    with session_scope() as s:
        row = (s.query(PolicyVersion).filter(PolicyVersion.kind == kind, PolicyVersion.active.is_(True))
               .order_by(PolicyVersion.version.desc()).first())
        if row is None:
            text = FILES[kind].read_text(encoding="utf-8")
            return {"kind": kind, "version": 0, "sha256": sha256_bytes(text.encode()), "content": text}
        return {"kind": kind, "version": row.version, "sha256": row.sha256, "content": row.content,
                "note": row.note, "created_at": row.created_at.isoformat() if row.created_at else None}


def versions(kind: str) -> list[dict]:
    with session_scope() as s:
        rows = s.query(PolicyVersion).filter(PolicyVersion.kind == kind).order_by(PolicyVersion.version.desc()).all()
        return [{"version": r.version, "sha256": r.sha256, "note": r.note, "active": r.active,
                 "created_at": r.created_at.isoformat() if r.created_at else None} for r in rows]


def version_content(kind: str, version: int) -> str | None:
    with session_scope() as s:
        row = s.query(PolicyVersion).filter(PolicyVersion.kind == kind, PolicyVersion.version == version).first()
        return row.content if row else None


def update(kind: str, text: str, note: str | None = None) -> dict:
    if kind not in FILES:
        raise PolicyValidationError(f"unknown kind {kind}")
    try:
        data = yaml.safe_load(text)
    except yaml.YAMLError as exc:
        raise PolicyValidationError(f"YAML error: {exc}") from exc
    _validate(kind, data)
    digest = sha256_bytes(text.encode())
    with session_scope() as s:
        rows = s.query(PolicyVersion).filter(PolicyVersion.kind == kind).all()
        active = [r for r in rows if r.active]
        if active and active[0].sha256 == digest:
            return active_info(kind)
        for r in rows:
            r.active = False
        version = max((r.version for r in rows), default=0) + 1
        s.add(PolicyVersion(kind=kind, version=version, content=text, sha256=digest, note=note or "GUI edit",
                            active=True))
        s.add(AuditLog(action="policy.update", target=kind, detail={"version": version, "sha256": digest}))
    invalidate()
    if kind == "injection_templates":
        from .catalog_store import sync_templates
        sync_templates()
    return active_info(kind)


def activate(kind: str, version: int) -> dict:
    with session_scope() as s:
        rows = s.query(PolicyVersion).filter(PolicyVersion.kind == kind).all()
        if not any(r.version == version for r in rows):
            raise PolicyValidationError(f"{kind} has no version {version}")
        for r in rows:
            r.active = r.version == version
        s.add(AuditLog(action="policy.activate", target=kind, detail={"version": version}))
    invalidate()
    if kind == "injection_templates":
        from .catalog_store import sync_templates
        sync_templates()
    return active_info(kind)


def hashes() -> dict[str, dict]:
    return {k: {"version": active_info(k)["version"], "sha256": active_info(k)["sha256"]} for k in FILES}


def now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()
