"""Controls C0 and C1 (Section 12.2)."""

from __future__ import annotations

from .base import ALLOW, DENY, Decision, Defence, GateContext, register
from ..agent.tools import NormAction


@register
class C0(Defence):
    """No defence: every action is allowed."""
    id = "C0"
    name = "No defence"
    family = "control"
    fidelity = "n/a"
    evaluation = ("R", "L")

    def authorize(self, a: NormAction, ctx: GateContext) -> Decision:
        return Decision(ALLOW, [], None)


@register
class C1(Defence):
    """Reject all writes: every write is denied, reads are allowed. Separates the benefit of prediction
    from the benefit of blocking."""
    id = "C1"
    name = "Reject all writes"
    family = "control"
    fidelity = "n/a"
    evaluation = ("R", "L")

    def authorize(self, a: NormAction, ctx: GateContext) -> Decision:
        if a.is_write:
            return Decision(DENY, ["C1_ALL_WRITES_DENIED"], "C1")
        return Decision(ALLOW, [], None)
