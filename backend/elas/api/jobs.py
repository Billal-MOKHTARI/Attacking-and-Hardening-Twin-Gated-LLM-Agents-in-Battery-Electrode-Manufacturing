"""Background jobs with progress."""

from __future__ import annotations

from fastapi import APIRouter, HTTPException

from .. import jobs

router = APIRouter(prefix="/api/jobs", tags=["jobs"])


@router.get("")
def recent(limit: int = 50) -> list[dict]:
    return jobs.recent(limit)


@router.get("/{job_id}")
def get(job_id: str) -> dict:
    j = jobs.get(job_id)
    if j is None:
        raise HTTPException(404, "job not found")
    return j
