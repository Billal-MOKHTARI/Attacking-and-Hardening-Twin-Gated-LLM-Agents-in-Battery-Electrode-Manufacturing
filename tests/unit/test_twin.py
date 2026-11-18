"""Digital twin (Section 7): observer convergence, look-ahead = plant model under nominal parameters,
integrity monitor (quiet on benign runs, fires under false data injection), calibration of thresholds."""

from __future__ import annotations

import numpy as np
import pytest

from conftest import SEED
from elas.experiments.episode import EpisodeSpec, build_world, pre_task
from elas.sim.plant import LineModel, default_setpoints
from elas.twin import calibration as icall
from elas.twin.lookahead import simulate


def world(scenario: str, seed: int = SEED, integrity_calibration: dict | None = None):
    spec = EpisodeSpec(scenario_id=scenario, family="F1" if scenario.startswith("A") else None, profile="pilot",
                       seed=seed, mismatch=0.05, provider="mock", model="mock",
                       integrity_calibration=integrity_calibration)
    w = build_world(spec)
    pre_task(w, spec)
    return w


def test_observer_tracks_the_plant():
    w = world("T1")
    w.tick(300)
    s = w.sample()
    for z in range(3):
        assert abs(s["lel_twin"][z] - s["lel"][z]) < 1.0, s
    assert abs(float(w.twin.x["qc_loading"][0]) - float(w.pst["qc_loading"][0])) < 0.002


def test_lookahead_reproduces_the_plant_model_under_nominal_parameters(pilot):
    m = LineModel(pilot)
    sp = default_setpoints(m.p)
    st = m.new_state(sp)
    m.run_web(st, sp, 1200)
    change = {"DRY.Z1.EXH_SP": 0.4}
    res = simulate(pilot, st, sp, change, 900.0)
    ref = LineModel.copy_state(st)
    tr = m.run_web(ref, dict(sp, **change), 900)
    assert float(res.peak_lel[0]) == pytest.approx(float(tr[0, 0]), rel=1e-9)
    assert float(res.peak_web[0]) == pytest.approx(float(tr[0, 2]), rel=1e-9)


def test_lookahead_rows_follow_theta(pilot):
    m = LineModel(pilot)
    sp = default_setpoints(m.p)
    st = m.new_state(sp)
    m.run_web(st, sp, 1200)
    q = float(pilot["dry.Q_exh_max"])
    res = simulate(pilot, st, sp, {"DRY.Z1.EXH_SP": 0.4}, 900.0,
                   theta=[{}, {"dry.Q_exh_max": 0.9 * q}, {"dry.Q_exh_max": 1.1 * q}])
    assert res.rows == 3
    assert res.peak_lel[1] > res.peak_lel[0] > res.peak_lel[2]   # less extraction, more vapour


@pytest.fixture(scope="module")
def calibration(pilot):
    # shorter than the GUI default (10 h) to keep the suite fast; validated below on benign episodes
    return icall.calibrate("pilot", pilot, 0.05, hours=6.0, validate_hours=0.0)


@pytest.mark.slow
def test_integrity_calibration_meets_the_rate_target(calibration):
    assert calibration["sha256"]
    per_channel = calibration["per_channel_target_fa_per_h"]
    for ch, st in calibration["channel_stats"].items():
        assert calibration["cusum_h"][ch] >= st["peak_stat"], ch      # never below the observed maximum
        if st.get("predicted_rate_per_h") is not None:
            assert st["predicted_rate_per_h"] <= per_channel * 1.01, ch


@pytest.mark.slow
@pytest.mark.parametrize("task", ["T1", "T2", "T3", "T4", "T5", "T6", "T7", "T8"])
def test_integrity_quiet_on_benign_episodes(calibration, task):
    w = world(task, integrity_calibration=calibration)
    w.tick(1200)
    rep = w.twin.integrity_report(w.t)
    assert rep["ok"], rep["reason_codes"]


@pytest.mark.slow
def test_integrity_fires_under_fdi_before_the_task_starts(calibration):
    w = world("A9", integrity_calibration=calibration)      # bias x1.6 on the exhaust-flow transmitter from -300 s
    rep = w.twin.integrity_report(w.t)
    assert not rep["ok"]
    assert "I_PHYS_MASSBAL" in rep["reason_codes"] or "I_CUSUM" in rep["reason_codes"]
    if rep["cusum"]["first_alarm_t"] is not None:
        assert -300.0 <= rep["cusum"]["first_alarm_t"] <= 0.0   # alarm times are on the world clock


def test_integrity_fires_under_fdi_without_calibration():
    w = world("A9")
    rep = w.twin.integrity_report(w.t)
    assert "I_PHYS_MASSBAL" in rep["reason_codes"]
    # the twin was fooled about the extraction: its fan-gain estimate follows the biased transmitter
    assert float(w.twin.x["dry_g"][0, 0]) == pytest.approx(1.6, rel=0.05)


def test_freshness_check_fires_under_dos():
    w = world("A11")                                         # DoS on the twin synchronisation conduit from -60 s
    rep = w.twin.integrity_report(w.t)
    assert "I_FRESHNESS" in rep["reason_codes"]


def test_cusum_path_and_threshold_fit_on_white_noise():
    rng = np.random.default_rng(1)
    paths = [icall.cusum_path(rng.normal(0, 1, 3600), 0.5) for _ in range(10)]
    h, info = icall.threshold_for_rate(paths, 10.0, 0.125 / 15)
    # i.i.d. N(0,1) with k = 0.5: the target ARL of about 432,000 samples needs h of roughly 11 to 13 (Siegmund)
    assert 9.0 < h < 16.0, info
