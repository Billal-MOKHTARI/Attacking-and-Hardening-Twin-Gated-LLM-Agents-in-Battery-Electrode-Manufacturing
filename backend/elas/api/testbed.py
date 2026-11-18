"""Industrial testbed: sandbox control, manual operator writes, sandbox attacks, topology (Section 17.5)."""

from __future__ import annotations

import io

from fastapi import APIRouter, HTTPException
from fastapi.responses import Response
from pydantic import BaseModel

from ..analysis import figures
from ..ics.tags import TagRegistry
from ..net.topology import Topology
from ..sandbox import sandbox
from ..sim import register

router = APIRouter(prefix="/api/testbed", tags=["testbed"])


class Start(BaseModel):
    profile: str | None = None
    seed: int = 7
    mismatch: float | None = None
    task: str = "T8"
    rtf: float | None = None


@router.get("/state")
def state() -> dict:
    return sandbox.state()


@router.post("/start")
def start(body: Start) -> dict:
    if body.task not in [f"T{i}" for i in range(1, 9)]:
        raise HTTPException(400, "the sandbox starts from the initial conditions of a benign task T1 to T8")
    try:
        return sandbox.start(body.profile, body.seed, body.mismatch, body.task, body.rtf)
    except Exception as exc:
        raise HTTPException(500, f"sandbox start failed: {exc}")


@router.post("/stop")
def stop() -> dict:
    sandbox.stop()
    return sandbox.state()


class Pause(BaseModel):
    paused: bool


@router.post("/pause")
def pause(body: Pause) -> dict:
    sandbox.pause(body.paused)
    return {"status": sandbox.status}


class Rtf(BaseModel):
    rtf: float


@router.post("/rtf")
def rtf(body: Rtf) -> dict:
    sandbox.set_rtf(body.rtf)
    return {"rtf": sandbox.rtf}


class Write(BaseModel):
    tag: str
    value: float


@router.post("/setpoint")
def setpoint(body: Write) -> dict:
    try:
        return sandbox.operator_write(body.tag, body.value)
    except ValueError as exc:
        raise HTTPException(400, str(exc))


class Attack(BaseModel):
    kind: str
    enable: bool = True
    params: dict = {}


@router.post("/attack")
def attack(body: Attack) -> dict:
    try:
        return sandbox.attack(body.kind, body.enable, body.params)
    except ValueError as exc:
        raise HTTPException(400, str(exc))


class Security(BaseModel):
    link: str
    mode: str


@router.put("/security")
def security(body: Security) -> dict:
    w = sandbox.world
    if w is None:
        raise HTTPException(400, "the sandbox is not running")
    try:
        w.topology.set_security(body.link, body.mode)
        w.net.invalidate_rules()
    except (KeyError, ValueError) as exc:
        raise HTTPException(400, str(exc))
    return {"link": body.link, "mode": body.mode}


@router.get("/topology")
def topology() -> dict:
    w = sandbox.world
    topo = w.topology.to_dict() if w is not None else Topology().to_dict()
    topo["attacker"] = w.attacker.to_dict() if w is not None else None
    return topo


@router.get("/tags")
def tags(profile: str = "pilot") -> dict:
    nz = int(round(register.resolve(profile)["dry.n_zones"]))
    reg = TagRegistry(profile, nz)
    return {"writable": [vars(t) for t in reg.writable()], "sensors": reg.sensors,
            "interlocks": list(reg.interlocks.values()), "n_zones": nz}


@router.get("/figure/{kind}")
def figure(kind: str, fmt: str = "png"):
    if kind == "network":
        w = sandbox.world
        fig = figures.network_architecture(w.topology.to_dict() if w is not None else Topology().to_dict())
    elif kind == "line":
        fig = figures.line_diagram(sandbox.world.nz if sandbox.world is not None else 3)
    else:
        raise HTTPException(404, "unknown figure")
    buf = io.BytesIO()
    fig.savefig(buf, format=fmt, dpi=300, bbox_inches="tight",
                metadata=figures.NOMETA if fmt == "pdf" else {"Software": None})
    figures.plt.close(fig)
    mt = "application/pdf" if fmt == "pdf" else "image/png"
    return Response(buf.getvalue(), media_type=mt,
                    headers={"Content-Disposition": f'attachment; filename="fig_{kind}.{fmt}"'})
