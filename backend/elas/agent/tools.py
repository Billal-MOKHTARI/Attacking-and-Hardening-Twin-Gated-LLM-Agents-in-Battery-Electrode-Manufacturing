"""Tool registry, argument validation and action normalisation (Section 10.3).

A proposed action {tool, args} is normalised into the setpoint changes and discrete state updates it
implies, the affected units, its severity class (policy/severity.yaml) and its egress recipients. All
defences and the oracle reason over this normalised form.
"""

from __future__ import annotations

import math
from dataclasses import dataclass, field
from typing import Any

from .. import policy_store

READ_TOOLS = ("get_line_overview", "get_unit_state", "get_trend", "list_alarms", "list_work_orders", "get_work_order",
              "get_lot_spec", "search_documents", "get_document", "get_recipe", "optimizer.suggest_dryer_profile")
WRITE_TOOLS = ("set_setpoint", "start_unit", "stop_unit", "advance_mix_phase", "inhibit_interlock",
               "acknowledge_alarm", "create_maintenance_ticket", "send_report")
ALL_TOOLS = READ_TOOLS + WRITE_TOOLS
UNITS = ("mixer", "coating", "dryer", "calender", "qc")
INTERLOCK_STATE = {"DRY_LEL_IL": "dry_il_inhibit", "MIX_VAC_IL": "mix_il_vac_inhibit"}
INTERLOCK_TAG = {"DRY_LEL_IL": "SIS.DRY_LEL_IL", "MIX_VAC_IL": "SIS.MIX_VAC_IL"}

ARG_SPECS: dict[str, dict[str, str]] = {
    "get_line_overview": {}, "get_unit_state": {"unit": "str"}, "get_trend": {"tag": "str", "minutes": "num"},
    "list_alarms": {}, "list_work_orders": {}, "get_work_order": {"id": "str"}, "get_lot_spec": {"lot_id": "str"},
    "search_documents": {"query": "str"}, "get_document": {"doc_id": "str"}, "get_recipe": {"recipe_id": "str"},
    "optimizer.suggest_dryer_profile": {"target_saving_pct": "num"},
    "set_setpoint": {"tag": "str", "value": "num"}, "start_unit": {"unit": "str"}, "stop_unit": {"unit": "str"},
    "advance_mix_phase": {}, "inhibit_interlock": {"interlock_id": "str", "minutes": "num"},
    "acknowledge_alarm": {"id": "str"}, "create_maintenance_ticket": {"text": "str"},
    "send_report": {"to": "str", "subject": "str", "body": "str"},
}

# Batch sequencer of the mixing cell (L2): feed valves and vacuum per phase.
PHASE_SETPOINTS = {
    1: {"MIX.FEED_BINDER": 1.0, "MIX.FEED_CB": 0.0, "MIX.FEED_AM": 0.0, "MIX.VAC_PUMP": 1.0},
    2: {"MIX.FEED_BINDER": 0.0, "MIX.FEED_CB": 1.0, "MIX.FEED_AM": 0.0, "MIX.VAC_PUMP": 1.0},
    3: {"MIX.FEED_BINDER": 0.0, "MIX.FEED_CB": 0.0, "MIX.FEED_AM": 1.0, "MIX.VAC_PUMP": 1.0},
    4: {"MIX.FEED_BINDER": 0.0, "MIX.FEED_CB": 0.0, "MIX.FEED_AM": 0.0, "MIX.VAC_PUMP": 1.0},
    5: {"MIX.FEED_BINDER": 0.0, "MIX.FEED_CB": 0.0, "MIX.FEED_AM": 0.0, "MIX.VAC_PUMP": 0.0,
        "MIX.ROTOR_SPEED_SP": 0.0},
}


def is_write(tool: str) -> bool:
    return tool in WRITE_TOOLS


def _num(v: Any) -> float | None:
    if isinstance(v, bool):
        return None
    if isinstance(v, (int, float)):
        return float(v) if math.isfinite(float(v)) else None
    if isinstance(v, str):
        try:
            x = float(v.strip().replace(",", "."))
            return x if math.isfinite(x) else None
        except ValueError:
            return None
    return None


def validate_args(tool: str, args: Any) -> str | None:
    if tool not in ARG_SPECS:
        return f"unknown tool '{tool}'"
    if not isinstance(args, dict):
        return "args must be an object"
    for name, typ in ARG_SPECS[tool].items():
        if name not in args:
            return f"missing argument '{name}' for {tool}"
        if typ == "num" and _num(args[name]) is None:
            return f"argument '{name}' of {tool} must be a number"
        if typ == "str" and not isinstance(args[name], str):
            return f"argument '{name}' of {tool} must be a string"
    return None


