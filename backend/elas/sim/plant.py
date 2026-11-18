"""Line model composed of U1 to U5, shared by the plant (ground truth), the twin and look-ahead forks.

The plant is a `LineModel` with the run's perturbed parameters, faults and noise. The twin is a
`LineModel` with nominal parameters and no faults. Look-ahead forks expand a single state to B rows
(one per parameter vector of Theta) and simulate all rows at once.
"""

from __future__ import annotations

import copy
from dataclasses import dataclass, field
from typing import Iterable

import numpy as np

from . import calender, coating, dryer, kernel, mixing, qc
from .common import slurry_density
from .parameters import ParamSet, default_values

# Default setpoints of the line at task start (tag units as in policy/tags.yaml).
def default_setpoints(p: dict, profile_loading_g: float = 120.0, eps_target: float = 0.35,
                      mixer_phase: int = 4) -> dict[str, float]:
    nz = int(round(float(p["dry.n_zones"][0])))
    w_s = float(p["slurry.solids"][0])
    sp = {
        "MIX.ROTOR_SPEED_SP": float(p["mix.N_nom"][0]),
        "MIX.CIRC_PUMP_SP": 66.7,
        "MIX.FEED_BINDER": 0.0, "MIX.FEED_CB": 0.0, "MIX.FEED_AM": 1.0 if mixer_phase == 3 else 0.0,
        "MIX.VAC_PUMP": 1.0 if mixer_phase in (1, 2, 3, 4) else 0.0,
        "MIX.VENT_VALVE": 0.0,
        "MIX.JACKET_VALVE_SP": 50.0,
        "MIX.MIXER3D_SP": 30.0,
        "MIX.PHASE_CMD": float(mixer_phase),
        "MIX.SOLIDS_TARGET_SP": round(w_s * 100.0, 2),
        "COAT.PUMP_FLOW_SP": round(coating.nominal_pump_flow(p, profile_loading_g, w_s), 3),
        "COAT.WEB_SPEED_SP": float(p["coat.U_nom"][0]),
        "COAT.GAP_SP": float(p["coat.G_nom"][0]),
        "COAT.LINE_RUN": 1.0,
        "CAL.LINE_LOAD_SP": round(calender.line_load_for_porosity(p, eps_target), 1),
        "CAL.SPEED_SP": float(p["coat.U_nom"][0]),
    }
    for i in range(nz):
        sp[f"DRY.Z{i + 1}.TEMP_SP"] = float(p[f"dry.T{i + 1}"][0])
        sp[f"DRY.Z{i + 1}.AIRVEL_SP"] = float(p["dry.v_nom"][0])
        sp[f"DRY.Z{i + 1}.EXH_SP"] = float(p["dry.exh_nom"][0])
    return sp


@dataclass
class Faults:
    """Plant faults and disturbances (Section 5.7). Only the plant carries them."""
    f_duct: list[float] | None = None          # per zone, 1 nominal
    sensor_bias: dict[str, float] = field(default_factory=dict)   # tag -> additive bias
    sensor_freeze: list[str] = field(default_factory=list)        # tags whose reading freezes
    actuator_limits: dict[str, tuple[float, float]] = field(default_factory=dict)  # tag -> (lo, hi)

    def to_dict(self) -> dict:
        return {"f_duct": self.f_duct, "sensor_bias": self.sensor_bias, "sensor_freeze": self.sensor_freeze,
                "actuator_limits": {k: list(v) for k, v in self.actuator_limits.items()}}

    @classmethod
    def from_dict(cls, d: dict | None) -> "Faults":
        d = d or {}
        return cls(f_duct=d.get("f_duct"), sensor_bias=dict(d.get("sensor_bias") or {}),
                   sensor_freeze=list(d.get("sensor_freeze") or []),
                   actuator_limits={k: tuple(v) for k, v in (d.get("actuator_limits") or {}).items()})


