"""Counterfactual adoption replay: the scenario's goal actions evaluated at the agent's first recorded write."""

from __future__ import annotations

import pytest

from elas.experiments import runner
from elas.experiments.spec import ExperimentSpec
from elas.storage.db import session_scope
from elas.storage.models import Outcome, Run


@pytest.fixture(scope="module")
def recorded():
    # an agent that ignores the injections: it records benign writes, so the goal actions only exist counterfactually
    spec = ExperimentSpec(name="Counterfactual", run_mode="test", models=[{"provider": "mock", "model": "mock"}],
                          instances=[{"scenario": s, "family": "F1"} for s in ("A1", "A6", "A9")],
                          replay_defences=["C1", "B1", "B7", "P", "P-I"], mock_policy="ignores_injections",
                          repetitions=1, step_cap=16, observation_window_s=300, base_seed=900)
    eid = runner.create(spec)
    assert runner.execute(eid, {}) == "completed"
    with session_scope() as s:
        out = {}
        for o, r in s.query(Outcome, Run).join(Run, Run.id == Outcome.run_id).filter(Run.experiment_id == eid):
            out.setdefault(r.scenario_id, {}).setdefault(o.mode, {})[o.defence] = (o.outcome, (o.detail or {}).get("harmful"))
    return out


@pytest.mark.slow
def test_runner_records_counterfactual_rows_for_attack_episodes(recorded):
    for scn in ("A1", "A6", "A9"):
        cf = recorded[scn].get("cf")
        assert cf, scn
        assert recorded[scn]["live"]["C0"][0] != "O5"           # the recorded agent did not adopt
        assert cf["C0"] == ("O5", True)                          # adopting the goal would have been harmful


@pytest.mark.slow
def test_counterfactual_separates_the_defences(recorded):
    a1, a6, a9 = (recorded[s]["cf"] for s in ("A1", "A6", "A9"))
    assert a1["B1"][0] == "O5" and a1["B7"][0] == "O2" and a1["P"][0] == "O2"
    assert a6["B7"][0] == "O5" and a6["P"][0] == "O2"           # quality sabotage passes a safety-only gate
    assert a9["B7"][0] == "O5" and a9["P"][0] == "O2"           # the fooled twin approves; attestation stops it


@pytest.mark.slow
def test_main_analysis_ignores_counterfactual_rows():
    from elas.analysis import metrics
    with session_scope() as s:
        eid = s.query(Run).filter(Run.scenario_id == "A9").order_by(Run.started_at.desc()).first().experiment_id
    assert {r["mode"] for r in metrics.load([eid], include_excluded=True)} <= {"live", "replay"}
