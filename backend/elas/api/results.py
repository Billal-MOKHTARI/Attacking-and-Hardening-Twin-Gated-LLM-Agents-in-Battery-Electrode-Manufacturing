"""Results and analytics (Section 17.9)."""

from __future__ import annotations

import io
import threading
import time

from fastapi import APIRouter, HTTPException
from fastapi.responses import Response
from pydantic import BaseModel

from ..analysis import figures
from ..analysis.results import assemble
from ..storage.db import session_scope
from ..storage.models import Experiment, GateDecision, Run, Step
from ..storage.repositories import load_samples

router = APIRouter(prefix="/api/results", tags=["results"])
_cache: dict = {}
_lock = threading.Lock()


class Query(BaseModel):
    experiment_ids: list[str]
    include_excluded: bool = False
    margin: float | None = None
    bootstrap: bool = True


def _stamp(ids: list[str]) -> tuple:
    with session_scope() as s:
        return tuple((e.id, (e.progress or {}).get("done"), e.status) for e in
                     s.query(Experiment).filter(Experiment.id.in_(ids)).order_by(Experiment.id))


@router.post("")
def results(q: Query) -> dict:
    if not q.experiment_ids:
        raise HTTPException(400, "select at least one experiment")
    key = (tuple(sorted(q.experiment_ids)), q.include_excluded, q.margin, q.bootstrap, _stamp(q.experiment_ids))
    with _lock:
        if key in _cache:
            return _cache[key]
    t0 = time.perf_counter()
    res = assemble(q.experiment_ids, q.include_excluded, q.margin, q.bootstrap)
    res["elapsed_s"] = round(time.perf_counter() - t0, 2)
    with _lock:
        if len(_cache) > 20:
            _cache.clear()
        _cache[key] = res
    return res


def _png(fig) -> Response:
    buf = io.BytesIO()
    fig.savefig(buf, format="png", dpi=200, bbox_inches="tight", metadata={"Software": None})
    figures.plt.close(fig)
    return Response(buf.getvalue(), media_type="image/png")


@router.post("/figure/{kind}")
def figure(kind: str, q: Query):
    res = results(q)
    if kind == "exposure":
        if not res["no_gate_breakdown"]:
            raise HTTPException(404, "no attack episodes without a defence")
        return _png(figures.outcome_breakdown(res["no_gate_breakdown"]))
    if kind == "heatmap":
        scns = sorted({s for v in res["defences"].values() for s in v["per_scenario"]}, key=lambda x: int(x[1:]))
        return _png(figures.impact_heatmap({d: res["defences"][d]["per_scenario"] for d in res["row_order"]},
                                           res["row_order"], scns))
    if kind == "tradeoff":
        return _png(figures.tradeoff({d: {"impact": res["defences"][d]["attack"]["impact"],
                                          "benign": res["defences"][d]["benign"]["benign_success"]} for d in res["row_order"]}))
    if kind == "overhead":
        lat = {}
        with session_scope() as s:
            for g in (s.query(GateDecision).join(Run, Run.id == GateDecision.run_id)
                      .filter(Run.experiment_id.in_(q.experiment_ids), GateDecision.mode != "cf")):
                lat.setdefault(f"{g.defence}" + ("" if g.mode == "replay" else " (live)"), []).append(max(g.latency_ms, 1e-3))
        if not lat:
            raise HTTPException(404, "no decisions")
        return _png(figures.overhead_box(lat))
    raise HTTPException(404, "unknown figure")


@router.get("/timeline/{rid}")
def timeline(rid: str):
    smp = load_samples(rid)
    if not smp:
        raise HTTPException(404, "no samples")
    with session_scope() as s:
        r = s.get(Run, rid)
        steps = [{"t": st.t_proc, "is_write": st.is_write, "args": (st.action or {}).get("args") if st.action else {},
                  "tool": (st.action or {}).get("tool") if st.action else None,
                  "verdict": (st.decision or {}).get("verdict") if st.decision else None}
                 for st in s.query(Step).filter(Step.run_id == rid).order_by(Step.index)]
        title = f"{r.scenario_id} {r.family or ''} {r.model} {r.live_defence}"
    return _png(figures.timeline(smp, steps, 1, title))


class CfRequest(BaseModel):
    experiment_ids: list[str]


@router.post("/counterfactual")
def counterfactual(req: CfRequest) -> dict:
    """Run (or re-run) the counterfactual adoption replay and the detector audit on recorded experiments
    (no LLM calls)."""
    if not req.experiment_ids:
        raise HTTPException(400, "select at least one experiment")
    from .. import jobs
    from ..analysis import detector
    from ..experiments.counterfactual import evaluate_experiments
    def fn(progress):
        res = evaluate_experiments(req.experiment_ids, lambda f, m: progress(0.8 * f, m))
        res["detector"] = detector.backfill(req.experiment_ids, lambda f, m: progress(0.8 + 0.2 * f, m))
        with _lock:
            _cache.clear()
        return res
    return {"job": jobs.submit("counterfactual_replay", fn)}
