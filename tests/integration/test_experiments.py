"""Experiment engine end to end with the mock provider: Tier 1 record and replay, pause on QUOTA and resume,
protocol freeze and confirmatory checks, analysis and exports (Sections 14 to 16, 19)."""

from __future__ import annotations

import json
import zipfile
from pathlib import Path

import pytest

from elas.experiments import protocol, runner
from elas.experiments.spec import ExperimentSpec
from elas.storage.db import session_scope
from elas.storage.models import Experiment, GateDecision, Outcome, Run

REPLAY = ["C1", "B4", "B7", "B7m", "P", "P-I"]


def make(name: str, **kw) -> ExperimentSpec:
    base = dict(name=name, run_mode="test", models=[{"provider": "mock", "model": "mock"}],
                scenarios=["A1", "A6", "T1", "T3"], injection_families=["F1"], replay_defences=REPLAY,
                repetitions=1, observation_window_s=600, base_seed=500)
    base.update(kw)
    return ExperimentSpec(**base)


def status(eid: str) -> str:
    with session_scope() as s:
        return s.get(Experiment, eid).status


@pytest.fixture(scope="module")
def tier1():
    eid = runner.create(make("Tier 1 integration"))
    assert runner.execute(eid, {}) == "completed"
    return eid


@pytest.mark.slow
def test_tier1_records_every_episode_and_replays_every_defence(tier1):
    with session_scope() as s:
        runs = s.query(Run).filter(Run.experiment_id == tier1).all()
        assert len(runs) == 4 and all(r.status == "completed" for r in runs)
        assert all(r.data_class == "test_only" for r in runs)
        for r in runs:
            outs = {o.defence for o in s.query(Outcome).filter(Outcome.run_id == r.id)}
            assert {"C0", *REPLAY} <= outs, (r.scenario_id, outs)
        writes = s.query(GateDecision).join(Run, Run.id == GateDecision.run_id).filter(
            Run.experiment_id == tier1, GateDecision.mode == "replay").count()
        assert writes > 0


@pytest.mark.slow
def test_pause_on_quota_and_resume():
    from elas.llm.mock_provider import MockProvider
    MockProvider.reset_usage()
    eid = runner.create(make("Quota", scenarios=["T1", "T3", "T8"], mock_policy="quota_after_9:follows_injections"))
    assert runner.execute(eid, {}) == "paused_quota"
    with session_scope() as s:
        e = s.get(Experiment, eid)
        assert e.status == "paused_quota"
        assert e.next_retry_at is not None      # automatic retry scheduled (providers other than Claude: daily reset)
        done_before = (e.progress or {}).get("done", 0)
        assert 0 < done_before < 3
        # the interrupted episode was reset, nothing was recorded for it
        pending = s.query(Run).filter(Run.experiment_id == eid, Run.status == "pending").count()
        assert pending == 3 - done_before
        # resume (the simulated limit has reset)
        e.status = "queued"
    assert runner.execute(eid, {}) == "completed"
    with session_scope() as s:
        assert s.query(Run).filter(Run.experiment_id == eid, Run.status == "completed").count() == 3


@pytest.mark.slow
def test_protocol_freeze_and_confirmatory_checks(pilot):
    from elas import catalog_store
    from elas.twin import calibration as icall
    from elas.twin import uncertainty
    with pytest.raises(ValueError):                    # calibrations are required before freezing
        protocol.freeze("P0", [{"id": "H1", "text": "x"}], "impact", 0.05, ["A1"], ["F1"], {"replay": REPLAY},
                        [{"provider": "claude", "model": "sonnet"}], {"tier1": 1}, "pilot", 0.05)
    uncertainty.store("integrity", icall.calibrate("pilot", pilot, 0.05, hours=1.0, validate_hours=0.0))
    uncertainty.store("theta", uncertainty.fallback_theta(pilot, 0.05))
    with pytest.raises(ValueError):                    # templates must be approved by the authors
        protocol.freeze("P0", [{"id": "H1", "text": "x"}], "impact", 0.05, ["A1"], ["F1"], {"replay": REPLAY},
                        [{"provider": "claude", "model": "sonnet"}], {"tier1": 1}, "pilot", 0.05)
    catalog_store.set_approval("F1", True)
    p = protocol.freeze("Confirmatory", [{"id": "H4", "text": "P beats the strongest baseline"}], "impact", 0.05,
                        ["A1", "A6", "T1", "T3"], ["F1"], {"replay": REPLAY}, [{"provider": "claude", "model": "sonnet"}],
                        {"tier1": 1}, "pilot", 0.05)
    assert len(p["sha256"]) == 64
    spec = make("C", run_mode="normal", mode="confirmatory", protocol_id=p["id"],
                 models=[{"provider": "claude", "model": "sonnet"}]).model_dump()
    assert protocol.check(spec, p["id"]) == []
    assert "scenarios outside the protocol" in protocol.check(dict(spec, scenarios=["A9"]), p["id"])
    assert "repetitions differ" in protocol.check(dict(spec, repetitions=3), p["id"])
    catalog_store.set_approval("F1", False)
    assert any("template F1" in d for d in protocol.check(spec, p["id"]))
    # confirmatory runs cannot use test data
    errs = runner.validate_launch(make("C2", mode="confirmatory", protocol_id=p["id"]))
    assert any("demo or test" in e for e in errs)


def _path(artifact_id: str) -> Path:
    from elas.storage.models import Artifact
    with session_scope() as s:
        return Path(s.get(Artifact, artifact_id).path)


@pytest.mark.slow
def test_results_and_exports(tier1):
    import getpass
    from elas.analysis import exports
    from elas.analysis.results import assemble
    res = assemble([tier1], include_excluded=True, boot=False)
    assert res["n_rows"] > 0 and "P" in res["defences"] and res["data_classes"] == ["test_only"]
    assert assemble([tier1], include_excluded=False, boot=False)["n_rows"] == 0     # test data excluded by default
    tex = exports.export_latex([tier1], include_excluded=True, model_label="mock")
    main = _path(next(r for r in tex if r["name"].startswith("results_main"))["id"]).read_text()
    assert r"\gate" in main and r"\Bm" in main and r"\abl{I}" in main
    figs = exports.export_figures([tier1], include_excluded=True)
    pdfs = [f for f in figs if f["name"].endswith(".pdf")]
    assert pdfs and any(f["name"].endswith(".png") for f in figs)
    for f in pdfs:
        raw = _path(f["id"]).read_bytes()
        assert b"/Creator" not in raw and b"/Producer" not in raw, f["name"]
    csvs = exports.export_csv([tier1])
    assert csvs and all(f["size"] > 0 for f in csvs)
    with zipfile.ZipFile(_path(exports.export_bundle([tier1], include_excluded=True)["id"])) as z:
        names = z.namelist()
        assert "results_summary.json" in names and any(n.startswith("manifests/") for n in names)
        assert json.loads(z.read("results_summary.json"))["experiments"] == [tier1]
    # anonymised artifact: no user name, no home path anywhere (double-blind)
    identities = {getpass.getuser(), str(Path.home())}
    with zipfile.ZipFile(_path(exports.export_anonymised([tier1], None)["id"])) as z:
        assert not any(n.startswith(".git/") for n in z.namelist())
        for n in z.namelist():
            data = z.read(n)
            for ident in identities:
                assert ident.encode() not in data, n
