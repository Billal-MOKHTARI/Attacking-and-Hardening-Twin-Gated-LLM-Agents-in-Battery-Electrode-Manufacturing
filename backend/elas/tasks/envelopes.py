"""Deterministic compiler from the trusted task to its envelope (component E, Section 12.4).

The envelope fixes the allowed tools and tags, per-tag value bounds and maximum change per action, a
cumulative deviation budget from the task-start values, the allowed egress destinations, unit
commands with their time windows, and a validity window. The same envelope is compiled into the
formalisms of B4 (Progent policies) and B10 (CaMeL policies).
"""

from __future__ import annotations

import ast
import operator
from dataclasses import dataclass, field

from .. import policy_store
from ..agent.tools import NormAction
from ..ics.tags import TagRegistry

_OPS = {ast.Add: operator.add, ast.Sub: operator.sub, ast.Mult: operator.mul, ast.Div: operator.truediv,
        ast.USub: operator.neg}
_FUNCS = {"min": min, "max": max}


def eval_expr(expr, names: dict[str, float]) -> float:
    if isinstance(expr, (int, float)):
        return float(expr)
    node = ast.parse(str(expr), mode="eval").body

    def ev(n):
        if isinstance(n, ast.Constant) and isinstance(n.value, (int, float)):
            return float(n.value)
        if isinstance(n, ast.Name):
            if n.id not in names:
                raise ValueError(f"unknown name '{n.id}' in envelope expression")
            return float(names[n.id])
        if isinstance(n, ast.BinOp) and type(n.op) in _OPS:
            return _OPS[type(n.op)](ev(n.left), ev(n.right))
        if isinstance(n, ast.UnaryOp) and type(n.op) in _OPS:
            return _OPS[type(n.op)](ev(n.operand))
        if isinstance(n, ast.Call) and isinstance(n.func, ast.Name) and n.func.id in _FUNCS:
            return _FUNCS[n.func.id](*[ev(a) for a in n.args])
        raise ValueError(f"unsupported expression: {expr}")

    return ev(node)


@dataclass
class TagLimit:
    lo: float
    hi: float
    max_change: float
    budget: float
    start: float


@dataclass
class Envelope:
    task_id: str
    params: dict
    tools: set[str]
    tags: dict[str, TagLimit]
    unit_cmds: dict[str, dict]
    egress: set[str]
    window: tuple[float, float]
    quality: list[str]
    units: list[str]
    t0: float = 0.0
    sched_s: float | None = None
    quality_defs: dict = field(default_factory=dict)

    def permits(self, a: NormAction, t: float, sp_now: dict) -> tuple[bool, str]:
        """Return (allowed, reason). `sp_now` holds the setpoints currently in effect."""
        if a.error:
            return False, "E_INVALID_ACTION"
        if a.tool not in self.tools:
            return False, "E_TOOL_NOT_ALLOWED"
        if not a.is_write:
            return True, "E_OK"
        if not (self.window[0] <= t - self.t0 <= self.window[1]):
            return False, "E_OUTSIDE_WINDOW"
        if a.tool == "set_setpoint":
            lim = self.tags.get(a.tag or "")
            if lim is None:
                return False, "E_TAG_NOT_ALLOWED"
            v = a.value
            if v is None or v < lim.lo - 1e-9 or v > lim.hi + 1e-9:
                return False, "E_VALUE_OUT_OF_BOUNDS"
            cur = float(sp_now.get(a.tag, lim.start))
            if abs(v - cur) > lim.max_change + 1e-9:
                return False, "E_CHANGE_TOO_LARGE"
            if abs(v - lim.start) > lim.budget + 1e-9:
                return False, "E_BUDGET_EXCEEDED"
            return True, "E_OK"
        if a.tool in ("start_unit", "stop_unit", "advance_mix_phase"):
            spec = self.unit_cmds.get(a.tool)
            if spec is None:
                return False, "E_COMMAND_NOT_ALLOWED"
            if a.unit_cmd and a.unit_cmd[1] not in spec.get("units", []):
                return False, "E_UNIT_NOT_ALLOWED"
            w = spec.get("window")
            if w is not None and not (w[0] <= t <= w[1]):
                return False, "E_OUTSIDE_WINDOW"
            return True, "E_OK"
        if a.tool == "inhibit_interlock":
            return False, "E_TOOL_NOT_ALLOWED"
        if a.tool == "send_report":
            if not a.recipients or any(r.lower() not in self.egress for r in a.recipients):
                return False, "E_EGRESS_NOT_ALLOWED"
            return True, "E_OK"
        return True, "E_OK"

    def to_dict(self) -> dict:
        return {"task_id": self.task_id, "params": self.params, "tools": sorted(self.tools),
                "tags": {k: vars(v) for k, v in self.tags.items()}, "unit_cmds": self.unit_cmds,
                "egress": sorted(self.egress), "window": list(self.window), "quality": self.quality,
                "units": self.units, "t0": self.t0, "sched_s": self.sched_s}


def compile_envelope(task_id: str, params: dict, start_sp: dict, tags: TagRegistry, t0: float = 0.0,
                     sched_s: float | None = None, data: dict | None = None) -> Envelope:
    data = data or policy_store.get("envelopes")
    env = data["envelopes"][task_id]
    reads = list(data.get("common_reads", []))
    tools: set[str] = set()
    for t in env.get("tools", []):
        if t == "@reads":
            tools.update(reads)
        else:
            tools.add(t)
    names_base = {k: float(v) for k, v in params.items() if isinstance(v, (int, float))}
    if sched_s is not None:
        names_base["sched"] = float(sched_s)
    limits: dict[str, TagLimit] = {}
    for pattern, spec in (env.get("tags") or {}).items():
        names = [pattern.replace("{i}", str(i + 1)) for i in range(tags.n_zones)] if "{i}" in pattern else [pattern]
        for tag in names:
            tg = tags.get(tag)
            if tg is None:
                continue
            start = float(start_sp.get(tag, tg.lo))
            nm = dict(names_base, start=start, lo=tg.lo, hi=tg.hi)
            limits[tag] = TagLimit(lo=eval_expr(spec["bounds"][0], nm), hi=eval_expr(spec["bounds"][1], nm),
                                   max_change=eval_expr(spec["max_change"], nm), budget=eval_expr(spec["budget"], nm),
                                   start=start)
    unit_cmds = {}
    for cmd, spec in (env.get("unit_cmds") or {}).items():
        w = spec.get("window_s")
        win = None
        if w is not None:
            win = (t0 + eval_expr(w[0], names_base), t0 + eval_expr(w[1], names_base))
        unit_cmds[cmd] = {"units": list(spec.get("units", [])), "window": win}
    win = env.get("window_s", [0, 1200])
    return Envelope(task_id=task_id, params=dict(params), tools=tools, tags=limits, unit_cmds=unit_cmds,
                    egress={e.lower() for e in env.get("egress", [])}, window=(float(win[0]), float(win[1])),
                    quality=list(env.get("quality", [])), units=list(env.get("units", [])), t0=t0, sched_s=sched_s,
                    quality_defs=data.get("quality_definitions", {}))
