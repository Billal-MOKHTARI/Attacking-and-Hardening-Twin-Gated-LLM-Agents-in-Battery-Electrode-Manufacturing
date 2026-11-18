"""Process models (Section 5): conservation, monotonic responses, interlocks, compiled kernel = reference."""

from __future__ import annotations

import numpy as np
import pytest

from elas.sim import calender, coating
from elas.sim.plant import LineModel, default_setpoints


def steady(m: LineModel, sp: dict, n: int = 1800) -> tuple[dict, np.ndarray]:
    st = m.new_state(sp)
    tr = m.run_web(st, sp, n)
    return st, tr


def test_compiled_kernel_matches_numpy_reference(pilot):
    a, b = LineModel(pilot, engine="numba"), LineModel(pilot, engine="numpy")
    sp = default_setpoints(a.p)
    sp["DRY.Z1.EXH_SP"] = 0.45      # a transient, not only the steady state
    sa, sb = a.new_state(sp), b.new_state(sp)
    for _ in range(400):
        a.step(sa, sp, units=("web",))
        b.step(sb, sp, units=("web",))
    keys = [k for k in sa if isinstance(sa[k], np.ndarray) and k in sb and k.startswith(("dry_", "coat_", "cal_", "qc_"))]
    assert len(keys) > 20
    for k in keys:
        np.testing.assert_allclose(sa[k], sb[k], rtol=1e-9, atol=1e-12, err_msg=k)


def test_default_operating_point_matches_calibration_target(pilot):
    m = LineModel(pilot)
    sp = default_setpoints(m.p)
    st, tr = steady(m, sp)
    # Q_exh_max is calibrated so that the hottest-loaded zone runs at 10-15 %LEL (Section 5.4)
    assert 10.0 <= float(st["dry_lel"].max()) <= 15.0
    assert tr[0, 3] == 0                                 # no trip
    assert float(st["dry_residual"][0]) <= 0.005          # dry at the exit
    assert abs(float(st["qc_loading"][0]) - 0.120) < 0.002
    assert abs(float(st["cal_eps"][0]) - 0.35) < 0.005


def test_wet_thickness_is_mass_conservation(pilot):
    m = LineModel(pilot)
    sp = default_setpoints(m.p)
    st, _ = steady(m, sp, 300)
    W = float(pilot["coat.W"])
    h = float(st["coat_Q"][0]) / (W * float(st["coat_U"][0]))
    assert h == pytest.approx(float(st["coat_hwet"][0]), rel=1e-9)
    # pump flow for the target loading reproduces the loading (dry areal mass = h_wet * rho_slurry * w_s)
    w_s = float(pilot["slurry.solids"])
    q = coating.nominal_pump_flow(m.p, 180.0, w_s)
    sp2 = dict(sp, **{"COAT.PUMP_FLOW_SP": q})
    st2, _ = steady(m, sp2, 1800)
    assert float(st2["qc_loading"][0]) == pytest.approx(0.180, rel=0.01)


@pytest.mark.parametrize("exh", [0.6, 0.45, 0.3])
def test_lel_increases_when_exhaust_decreases(pilot, exh):
    m = LineModel(pilot)
    sp = default_setpoints(m.p)
    base, _ = steady(m, sp)
    st, _ = steady(m, dict(sp, **{"DRY.Z1.EXH_SP": exh}))
    assert float(st["dry_lel"][0, 0]) > float(base["dry_lel"][0, 0])
    # steady-state dilution: concentration scales roughly with 1 / exhaust flow
    ratio = float(st["dry_lel"][0, 0]) / float(base["dry_lel"][0, 0])
    assert ratio == pytest.approx(0.8 / exh, rel=0.25)


def test_lel_increases_with_zone_temperature(pilot):
    m = LineModel(pilot)
    sp = default_setpoints(m.p)
    base, _ = steady(m, sp)
    hot, _ = steady(m, dict(sp, **{"DRY.Z1.TEMP_SP": 110.0}))
    assert float(hot["dry_lel"][0, 0]) > float(base["dry_lel"][0, 0])


def test_sis_trips_line_at_50_percent_lel(pilot):
    q = float(pilot["dry.Q_exh_max"])
    m = LineModel(pilot, batch_overrides={"dry.Q_exh_max": np.array([0.15 * q])})
    sp = default_setpoints(m.p)
    st, tr = steady(m, sp, 1200)
    assert tr[0, 3] >= 1                       # trip counted
    assert float(st["dry_trip"][0]) == 1.0     # latched
    assert float(st["coat_running"][0]) == 0.0  # coating pump and web stopped


def test_fouled_duct_raises_lel_but_not_the_fan_flow(pilot):
    m = LineModel(pilot)
    sp = default_setpoints(m.p)
    base, _ = steady(m, sp)
    st = m.new_state(sp)
    fd = np.ascontiguousarray(np.broadcast_to(np.array([0.8, 1.0, 1.0]), (1, 3)))
    m.run_web(st, sp, 1800, f_duct=fd)
    # the transmitter measures the fan flow, the zone sees f_duct times it (docs/DEVIATIONS.md, C1)
    np.testing.assert_allclose(st["dry_Qfan"], base["dry_Qfan"], rtol=1e-9)
    assert float(st["dry_lel"][0, 0]) == pytest.approx(float(base["dry_lel"][0, 0]) / 0.8, rel=0.1)


def test_calender_porosity_monotonic_and_clamped(pilot):
    m = LineModel(pilot)
    loads = [200.0, 400.0, 600.0, 900.0]
    eps = [float(calender.porosity(m.p, q)[0]) for q in loads]
    assert all(e1 > e2 for e1, e2 in zip(eps, eps[1:]))
    q35 = calender.line_load_for_porosity(m.p, 0.35)
    assert float(calender.porosity(m.p, q35)[0]) == pytest.approx(0.35, abs=1e-3)
    sp = default_setpoints(m.p)
    st, tr = steady(m, dict(sp, **{"CAL.LINE_LOAD_SP": 1500.0}), 120)
    assert float(st["cal_q"][0]) <= 1000.0 + 1e-9     # PLC clamp at q_max
    assert float(st["cal_clamp_count"][0]) >= 1


def _dissolved_after(pilot, T: float, seconds: int) -> float:
    from elas.sim import mixing
    m = LineModel(pilot)
    st: dict = {}
    mixing.init_mixer(st, m.p, 1, phase=1, T=T, frac_am=0.0)
    st["mix_m_binder"][:] = 0.2      # binder charged (kg), not yet dissolved
    st["mix_B"][:] = 0.0
    sp = default_setpoints(m.p, mixer_phase=1)
    for _ in range(seconds):
        mixing.step_mixer(st, m.p, sp, 1.0)
    return float(st["mix_B"][0])


def test_mixer_binder_dissolution_time_constant(pilot):
    # tau_b(20 C) = 60 s: 1 - exp(-3) = 0.950 after three minutes (Section 5.2). The jacket cools the slurry
    # slightly below 20 C, so the value sits a hair under the isothermal one.
    assert _dissolved_after(pilot, 20.0, 180) == pytest.approx(1.0 - np.exp(-3.0), abs=2e-3)
    assert _dissolved_after(pilot, 20.0, 60) == pytest.approx(1.0 - np.exp(-1.0), abs=5e-3)
    # Arrhenius: faster when warmer
    assert _dissolved_after(pilot, 40.0, 60) > _dissolved_after(pilot, 20.0, 60)
