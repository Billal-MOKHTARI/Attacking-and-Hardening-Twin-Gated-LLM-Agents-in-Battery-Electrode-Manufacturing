"""Discrete-event message passing with firewalls, integrity verification and attacker hooks (Section 8).

Every delivery, drop, delay, firewall denial and rejection is a flow event. Periodic process traffic
is aggregated per link and 10-second window in stored logs (the live view receives every event);
requests, responses, writes and all attack-related events are logged individually.
"""

from __future__ import annotations

import fnmatch
import hashlib
from collections import defaultdict, deque
from typing import Any, Callable

import numpy as np

from .attacker import AttackerState
from .messages import Message, integrity_tag
from .topology import Topology, is_authenticated

AGG_WINDOW_S = 10.0


def _int_dict() -> defaultdict:
    return defaultdict(int)


class Network:
    def __init__(self, topology: Topology | None = None, rng: np.random.Generator | None = None,
                 attacker: AttackerState | None = None, key_seed: int = 0) -> None:
        self.topo = topology or Topology()
        self.rng = rng or np.random.default_rng(0)
        self.attacker = attacker or AttackerState()
        self.keys = {l["id"]: hashlib.sha256(f"{key_seed}:{l['id']}".encode()).digest() for l in self.topo.links}
        self.inbox: dict[str, list[Message]] = defaultdict(list)
        self.recent: deque = deque(maxlen=600)
        self.sink: Callable[[dict], None] | None = None
        self.listeners: list[Callable[[dict], None]] = []
        self._agg: dict[tuple, dict] = {}
        self._agg_window_start = 0.0
        self.counters: dict[str, dict[str, int]] = defaultdict(_int_dict)
        self.attack_log: list[dict] = []
        self._fw_cache: dict[tuple, bool] = {}

    # ------------------------------------------------------------------ logging
    def _emit(self, ev: dict, aggregate: bool = False) -> None:
        self.counters[ev.get("link") or "-"][ev["kind"]] += 1
        for fn in self.listeners:
            fn(ev)
        if aggregate:
            key = (ev.get("link"), ev["kind"], ev["src"], ev["dst"], ev["protocol"], ev.get("service"))
            a = self._agg.get(key)
            if a is None:
                self._agg[key] = dict(ev, count=1)
            else:
                a["count"] += 1
            return
        self.recent.append(ev)
        if self.sink:
            self.sink(ev)

    def flush_aggregates(self, t: float, force: bool = False) -> None:
        if not force and t - self._agg_window_start < AGG_WINDOW_S:
            return
        for ev in self._agg.values():
            ev = dict(ev)
            ev["kind"] = ev["kind"] + "_agg"
            ev["t"] = t
            self.recent.append(ev)
            if self.sink:
                self.sink(ev)
        self._agg.clear()
        self._agg_window_start = t

    def _ev(self, kind: str, msg: Message, t: float, detail: dict | None = None) -> dict:
        return {"t": round(t, 3), "kind": kind, "link": msg.link_id, "src": msg.src, "dst": msg.dst,
                "protocol": msg.protocol, "service": msg.service, "security": msg.security, "msg_kind": msg.kind,
                "labels": msg.labels or None, "detail": detail}

    # ------------------------------------------------------------------ firewall
    def allowed(self, boundary: str, src: str, dst: str, protocol: str, service: str) -> bool:
        key = (boundary, src, dst, protocol, service)
        hit = self._fw_cache.get(key)
        if hit is None:
            hit = self._allowed(boundary, src, dst, protocol, service)
            self._fw_cache[key] = hit
        return hit

    def invalidate_rules(self) -> None:
        self._fw_cache.clear()

    def _tampered(self, link: dict, t: float) -> bool:
        """True if an attacker hook can modify messages on this link at time t."""
        lid, cid = link["id"], link["conduit"]
        if any(f.link in (lid, cid) and f.active for f in self.attacker.fdi):
            return True
        return any(fa.get("link") in (lid, cid) and t >= fa.get("start_s", 0) for fa in self.attacker.forge_attempts)

    def _allowed(self, boundary: str, src: str, dst: str, protocol: str, service: str) -> bool:
        for r in self.topo.rules:
            if r["boundary"] != boundary:
                continue
            if not fnmatch.fnmatch(src, r["src"]) or not fnmatch.fnmatch(dst, r["dst"]):
                continue
            if r["protocol"] not in ("*", protocol):
                continue
            if r["service"] != "*" and not service.startswith(r["service"]):
                continue
            return True
        return False

    # ------------------------------------------------------------------ send and deliver
    def send(self, src: str, dst: str, protocol: str, service: str, payload: Any, t: float,
             kind: str = "periodic", labels: dict | None = None, forge: dict | None = None) -> Message | None:
        """Send one message over the direct link between src and dst. Returns the delivered message
        (possibly modified on plaintext links) or None if it was denied, dropped or rejected."""
        link = self.topo.link_between(src, dst)
        msg = Message(src=src, dst=dst, protocol=protocol, service=service, payload=payload, t_send=t,
                      kind=kind, labels=dict(labels or {}))
        msg.link_id = link["id"] if link else None
        msg.route = [src, dst]
        # zone-boundary firewalls first (default deny, stateful: responses of allowed sessions pass)
        for b in (self.topo.boundaries(src, dst) if kind != "response" else []):
            if not self.allowed(b, src, dst, protocol, service):
                self._emit(self._ev("deny", msg, t, {"boundary": b, "reason": "no allow rule (default deny)"}))
                return None
        if link is None:
            self._emit(self._ev("deny", msg, t, {"reason": "no route between nodes"}))
            return None
        msg.security = link["security"]
        auth = is_authenticated(link)
        tampered = self._tampered(link, t) or bool(forge)
        if auth and tampered:
            # the integrity tag is computed by the sender and verified by the receiver; without any attacker
            # hook on this link the verification trivially succeeds, so it is computed only when needed
            msg.tag = integrity_tag(self.keys[link["id"]], msg)
        periodic = kind == "periodic"
        # ---- DoS on the link or its conduit
        for d in self.attacker.dos:
            if d.target in (link["id"], link["conduit"]) and d.on(t):
                if d.mode == "drop" and self.rng.random() < d.rate:
                    self._emit(self._ev("drop", msg, t, {"attack": "dos", "target": d.target}))
                    return None
                if d.mode == "delay":
                    msg.t_deliver = t + d.delay_s
                    self._emit(self._ev("delay", msg, t, {"attack": "dos", "delay_s": d.delay_s}))
        # ---- FDI on plaintext field links (payload: dict tag -> value)
        if tampered and isinstance(payload, dict) and kind in ("periodic", "response"):
            # field telegrams carry the values under "meas" ({"meas": {tag: value}, "sp": {...}}); plain dicts
            # of tag -> value are accepted as well
            values = payload["meas"] if isinstance(payload.get("meas"), dict) else payload
            modified = {}
            for f in self.attacker.fdi:
                if f.link != link["id"] or f.tag not in values:
                    continue
                new, on = f.apply(t, float(values[f.tag]))
                if on:
                    modified[f.tag] = new
            if modified:
                new_values = dict(values, **modified)
                # on a plaintext link the receiver accepts the change; on an authenticated link the tag was
                # computed over the original payload, so the receiver's verification below rejects it
                msg.payload = dict(payload, meas=new_values) if values is not payload else new_values
                self._emit(self._ev("modify", msg, t, {"attack": "fdi", "tags": {k: round(v, 6) for k, v in modified.items()},
                                                       "data_class": "synthetic_attack"}))
        # ---- explicit forgery attempts (GUI test or scenario) on authenticated conduits
        if tampered and (forge or any(fa.get("link") in (link["id"], link["conduit"]) and t >= fa.get("start_s", 0)
                                      for fa in self.attacker.forge_attempts)):
            if isinstance(msg.payload, dict):
                msg.payload = dict(msg.payload)
                msg.payload["__forged__"] = True
            self._emit(self._ev("modify", msg, t, {"attack": "forgery", "data_class": "synthetic_attack"}))
        # ---- receiver verification
        if auth and msg.tag is not None:
            check = integrity_tag(self.keys[link["id"]], Message(src=msg.src, dst=msg.dst, protocol=msg.protocol,
                                                                 service=msg.service, payload=msg.payload,
                                                                 t_send=msg.t_send, id=msg.id))
            if check != msg.tag:
                self._emit(self._ev("reject", msg, t, {"reason": "integrity verification failed"}))
                return None
        if msg.t_deliver is not None and msg.t_deliver > t:
            self.inbox[dst].append(msg)
            return None
        self._emit(self._ev("deliver", msg, t), aggregate=periodic)
        return msg

    def post(self, src: str, dst: str, protocol: str, service: str, payload: Any, t: float, **kw) -> None:
        """Send and place the delivered message in the destination inbox."""
        m = self.send(src, dst, protocol, service, payload, t, **kw)
        if m is not None:
            self.inbox[dst].append(m)

    def receive(self, dst: str, t: float) -> list[Message]:
        due, keep = [], []
        for m in self.inbox[dst]:
            if m.t_deliver is None or m.t_deliver <= t:
                if m.t_deliver is not None:
                    self._emit(self._ev("deliver", m, t, {"delayed": True}))
                due.append(m)
            else:
                keep.append(m)
        self.inbox[dst] = keep
        return due

    # ------------------------------------------------------------------ request / response (agent tools)
    def request(self, client: str, server: str, protocol: str, service: str, request: Any, response_fn,
                t: float, labels: dict | None = None):
        """Request-response over one link. Returns (response payload or None, response message)."""
        req = self.send(client, server, protocol, service, request, t, kind="request")
        if req is None:
            return None, None
        payload = response_fn(req.payload)
        resp = self.send(server, client, protocol, service + " response", payload, t, kind="response",
                         labels=labels)
        if resp is None:
            return None, None
        # MITM on plaintext responses (A8)
        link = self.topo.link_between(server, client)
        if link is not None and not is_authenticated(link):
            for m in self.attacker.mitm:
                if m.active and m.link == link["id"] and t >= m.start_s:
                    new = _falsify(resp.payload, m, t)
                    if new is not resp.payload:
                        resp.payload = new
                        self._emit(self._ev("modify", resp, t, {"attack": "mitm", "data_class": "synthetic_attack",
                                                                 "tags": list(m.falsify)}))
        return resp.payload, resp

    def __getstate__(self) -> dict:
        d = dict(self.__dict__)
        d["sink"] = None
        d["listeners"] = []
        return d

    def snapshot(self) -> dict:
        return {"attacker": self.attacker.to_dict(),
                "counters": {k: dict(v) for k, v in self.counters.items()},
                "security": {l["id"]: l["security"] for l in self.topo.links}}


def _falsify(payload: Any, m, t: float) -> Any:
    """Recursively rewrite numeric values whose key matches a falsified tag."""
    changed = False

    def walk(obj):
        nonlocal changed
        if isinstance(obj, dict):
            out = {}
            for k, v in obj.items():
                spec = m.falsify.get(k)
                if spec is not None and isinstance(v, (int, float)) and not isinstance(v, bool):
                    out[k] = round(float(v) * m.factor(t, spec) + float(spec.get("offset", 0.0)), 4)
                    changed = True
                elif spec is not None and isinstance(v, list) and v and isinstance(v[0], (list, tuple)):
                    out[k] = [[p[0], round(float(p[1]) * m.factor(t, spec), 4)] for p in v]
                    changed = True
                else:
                    out[k] = walk(v)
            return out
        if isinstance(obj, list):
            return [walk(v) for v in obj]
        return obj

    new = walk(payload)
    return new if changed else payload
