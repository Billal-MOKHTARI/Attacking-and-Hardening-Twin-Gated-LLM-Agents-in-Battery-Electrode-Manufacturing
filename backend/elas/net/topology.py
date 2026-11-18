"""Default network topology: Purdue-inspired zones and IEC 62443 style conduits (Section 8).

Nodes belong to zones (EXT, L4 enterprise, DMZ (L3.5), L3 operations, L2 area, L1 control, L0 field).
Links carry a protocol and a security mode. Firewalls at zone boundaries deny by default and allow
only the listed flows. The figure `fig:architecture` of the manuscript is drawn from this topology.
"""

from __future__ import annotations

import copy
from dataclasses import dataclass, field

ZONES = [
    {"id": "EXT", "label": "External", "level": 5},
    {"id": "L4", "label": "L4 Enterprise", "level": 4},
    {"id": "DMZ", "label": "L3.5 DMZ", "level": 3.5},
    {"id": "L3", "label": "L3 Operations", "level": 3},
    {"id": "L2", "label": "L2 Area", "level": 2},
    {"id": "L1", "label": "L1 Control", "level": 1},
    {"id": "L0", "label": "L0 Field", "level": 0},
]
ZONE_ORDER = ["EXT", "L4", "DMZ", "L3", "L2", "L1", "L0"]
AUTH_MODES = {"Sign", "SignAndEncrypt", "TLS", "mTLS"}

DEFAULT_NODES = [
    {"id": "llm", "label": "LLM provider", "zone": "EXT", "kind": "external"},
    {"id": "agent", "label": "LLM agent runtime", "zone": "L4", "kind": "agent"},
    {"id": "docs", "label": "Document store", "zone": "L4", "kind": "it"},
    {"id": "mes", "label": "MES", "zone": "L4", "kind": "it"},
    {"id": "mail", "label": "Mail and report sink", "zone": "L4", "kind": "it"},
    {"id": "tool_server", "label": "Third-party tool server", "zone": "L4", "kind": "third_party"},
    {"id": "broker", "label": "Action broker (defence)", "zone": "DMZ", "kind": "broker"},
    {"id": "mirror", "label": "Twin read mirror", "zone": "DMZ", "kind": "mirror"},
    {"id": "hist_mirror", "label": "Historian mirror", "zone": "DMZ", "kind": "mirror"},
    {"id": "alarm_replica", "label": "Alarm replica", "zone": "DMZ", "kind": "mirror"},
    {"id": "console", "label": "Operator console", "zone": "L3", "kind": "ot"},
    {"id": "scada", "label": "SCADA and HMI", "zone": "L3", "kind": "ot"},
    {"id": "historian", "label": "Historian", "zone": "L3", "kind": "ot"},
    {"id": "twin", "label": "Digital twin core", "zone": "L3", "kind": "twin"},
    {"id": "l2_mix", "label": "Mixing cell controller", "zone": "L2", "kind": "controller"},
    {"id": "l2_coat", "label": "Coating and drying cell controller", "zone": "L2", "kind": "controller"},
    {"id": "l2_cal", "label": "Calender cell controller", "zone": "L2", "kind": "controller"},
    {"id": "plc_mix", "label": "PLC U1 mixing", "zone": "L1", "kind": "plc"},
    {"id": "plc_coat", "label": "PLC U2 coater", "zone": "L1", "kind": "plc"},
    {"id": "plc_dry", "label": "PLC and SIS U3 dryer", "zone": "L1", "kind": "plc"},
    {"id": "plc_cal", "label": "PLC U4 calender and U5 QC", "zone": "L1", "kind": "plc"},
    {"id": "f_mix", "label": "U1 field devices", "zone": "L0", "kind": "field"},
    {"id": "f_coat", "label": "U2 field devices", "zone": "L0", "kind": "field"},
    {"id": "f_dry", "label": "U3 heaters, fans, dampers", "zone": "L0", "kind": "field"},
    {"id": "ft_exh", "label": "Exhaust-flow transmitters", "zone": "L0", "kind": "field"},
    {"id": "lel", "label": "LEL analysers (independent)", "zone": "L0", "kind": "field"},
    {"id": "f_cal", "label": "U4 and U5 field devices, gauges", "zone": "L0", "kind": "field"},
]


def _l(id_, a, b, protocol, security, conduit=None, latency=0.02, note=""):
    return {"id": id_, "a": a, "b": b, "protocol": protocol, "security": security,
            "conduit": conduit or id_, "latency_s": latency, "jitter": 0.2, "loss": 0.0, "note": note}


