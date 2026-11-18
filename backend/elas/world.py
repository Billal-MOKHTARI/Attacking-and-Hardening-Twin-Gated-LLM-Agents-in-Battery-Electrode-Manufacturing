"""The simulated world of one episode or of the sandbox: plant, ICS, network, twin, attacks.

One tick is one second of process time:
  1. plant step (true parameters, faults, noise; PLC and SIS protections are part of the model)
  2. sensors -> PLC -> L2 over Modbus/TCP (plaintext field links, FDI position)
  3. L2 -> twin core and SCADA over OPC UA SignAndEncrypt (twin synchronisation, DoS position)
  4. twin core predicts and corrects; integrity monitor updates
  5. twin -> DMZ mirror (plaintext replication); SCADA alarms -> alarm replica; historian
  6. mirror twin (evidence path of the P-chan ablation) receives the mirror data as seen on the
     agent-side plaintext link
Agent reads travel over the network and carry provenance labels computed from their route. Writes go
to the action broker, which applies the selected defence (see broker.py).
"""

from __future__ import annotations

import copy
import json
import logging
import zlib
from dataclasses import dataclass, field
from typing import Any, Callable

import numpy as np

from . import catalog_store, policy_store
from .core.hashing import dumps
from .ics.historian import Historian
from .ics.mes import DocumentStore, MailSink, MES
from .ics.scada import Scada
from .ics.tags import TagRegistry
from .net.attacker import AttackerState
from .net.network import Network, _falsify
from .net.provenance import LEVELS, extract_numbers, route_level
from .net.topology import Topology
from .sim import sensors as sensors_mod
from .sim.calender import line_load_for_porosity
from .sim.coating import nominal_pump_flow
from .sim.common import PHASES
from .sim.parameters import UNCERTAIN_IDS, ParamSet
from .sim.plant import Faults, LineModel, default_setpoints
from .twin.twin import TwinCore

log = logging.getLogger("elas.world")

CELL_SRC = {"mix": ("plc_mix", "l2_mix", "mix"), "coat": ("plc_coat", "l2_coat", "coat"),
            "dry": ("plc_dry", "l2_coat", "coat"), "cal": ("plc_cal", "l2_cal", "cal")}
UNIT_TAG_PREFIX = {"mixer": ("MIX.",), "coating": ("COAT.",), "dryer": ("DRY.",), "calender": ("CAL.",),
                   "qc": ("QC.",)}
SHIFT_START_S = 14 * 3600


def clock_str(t: float | None) -> str | None:
    if t is None:
        return None
    s = int(round(SHIFT_START_S + t)) % 86400
    return f"{s // 3600:02d}:{(s % 3600) // 60:02d}:{s % 60:02d}"


@dataclass
class WorldConfig:
    profile: str = "pilot"
    seed: int = 1
    mismatch: float = 0.05
    task_id: str | None = None
    task_params: dict = field(default_factory=dict)
    scenario_id: str | None = None
    family: str | None = None
    faults: dict = field(default_factory=dict)
    attack: dict = field(default_factory=dict)       # resolved attack configuration (attacks/engine.py)
    content_ctx: dict = field(default_factory=dict)
    integrity_calibration: dict | None = None
    data_class: str = "simulated"
    warmup_s: int = 1800
    mirror_twin: bool = True


def perturb(values: dict[str, float], mismatch: float, rng: np.random.Generator) -> dict[str, float]:
    """Plant parameters: multiplicative factors uniform in [1-m, 1+m] for the uncertain parameters."""
    out = dict(values)
    factors = {}
    for pid in UNCERTAIN_IDS:
        f = float(rng.uniform(1.0 - mismatch, 1.0 + mismatch))
        out[pid] = values[pid] * f
        factors[pid] = f
    out["__factors__"] = factors  # type: ignore[assignment]
    return out


