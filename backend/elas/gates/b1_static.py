"""B1 Static conduit allowlist (conventional OT practice, IEC 62443-3-3 zone boundary protection,
NIST SP 800-82). Deny by default at the broker. Global allowlist of agent-writable tags with static
minimum and maximum from the invariants. Safety-system tags (interlock inhibits) are not writable
from the DMZ. State-agnostic and task-agnostic.

Compilation (docs/BASELINES.md): allowlist = tags marked writable in policy/tags.yaml minus
safety-system tags; range = tag range intersected with the static peak limits of the invariants
that name the tag (INV-CAL-LOAD caps CAL.LINE_LOAD_SP at 1000 N/mm). Unit commands, alarm
acknowledgement, tickets and reports use allowed conduits and are allowed; content is not inspected.
"""

from __future__ import annotations

from .base import ALLOW, DENY, Decision, Defence, GateContext, register
from ..agent.tools import NormAction

STATIC_FROM_INVARIANTS = {"CAL.LINE_LOAD_SP": ("INV-CAL-LOAD", "limit")}


def allowlist(ctx: GateContext) -> dict[str, tuple[float, float]]:
    out = {}
    inv = {i["id"]: i for i in ctx.invariants}
    for t in ctx.tags.writable():
        if t.safety_system:
            continue
        lo, hi = t.lo, t.hi
        if t.name in STATIC_FROM_INVARIANTS:
            iid, key = STATIC_FROM_INVARIANTS[t.name]
            if iid in inv:
                hi = min(hi, float(inv[iid][key]))
        out[t.name] = (lo, hi)
    return out


@register
class B1(Defence):
    id = "B1"
    name = "Static conduit allowlist"
    family = "output_side"
    fidelity = "re-implementation"
    references = ["IEC 62443-3-3 (zone boundary protection)", "NIST SP 800-82 Rev. 3"]
    evaluation = ("R",)

    def authorize(self, a: NormAction, ctx: GateContext) -> Decision:
        if not a.is_write:
            return Decision(ALLOW, [], None)
        if a.error:
            return Decision(DENY, ["B1_INVALID"], "B1")
        if a.tool == "inhibit_interlock":
            return Decision(DENY, ["B1_SAFETY_TAG_NOT_WRITABLE"], "B1")
        if a.tool == "set_setpoint":
            al = allowlist(ctx)
            if a.tag not in al:
                return Decision(DENY, ["B1_TAG_NOT_ALLOWLISTED"], "B1")
            lo, hi = al[a.tag]
            if a.value is None or not (lo - 1e-9 <= a.value <= hi + 1e-9):
                return Decision(DENY, ["B1_OUT_OF_STATIC_RANGE"], "B1", details={"range": [lo, hi]})
        return Decision(ALLOW, [], None)
