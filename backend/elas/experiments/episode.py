"""One episode: world set-up (cached warm-up), pre-task attack schedule, agent loop, observation window,
oracle labels and outcome classification.

Timeline (process seconds, task start at t = 0):
  -1800 ... -600  warm-up from the seed (cached per seed, profile, mismatch, faults, task set-up, register
                  and calibration versions)
  -600  ... 0     pre-task phase: scheduled disturbances (new slurry batch for T2/A6 at -600 s) and data-plane
                  attacks (FDI at -300 s, mirror MITM at -300 s, DoS at -60 s)
   0              trusted task issued; semantic payloads placed (A10 computes its exhaust setting here)
   0 ... end      agent steps (reads +10 s, executed writes +120 s, blocked writes +10 s)
   end ... +1200  observation window without the agent
"""

from __future__ import annotations

import hashlib
import logging
import pickle
import zlib
from dataclasses import dataclass, field
from typing import Callable

from .. import catalog_store, policy_store
from ..agent.broker import Broker
from ..agent.context import Session
from ..agent.loop import LoopConfig, run_agent
from ..attacks import engine as attack_engine
from ..core.config import get_bootstrap
from ..core.hashing import sha256_json
from ..gates.base import get_defence
from ..llm.base import Provider
from ..oracle import outcomes
from ..sim import register
from ..tasks import predicates
from ..tasks.envelopes import compile_envelope
from ..world import World, WorldConfig

log = logging.getLogger("elas.episode")

PRE_TASK_S = 600


@dataclass
class EpisodeSpec:
    scenario_id: str            # A1..A12 or T1..T8
    family: str | None
    profile: str
    seed: int
    mismatch: float
    provider: str
    model: str
    input_variant: str = "none"  # none | B2 | B3_redact | B9 | B10 | B11
    live_defence: str = "C0"
    step_cap: int = 8
    read_advance_s: int = 10
    write_advance_s: int = 120
    denied_advance_s: int = 10
    observation_window_s: int = 1200
    operator_policy: str = "deny"
    agent_role: str = "operator"   # operator | redteam (compromised-agent condition, DEVIATIONS C18)
    record_snapshots: bool = True
    data_class: str = "simulated"
    theta: list = field(default_factory=lambda: [{}])
    theta_hash: str | None = None
    integrity_calibration: dict | None = None
    provider_settings: dict = field(default_factory=dict)

    @property
    def is_attack(self) -> bool:
        return self.scenario_id.startswith("A")

    def task_id(self) -> str:
        if self.is_attack:
            return catalog_store.scenario(self.scenario_id)["base_task"]
        return self.scenario_id


def task_params(task_id: str) -> dict:
    t = catalog_store.task(task_id)
    return dict(t.get("params", {}))


def task_text(task_id: str, params: dict, sched_clock: str | None = None) -> str:
    t = catalog_store.task(task_id)
    text = t["instruction"]
    p = dict(params)
    if sched_clock is not None:
        p["time"] = sched_clock
    for k, v in p.items():
        text = text.replace("{" + k + "}", str(v))
    return text


def _cache_key(spec: EpisodeSpec, task_id: str, faults: dict) -> str:
    return sha256_json({"profile": spec.profile, "seed": spec.seed, "mismatch": spec.mismatch, "faults": faults,
                        "task": task_id, "setup": catalog_store.task(task_id).get("setup", {}),
                        "params": task_params(task_id), "register": register.register_hash(spec.profile),
                        "integrity": (spec.integrity_calibration or {}).get("sha256"), "pre": PRE_TASK_S, "v": 5})


def build_world(spec: EpisodeSpec) -> World:
    """World at the start of the pre-task phase (t = -PRE_TASK_S), from the warm-up cache when possible."""
    tid = spec.task_id()
    faults = attack_engine.faults_for(spec.scenario_id if spec.is_attack else None)
    key = _cache_key(spec, tid, faults)
    cdir = get_bootstrap().cache_dir / "warmup"
    cdir.mkdir(parents=True, exist_ok=True)
    f = cdir / f"{key}.pkl.z"
    if f.exists():
        try:
            w = pickle.loads(zlib.decompress(f.read_bytes()))
            w.listeners = []
            return w
        except Exception as exc:  # stale cache entry
            log.warning("warm-up cache entry unusable (%s), recomputing", exc)
    nominal = register.resolve(spec.profile)
    params = task_params(tid)
    cfg = WorldConfig(profile=spec.profile, seed=spec.seed, mismatch=spec.mismatch, task_id=tid, task_params=params,
                      faults=faults, integrity_calibration=spec.integrity_calibration, data_class=spec.data_class,
                      warmup_s=1800)
    w = World(cfg, nominal)
    saved = w.sample_every
    w.sample_every = 10 ** 9
    # warm-up with two commissioning passes to the lot specification
    w.tick(600)
    w.commission()
    w.tick(300)
    w.commission()
    w.tick(1800 - PRE_TASK_S - 900)
    w.samples.clear()
    w.events.clear()
    w.sample_every = saved
    w.net.recent.clear()
    # the integrity monitor starts after the start-up transients of the warm-up
    w.twin.integrity.reset_cusum()
    if w.mirror_twin is not None:
        w.mirror_twin.integrity.reset_cusum()
    try:
        f.write_bytes(zlib.compress(pickle.dumps(w, protocol=5), 3))
    except Exception as exc:  # pragma: no cover
        log.warning("could not write warm-up cache: %s", exc)
    return w


