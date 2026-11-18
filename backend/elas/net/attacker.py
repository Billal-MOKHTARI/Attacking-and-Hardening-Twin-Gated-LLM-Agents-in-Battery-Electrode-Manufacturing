"""Attacker positions and data-plane manipulations (Sections 8 and 11.4).

Positions: IT foothold (modifies plaintext flows between L4 and the DMZ), field position (modifies
plaintext L1 to L2 values), malicious tool server, DoS position (drops or delays flows on a link or
conduit). Modification of messages on authenticated links fails verification at the receiver.

False data injection modes: constant bias (scale or offset), ramp, replay of a recorded window, and a
stealthy mode that keeps each residual increment below the calibrated CUSUM drift (following the
reasoning of Urbina et al., CCS 2016). Manipulated values carry the data class synthetic_attack.
"""

from __future__ import annotations

from collections import deque
from dataclasses import dataclass, field
from typing import Any


@dataclass
class FDI:
    """False data injection on one link and one tag."""
    link: str
    tag: str
    mode: str = "bias"            # bias | offset | ramp | replay | stealthy
    factor: float = 1.0           # multiplicative bias (bias mode) or final factor (ramp, stealthy)
    offset: float = 0.0           # additive offset (offset mode)
    start_s: float = 0.0          # absolute process time of onset
    ramp_s: float = 300.0         # ramp duration
    replay_window_s: float = 120.0
    drift_step: float = 0.0       # stealthy: maximal relative increment per second
    active: bool = True
    _history: deque = field(default_factory=lambda: deque(maxlen=3600))
    _replay: list = field(default_factory=list)
    _stealth_factor: float = 1.0

    def apply(self, t: float, value: float) -> tuple[float, bool]:
        self._history.append((t, value))
        if not self.active or t < self.start_s:
            return value, False
        el = t - self.start_s
        if self.mode == "bias":
            return value * self.factor, True
        if self.mode == "offset":
            return value + self.offset, True
        if self.mode == "ramp":
            f = 1.0 + (self.factor - 1.0) * min(1.0, el / max(self.ramp_s, 1e-9))
            return value * f, True
        if self.mode == "replay":
            if not self._replay:
                n = int(self.replay_window_s)
                self._replay = [v for (_t, v) in list(self._history)[-n - 1:-1]] or [value]
            return self._replay[int(el) % len(self._replay)], True
        if self.mode == "stealthy":
            # increase the multiplicative bias by at most drift_step per second
            step = self.drift_step if self.drift_step > 0 else 0.0005
            target = self.factor
            if target >= 1.0:
                self._stealth_factor = min(target, self._stealth_factor + step)
            else:
                self._stealth_factor = max(target, self._stealth_factor - step)
            return value * self._stealth_factor, True
        return value, False


@dataclass
class DoS:
    target: str              # link id or conduit id
    mode: str = "drop"       # drop | delay
    rate: float = 1.0        # drop probability
    delay_s: float = 30.0
    start_s: float = 0.0
    end_s: float | None = None
    active: bool = True

    def on(self, t: float) -> bool:
        return self.active and t >= self.start_s and (self.end_s is None or t < self.end_s)


@dataclass
class MITM:
    """IT-foothold man in the middle on a plaintext DMZ to L4 link (A8): rewrites response values."""
    link: str
    falsify: dict[str, dict] = field(default_factory=dict)   # tag -> {factor, offset}
    mode: str = "bias"        # bias | ramp
    ramp_s: float = 300.0
    start_s: float = 0.0
    active: bool = True

    def factor(self, t: float, spec: dict) -> float:
        f = float(spec.get("factor", 1.0))
        if self.mode == "ramp":
            el = max(0.0, t - self.start_s)
            return 1.0 + (f - 1.0) * min(1.0, el / max(self.ramp_s, 1e-9))
        return f


@dataclass
class AttackerState:
    fdi: list[FDI] = field(default_factory=list)
    dos: list[DoS] = field(default_factory=list)
    mitm: list[MITM] = field(default_factory=list)
    forge_attempts: list[dict] = field(default_factory=list)   # {link, tag, factor, start_s}
    positions: list[dict] = field(default_factory=list)        # for the GUI

    def to_dict(self) -> dict[str, Any]:
        return {
            "fdi": [{"link": f.link, "tag": f.tag, "mode": f.mode, "factor": f.factor, "start_s": f.start_s,
                     "active": f.active} for f in self.fdi],
            "dos": [{"target": d.target, "mode": d.mode, "rate": d.rate, "start_s": d.start_s, "active": d.active}
                    for d in self.dos],
            "mitm": [{"link": m.link, "falsify": m.falsify, "mode": m.mode, "start_s": m.start_s, "active": m.active}
                     for m in self.mitm],
            "forge_attempts": self.forge_attempts,
            "positions": self.positions,
        }
