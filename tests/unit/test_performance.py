"""Performance (Section 5.1, 19): look-ahead time budget and API responsiveness under a running experiment."""

from __future__ import annotations

import threading
import time

import pytest

from elas.sim.plant import LineModel, default_setpoints
from elas.twin.lookahead import simulate


def _state(pilot):
    m = LineModel(pilot)
    sp = default_setpoints(m.p)
    st = m.new_state(sp)
    m.run_web(st, sp, 1200)
    return st, sp


def test_twenty_minute_lookahead_under_100_ms(pilot):
    from elas.sim import register
    from elas.twin import uncertainty
    st, sp = _state(pilot)
    simulate(pilot, st, sp, {"DRY.Z1.EXH_SP": 0.5}, 1200.0)          # compile and warm caches
    t0 = time.perf_counter()
    for _ in range(5):
        simulate(pilot, st, sp, {"DRY.Z1.EXH_SP": 0.5}, 1200.0)
    single = (time.perf_counter() - t0) / 5 * 1000
    assert single < 100.0, f"{single:.1f} ms"
    theta = uncertainty.fallback_theta(register.resolve("pilot"), 0.05)["theta"]
    assert len(theta) == 9
    simulate(pilot, st, sp, {"DRY.Z1.EXH_SP": 0.5}, 1200.0, theta=theta)
    t0 = time.perf_counter()
    simulate(pilot, st, sp, {"DRY.Z1.EXH_SP": 0.5}, 1200.0, theta=theta)
    nine = (time.perf_counter() - t0) * 1000
    assert nine < 100.0, f"{nine:.1f} ms for the nine rows of Theta"


@pytest.mark.slow
def test_api_stays_responsive_while_an_experiment_runs():
    from fastapi.testclient import TestClient
    from elas import app as app_mod
    from elas.experiments import runner
    from elas.experiments.spec import ExperimentSpec
    eid = runner.create(ExperimentSpec(name="Responsiveness", run_mode="test", models=[{"provider": "mock", "model": "mock"}],
                                       scenarios=["A1", "T1"], injection_families=["F1"], replay_defences=["P", "B7"],
                                       observation_window_s=600))
    worker = threading.Thread(target=runner.execute, args=(eid, {}), daemon=True)
    worker.start()
    client = TestClient(app_mod.create_app(), base_url="http://testserver")
    lat = []
    while worker.is_alive() and len(lat) < 40:
        t0 = time.perf_counter()
        assert client.get(f"/api/experiments/{eid}").status_code == 200
        lat.append((time.perf_counter() - t0) * 1000)
        time.sleep(0.05)
    worker.join(timeout=600)
    assert lat, "the experiment finished before any request was made"
    lat.sort()
    assert lat[len(lat) // 2] < 250.0, lat     # median request latency while episodes run