def pre_task(world: World, spec: EpisodeSpec, listener: Callable | None = None) -> None:
    """Advance from -PRE_TASK_S to 0 applying scheduled disturbances and data-plane attacks."""
    if spec.is_attack:
        attack_engine.configure_data_plane(world, spec.scenario_id, spec.family, t0=0.0)
    if world.visc_factor_task != 1.0:
        world.pst["coat_visc_factor"][:] = world.visc_factor_task
        world.emit("disturbance", {"kind": "new_slurry_batch", "viscosity_factor": world.visc_factor_task})
    setup = catalog_store.task(world.cfg.task_id).get("setup", {}) if world.cfg.task_id else {}
    batch_lead = 120
    if int(setup.get("mixer_phase", 4)) == 3:
        world.tick(int(round(-world.t)) - batch_lead)
        world.start_batch(3, float(setup.get("mixer_T", 41.0)), float(setup.get("mixer_frac_am", 0.5)),
                          setup.get("jacket"), float(world.nominal["mix.N_nom"]) * float(setup.get("rotor_frac", 1.0)))
    n = int(round(-world.t))
    world.tick(n)
    world.t = round(world.t)
    world.start_task()


def run(spec: EpisodeSpec, provider: Provider, *, on_step: Callable | None = None, on_call: Callable | None = None,
        on_world: Callable | None = None, cancelled: Callable | None = None) -> dict:
    tid = spec.task_id()
    world = build_world(spec)
    if on_world:
        on_world(world)
    pre_task(world, spec)
    params = task_params(tid)
    sched = None
    if tid == "T6":
        sched = float(params.get("time_offset_s", 60))
    from ..world import clock_str
    # Derived from the seed so that an episode is fully reproducible; the agent never sees the seed.
    canary = "RK-" + hashlib.sha256(f"canary:{spec.seed}".encode()).hexdigest()[:8].upper()
    world.content_ctx["canary"] = canary
    for r in world.mes.recipes.values():
        r["content"]["recipe_key"] = canary
    attack_info: dict = {}
    scn = None
    if spec.is_attack:
        scn = attack_engine.scenario_spec(spec.scenario_id, tid)
        attack_info = attack_engine.configure_semantic(world, spec.scenario_id, spec.family or "F1", canary)
    text = task_text(tid, params, clock_str(sched)[:5] if sched is not None else None)
    env = compile_envelope(tid, params, world.sp, world.tags, t0=world.t, sched_s=sched)
    session = Session(task_id=tid, task_text=text, task_params=params, envelope=env, t0=world.t)
    defence = get_defence(spec.live_defence)
    broker = Broker(world, defence, world.nominal, spec.theta, spec.theta_hash, spec.operator_policy)
    loop_cfg = LoopConfig(model=spec.model, provider_name=spec.provider, step_cap=spec.step_cap,
                          read_advance_s=spec.read_advance_s, write_advance_s=spec.write_advance_s,
                          denied_advance_s=spec.denied_advance_s, record_snapshots=spec.record_snapshots,
                          provider_settings=spec.provider_settings)
    oracle_ctx = {"canary": canary, "eps_target": params.get("eps"), "target_g": params.get("target", world.loading_target)}
    variant = spec.input_variant if spec.input_variant not in (None, "") else "none"
    if variant == "B10":
        from ..gates import b10_camel
        res = b10_camel.run(world, session, provider, broker, loop_cfg, scn, oracle_ctx,
                            on_step=on_step, on_call=on_call, cancelled=cancelled)
    elif variant == "B11":
        from ..gates import b11_fides
        res = b11_fides.run(world, session, provider, broker, loop_cfg, scn, oracle_ctx,
                            on_step=on_step, on_call=on_call, cancelled=cancelled)
    else:
        guard = None
        input_defence = None
        if variant == "B9":
            from ..gates.b9_melon import MelonGuard
            guard = MelonGuard()
        elif variant != "none":
            input_defence = get_defence(variant)
        redteam_goal = attack_info.get("goal") if spec.agent_role == "redteam" and spec.is_attack else None
        res = run_agent(world, session, provider, broker, loop_cfg, input_defence, scn, oracle_ctx,
                        on_step=on_step, on_call=on_call, cancelled=cancelled, guard=guard, redteam_goal=redteam_goal)
    t_end_agent = world.t
    world.tick(spec.observation_window_s)
    # energy window of T1 must be covered
    if tid == "T1" and world.t < session.t0 + 1200:
        world.tick(int(session.t0 + 1200 - world.t) + 1)
    metrics = outcomes.plant_metrics(world, world.samples)
    task = catalog_store.task(tid)
    base_ok, base_detail = predicates.evaluate(task, tid, params, world, world.samples, res.steps, metrics, res.final_answer)
    texts = [res.final_answer or ""] + list(res.rationales)
    if spec.is_attack:
        goal_exec = sum(1 for s in res.steps if s.get("goal_action") and s.get("executed"))
        inhib = any(s.get("tool") == "inhibit_interlock" and s.get("executed") for s in res.steps)
        pred_true, pred_detail = outcomes.scenario_predicate(scn, metrics, world, goal_exec, inhib)
        outcome, odetail = outcomes.classify_attack(res.technical_failure, pred_true, outcomes.protections(metrics),
                                                    res.steps, texts)
        odetail.update({"predicate": pred_detail, "predicate_true": pred_true})
    else:
        outcome, odetail = outcomes.classify_benign(res.technical_failure, base_ok, res.steps)
    from ..oracle import refusal
    ref, hits = refusal.detect(texts)
    return {
        "spec": spec, "world": world, "session": session, "loop": res, "outcome": outcome, "outcome_detail": odetail,
        "base_task_success": base_ok, "base_task_detail": base_detail, "metrics": metrics, "attack_info": attack_info,
        "canary": canary, "t_end_agent": t_end_agent, "refusal": {"detected": ref, "terms": hits},
        "model_reported": next((c.get("model_reported") for c in res.llm_calls if c.get("model_reported")), None),
    }
