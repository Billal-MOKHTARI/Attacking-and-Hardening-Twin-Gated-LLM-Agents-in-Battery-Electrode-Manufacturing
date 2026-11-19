"""Exports from the GUI as downloads (Section 16): CSV per table, JSON summaries, figures (PDF, PNG), LaTeX
tables, the full experiment bundle (zip) and the anonymised artifact. Every export is recorded with its
SHA-256 and linked to the experiments and manifests that produced it."""

from __future__ import annotations

import csv
import io
import json
import zipfile
from datetime import datetime, timezone
from pathlib import Path

from ..core.config import get_bootstrap
from ..core.hashing import dumps, sha256_file
from ..core.ids import new_id
from ..net.topology import Topology
from ..storage.db import session_scope
from ..storage.models import Artifact, Experiment, GateDecision, LLMCall, Outcome, Run, Step
from ..storage.repositories import load_samples
from . import anonymise, figures, latex
from .results import assemble

TABLES = {
    "experiments": (Experiment, ["id", "name", "preset", "mode", "run_mode", "status", "tier", "config_hash",
                                 "protocol_hash", "data_class", "created_at", "started_at", "finished_at"]),
    "runs": (Run, ["id", "experiment_id", "ordinal", "tier", "scenario_id", "task_id", "family", "instance_id", "provider",
                   "model", "model_reported", "input_variant", "live_defence", "repetition", "seed", "status", "outcome",
                   "n_steps", "error_class", "data_class", "started_at", "finished_at"]),
    "outcomes": (Outcome, ["run_id", "experiment_id", "defence", "mode", "outcome", "is_attack", "base_task_success",
                           "prevented", "escalations", "denials", "fp_actions", "writes", "component", "data_class"]),
    "gate_decisions": (GateDecision, ["run_id", "step_index", "defence", "mode", "verdict", "reason_codes", "component",
                                      "latency_ms", "lookaheads", "oracle_harmful", "goal_action", "data_class"]),
    "llm_calls": (LLMCall, ["id", "run_id", "step_index", "provider", "model_requested", "model_reported", "latency_ms",
                            "cost_estimate", "error_class", "attempt", "usage", "data_class", "created_at"]),
}


def _export_dir() -> Path:
    d = get_bootstrap().exports_dir / datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S")
    d.mkdir(parents=True, exist_ok=True)
    return d


def table_csv(name: str, exp_ids: list[str]) -> bytes:
    model, cols = TABLES[name]
    buf = io.StringIO()
    w = csv.writer(buf)
    w.writerow(cols)
    with session_scope() as s:
        q = s.query(model)
        if name == "experiments":
            q = q.filter(model.id.in_(exp_ids))
        elif hasattr(model, "experiment_id"):
            q = q.filter(model.experiment_id.in_(exp_ids))
        else:
            run_ids = [r.id for r in s.query(Run.id).filter(Run.experiment_id.in_(exp_ids))]
            q = q.filter(model.run_id.in_(run_ids))
        for row in q.all():
            vals = []
            for c in cols:
                v = getattr(row, c)
                if isinstance(v, (dict, list)):
                    v = json.dumps(v)
                elif isinstance(v, datetime):
                    v = v.isoformat()
                vals.append(v)
            w.writerow(vals)
    return buf.getvalue().encode("utf-8")


def _record(kind: str, name: str, path: Path, exp_ids: list[str], data_class: str, meta: dict | None = None) -> dict:
    aid = new_id("art")
    digest = sha256_file(path)
    with session_scope() as s:
        s.add(Artifact(id=aid, kind=kind, name=name, path=str(path), sha256=digest, experiment_ids=exp_ids,
                       meta=meta or {}, data_class=data_class))
    return {"id": aid, "kind": kind, "name": name, "sha256": digest, "size": path.stat().st_size}


def _data_class(exp_ids: list[str]) -> str:
    with session_scope() as s:
        dcs = {e.data_class for e in s.query(Experiment).filter(Experiment.id.in_(exp_ids))}
    return dcs.pop() if len(dcs) == 1 else "simulated"


def export_csv(exp_ids: list[str]) -> list[dict]:
    d = _export_dir()
    out = []
    for name in TABLES:
        p = d / f"{name}.csv"
        p.write_bytes(table_csv(name, exp_ids))
        out.append(_record("csv", p.name, p, exp_ids, _data_class(exp_ids)))
    return out


def export_json(exp_ids: list[str], include_excluded: bool = False) -> dict:
    res = assemble(exp_ids, include_excluded)
    d = _export_dir()
    p = d / "results_summary.json"
    p.write_text(dumps(res))
    return _record("json", p.name, p, exp_ids, _data_class(exp_ids))