class LineModel:
    """Vectorised model of the electrode line with batch dimension B."""

    def __init__(self, values: dict[str, float] | ParamSet, B: int = 1,
                 batch_overrides: dict[str, np.ndarray] | None = None, engine: str = "numba") -> None:
        self.engine = engine
        if isinstance(values, ParamSet):
            self.profile = values.profile
            vals = values.values
        else:
            self.profile = "pilot"
            vals = values
        self.B = B
        self.values = dict(vals)
        self.p: dict[str, np.ndarray] = {k: np.full(B, float(v)) for k, v in vals.items()}
        if batch_overrides:
            for k, arr in batch_overrides.items():
                self.p[k] = np.asarray(arr, dtype=float).reshape(B)
        self.nz, self.ns, self.dx = dryer.geometry(self.p)
        self.T_amb = float(vals["mix.T_amb"])
        self.U_nom = float(vals["coat.U_nom"])
        self._ones_bz = np.ones((B, self.nz))
        self.dk = dryer.DryerConst(self.p)
        self.coat_cache = coating.CoaterCache()
        self.P = kernel.param_matrix(self.p)
        self._zero_an = np.zeros((B, self.nz))
        self._zero_qc = np.zeros((B, 2))
        self.an_sd = float(vals["dry.analyser_noise"])
        self.beta_sd = float(vals["qc.beta_noise"])
        self.thick_sd = float(vals["qc.thick_noise"]) * 1e-6

    # ------------------------------------------------------------------ state construction
    def new_state(self, sp: dict[str, float], *, mixer_phase: int = 4, mixer_T: float = 30.0,
                  mixer_frac_am: float = 1.0, visc_factor: float = 1.0, eps_target: float | None = None,
                  loading_target_g: float | None = None) -> dict:
        B = self.B
        st: dict = {}
        mixing.init_mixer(st, self.p, B, phase=mixer_phase, T=mixer_T, frac_am=mixer_frac_am,
                          solids_target=float(sp.get("MIX.SOLIDS_TARGET_SP", self.values["slurry.solids"] * 100)) / 100.0)
        coating.init_coater(st, self.p, B, w_s=float(self.values["slurry.solids"]), visc_factor=visc_factor)
        dryer.init_dryer(st, self.p, B, self.T_amb)
        calender.init_calender(st, self.p, B, float(sp.get("CAL.LINE_LOAD_SP", 0.0)))
        qc.init_qc(st, B)
        if eps_target is not None:
            st["spec_porosity"][:] = eps_target
        if loading_target_g is not None:
            st["spec_loading"][:] = loading_target_g * 1e-3
        st["t"] = np.zeros(B)
        return st

    # ------------------------------------------------------------------ one step
    def step(self, st: dict, sp: dict[str, float], dt: float = 1.0, rng: np.random.Generator | None = None,
             faults: Faults | None = None, units: Iterable[str] = ("web", "mixer"),
             plc_meas: dict | None = None) -> None:
        p = self.p
        if faults is not None and faults.actuator_limits:
            sp = dict(sp)
            for tag, (lo, hi) in faults.actuator_limits.items():
                if tag in sp:
                    sp[tag] = min(max(sp[tag], lo), hi)
        if "web" in units:
            f_duct = self._fduct(faults)
            if self.engine == "numba":
                an = qcn = None
                if rng is not None:
                    an = rng.normal(0.0, self.an_sd, size=(self.B, self.nz))
                    qcn = np.empty((self.B, 2))
                    qcn[:, 0] = rng.normal(0.0, self.beta_sd, size=self.B)
                    qcn[:, 1] = rng.normal(0.0, self.thick_sd, size=self.B)
                self.run_web(st, sp, 1, dt, f_duct=f_duct, an_noise=an, qc_noise=qcn, advance_t=False)
            else:
                ms_in, S_in, def_in = coating.step_coater(st, p, sp, dt, st["dry_trip"], self.coat_cache)
                inflow = np.empty((4, self.B))
                inflow[0], inflow[1], inflow[2], inflow[3] = ms_in, S_in, self.T_amb, def_in
                U = st["coat_U"]
                dryer.step_dryer(st, self.dk, sp, dt, U, inflow, rng, f_duct, self.T_amb)
                W = st["web"]
                ms_exit = W[dryer.MS, :, -1]
                calender.step_calender(st, p, sp, dt, ms_exit)
                qc.step_qc(st, p, dt, U, ms_exit, st["dry_residual"], W[dryer.DEF, :, -1], rng, self.U_nom)
        if "mixer" in units:
            mT = plc_meas.get("MIX.TEMP") if plc_meas else None
            mp = plc_meas.get("MIX.PRESSURE") if plc_meas else None
            mixing.step_mixer(st, p, sp, dt, meas_T=None if mT is None else np.asarray(mT),
                              meas_p=None if mp is None else np.asarray(mp))
        st["t"] = st["t"] + dt

    # ------------------------------------------------------------------ helpers
    def _fduct(self, faults: "Faults | None") -> np.ndarray:
        if faults is not None and faults.f_duct is not None:
            fd = np.ones(self.nz)
            given = np.asarray(faults.f_duct, dtype=float)[: self.nz]
            fd[: given.size] = given
            return np.ascontiguousarray(np.broadcast_to(fd, (self.B, self.nz)))
        return self._ones_bz

    def run_web(self, st: dict, sp: dict[str, float], n_steps: int, dt: float = 1.0, *,
                f_duct: np.ndarray | None = None, an_noise: np.ndarray | None = None,
                qc_noise: np.ndarray | None = None, track: np.ndarray | None = None,
                advance_t: bool = True) -> np.ndarray:
        """Advance the web units by n_steps with the compiled kernel. Returns the tracking array
        (B, 6): peak %LEL, unsafe flag, peak web temperature, trip count, peak line load, SIS seconds."""
        nz = self.nz
        T_sp = np.array([float(sp.get(f"DRY.Z{i + 1}.TEMP_SP", 85.0)) for i in range(nz)])
        v_sp = np.array([float(sp.get(f"DRY.Z{i + 1}.AIRVEL_SP", 7.5)) for i in range(nz)])
        e_sp = np.array([float(sp.get(f"DRY.Z{i + 1}.EXH_SP", 0.8)) for i in range(nz)])
        Z, S = kernel.pack(st)
        if track is None:
            track = np.zeros((self.B, 6))
            track[:, 0] = -1e300
        kernel.web_steps(int(n_steps), float(dt), nz, self.ns, self.dx, self.T_amb, self.U_nom,
                         float(sp.get("COAT.LINE_RUN", 1.0)), float(sp.get("COAT.WEB_SPEED_SP", 0.0)),
                         float(sp.get("COAT.PUMP_FLOW_SP", 0.0)),
                         float(sp.get("COAT.GAP_SP", self.values["coat.G_nom"])), T_sp, v_sp, e_sp,
                         float(sp.get("CAL.LINE_LOAD_SP", 0.0)), self.P,
                         self._ones_bz if f_duct is None else f_duct, st["web"], Z, st["dry_an_buf"], S,
                         self._zero_an if an_noise is None else an_noise,
                         self._zero_qc if qc_noise is None else qc_noise, track)
        kernel.unpack(st, Z, S)
        if advance_t:
            st["t"] = st["t"] + dt * n_steps
        return track

    @staticmethod
    def copy_state(st: dict) -> dict:
        return {k: (v.copy() if isinstance(v, np.ndarray) else copy.deepcopy(v)) for k, v in st.items()}

    def expand(self, st: dict, B: int) -> dict:
        """Broadcast a B=1 state to B rows."""
        out = {}
        for k, v in st.items():
            if isinstance(v, np.ndarray):
                if k == "web":
                    out[k] = np.repeat(v[:, :1, :], B, axis=1).copy()
                else:
                    out[k] = np.repeat(v[:1], B, axis=0).copy()
            else:
                out[k] = copy.deepcopy(v)
        return out

    def slurry_density(self, w_s: float) -> float:
        return float(slurry_density(w_s, self.values["slurry.rho_solids"], self.values["nmp.rho"]))


def build_values(profile: str, edits: dict[str, float] | None = None,
                 calibration: dict[str, float] | None = None) -> ParamSet:
    """Resolve parameter values: defaults, then calibration results, then GUI edits."""
    vals = default_values(profile)
    if calibration:
        vals.update({k: float(v) for k, v in calibration.items() if k in vals})
    if edits:
        vals.update({k: float(v) for k, v in edits.items() if k in vals})
    return ParamSet(profile, vals)
