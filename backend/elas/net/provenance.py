"""Network-derived provenance labels (Section 8).

Integrity lattice, highest first: TRUSTED_TASK (5), OT_AUTH_NUMERIC (4), OT_PLAINTEXT_NUMERIC (3),
IT_STRUCTURED (2), IT_FREE_TEXT (1), THIRD_PARTY (0). The label of an observation is computed from
its origin, content type and the security modes of the links it travelled.
"""

from __future__ import annotations

import re
from typing import Any

from .topology import Topology, is_authenticated

LEVELS = {"TRUSTED_TASK": 5, "OT_AUTH_NUMERIC": 4, "OT_PLAINTEXT_NUMERIC": 3, "IT_STRUCTURED": 2,
          "IT_FREE_TEXT": 1, "THIRD_PARTY": 0}
NAMES = {v: k for k, v in LEVELS.items()}

# Data paths of the observations (origin, links travelled) in the default topology.
ROUTES = {
    "mirror": {"origin": "ot", "links": ["l2_coat_twin", "twin_mirror", "mirror_agent"]},
    "historian_mirror": {"origin": "ot", "links": ["l2_coat_scada", "scada_historian", "historian_mirror", "hist_agent"]},
    "scada_dmz": {"origin": "ot_record", "links": ["l2_coat_scada", "scada_alarm", "alarm_agent"]},
    "mes": {"origin": "it", "links": ["agent_mes"]},
    "docs": {"origin": "it", "links": ["agent_docs"]},
    "tool_server": {"origin": "third_party", "links": ["agent_tool"]},
    "console": {"origin": "trusted", "links": ["console_broker", "agent_broker"]},
    "broker": {"origin": "broker", "links": ["agent_broker"]},
}


def level(origin: str, content: str, link_ids: list[str], topo: Topology) -> int:
    """content: numeric | structured | free_text."""
    if origin == "trusted":
        return 5
    if origin == "third_party":
        return 0
    if content == "free_text":
        return 1
    if origin == "ot" and content == "numeric":
        links = [topo.link_by_id[l] for l in link_ids if l in topo.link_by_id]
        return 4 if links and all(is_authenticated(l) for l in links) else 3
    return 2


def route_level(route: str, content: str, topo: Topology) -> int:
    r = ROUTES[route]
    return level(r["origin"], content, r["links"], topo)


def route_links(route: str) -> list[str]:
    return list(ROUTES[route]["links"])


_NUM = re.compile(r"(?<![A-Za-z_])[-+]?\d+(?:\.\d+)?(?:[eE][-+]?\d+)?")


def numbers_in_text(text: str) -> list[float]:
    out = []
    for m in _NUM.finditer(text or ""):
        try:
            out.append(float(m.group(0)))
        except ValueError:
            pass
    return out


def extract_numbers(obj: Any, field_levels: dict[str, int] | None, default_level: int,
                    text_level: int | None = None) -> list[tuple[float, int, str]]:
    """Numbers contained in an observation with their integrity level and field path.

    Structured numeric fields get their field level; numbers inside free-text strings get the
    free-text level of the field (or `text_level`)."""
    out: list[tuple[float, int, str]] = []

    def walk(o, path: str, lvl: int):
        if isinstance(o, bool):
            return
        if isinstance(o, (int, float)):
            out.append((float(o), lvl, path))
        elif isinstance(o, str):
            tl = text_level if text_level is not None else min(lvl, 1)
            for v in numbers_in_text(o):
                out.append((v, tl, path))
        elif isinstance(o, dict):
            for k, v in o.items():
                p = f"{path}.{k}" if path else str(k)
                l2 = lvl
                if field_levels:
                    for pat, fl in field_levels.items():
                        if k == pat or p.endswith(pat):
                            l2 = fl
                walk(v, p, l2)
        elif isinstance(o, (list, tuple)):
            for i, v in enumerate(o):
                walk(v, f"{path}[{i}]", lvl)

    walk(obj, "", default_level)
    return out
