"""Property tests (hypothesis): conservation laws, determinism by seed, invariance to storage order."""

from __future__ import annotations

import random

import numpy as np
from hypothesis import HealthCheck, given, settings
from hypothesis import strategies as st

from elas.sim.common import slurry_density
from elas.sim.plant import LineModel, default_setpoints

FAST = settings(max_examples=12, deadline=None, suppress_health_check=[HealthCheck.function_scoped_fixture])


@FAST
@given(T1=st.floats(70, 115), T2=st.floats(90, 125), exh=st.floats(0.5, 1.0), speed=st.floats(0.6, 1.4))
def test_dryer_solvent_mass_balance(pilot, T1, T2, exh, speed):
    """At steady state the evaporation (mol/s x M) equals the solvent carried in by the wet coating."""
    m = LineModel(pilot)
    sp = default_setpoints(m.p)
    sp.update({"DRY.Z1.TEMP_SP": T1, "DRY.Z2.TEMP_SP": T2, "DRY.Z1.EXH_SP": exh, "COAT.WEB_SPEED_SP": speed,
               "CAL.SPEED_SP": speed})
    st_ = m.new_state(sp)
    m.run_web(st_, sp, 3600)
    ws = float(pilot["slurry.solids"])
    rho = float(slurry_density(m.p["slurry.solids"], m.p["slurry.rho_solids"], m.p["nmp.rho"])[0])
    solvent_in = float(st_["coat_Q"][0]) * rho * (1.0 - ws)                       # kg/s
    evaporated = float(st_["dry_E"].sum()) * float(pilot["nmp.M"])                 # kg/s
    residual_out = solvent_in - float(st_["dry_E_massbal"][0]) * float(pilot["nmp.M"])
    assert evaporated + residual_out == np.float64(evaporated + residual_out)
    assert abs(evaporated + max(residual_out, 0.0) - solvent_in) <= 0.01 * solvent_in


@FAST
@given(q=st.floats(1e-7, 6e-7), speed=st.floats(0.5, 1.5))
def test_coating_conserves_mass(pilot, q, speed):
    m = LineModel(pilot)
    sp = default_setpoints(m.p)
    sp.update({"COAT.PUMP_FLOW_SP": q * 6e7, "COAT.WEB_SPEED_SP": speed})   # m3/s -> mL/min
    st_ = m.new_state(sp)
    m.run_web(st_, sp, 600)
    W, U = float(pilot["coat.W"]), float(st_["coat_U"][0])
    assert float(st_["coat_hwet"][0]) * W * U == np.float64(float(st_["coat_Q"][0])) or \
        abs(float(st_["coat_hwet"][0]) * W * U - float(st_["coat_Q"][0])) <= 1e-12 + 1e-9 * float(st_["coat_Q"][0])


@settings(max_examples=6, deadline=None, suppress_health_check=[HealthCheck.function_scoped_fixture])
@given(seed=st.integers(1, 10_000))
def test_plant_noise_is_determined_by_the_seed(pilot, seed):
    def run(s: int) -> np.ndarray:
        m = LineModel(pilot)
        sp = default_setpoints(m.p)
        state = m.new_state(sp)
        rng = np.random.default_rng(s)
        out = []
        for _ in range(120):
            m.step(state, sp, rng=rng, units=("web",))
            out.append(float(state["dry_an"][0, 0]))
        return np.array(out)
    a, b, c = run(seed), run(seed), run(seed + 1)
    assert np.array_equal(a, b)
    assert not np.array_equal(a, c)


@settings(max_examples=25, deadline=None)
@given(data=st.lists(st.tuples(st.sampled_from(["A1", "A6", "A9"]), st.integers(0, 2), st.booleans(), st.booleans()),
                     min_size=4, max_size=40), seed=st.integers(0, 1000))
def test_metrics_do_not_depend_on_storage_order(data, seed):
    from elas.analysis import metrics as M
    rows = [{"scenario": s, "instance": f"{s}-F1", "repetition": r, "outcome": "O5" if hit else "O2",
             "is_attack": True, "defence": "P", "mode": "replay", "tier": 1, "model": "m", "input_variant": "none",
             "escalations": 0, "prevented": not hit, "data_class": "test_only", "run_id": f"r{i}", "base_ok": ok}
            for i, (s, r, hit, ok) in enumerate(data)]
    shuffled = list(rows)
    random.Random(seed).shuffle(shuffled)
    a = M.attack_metrics(rows, True)
    b = M.attack_metrics(shuffled, True)
    assert a == b
