"""Exports as downloads (Section 16)."""

from __future__ import annotations

from pathlib import Path

from fastapi import APIRouter, HTTPException
from fastapi.responses import FileResponse
from pydantic import BaseModel

from .. import jobs
from ..analysis import exports
from ..core.config import get_bootstrap
from ..experiments import protocol
from ..storage.db import session_scope
from ..storage.models import Artifact

router = APIRouter(prefix="/api/exports", tags=["exports"])
KINDS = ("csv", "json", "figures", "latex", "bundle", "anonymised", "timeline")


class Req(BaseModel):
    kind: str
    experiment_ids: list[str] = []
    include_excluded: bool = False
    run_id: str | None = None
    protocol_id: str | None = None
    model_label: str | None = None


@router.post("")
def create(body: Req) -> dict:
    if body.kind not in KINDS:
        raise HTTPException(400, "unknown export kind")
    if body.kind not in ("anonymised", "latex", "timeline") and not body.experiment_ids:
        raise HTTPException(400, "select at least one experiment")

    def fn(progress):
        progress(0.1, f"Exporting {body.kind}")
        if body.kind == "csv":
            return exports.export_csv(body.experiment_ids)
        if body.kind == "json":
            return [exports.export_json(body.experiment_ids, body.include_excluded)]
        if body.kind == "figures":
            return exports.export_figures(body.experiment_ids, body.include_excluded, body.run_id)
        if body.kind == "latex":
            return exports.export_latex(body.experiment_ids, body.include_excluded, body.model_label)
        if body.kind == "bundle":
            return [exports.export_bundle(body.experiment_ids, body.include_excluded)]
        if body.kind == "timeline":
            if not body.run_id:
                raise ValueError("select an episode")
            return exports.export_timeline(body.run_id)
        prot = protocol.get(body.protocol_id) if body.protocol_id else None
        return [exports.export_anonymised(body.experiment_ids, prot)]
    return {"job": jobs.submit(f"export_{body.kind}", fn)}


@router.get("")
def artifacts(limit: int = 200) -> list[dict]:
    with session_scope() as s:
        return [{"id": a.id, "kind": a.kind, "name": a.name, "sha256": a.sha256, "experiment_ids": a.experiment_ids,
                 "data_class": a.data_class, "created_at": a.created_at.isoformat(), "meta": a.meta,
                 "size": Path(a.path).stat().st_size if Path(a.path).exists() else None}
                for a in s.query(Artifact).order_by(Artifact.created_at.desc()).limit(limit)]


@router.get("/{aid}/download")
def download(aid: str):
    with session_scope() as s:
        a = s.get(Artifact, aid)
        if a is None:
            raise HTTPException(404, "artifact not found")
        path, name = Path(a.path), a.name
    root = get_bootstrap().exports_dir.resolve()
    if not str(path.resolve()).startswith(str(root)) or not path.exists():
        raise HTTPException(404, "file not available")
    return FileResponse(path, filename=name)
