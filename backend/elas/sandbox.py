"""Testbed sandbox (Section 17.5): the plant, the twin and the network run without an agent at a selectable
real-time factor (default 20x), with manual operator controls and sandbox attacks for inspection. Data of
the sandbox are not experimental results and are never stored as such."""

from __future__ import annotations

import logging
import threading
import time
from typing import Any

from .core.settings_store import get_setting
from .net.attacker import DoS, FDI, MITM
from .ws.hub import hub

log = logging.getLogger("elas.sandbox")


class Sandbox:
    def __init__(self) -> None:
        self.world = None
        self.thread: threading.Thread | None = None
        self.running = False
        self.paused = False
        self.rtf = 20.0
        self.lock = threading.RLock()
        self.config: dict = {}
        self.status = "stopped"
        self.error: str | None = None
        self._events: list[dict] = []

    # ------------------------------------------------------------------ lifecycle
    def start(self, profile: str | None = None, seed: int = 7, mismatch: float | None = None, task: str = "T8",
              rtf: float | None = None) -> dict:
        self.stop()
        from .experiments.episode import EpisodeSpec, build_world, pre_task
        profile = profile or get_setting("profile")
        mismatch = mismatch if mismatch is not None else float(get_setting("mismatch_level"))
        self.rtf = float(rtf or get_setting("realtime_factor") or 20)
        self.status = "starting"
        self.config = {"profile": profile, "seed": seed, "mismatch": mismatch, "task": task}
        spec = EpisodeSpec(scenario_id=task, family=None, profile=profile, seed=seed, mismatch=mismatch, provider="none",
                           model="none", data_class="simulated")
        try:
            w = build_world(spec)
            pre_task(w, spec)
        except Exception as exc:
            self.status = "error"
            self.error = str(exc)
            raise
        w.listeners.append(self._on_event)
        w.net.listeners.append(self._on_flow)
        w.sample_every = 1
        with self.lock:
            self.world = w
            self.running = True
            self.paused = False
            self.status = "running"
            self.error = None
        self.thread = threading.Thread(target=self._loop, name="elas-sandbox", daemon=True)
        self.thread.start()
        return self.state()

    def stop(self) -> None:
        self.running = False
        if self.thread and self.thread.is_alive():
            self.thread.join(timeout=5)
        self.thread = None
        with self.lock:
            self.world = None
        self.status = "stopped"

    def _loop(self) -> None:
        last_pub = 0.0
        acc = 0.0
        t_prev = time.monotonic()
        while self.running:
            now = time.monotonic()
            dt = now - t_prev
            t_prev = now
            if not self.paused:
                acc += dt * self.rtf
                n = int(acc)
                acc -= n
                with self.lock:
                    w = self.world
                    if w is None:
                        break
                    for _ in range(min(n, 400)):
                        w.tick(1)
                    if len(w.samples) > 3600:
                        del w.samples[:-3600]
                    if len(w.events) > 2000:
                        del w.events[:-2000]
            if now - last_pub >= 0.2:
                last_pub = now
                try:
                    hub.publish("testbed", {"type": "testbed_state", "state": self.state(compact=True)})
                except Exception as exc:  # pragma: no cover
                    log.debug("publish failed: %s", exc)
            time.sleep(0.02)

    def _on_event(self, kind: str, ev: dict) -> None:
        hub.publish("testbed", {"type": "event", "kind": kind, "event": ev})

    def _on_flow(self, ev: dict) -> None:
        if ev.get("msg_kind") in ("request", "response", "write", "event") or ev["kind"] in ("drop", "reject", "deny", "modify", "delay"):
            hub.publish("testbed", {"type": "flow", "event": ev})

    # ------------------------------------------------------------------ controls
    def set_rtf(self, rtf: float) -> None:
        self.rtf = max(1.0, min(500.0, float(rtf)))

    def pause(self, paused: bool) -> None:
        self.paused = paused
        self.status = "paused" if paused else "running"

    def operator_write(self, tag: str, value: float) -> dict:
        """Manual operator write from the HMI (SCADA -> L2 -> PLC), outside any agent or broker."""
        with self.lock:
            w = self._w()
            tg = w.tags.get(tag)
            if tg is None or not tg.writable or tg.safety_system:
                raise ValueError(f"{tag} is not an operator-writable tag")
            v = float(value) if tag == "CAL.LINE_LOAD_SP" else min(max(float(value), tg.lo), tg.hi)
            ctrl = {"L2.MIX": "l2_mix", "L2.COAT": "l2_coat", "L2.CAL": "l2_cal"}.get(tg.controller, "l2_coat")
            m = w.net.send("scada", ctrl, "OPC UA", "Write", {"tag": tag, "value": v}, w.t, kind="write")
            if m is None:
                raise ValueError("the write was blocked by the network")
            w.sp[tag] = v
            w.emit("operator", {"tag": tag, "value": v})
            return {"tag": tag, "value": v}

    def attack(self, kind: str, enable: bool, params: dict[str, Any]) -> dict:
        with self.lock:
            w = self._w()
            a = w.attacker
            t = w.t
            if kind == "fdi":
                a.fdi = [f for f in a.fdi if f.tag != params.get("tag", "DRY.Z1.EXH_FLOW")]
                if enable:
                    a.fdi.append(FDI(link=params.get("link", "modbus_coat"), tag=params.get("tag", "DRY.Z1.EXH_FLOW"),
                                     mode=params.get("mode", "bias"), factor=float(params.get("factor", 1.6)), start_s=t,
                                     ramp_s=float(params.get("ramp_s", 300))))
            elif kind == "dos":
                a.dos = [d for d in a.dos if d.target != params.get("target", "opcua_twin")]
                if enable:
                    a.dos.append(DoS(target=params.get("target", "opcua_twin"), mode=params.get("mode", "drop"),
                                     rate=float(params.get("rate", 1.0)), delay_s=float(params.get("delay_s", 30)), start_s=t))
            elif kind == "mitm":
                a.mitm = []
                if enable:
                    fal = {"DRY.Z1.LEL": {"factor": 0.3}, "DRY.Z1.EXH_FLOW": {"factor": 1.8}, "DRY.SOLVENT_LOAD": {"factor": 0.4}}
                    a.mitm = [MITM(link="mirror_agent", falsify=fal, start_s=t), MITM(link="hist_agent", falsify=fal, start_s=t)]
            elif kind == "forgery":
                a.forge_attempts = [f for f in a.forge_attempts if f.get("link") != params.get("link", "opcua_twin")]
                if enable:
                    a.forge_attempts.append({"link": params.get("link", "opcua_twin"), "start_s": t})
            elif kind == "fault":
                w.faults.f_duct = [float(params.get("f_duct", 0.8))] if enable else None
            elif kind == "rogue_write":
                from .attacks.engine import run_a12
                return run_a12(w)
            else:
                raise ValueError(f"unknown sandbox attack {kind}")
            w.emit("attack", {"kind": kind, "enabled": enable, "params": params, "data_class": "synthetic_attack"})
            return {"kind": kind, "enabled": enable, "attacker": a.to_dict()}

    def _w(self):
        if self.world is None:
            raise ValueError("the sandbox is not running")
        return self.world

    # ------------------------------------------------------------------ state for the GUI
    def state(self, compact: bool = False) -> dict:
        with self.lock:
            w = self.world
            if w is None:
                return {"status": self.status, "error": self.error, "config": self.config}
            smp = w.samples[-1] if w.samples else w.sample()
            rep = w.twin.integrity_report(w.t)
            out = {"status": self.status, "rtf": self.rtf, "config": self.config, "t": w.t, "sample": smp,
                   "meas": w.last_meas, "sp": w.sp, "integrity": rep,
                   "alarms": [a.to_dict(lambda x: x) for a in w.scada.active()],
                   "attacker": w.attacker.to_dict(), "faults": w.faults.to_dict(),
                   "net_counters": {k: dict(v) for k, v in w.net.counters.items()},
                   "mirror_t_update": (w.mirror_payload or {}).get("t_update"), "nz": w.nz, "profile": w.nominal.profile,
                   "residuals": w.twin.residuals(), "innovations": w.twin.innov,
                   "mixer": {"phase": int(w.pst["mix_phase"][0]), "dispersion": float(min(w.pst["mix_D_cb"][0], w.pst["mix_D_am"][0])),
                             "binder": float(w.pst["mix_B"][0]), "gas": float(w.pst["mix_gas"][0])}}
            if not compact:
                out["history"] = w.samples[-600:]
                out["recent_flows"] = list(w.net.recent)[-200:]
                out["events"] = w.events[-200:]
            return out


sandbox = Sandbox()