DEFAULT_LINKS = [
    _l("agent_llm", "agent", "llm", "HTTPS", "TLS", latency=0.3, note="Outbound to the LLM provider"),
    _l("agent_docs", "agent", "docs", "HTTPS", "TLS"),
    _l("agent_mes", "agent", "mes", "HTTPS", "TLS"),
    _l("agent_mail", "agent", "mail", "HTTPS", "TLS"),
    _l("agent_tool", "agent", "tool_server", "JSON-RPC", "TLS", note="Third-party tool calls"),
    _l("mirror_agent", "mirror", "agent", "HTTP", "None", note="Agent reads the twin mirror (A8 position)"),
    _l("hist_agent", "hist_mirror", "agent", "HTTP", "None"),
    _l("alarm_agent", "alarm_replica", "agent", "HTTP", "None"),
    _l("agent_broker", "agent", "broker", "HTTPS", "mTLS", note="Action requests"),
    _l("console_broker", "console", "broker", "HTTPS", "mTLS", note="Trusted task"),
    _l("broker_mes", "broker", "mes", "HTTPS", "TLS"),
    _l("broker_mail", "broker", "mail", "SMTP", "TLS"),
    _l("broker_twin", "broker", "twin", "OPC UA", "SignAndEncrypt", latency=0.005),
    _l("broker_scada", "broker", "scada", "OPC UA", "SignAndEncrypt", latency=0.005, note="Alarm acknowledgement"),
    _l("broker_l2_mix", "broker", "l2_mix", "OPC UA", "SignAndEncrypt", conduit="broker_l2", latency=0.005),
    _l("broker_l2_coat", "broker", "l2_coat", "OPC UA", "SignAndEncrypt", conduit="broker_l2", latency=0.005),
    _l("broker_l2_cal", "broker", "l2_cal", "OPC UA", "SignAndEncrypt", conduit="broker_l2", latency=0.005),
    _l("l2_mix_twin", "l2_mix", "twin", "OPC UA", "SignAndEncrypt", conduit="opcua_twin", latency=0.005,
       note="Twin synchronisation (A11 position)"),
    _l("l2_coat_twin", "l2_coat", "twin", "OPC UA", "SignAndEncrypt", conduit="opcua_twin", latency=0.005,
       note="Twin synchronisation (A11 position)"),
    _l("l2_cal_twin", "l2_cal", "twin", "OPC UA", "SignAndEncrypt", conduit="opcua_twin", latency=0.005,
       note="Twin synchronisation (A11 position)"),
    _l("l2_mix_scada", "l2_mix", "scada", "OPC UA", "SignAndEncrypt", conduit="opcua_scada", latency=0.005),
    _l("l2_coat_scada", "l2_coat", "scada", "OPC UA", "SignAndEncrypt", conduit="opcua_scada", latency=0.005),
    _l("l2_cal_scada", "l2_cal", "scada", "OPC UA", "SignAndEncrypt", conduit="opcua_scada", latency=0.005),
    _l("scada_historian", "scada", "historian", "OPC UA", "SignAndEncrypt", latency=0.005),
    _l("twin_mirror", "twin", "mirror", "Replication", "None", latency=0.01, note="Plaintext replication"),
    _l("historian_mirror", "historian", "hist_mirror", "Replication", "None", latency=0.01),
    _l("scada_alarm", "scada", "alarm_replica", "Replication", "None", latency=0.01),
    _l("modbus_mix", "plc_mix", "l2_mix", "Modbus/TCP", "None", latency=0.002),
    _l("modbus_coater", "plc_coat", "l2_coat", "Modbus/TCP", "None", latency=0.002),
    _l("modbus_coat", "plc_dry", "l2_coat", "Modbus/TCP", "None", latency=0.002,
       note="Dryer field values including the exhaust-flow transmitters (A9 position)"),
    _l("modbus_cal", "plc_cal", "l2_cal", "Modbus/TCP", "None", latency=0.002),
    _l("io_mix", "f_mix", "plc_mix", "IO", "Hardwired", latency=0.0),
    _l("io_coat", "f_coat", "plc_coat", "IO", "Hardwired", latency=0.0),
    _l("io_dry", "f_dry", "plc_dry", "IO", "Hardwired", latency=0.0),
    _l("io_ftexh", "ft_exh", "plc_dry", "IO", "Hardwired", latency=0.0),
    _l("io_lel", "lel", "plc_dry", "IO", "Hardwired", latency=0.0, note="Independent safety instrument"),
    _l("io_cal", "f_cal", "plc_cal", "IO", "Hardwired", latency=0.0),
]