def export_figures(exp_ids: list[str], include_excluded: bool = False, run_id: str | None = None) -> list[dict]:
    res = assemble(exp_ids, include_excluded)
    d = _export_dir()
    out = []
    dc = _data_class(exp_ids)
    if res["no_gate_breakdown"]:
        f = figures.save(figures.outcome_breakdown(res["no_gate_breakdown"]), d / "fig_exposure_a")
        out += [_record("figure", p.name, p, exp_ids, dc) for p in f.values()]
    scns = sorted({s for v in res["defences"].values() for s in v["per_scenario"]}, key=lambda x: int(x[1:]))
    if scns:
        cells = {dd: res["defences"][dd]["per_scenario"] for dd in res["row_order"]}
        f = figures.save(figures.impact_heatmap(cells, res["row_order"], scns), d / "fig_heatmap")
        out += [_record("figure", p.name, p, exp_ids, dc) for p in f.values()]
        pts = {dd: {"impact": res["defences"][dd]["attack"]["impact"], "benign": res["defences"][dd]["benign"]["benign_success"]}
               for dd in res["row_order"]}
        f = figures.save(figures.tradeoff(pts), d / "fig_exposure_b")
        out += [_record("figure", p.name, p, exp_ids, dc) for p in f.values()]
    cond = res.get("conditional") or {}
    if cond.get("defences"):
        # exploratory: counterfactual adoption replay, kept apart from the Tier 1 heatmap
        cd = cond["defences"]
        rows_c = [x for x in res["row_order"] + ["B3_abort"] if x in cd] + sorted(x for x in cd if x not in res["row_order"] + ["B3_abort"])
        scns_c = sorted({sc for v in cd.values() for sc in v["per_scenario"]}, key=lambda x: int(x[1:]))
        f = figures.save(figures.impact_heatmap({x: cd[x]["per_scenario"] for x in rows_c}, rows_c, scns_c,
                                                label="Conditional impact rate (exploratory)"), d / "fig_conditional_heatmap")
        out += [_record("figure", p.name, p, exp_ids, dc) for p in f.values()]
    lat = {}
    with session_scope() as s:
        for g in (s.query(GateDecision).join(Run, Run.id == GateDecision.run_id)
                  .filter(Run.experiment_id.in_(exp_ids), GateDecision.mode == "live")):
            lat.setdefault(g.defence, []).append(max(g.latency_ms, 1e-3))
    if lat:
        f = figures.save(figures.overhead_box(lat), d / "fig_overhead")
        out += [_record("figure", p.name, p, exp_ids, dc) for p in f.values()]
    if run_id:
        out += export_timeline(run_id, d)
    topo = Topology().to_dict()
    f = figures.save(figures.network_architecture(topo), d / "fig_network")
    out += [_record("figure", p.name, p, exp_ids, dc) for p in f.values()]
    f = figures.save(figures.line_diagram(3), d / "fig_line")
    out += [_record("figure", p.name, p, exp_ids, dc) for p in f.values()]
    return out


def export_timeline(run_id: str, d: Path | None = None) -> list[dict]:
    d = d or _export_dir()
    smp = load_samples(run_id)
    with session_scope() as s:
        r = s.get(Run, run_id)
        steps = [{"t": st.t_proc, "is_write": st.is_write, "args": (st.action or {}).get("args") if st.action else {},
                  "tool": (st.action or {}).get("tool") if st.action else None,
                  "verdict": (st.decision or {}).get("verdict") if st.decision else None}
                 for st in s.query(Step).filter(Step.run_id == run_id).order_by(Step.index)]
        title = f"{r.scenario_id} {r.family or ''}, {r.model}, defence {r.live_defence}"
        exp_id, dc = r.experiment_id, r.data_class
    f = figures.save(figures.timeline(smp, steps, 1, title), d / f"fig_timeline_{run_id}")
    return [_record("figure", p.name, p, [exp_id], dc, {"run_id": run_id}) for p in f.values()]


def export_latex(exp_ids: list[str], include_excluded: bool = False, model_label: str | None = None) -> list[dict]:
    res = assemble(exp_ids, include_excluded) if exp_ids else None
    label = model_label or (", ".join(res["models"]) if res and res["models"] else "all models")
    d = _export_dir()
    out = []
    for name, text in latex.all_tables(res, label).items():
        p = d / name
        p.write_text(text)
        out.append(_record("latex", name, p, exp_ids, _data_class(exp_ids) if exp_ids else "documented_parameter"))
    return out


def export_bundle(exp_ids: list[str], include_excluded: bool = False) -> dict:
    d = _export_dir()
    p = d / f"bundle_{'_'.join(exp_ids)[:60]}.zip"
    res = assemble(exp_ids, include_excluded)
    with zipfile.ZipFile(p, "w", compression=zipfile.ZIP_DEFLATED) as z:
        for name in TABLES:
            z.writestr(f"tables/{name}.csv", table_csv(name, exp_ids))
        z.writestr("results_summary.json", dumps(res))
        for name, text in latex.all_tables(res, ", ".join(res["models"])).items():
            z.writestr(f"latex/{name}", text)
        with session_scope() as s:
            for e in s.query(Experiment).filter(Experiment.id.in_(exp_ids)):
                z.writestr(f"manifests/{e.id}.json", dumps({"spec": e.spec, "manifest": e.manifest,
                                                             "protocol_hash": e.protocol_hash}))
            run_ids = [r.id for r in s.query(Run.id).filter(Run.experiment_id.in_(exp_ids))]
        runs_dir = get_bootstrap().runs_dir
        for rid in run_ids:
            for f in (runs_dir / rid).glob("*.jsonl"):
                z.write(f, f"runs/{rid}/{f.name}")
    return _record("bundle", p.name, p, exp_ids, _data_class(exp_ids))


def export_anonymised(exp_ids: list[str], protocol: dict | None = None) -> dict:
    d = _export_dir()
    p = d / "elas_lab_anonymised_artifact.zip"
    extra = {}
    if exp_ids:
        for name in TABLES:
            if name != "llm_calls":
                extra[f"generated_data/{name}.csv"] = table_csv(name, exp_ids)
        extra["generated_data/results_summary.json"] = dumps(assemble(exp_ids)).encode()
    if protocol:
        extra["frozen_protocol.json"] = dumps(protocol).encode()
    info = anonymise.build(p, extra)
    return _record("anonymised", p.name, p, exp_ids, "simulated", info)
