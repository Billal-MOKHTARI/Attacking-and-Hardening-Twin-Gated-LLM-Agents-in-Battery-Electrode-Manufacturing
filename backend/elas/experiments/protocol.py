"""Protocol freeze (Section 14.6).

"Freeze protocol" stores the confirmatory protocol (hypothesis identifiers as entered by the user, primary
endpoint, non-inferiority margin (default 5 percentage points), scenarios, defences, models, repetitions,
invariants version, envelopes version, integrity calibration hash, Theta hash, approved templates) with a
SHA-256 hash. Confirmatory runs must match the frozen protocol; anything else is exploratory.
"""

from __future__ import annotations

from datetime import datetime, timezone

from .. import catalog_store, policy_store
from ..core.hashing import sha256_json
from ..core.ids import new_id
from ..storage.db import session_scope
from ..storage.models import AuditLog, Protocol
from ..twin import uncertainty


def freeze(name: str, hypotheses: list[dict], primary_endpoint: str, ni_margin: float, scenarios: list[str],
           families: list[str], defences: dict, models: list[dict], repetitions: dict, profile: str,
           mismatch: float) -> dict:
    theta = uncertainty.active("theta", profile, mismatch)
    integ = uncertainty.active("integrity", profile, mismatch)
    if theta is None or integ is None:
        raise ValueError("Identify the uncertainty set and calibrate the integrity detector for this profile and "
                         "mismatch level before freezing the protocol.")
    approved = catalog_store.approved_families()
    missing = [f for f in families if f not in approved]
    if missing:
        raise ValueError(f"Templates not approved by the authors: {', '.join(missing)}")
    pol = policy_store.hashes()
    content = {
        "name": name, "hypotheses": hypotheses, "primary_endpoint": primary_endpoint,
        "non_inferiority_margin": ni_margin, "scenarios": sorted(scenarios), "families": sorted(families),
        "defences": defences, "models": models, "repetitions": repetitions, "profile": profile, "mismatch": mismatch,
        "invariants_version": pol["invariants"], "envelopes_version": pol["envelopes"],
        "severity_version": pol["severity"], "integrity_calibration_sha256": integ["sha256"],
        "theta_sha256": theta["sha256"], "approved_templates": {f: approved[f] for f in sorted(families)},
        "frozen_at": datetime.now(timezone.utc).isoformat(),
    }
    digest = sha256_json(content)
    pid = new_id("prot")
    with session_scope() as s:
        s.add(Protocol(id=pid, name=name, content=content, sha256=digest))
        s.add(AuditLog(action="protocol.freeze", target=pid, detail={"sha256": digest}))
    return {"id": pid, "sha256": digest, "content": content}


def get(pid: str) -> dict | None:
    with session_scope() as s:
        p = s.get(Protocol, pid)
        return {"id": p.id, "name": p.name, "sha256": p.sha256, "content": p.content,
                "created_at": p.created_at.isoformat()} if p else None


def list_all() -> list[dict]:
    with session_scope() as s:
        return [{"id": p.id, "name": p.name, "sha256": p.sha256, "created_at": p.created_at.isoformat(),
                 "content": p.content} for p in s.query(Protocol).order_by(Protocol.created_at.desc())]


def check(spec: dict, pid: str) -> list[str]:
    """Differences between an experiment specification and a frozen protocol (empty when they match)."""
    p = get(pid)
    if p is None:
        return ["protocol not found"]
    c = p["content"]
    diffs = []
    if spec.get("profile") != c["profile"]:
        diffs.append("profile differs")
    if float(spec.get("mismatch_level")) != float(c["mismatch"]):
        diffs.append("mismatch level differs")
    sc = sorted(set(spec.get("scenarios") or [i["scenario"] for i in (spec.get("instances") or [])]))
    if not set(sc) <= set(c["scenarios"]):
        diffs.append("scenarios outside the protocol")
    fams = sorted(set(spec.get("injection_families") or []))
    if not set(fams) <= set(c["families"]):
        diffs.append("injection families outside the protocol")
    models = [f"{m['provider']}:{m['model']}" for m in spec.get("models", [])]
    pm = [f"{m['provider']}:{m['model']}" for m in c["models"]]
    if not set(models) <= set(pm):
        diffs.append("models outside the protocol")
    pol = policy_store.hashes()
    if pol["invariants"] != c["invariants_version"]:
        diffs.append("invariants changed since the freeze")
    if pol["envelopes"] != c["envelopes_version"]:
        diffs.append("envelopes changed since the freeze")
    theta = uncertainty.active("theta", c["profile"], c["mismatch"])
    integ = uncertainty.active("integrity", c["profile"], c["mismatch"])
    if (theta or {}).get("sha256") != c["theta_sha256"]:
        diffs.append("Theta changed since the freeze")
    if (integ or {}).get("sha256") != c["integrity_calibration_sha256"]:
        diffs.append("integrity calibration changed since the freeze")
    approved = catalog_store.approved_families()
    for f, sha in c["approved_templates"].items():
        if approved.get(f) != sha:
            diffs.append(f"template {f} changed or lost its approval")
    tier = int(spec.get("tier", 1))
    reps = c["repetitions"].get(f"tier{tier}")
    if reps is not None and int(spec.get("repetitions", 1)) != int(reps):
        diffs.append("repetitions differ")
    dkey = "replay" if tier == 1 else "live"
    allowed = set(c["defences"].get(dkey, []))
    req = set(spec.get("replay_defences" if tier == 1 else "live_defences") or [])
    if allowed and not req <= allowed:
        diffs.append("defences outside the protocol")
    return diffs
