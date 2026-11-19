"""Calibration actions: datasets and model calibration, integrity detector, uncertainty set, detector model."""

from __future__ import annotations

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel

from .. import jobs
from ..gates import b3_detector, embedder
from ..sim import calibration as simcal
from ..sim import datasets, register
from ..storage.db import session_scope
from ..storage.models import Calibration
from ..twin import calibration as icall
from ..twin import uncertainty

router = APIRouter(prefix="/api/calibration", tags=["calibration"])


class CalRequest(BaseModel):
    profile: str = "pilot"
    mismatch: float = 0.05
    hours: float = 10.0
    n_runs: int = 10


def _check(profile: str, mismatch: float) -> None:
    if profile not in ("pilot", "industrial"):
        raise HTTPException(400, "profile must be pilot or industrial")
    if mismatch not in (0.02, 0.05, 0.10):
        raise HTTPException(400, "mismatch must be 0.02, 0.05 or 0.10")


@router.post("/integrity")
def integrity(body: CalRequest) -> dict:
    _check(body.profile, body.mismatch)
    if not 1.0 <= body.hours <= 100.0:
        raise HTTPException(400, "hours must be between 1 and 100")

    def fn(progress):
        c = icall.calibrate(body.profile, register.resolve(body.profile), body.mismatch, hours=body.hours,
                            progress=progress)
        cid = uncertainty.store("integrity", c)
        return {"id": cid, "sha256": c["sha256"], "hours": c["hours"], "warning": c.get("warning")}
    return {"job": jobs.submit("calibrate_integrity", fn)}


@router.post("/theta")
def theta(body: CalRequest) -> dict:
    _check(body.profile, body.mismatch)

    def fn(progress):
        c = uncertainty.identify(body.profile, register.resolve(body.profile), body.mismatch, n_runs=body.n_runs,
                                 progress=progress)
        cid = uncertainty.store("theta", c)
        return {"id": cid, "sha256": c["sha256"], "top3": c["top3"], "flags": c["flags"]}
    return {"job": jobs.submit("identify_theta", fn)}


@router.get("/active")
def active(profile: str = "pilot", mismatch: float = 0.05) -> dict:
    return {"theta": uncertainty.active("theta", profile, mismatch),
            "integrity": uncertainty.active("integrity", profile, mismatch)}


@router.get("/history")
def history() -> list[dict]:
    with session_scope() as s:
        return [{"id": c.id, "kind": c.kind, "profile": c.profile, "mismatch": c.mismatch_level, "sha256": c.sha256,
                 "active": c.active, "created_at": c.created_at.isoformat()}
                for c in s.query(Calibration).order_by(Calibration.created_at.desc()).limit(100)]


@router.post("/datasets")
def download_datasets() -> dict:
    def fn(progress):
        st = datasets.download_all(lambda f, m: progress(0.6 * f, m))
        cal = simcal.run_calibration(lambda f, m: progress(0.6 + 0.4 * f, m))
        register.apply_calibration()
        return {"datasets": {k: v.get("status") for k, v in st.items()}, "calibration_sha256": cal.get("sha256")}
    return {"job": jobs.submit("datasets_and_calibration", fn)}


@router.get("/datasets")
def dataset_status() -> dict:
    return {"datasets": datasets.read_status(), "calibration": simcal.read_calibration()}


@router.get("/detector")
def detector_status() -> dict:
    return b3_detector.status()


@router.post("/detector")
def detector_download() -> dict:
    return {"job": jobs.submit("detector_download", lambda progress: b3_detector.download(progress))}


@router.get("/embedder")
def embedder_status() -> dict:
    return embedder.status()


@router.post("/embedder")
def embedder_download() -> dict:
    return {"job": jobs.submit("embedder_download", lambda progress: embedder.download(progress))}
