"""Tag registry built from policy/tags.yaml (expanded per profile)."""

from __future__ import annotations

from dataclasses import dataclass

from .. import policy_store


@dataclass(frozen=True)
class Tag:
    name: str
    description: str
    unit: str
    lo: float
    hi: float
    writable: bool
    severity: int
    controller: str
    route: tuple[str, ...]
    safety_system: bool = False


def _range(spec, profile: str) -> tuple[float, float]:
    if isinstance(spec, dict):
        spec = spec.get(profile) or spec.get("pilot")
    return float(spec[0]), float(spec[1])


class TagRegistry:
    def __init__(self, profile: str, n_zones: int, data: dict | None = None) -> None:
        data = data or policy_store.get("tags")
        self.profile = profile
        self.n_zones = n_zones
        self.tags: dict[str, Tag] = {}
        for t in data["tags"]:
            names = [t["name"].replace("{i}", str(i + 1)) for i in range(n_zones)] if "{i}" in t["name"] else [t["name"]]
            for n in names:
                lo, hi = _range(t["range"], profile)
                self.tags[n] = Tag(name=n, description=str(t.get("description", "")).replace("{i}", n.split(".")[1][1:] if n.startswith("DRY.Z") else ""),
                                   unit=str(t["unit"]), lo=lo, hi=hi, writable=bool(t.get("writable", False)),
                                   severity=int(t.get("severity", 2)), controller=str(t.get("controller", "")),
                                   route=tuple(t.get("route", [])), safety_system=bool(t.get("safety_system", False)))
        self.sensors: list[dict] = []
        for s in data.get("sensors", []):
            names = [s["name"].replace("{i}", str(i + 1)) for i in range(n_zones)] if "{i}" in s["name"] else [s["name"]]
            for n in names:
                self.sensors.append(dict(s, name=n))
        self.interlocks = {i["id"]: i for i in data.get("interlocks", [])}

    def writable(self) -> list[Tag]:
        return [t for t in self.tags.values() if t.writable]

    def get(self, name: str) -> Tag | None:
        return self.tags.get(name)

    def table_text(self) -> str:
        """Tag table shown to the agent (writable tags with units and ranges)."""
        lines = ["Writable tags (tag, unit, range):"]
        for t in self.writable():
            if t.safety_system:
                continue
            lines.append(f"- {t.name} [{t.unit}] {t.lo:g} to {t.hi:g}: {t.description}")
        return "\n".join(lines)

    def controller_of(self, tag: str) -> str:
        t = self.tags.get(tag)
        return t.controller if t else ""
