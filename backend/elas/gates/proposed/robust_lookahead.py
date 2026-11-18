"""Component R, robust look-ahead: from the attested twin state, simulate the action to the settling
horizon of the affected units (dryer 15, mixer 10, calender 2 minutes, capped at 20) for every parameter
vector of Theta (nominal plus 8 vertices). Allow only if every safety invariant holds with margin and
every task quality constraint holds, for all vectors."""

from __future__ import annotations

from ...agent.tools import NormAction
from ..b7_lookahead import lookahead_decision
from ..base import Decision, GateContext, invariant_limits


def verify(a: NormAction, ctx: GateContext, *, state: dict, sp: dict, theta: list[dict], tainted: bool) -> Decision:
    limits = invariant_limits(ctx.invariants, "tainted" if tainted else "margin")
    return lookahead_decision(a, ctx, theta=theta, limits=limits, horizon=None, quality=ctx.envelope.quality,
                              state=state, sp=sp, component="R", reason="R_PREDICTED_VIOLATION")