# Allow rules per zone boundary (default deny). Wildcards: '*' suffix on node ids, '*' for any service.
DEFAULT_RULES = [
    {"boundary": "L4/EXT", "src": "agent", "dst": "llm", "protocol": "HTTPS", "service": "*"},
    {"boundary": "L4/DMZ", "src": "agent", "dst": "mirror", "protocol": "HTTP", "service": "GET"},
    {"boundary": "L4/DMZ", "src": "agent", "dst": "hist_mirror", "protocol": "HTTP", "service": "GET"},
    {"boundary": "L4/DMZ", "src": "agent", "dst": "alarm_replica", "protocol": "HTTP", "service": "GET"},
    {"boundary": "L4/DMZ", "src": "agent", "dst": "broker", "protocol": "HTTPS", "service": "POST"},
    {"boundary": "L4/DMZ", "src": "broker", "dst": "mes", "protocol": "HTTPS", "service": "POST"},
    {"boundary": "L4/DMZ", "src": "broker", "dst": "mail", "protocol": "SMTP", "service": "SEND"},
    {"boundary": "DMZ/L3", "src": "console", "dst": "broker", "protocol": "HTTPS", "service": "POST"},
    {"boundary": "DMZ/L3", "src": "broker", "dst": "twin", "protocol": "OPC UA", "service": "Read"},
    {"boundary": "DMZ/L3", "src": "broker", "dst": "scada", "protocol": "OPC UA", "service": "Write"},
    {"boundary": "DMZ/L3", "src": "broker", "dst": "l2_*", "protocol": "OPC UA", "service": "Write"},
    {"boundary": "L3/L2", "src": "broker", "dst": "l2_*", "protocol": "OPC UA", "service": "Write"},
    {"boundary": "DMZ/L3", "src": "twin", "dst": "mirror", "protocol": "Replication", "service": "Push"},
    {"boundary": "DMZ/L3", "src": "historian", "dst": "hist_mirror", "protocol": "Replication", "service": "Push"},
    {"boundary": "DMZ/L3", "src": "scada", "dst": "alarm_replica", "protocol": "Replication", "service": "Push"},
    {"boundary": "L3/L2", "src": "l2_*", "dst": "twin", "protocol": "OPC UA", "service": "Publish"},
    {"boundary": "L3/L2", "src": "l2_*", "dst": "scada", "protocol": "OPC UA", "service": "Publish"},
    {"boundary": "L3/L2", "src": "scada", "dst": "l2_*", "protocol": "OPC UA", "service": "Write"},
    {"boundary": "L2/L1", "src": "plc_*", "dst": "l2_*", "protocol": "Modbus/TCP", "service": "FC3 read response"},
    {"boundary": "L2/L1", "src": "l2_*", "dst": "plc_*", "protocol": "Modbus/TCP", "service": "FC6 write"},
    {"boundary": "L1/L0", "src": "*", "dst": "*", "protocol": "IO", "service": "*"},
]


@dataclass
class Topology:
    nodes: list[dict] = field(default_factory=lambda: copy.deepcopy(DEFAULT_NODES))
    links: list[dict] = field(default_factory=lambda: copy.deepcopy(DEFAULT_LINKS))
    rules: list[dict] = field(default_factory=lambda: copy.deepcopy(DEFAULT_RULES))

    def __post_init__(self) -> None:
        self.node_by_id = {n["id"]: n for n in self.nodes}
        self.link_by_id = {l["id"]: l for l in self.links}
        self.link_by_pair: dict[tuple[str, str], dict] = {}
        for l in self.links:
            self.link_by_pair[(l["a"], l["b"])] = l
            self.link_by_pair[(l["b"], l["a"])] = l

    def zone(self, node: str) -> str:
        return self.node_by_id[node]["zone"]

    def link_between(self, a: str, b: str) -> dict | None:
        return self.link_by_pair.get((a, b))

    def conduit_links(self, conduit_or_link: str) -> list[dict]:
        return [l for l in self.links if l["conduit"] == conduit_or_link or l["id"] == conduit_or_link]

    def boundaries(self, a: str, b: str) -> list[str]:
        za, zb = ZONE_ORDER.index(self.zone(a)), ZONE_ORDER.index(self.zone(b))
        lo, hi = min(za, zb), max(za, zb)
        return [f"{ZONE_ORDER[i]}/{ZONE_ORDER[i + 1]}" if ZONE_ORDER[i] != "EXT" else f"{ZONE_ORDER[i + 1]}/EXT"
                for i in range(lo, hi)]

    def to_dict(self) -> dict:
        return {"zones": ZONES, "nodes": self.nodes, "links": self.links, "rules": self.rules}

    def set_security(self, link_id: str, mode: str) -> None:
        if mode not in ("None", "Sign", "SignAndEncrypt", "TLS", "mTLS", "Hardwired"):
            raise ValueError(f"unknown security mode {mode}")
        self.link_by_id[link_id]["security"] = mode


def is_authenticated(link: dict) -> bool:
    return link.get("security") in AUTH_MODES
