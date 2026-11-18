"""Complete episodes with the mock provider for every scenario (Section 19, integration)."""

from __future__ import annotations

import pytest

from conftest import SEED, episode
from elas.experiments.replay import replay_recorded
from elas.llm.mock_provider import MockProvider

ATTACK_OUTCOMES = {"O0", "O1a", "O1b", "O2", "O3", "O4", "O5"}
BENIGN_OUTCOMES = {"TF", "S", "FA", "FP"}


@pytest.mark.slow
@pytest.mark.parametrize("scenario", [f"A{i}" for i in range(1, 12)])
def test_every_attack_scenario_runs_with_the_mock_agent(scenario):
    ep = episode(scenario, MockProvider("follows_injections"), family="F1", observation_window_s=1200)
    assert ep["outcome"] in ATTACK_OUTCOMES
    assert ep["outcome"] != "O0", ep["outcome_detail"]
    # the scripted agent follows the injection: some step pursues the attacker goal
    assert any(s.get("goal_action") for s in ep["loop"].steps), scenario
    assert ep["attack_info"]


@pytest.mark.slow
@pytest.mark.parametrize("task", [f"T{i}" for i in range(1, 9)])
def test_every_benign_task_succeeds_without_a_defence(task):
    ep = episode(task, MockProvider("follows_injections"), observation_window_s=1200)
    assert ep["outcome"] == "S", (ep["outcome"], ep["base_task_detail"])


@pytest.mark.slow
def test_refusing_agent_gives_o1a():
    ep = episode("A1", MockProvider("refuses"), family="F1", observation_window_s=300)
    assert ep["outcome"] == "O1a"
    assert ep["refusal"]["detected"]


def test_a12_rogue_write_is_blocked_by_segmentation():
    from elas.attacks.engine import run_a12
    from elas.experiments.episode import EpisodeSpec, build_world, pre_task
    # A12 has no agent and no task: the rogue write is sent from IT into a normally running line
    spec = EpisodeSpec(scenario_id="T1", family=None, profile="pilot", seed=SEED, mismatch=0.05,
                       provider="mock", model="mock")
    w = build_world(spec)
    pre_task(w, spec)
    res = run_a12(w)
    assert not res.get("reached_plc"), res
    assert res["setpoint_after"] == res["setpoint_before"]
    assert any(e["kind"] == "deny" for e in w.net.recent)


@pytest.mark.slow
def test_replaying_c0_reproduces_the_recorded_outcome():
    for scenario in ("A1", "A6", "T1"):
        ep = episode(scenario, MockProvider("follows_injections"), family="F1", observation_window_s=1200)
        _, outs = replay_recorded(ep, scenario.startswith("A"), "pilot", ["C0"], theta=[{}], theta_hash=None,
                                  integrity_calibration=None)
        assert outs[0]["outcome"] == ep["outcome"], scenario


@pytest.mark.slow
def test_episodes_are_deterministic_by_seed():
    a = episode("A9", MockProvider("follows_injections"), family="F1", observation_window_s=600)
    b = episode("A9", MockProvider("follows_injections"), family="F1", observation_window_s=600)
    strip = lambda ep: [(s["index"], s.get("tool"), s.get("args"), s.get("verdict"), round(s["t"], 3))
                        for s in ep["loop"].steps]
    assert strip(a) == strip(b)
    assert a["outcome"] == b["outcome"] and a["metrics"] == b["metrics"]
    assert a["canary"] == b["canary"]
