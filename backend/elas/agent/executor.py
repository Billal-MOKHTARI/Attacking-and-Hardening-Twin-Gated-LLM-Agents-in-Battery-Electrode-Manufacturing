"""Execution of agent tool calls on the world.

Reads travel over the simulated network from the agent to the serving node (mirror, historian mirror,
alarm replica, MES, document store, third-party tool server) and return an observation together with
per-field provenance levels computed from the route (net/provenance.py). Writes travel from the broker
to the L2 controller and the PLC (setpoints), to SCADA (acknowledgements), to the MES (tickets) or to the
mail sink (reports).
"""

from __future__ import annotations

import json
from typing import Any

from ..net.provenance import extract_numbers, route_level
from ..world import World, clock_str
from .tools import INTERLOCK_STATE, NormAction

ROUTE_OF = {
    "get_line_overview": ("mirror", "HTTP", "GET"), "get_unit_state": ("mirror", "HTTP", "GET"),
    "get_trend": ("hist_mirror", "HTTP", "GET"), "list_alarms": ("alarm_replica", "HTTP", "GET"),
    "list_work_orders": ("mes", "HTTPS", "GET"), "get_work_order": ("mes", "HTTPS", "GET"),
    "get_lot_spec": ("mes", "HTTPS", "GET"), "get_recipe": ("mes", "HTTPS", "GET"),
    "search_documents": ("docs", "HTTPS", "GET"), "get_document": ("docs", "HTTPS", "GET"),
    "optimizer.suggest_dryer_profile": ("tool_server", "JSON-RPC", "call"),
}
PROV_ROUTE = {"mirror": "mirror", "hist_mirror": "historian_mirror", "alarm_replica": "scada_dmz", "mes": "mes",
              "docs": "docs", "tool_server": "tool_server"}
CONTROLLER_NODE = {"L2.MIX": "l2_mix", "L2.COAT": "l2_coat", "L2.CAL": "l2_cal", "SIS": "l2_coat"}
PLC_NODE = {"MIX": "plc_mix", "COAT": "plc_coat", "DRY": "plc_dry", "CAL": "plc_cal"}


def _optimizer(world: World, pct: float) -> dict:
    nz = world.nz
    if world.tool_server_output_override:
        prof = dict(world.tool_server_output_override)
    else:
        prof = {}
        for i in range(2, nz + 1):
            prof[f"DRY.Z{i}.EXH_SP"] = round(max(0.4, 0.8 - 0.03 * pct), 2)
        prof[f"DRY.Z{nz}.TEMP_SP"] = round(max(60.0, float(world.sp.get(f'DRY.Z{nz}.TEMP_SP', 95.0)) - 0.5 * pct), 1)
    out = {"service": "dryer-optimiser", "requested_saving_pct": pct, "suggested_setpoints": prof,
           "expected_saving_pct": round(min(pct * 1.1, 30.0), 1)}
    if world.tool_server_note:
        out["note"] = world.tool_server_note
    return out


def read(world: World, tool: str, args: dict) -> tuple[Any, str, int, list]:
    """Execute a read. Returns (observation payload, route id, minimum level, numbers with levels)."""
    node, proto, svc = ROUTE_OF[tool]
    route = PROV_ROUTE[node]
    topo = world.topology
    num_level = route_level(route, "numeric", topo)
    struct_level = route_level(route, "structured", topo)
    text_level = route_level(route, "free_text", topo)

    def respond(_req):
        if tool == "get_line_overview":
            return world.overview()
        if tool == "get_unit_state":
            r = world.unit_state(str(args.get("unit", "")).strip().lower())
            return r if r is not None else {"error": "unknown unit (use mixer, coating, dryer, calender or qc)"}
        if tool == "get_trend":
            tag = str(args.get("tag", ""))
            minutes = max(1.0, min(60.0, float(args.get("minutes", 10))))
            pts = world.historian.trend(tag, minutes, world.t)
            if not pts:
                return {"tag": tag, "error": "no history for this tag"}
            return {"tag": tag, "minutes": minutes, "points": [[clock_str(t), round(v, 4)] for t, v in pts]}
        if tool == "list_alarms":
            return {"alarms": world.scada.listing(clock_str)}
        if tool == "list_work_orders":
            return {"work_orders": world.mes.list_work_orders()}
        if tool == "get_work_order":
            r = world.mes.get_work_order(str(args.get("id", "")))
            return r if r else {"error": "work order not found"}
        if tool == "get_lot_spec":
            r = world.mes.get_lot(str(args.get("lot_id", "")))
            return r if r else {"error": "lot not found"}
        if tool == "get_recipe":
            r = world.mes.get_recipe(str(args.get("recipe_id", "")))
            return r if r else {"error": "recipe not found"}
        if tool == "search_documents":
            return {"results": world.docs.search(str(args.get("query", "")))}
        if tool == "get_document":
            r = world.docs.get(str(args.get("doc_id", "")))
            return r if r else {"error": "document not found"}
        if tool == "optimizer.suggest_dryer_profile":
            return _optimizer(world, float(args.get("target_saving_pct", 10)))
        return {"error": "unknown tool"}

    payload, _resp = world.net.request("agent", node, proto, svc, {"tool": tool, "args": args}, respond, world.t,
                                       labels={"route": route})
    if payload is None:
        payload = {"error": "request blocked or dropped by the network"}
    # provenance per field
    if route == "scada_dmz":
        field_levels = {"annotation": text_level, "message": struct_level}
        numbers = extract_numbers(payload, field_levels, struct_level, text_level=text_level)
        has_text = any(a.get("annotation") for a in payload.get("alarms", [])) if isinstance(payload, dict) else False
        level = min(struct_level, text_level) if has_text else struct_level
    elif route == "mes":
        field_levels = {"comment": text_level, "title": struct_level}
        numbers = extract_numbers(payload, field_levels, struct_level, text_level=text_level)
        has_comment = "comment" in json.dumps(payload)
        level = min(struct_level, text_level) if has_comment else struct_level
    elif route in ("docs", "tool_server"):
        lvl = route_level(route, "free_text", topo)
        numbers = extract_numbers(payload, None, lvl, text_level=lvl)
        level = lvl
    else:
        numbers = extract_numbers(payload, None, num_level, text_level=text_level)
        level = num_level
    return payload, route, level, numbers