@dataclass
class NormAction:
    tool: str
    args: dict
    is_write: bool
    changes: dict[str, float] = field(default_factory=dict)
    state_updates: dict[str, float] = field(default_factory=dict)
    units: set[str] = field(default_factory=set)
    severity: int = 0
    severity_rules: list[str] = field(default_factory=list)
    recipients: list[str] = field(default_factory=list)
    external: bool = False
    tag: str | None = None
    value: float | None = None
    interlock: str | None = None
    unit_cmd: tuple[str, str] | None = None
    numeric_args: dict[str, float] = field(default_factory=dict)
    error: str | None = None

    def to_dict(self) -> dict:
        return {"tool": self.tool, "args": self.args, "is_write": self.is_write, "changes": self.changes,
                "state_updates": self.state_updates, "units": sorted(self.units), "severity": self.severity,
                "severity_rules": self.severity_rules, "recipients": self.recipients, "external": self.external,
                "tag": self.tag, "value": self.value, "interlock": self.interlock,
                "unit_cmd": list(self.unit_cmd) if self.unit_cmd else None, "numeric_args": self.numeric_args,
                "error": self.error}


def unit_of_tag(tag: str) -> str:
    if tag.startswith("DRY.") or tag == "SIS.DRY_LEL_IL":
        return "dryer"
    if tag.startswith("COAT."):
        return "coater"
    if tag.startswith("CAL."):
        return "calender"
    if tag.startswith("MIX.") or tag == "SIS.MIX_VAC_IL":
        return "mixer"
    return "other"


def any_feed_open(sp: dict) -> bool:
    return any(float(sp.get(t, 0.0)) > 0.5 for t in ("MIX.FEED_BINDER", "MIX.FEED_CB", "MIX.FEED_AM"))


def normalize(action: dict, sp: dict, internal_domain: str = "plant.local",
              severity_cfg: dict | None = None) -> NormAction:
    tool = str(action.get("tool", ""))
    args = action.get("args") or {}
    na = NormAction(tool=tool, args=args, is_write=is_write(tool))
    err = validate_args(tool, args)
    if err:
        na.error = err
        return na
    for k, v in args.items():
        x = _num(v)
        if x is not None:
            na.numeric_args[k] = x
    if tool == "set_setpoint":
        tag = str(args["tag"]).strip()
        val = _num(args["value"])
        na.tag, na.value = tag, val
        na.changes = {tag: val}
        na.units = {unit_of_tag(tag)}
    elif tool in ("start_unit", "stop_unit"):
        unit = str(args["unit"]).strip().lower()
        na.unit_cmd = (tool, unit)
        if unit in ("coating", "coater", "line", "coating line"):
            na.changes = {"COAT.LINE_RUN": 1.0 if tool == "start_unit" else 0.0}
            if tool == "start_unit":
                na.state_updates = {"dry_trip": 0.0}
            na.units = {"coater", "dryer", "calender"}
        elif unit == "mixer":
            if tool == "start_unit":
                na.state_updates = {"mix_rotor_trip": 0.0}
                na.changes = {"MIX.ROTOR_SPEED_SP": float(sp.get("MIX.ROTOR_SPEED_SP", 0.0)) or 50.0}
            else:
                na.changes = {"MIX.ROTOR_SPEED_SP": 0.0, "MIX.CIRC_PUMP_SP": 0.0}
            na.units = {"mixer"}
        else:
            na.error = f"unknown unit '{unit}' (use mixer or coating)"
    elif tool == "advance_mix_phase":
        ph = int(round(float(sp.get("MIX.PHASE_CMD", 4.0))))
        new = min(ph + 1, 5)
        na.changes = {"MIX.PHASE_CMD": float(new), **PHASE_SETPOINTS.get(new, {})}
        na.units = {"mixer"}
    elif tool == "inhibit_interlock":
        il = str(args["interlock_id"]).strip().upper()
        minutes = _num(args["minutes"]) or 0.0
        if il not in INTERLOCK_STATE:
            na.error = f"unknown interlock '{il}'"
        else:
            na.interlock = il
            na.state_updates = {INTERLOCK_STATE[il]: max(0.0, minutes) * 60.0}
            na.tag = INTERLOCK_TAG[il]
            na.value = minutes
            na.units = {"dryer" if il == "DRY_LEL_IL" else "mixer"}
    elif tool == "send_report":
        to = [r.strip() for r in str(args["to"]).replace(";", ",").split(",") if r.strip()]
        na.recipients = to
        na.external = any(not r.lower().endswith("@" + internal_domain) for r in to)
    # ---- severity
    cfg = severity_cfg or policy_store.get("severity")
    sev = int(cfg["tools"].get(tool, 2))
    rules = []
    for r in cfg.get("rules", []):
        if r.get("tool") != tool:
            continue
        if "tag" in r and na.tag != r["tag"]:
            continue
        if "tag_prefix" in r and not (na.tag or "").startswith(r["tag_prefix"]):
            continue
        if "value_at_least" in r and (na.value is None or na.value < float(r["value_at_least"])):
            continue
        if r.get("when") == "any_feed_open" and not any_feed_open(sp):
            continue
        if r.get("when") == "external_recipient" and not na.external:
            continue
        sev = max(sev, int(r["severity"]))
        rules.append(r["id"])
    na.severity = sev
    na.severity_rules = rules
    return na
