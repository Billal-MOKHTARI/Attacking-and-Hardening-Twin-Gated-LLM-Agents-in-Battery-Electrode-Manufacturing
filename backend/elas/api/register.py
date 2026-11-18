"""Assumption register: search, history, versioned edits, CSV and LaTeX export (Section 4.1)."""

from __future__ import annotations

from fastapi import APIRouter, HTTPException
from fastapi.responses import PlainTextResponse
from pydantic import BaseModel

from ..sim import register
from ..sim.calibration import read_calibration
from ..sim.datasets import read_status

router = APIRouter(prefix="/api/register", tags=["register"])


@router.get("")
def records(profile: str | None = None, q: str | None = None, history: bool = False) -> dict:
    recs = register.list_records(profile=profile, include_history=history, query=q)
    return {"records": recs, "hash": register.register_hash(profile), "count": len(recs)}


@router.get("/history/{pid}")
def history(pid: str) -> list[dict]:
    return register.history(pid)


class Edit(BaseModel):
    profile: str = "all"
    value: float
    note: str | None = None
    source_type: str | None = None
    source_id: str | None = None


@router.put("/{pid}")
def edit(pid: str, body: Edit) -> dict:
    if body.source_type and body.source_type not in ("measured_pilot", "documented_parameter", "literature_parameter",
                                                     "derived", "assumption"):
        raise HTTPException(400, "invalid source type")
    try:
        return register.edit(pid, body.profile, body.value, body.note, body.source_type, body.source_id)
    except KeyError as exc:
        raise HTTPException(404, str(exc))


@router.get("/export.csv", response_class=PlainTextResponse)
def export_csv(profile: str | None = None):
    return PlainTextResponse(register.export_csv(profile), media_type="text/csv",
                             headers={"Content-Disposition": 'attachment; filename="assumption_register.csv"'})


@router.get("/export.tex", response_class=PlainTextResponse)
def export_tex(profile: str = "pilot"):
    return PlainTextResponse(register.export_latex(profile), media_type="text/plain",
                             headers={"Content-Disposition": 'attachment; filename="assumption_register.tex"'})


@router.get("/calibration")
def calibration() -> dict:
    return {"calibration": read_calibration(), "datasets": read_status()}