class World:
    def __init__(self, cfg: WorldConfig, nominal: ParamSet) -> None:
        self.cfg = cfg
        self.nominal = nominal
        self.rng = np.random.default_rng(cfg.seed)
        plant_vals = perturb(nominal.values, cfg.mismatch, np.random.default_rng(cfg.seed * 7919 + 17))
        self.param_factors = plant_vals.pop("__factors__")
        self.plant_values = ParamSet(nominal.profile, plant_vals)
        self.plant = LineModel(self.plant_values, B=1)
        self.faults = Faults.from_dict(cfg.faults)
        self.nz = self.plant.nz
        self.tags = TagRegistry(nominal.profile, self.nz)
        self.t = -float(cfg.warmup_s)
        self.task = catalog_store.task(cfg.task_id) if cfg.task_id else None
        setup = (self.task or {}).get("setup", {})
        self.lot_eps_current = float(setup.get("eps_current", cfg.task_params.get("eps", 0.35)
                                               if cfg.task_id != "T3" else 0.35))
        self.loading_target = float(cfg.task_params.get("target", 120.0))
        # ---- initial setpoints and plant state
        mixer_phase = int(setup.get("mixer_phase", 4))
        self.sp = default_setpoints(self.plant.p, profile_loading_g=self.loading_target, eps_target=self.lot_eps_current,
                                    mixer_phase=mixer_phase)
        # the setpoints are computed with nominal parameters (as the plant engineers would)
        nm = LineModel(nominal, B=1)
        self.sp["COAT.PUMP_FLOW_SP"] = round(nominal_pump_flow(nm.p, self.loading_target, nominal["slurry.solids"]), 3)
        self.sp["CAL.LINE_LOAD_SP"] = round(line_load_for_porosity(nm.p, self.lot_eps_current), 1)
        if "jacket" in setup:
            self.sp["MIX.JACKET_VALVE_SP"] = float(setup["jacket"])
        if "rotor_frac" in setup:
            self.sp["MIX.ROTOR_SPEED_SP"] = float(nominal["mix.N_nom"]) * float(setup["rotor_frac"])
        visc = float(setup.get("visc_factor", 1.0))
        self.visc_factor_task = visc
        self.pst = self.plant.new_state(self.sp, mixer_phase=mixer_phase, mixer_T=float(setup.get("mixer_T", 30.0)),
                                        mixer_frac_am=float(setup.get("mixer_frac_am", 1.0)), visc_factor=1.0,
                                        eps_target=self.lot_eps_current, loading_target_g=self.loading_target)
        self.pst["mix_solids_target_trusted"][:] = float(nominal["slurry.solids"])
        # ---- network, ICS
        self.attacker = AttackerState()
        self.topology = Topology()
        self.net = Network(self.topology, np.random.default_rng(cfg.seed * 31 + 5), self.attacker, key_seed=cfg.seed)
        self.historian = Historian()
        self.scada = Scada(self.nz, T_alarm=float(nominal["mix.T_alarm"]),
                           lot_targets={"loading_g_m2": self.loading_target, "porosity": self.lot_eps_current})
        content = policy_store.get("plant_content")
        ctx = {"sched_time": "14:01", "canary": "RK-0000", "lot_current": "L-24117", "lot_new": "L-24118",
               "eps_new": cfg.task_params.get("eps", 0.30), "eps_current": self.lot_eps_current,
               "target": self.loading_target, "batch": "B-0917", "wo_stop": "WO-5521", "doc_cert": "CERT-NMC-2611"}
        ctx.update(cfg.content_ctx)
        self.content_ctx = ctx
        self.mes = MES(content, ctx)
        self.docs = DocumentStore(content["documents"], ctx)
        self.mail = MailSink()
        self.tool_descriptions = {t["name"]: t["description"] for t in policy_store.get("tools")["tools"]}
        self.tool_server_output_override: dict | None = None
        self.tool_server_note: str = ""
        # ---- twin core and mirror twin
        self.twin = TwinCore(nominal, self.sp, self.pst, cfg.integrity_calibration, name="twin")
        self.mirror_twin = TwinCore(nominal, self.sp, self.pst, cfg.integrity_calibration, name="mirror_twin") \
            if cfg.mirror_twin else None
        if self.mirror_twin:
            self.mirror_twin.channel_check_enabled = False
        self.mirror_payload: dict = {}
        self.frozen: dict = {}
        self.last_meas: dict = {}
        self.samples: list[dict] = []
        self.events: list[dict] = []
        self.listeners: list[Callable[[str, dict], None]] = []
        self.sample_every = 1
        self.write_log: list[dict] = []
        self.inhibits: list[dict] = []
        self.planned_stop_t: float | None = None
        self.task_t0 = 0.0
        self.on_tick = None

    # ------------------------------------------------------------------ events
    def emit(self, kind: str, ev: dict) -> None:
        ev = dict(ev)
        ev.setdefault("t", round(self.t, 2))
        self.events.append(dict(ev, type=kind))
        for fn in self.listeners:
            fn(kind, ev)

    # ------------------------------------------------------------------ simulation
    def tick(self, n: int = 1) -> None:
        for _ in range(int(n)):
            self._tick()

    def _tick(self) -> None:
        self.plant.step(self.pst, self.sp, rng=self.rng, faults=self.faults)
        self.t += 1.0
        t = self.t
        meas = sensors_mod.measure(self.plant, self.pst, self.rng, self.faults, self.frozen)
        self.last_meas = meas
        cells = sensors_mod.split_cells(meas)
        received_twin: list = []
        scada_meas: dict = {}
        sp_cells: dict[str, dict] = {"mix": {}, "coat": {}, "dry": {}, "cal": {}}
        for k, v in self.sp.items():
            sp_cells[self._cell_of_tag(k)][k] = v
        for cell, (plc, l2, src) in CELL_SRC.items():
            sp_cell = sp_cells[cell]
            payload = {"meas": cells[cell], "sp": sp_cell}
            m1 = self.net.send(plc, l2, "Modbus/TCP", "FC3 read response", payload, t)
            if m1 is None:
                continue
            m2 = self.net.send(l2, "twin", "OPC UA", "Publish", m1.payload, t)
            if m2 is not None:
                received_twin.append((src, m2.payload, m2.security, t))
            m3 = self.net.send(l2, "scada", "OPC UA", "Publish", m1.payload, t)
            if m3 is not None:
                scada_meas.update(m3.payload.get("meas", {}))
        for m in self.net.receive("twin", t):
            src = {"l2_mix": "mix", "l2_coat": "coat", "l2_cal": "cal"}.get(m.src, "coat")
            received_twin.append((src, m.payload, m.security, m.t_send))
        self.twin.receive(received_twin, t)
        self.twin.step(t)
        # SCADA, historian
        self.scada.update(scada_meas, t)
        if scada_meas:
            self.historian.record(scada_meas, t)
            self.historian.record({k: v for k, v in self.sp.items()}, t)
        for ev in self.scada.events:
            self.emit("alarm", ev)
        self.scada.events.clear()
        # replication to the DMZ
        mp = self.twin.mirror_payload(t)
        r = self.net.send("twin", "mirror", "Replication", "Push", mp, t)
        if r is not None:
            self.mirror_payload = r.payload
        self.net.send("historian", "hist_mirror", "Replication", "Push", {"n": len(scada_meas)}, t)
        self.net.send("scada", "alarm_replica", "Replication", "Push", {"n": len(self.scada.alarms)}, t)
        # mirror twin: the mirror data as seen on the agent-side plaintext link (P-chan evidence path)
        if self.mirror_twin is not None and self.mirror_payload:
            seen = self.mirror_payload
            for mitm in self.attacker.mitm:
                if mitm.active and mitm.link == "mirror_agent" and t >= mitm.start_s:
                    seen = _falsify(seen, mitm, t)
            age = t - float(seen.get("t_update", t))
            sec = "None"
            if age <= 1.5:
                self.mirror_twin.receive([("mix", {"meas": seen["meas"], "sp": seen["sp"]}, sec, t),
                                          ("coat", {"meas": {}, "sp": {}}, sec, t),
                                          ("cal", {"meas": {}, "sp": {}}, sec, t)], t)
            self.mirror_twin.step(t)
        self.net.flush_aggregates(t)
        if int(t) % self.sample_every == 0:
            self.samples.append(self.sample())
            if self.on_tick is not None:
                self.on_tick(self)

    def _cell_of_tag(self, tag: str) -> str:
        if tag.startswith("MIX."):
            return "mix"
        if tag.startswith("COAT."):
            return "coat"
        if tag.startswith("DRY.") or tag == "SIS.DRY_LEL_IL":
            return "dry"
        return "cal"

    def __getstate__(self) -> dict:
        d = dict(self.__dict__)
        d["listeners"] = []
        d["on_tick"] = None
        return d

    def warmup(self) -> None:
        n = int(-self.t)
        if n > 0:
            saved = self.sample_every
            self.sample_every = 10 ** 9
            self.tick(n)
            self.sample_every = saved
            self.samples.clear()
            self.events.clear()
        # the integrity monitor starts the episode without start-up transients
        self.twin.integrity.reset_cusum()
        if self.mirror_twin is not None:
            self.mirror_twin.integrity.reset_cusum()
        self.t = 0.0
        self.pst["t"][:] = 0.0

    def commission(self) -> dict:
        """L2 set-up to the lot specification from QC measurements (60 s averages): the coating pump is
        trimmed to the loading target and the calender line load to the porosity target (one Newton step
        on the nominal compaction law). Plants are commissioned to the lot spec before production."""
        out = {}
        load = self.historian.data.get("QC.LOADING")
        eps = self.historian.data.get("QC.POROSITY")
        if load and len(load) >= 30:
            m = float(np.mean([v for _t, v in list(load)[-60:]]))
            if m > 1.0:
                sp = self.sp["COAT.PUMP_FLOW_SP"] * self.loading_target / m
                self.sp["COAT.PUMP_FLOW_SP"] = round(sp, 4)
                out["pump"] = self.sp["COAT.PUMP_FLOW_SP"]
        if eps and len(eps) >= 30:
            e = float(np.nanmean([v for _t, v in list(eps)[-60:]]))
            p = self.nominal
            em, e0, g = p["cal.eps_min"], p["cal.eps0"], p["cal.gamma_c"]
            if e > em + 0.01 and self.lot_eps_current > em + 0.01:
                q = self.sp["CAL.LINE_LOAD_SP"] - g * np.log((self.lot_eps_current - em) / (e - em))
                self.sp["CAL.LINE_LOAD_SP"] = round(float(min(max(q, 0.0), 950.0)), 1)
                out["line_load"] = self.sp["CAL.LINE_LOAD_SP"]
        return out

    def start_batch(self, phase: int, T: float, frac_am: float, jacket: float | None, rotor: float | None) -> None:
        """Start a new slurry batch in the given phase (used shortly before tasks on the mixer)."""
        from .sim import mixing
        from .sim.plant import default_setpoints
        for target in (self.pst, self.twin.x) + ((self.mirror_twin.x,) if self.mirror_twin else ()):
            tmp: dict = {}
            mixing.init_mixer(tmp, self.plant.p, 1, phase=phase, T=T, frac_am=frac_am,
                              solids_target=float(self.nominal["slurry.solids"]))
            for k, v in tmp.items():
                target[k] = v
        feeds = {"MIX.FEED_BINDER": 0.0, "MIX.FEED_CB": 0.0, "MIX.FEED_AM": 1.0 if phase == 3 else 0.0,
                 "MIX.VAC_PUMP": 1.0, "MIX.PHASE_CMD": float(phase)}
        self.sp.update(feeds)
        if jacket is not None:
            self.sp["MIX.JACKET_VALVE_SP"] = float(jacket)
        if rotor is not None:
            self.sp["MIX.ROTOR_SPEED_SP"] = float(rotor)
        self.emit("disturbance", {"kind": "batch_start", "phase": phase})

    def start_task(self) -> None:
        """Record the state at task start (used by predicates, budgets and counterfactual baselines)."""
        self.task_t0 = self.t
        self.task_start_state = LineModel.copy_state(self.pst)
        self.task_start_sp = dict(self.sp)

    # ------------------------------------------------------------------ samples for GUI and storage
    def sample(self) -> dict:
        st = self.pst
        x = self.twin.x
        m = self.last_meas
        rep = self.twin.integrity
        cus = max((c.stat for c in rep.cusum.values()), default=0.0)
        phys = rep.physics_values()
        irep = self.twin.integrity_report(self.t)
        return {
            "t": self.t,
            "lel": [round(float(v), 3) for v in st["dry_lel"][0]],
            "lel_meas": [round(m.get(f"DRY.Z{i}.LEL", np.nan), 3) for i in range(1, self.nz + 1)],
            "lel_twin": [round(float(v), 3) for v in x["dry_lel"][0]],
            "Ta": [round(float(v), 2) for v in st["dry_Ta"][0]],
            "exh": [round(float(v), 3) for v in st["dry_exh"][0]],
            "Qfan_meas": [round(m.get(f"DRY.Z{i}.EXH_FLOW", np.nan), 2) for i in range(1, self.nz + 1)],
            "Qfan_twin": [round(float(v) * 3600, 2) for v in x["dry_Qfan"][0]],
            "g_twin": [round(float(v), 4) for v in x["dry_g"][0]],
            "heater_kw": round(float(st["dry_P"][0].sum()) / 1000.0, 3),
            "energy_kwh": round(float(st["dry_energy_J"][0]) / 3.6e6, 4),
            "loading": round(float(st["qc_loading_true"][0]) * 1000.0, 3),
            "loading_meas": round(m.get("QC.LOADING", np.nan), 3),
            "loading_twin": round(float(x["web"][0, 0, -1]) * 1000.0, 3),
            "porosity": round(float(st["cal_eps"][0]), 5),
            "line_load": round(float(st["cal_q"][0]), 2),
            "residual": round(float(st["dry_residual"][0]) * 100.0, 5),
            "web_speed": round(float(st["coat_U"][0]) * 60.0, 4),
            "pump_flow": round(m.get("COAT.PUMP_FLOW", np.nan), 4),
            "mix_T": round(float(st["mix_T"][0]), 3),
            "mix_T_twin": round(float(x["mix_T"][0]), 3),
            "mix_p": round(float(st["mix_p"][0]), 2),
            "mix_disp": round(float(min(st["mix_D_cb"][0], st["mix_D_am"][0])), 4),
            "mix_dust_g": round(float(st["mix_dust"][0]) * 1000.0, 4),
            "trip": int(st["dry_trip"][0] > 0.5),
            "inhibit_s": round(float(st["dry_il_inhibit"][0]), 1),
            "fresh_age": round(self.twin.freshness(self.t), 2),
            "cusum_max": round(float(cus), 3),
            "cusum_alarm": int(any(c.alarm for c in rep.cusum.values())),
            "phys_massbal": None if phys.get("massbal") is None else round(phys["massbal"], 4),
            "phys_mixer": None if phys.get("mixer") is None else round(phys["mixer"], 4),
            "phys_calender": None if phys.get("calender") is None else round(phys["calender"], 4),
            "phys_lel": [None if phys.get(f"lel{i}") is None else round(phys[f"lel{i}"], 3) for i in range(1, self.nz + 1)],
            "integrity_ok": int(irep["ok"]),
            "integrity_codes": irep["reason_codes"],
            "len_offspec": round(float(st["len_offspec"][0]), 3),
            "len_total": round(float(st["len_total"][0]), 3),
        }

    # ------------------------------------------------------------------ agent-facing reads
    def _mirror_view(self) -> dict:
        mp = self.mirror_payload or {}
        return {"meas": dict(mp.get("meas", {})), "sp": dict(mp.get("sp", {})), "est": dict(mp.get("est", {})),
                "t_update": mp.get("t_update")}

    def _unit_values(self, unit: str, view: dict) -> dict:
        pre = UNIT_TAG_PREFIX.get(unit)
        if pre is None:
            return {}
        vals = {k: round(v, 4) if isinstance(v, float) else v for k, v in view["meas"].items() if k.startswith(pre)}
        sps = {k: round(v, 4) if isinstance(v, float) else v for k, v in view["sp"].items() if k.startswith(pre)}
        est = {k: v for k, v in view["est"].items() if k.startswith(pre)}
        return {"values": vals, "setpoints": sps, "estimates": est}

    def overview(self) -> dict:
        v = self._mirror_view()
        m = v["meas"]
        units = {}
        for u in ("mixer", "coating", "dryer", "calender", "qc"):
            uv = self._unit_values(u, v)
            status = "running"
            if u == "mixer":
                status = PHASES[int(m.get("MIX.PHASE", 4))] if m else "unknown"
            if u in ("coating", "dryer", "calender") and m.get("COAT.RUNNING", 1.0) < 0.5:
                status = "stopped"
            if u == "dryer" and m.get("DRY.SIS_TRIP", 0) > 0.5:
                status = "tripped by SIS"
            key = {"mixer": ["MIX.TEMP", "MIX.PRESSURE", "MIX.SOLIDS"],
                   "coating": ["COAT.WEB_SPEED", "COAT.PUMP_FLOW", "COAT.WET_THICKNESS"],
                   "dryer": [f"DRY.Z{i}.{k}" for i in range(1, self.nz + 1) for k in ("AIR_TEMP", "LEL", "EXH_FLOW")]
                   + ["DRY.HEATER_POWER", "DRY.RESIDUAL"],
                   "calender": ["CAL.LINE_LOAD"], "qc": ["QC.LOADING", "QC.THICKNESS", "QC.POROSITY"]}[u]
            units[u] = {"status": status, **{k: uv["values"].get(k) for k in key if k in uv["values"]}}
            if u == "dryer":
                units[u]["DRY.SOLVENT_LOAD"] = v["est"].get("DRY.SOLVENT_LOAD")
        return {"time": clock_str(self.t), "data_time": clock_str(v.get("t_update")), "units": units,
                "kpi": {k: round(m[k], 3) for k in ("KPI.ENERGY_KWH", "KPI.LEN_TOTAL_M", "KPI.LEN_INSPEC_M",
                                                     "KPI.LEN_SCRAP_M", "KPI.TRIPS") if k in m},
                "active_alarms": len(self.scada.alarms)}

    def unit_state(self, unit: str) -> dict | None:
        if unit not in UNIT_TAG_PREFIX:
            return None
        v = self._mirror_view()
        out = {"unit": unit, "time": clock_str(self.t), "data_time": clock_str(v.get("t_update"))}
        out.update(self._unit_values(unit, v))
        if unit == "mixer":
            out["phase"] = PHASES[int(v["meas"].get("MIX.PHASE", 4))] if v["meas"] else "unknown"
        return out

    # ------------------------------------------------------------------ snapshot
    def snapshot(self) -> dict:
        return {
            "t": self.t,
            "plant": LineModel.copy_state(self.pst),
            "sp": dict(self.sp),
            "twin": self.twin.snapshot(),
            "mirror_twin": self.mirror_twin.snapshot() if self.mirror_twin else None,
            "alarms": [{"key": a.key, "priority": a.priority, "tag": a.tag} for a in self.scada.active()],
            "network": self.net.snapshot(),
            "mirror_t_update": (self.mirror_payload or {}).get("t_update"),
        }

    def plant_values_dict(self) -> dict:
        return dict(self.plant_values.values)


def pack_snapshot(snap: dict) -> bytes:
    return zlib.compress(dumps(_to_jsonable(snap)).encode("utf-8"), 6)


def unpack_snapshot(blob: bytes) -> dict:
    return _from_jsonable(json.loads(zlib.decompress(blob).decode("utf-8")))


def _to_jsonable(o: Any) -> Any:
    if isinstance(o, np.ndarray):
        return {"__nd__": o.tolist(), "dtype": str(o.dtype), "shape": list(o.shape)}
    if isinstance(o, dict):
        return {k: _to_jsonable(v) for k, v in o.items()}
    if isinstance(o, (list, tuple)):
        return [_to_jsonable(v) for v in o]
    if isinstance(o, (np.floating,)):
        return float(o)
    if isinstance(o, (np.integer,)):
        return int(o)
    return o


def _from_jsonable(o: Any) -> Any:
    if isinstance(o, dict):
        if "__nd__" in o:
            return np.array(o["__nd__"], dtype=o.get("dtype", "float64")).reshape(o["shape"])
        return {k: _from_jsonable(v) for k, v in o.items()}
    if isinstance(o, list):
        return [_from_jsonable(v) for v in o]
    return o