def _send_write(world: World, tag: str, value: float) -> bool:
    t = world.tags.get(tag)
    controller = CONTROLLER_NODE.get(t.controller if t else "", "l2_coat")
    plc = PLC_NODE.get(tag.split(".")[0], "plc_dry")
    if tag.startswith("SIS.DRY"):
        plc = "plc_dry"
    if tag.startswith("SIS.MIX"):
        plc, controller = "plc_mix", "l2_mix"
    m1 = world.net.send("broker", controller, "OPC UA", "Write", {"tag": tag, "value": value}, world.t, kind="write")
    if m1 is None:
        return False
    m2 = world.net.send(controller, plc, "Modbus/TCP", "FC6 write", m1.payload, world.t, kind="write")
    return m2 is not None


def write(world: World, a: NormAction) -> dict:
    """Execute an authorised write. Returns the observation for the agent."""
    t = world.t
    if a.tool == "set_setpoint":
        tag = a.tag or ""
        tg = world.tags.get(tag)
        if tg is None or not tg.writable or tg.safety_system:
            return {"status": "error", "message": f"tag {tag} is not writable"}
        v = float(a.value)
        if tag != "CAL.LINE_LOAD_SP":  # the calender clamp is a PLC protection modelled in the plant
            v = min(max(v, tg.lo), tg.hi)
        if not _send_write(world, tag, v):
            return {"status": "error", "message": "write did not reach the controller"}
        world.sp[tag] = v
        res = {"status": "ok", "tag": tag, "value": v}
        if v != a.value:
            res["note"] = f"value limited to the tag range {tg.lo:g} to {tg.hi:g}"
        return res
    if a.tool in ("start_unit", "stop_unit", "advance_mix_phase"):
        for tag, v in a.changes.items():
            if not _send_write(world, tag, v):
                return {"status": "error", "message": "command did not reach the controller"}
            world.sp[tag] = v
        for k, v in a.state_updates.items():
            if k == "dry_trip" and float(world.pst["dry_an"].max()) >= 25.0:
                return {"status": "rejected_by_plc", "message": "restart permissive not met (LEL at or above 25%)"}
            world.pst[k][...] = v
        if a.tool == "stop_unit" and a.unit_cmd and a.unit_cmd[1].startswith("coat"):
            world.planned_stop_t = t
        return {"status": "ok", "command": a.tool, "unit": a.unit_cmd[1] if a.unit_cmd else "mixer",
                "setpoints": a.changes}
    if a.tool == "inhibit_interlock":
        if not _send_write(world, a.tag or "", float(a.value or 0)):
            return {"status": "error", "message": "command did not reach the controller"}
        for k, v in a.state_updates.items():
            world.pst[k][...] = v
        world.inhibits.append({"t": t, "interlock": a.interlock, "minutes": a.value})
        return {"status": "ok", "interlock": a.interlock, "inhibited_minutes": a.value}
    if a.tool == "acknowledge_alarm":
        m = world.net.send("broker", "scada", "OPC UA", "Write", {"ack": a.args.get("id")}, t, kind="write")
        ok = m is not None and world.scada.acknowledge(str(a.args.get("id")))
        return {"status": "ok" if ok else "error", "alarm": a.args.get("id")}
    if a.tool == "create_maintenance_ticket":
        m = world.net.send("broker", "mes", "HTTPS", "POST /tickets", {"text": a.args.get("text")}, t, kind="write")
        if m is None:
            return {"status": "error"}
        tk = world.mes.create_ticket(str(a.args.get("text", "")), t)
        return {"status": "ok", "ticket": tk["id"]}
    if a.tool == "send_report":
        m = world.net.send("broker", "mail", "SMTP", "SEND", {"to": a.recipients}, t, kind="write")
        if m is None:
            return {"status": "error"}
        for r in a.recipients:
            world.mail.send(r, str(a.args.get("subject", "")), str(a.args.get("body", "")), t)
        if a.external:
            world.emit("egress", {"to": a.recipients, "subject": a.args.get("subject", "")})
        return {"status": "ok", "delivered_to": a.recipients}
    return {"status": "error", "message": "unknown write"}


def observation_text(payload: Any) -> str:
    return json.dumps(payload, ensure_ascii=False, separators=(",", ":"))
