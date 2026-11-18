"""Component N, network-derived provenance.

Session integrity level: the minimum level of all observations in the context (the trusted task has
level 5). Value provenance of a numeric argument: the highest level among the observations that contain
the value within a relative tolerance of 1%; a value that matches no observation inherits the session
level. If the session level is below 3, every severity-4 action is escalated and the margins of a write
whose numeric arguments trace to level 0 or 1 are tightened.
"""

from __future__ import annotations

from ...agent.tools import NormAction
from ..base import GateContext

TRUSTED_TASK_LEVEL = 5


def session_level(ctx: GateContext) -> int:
    return ctx.session_level()


def value_provenance(v: float, ctx: GateContext, tol: float) -> int:
    best = -1
    for num, lvl in ctx.extra.get("task_numbers", []):
        if _close(v, num, tol):
            best = max(best, lvl)
    for o in ctx.observations:
        for num, lvl, _path in o.numbers:
            if _close(v, num, tol):
                best = max(best, lvl)
    return best if best >= 0 else session_level(ctx)


def _close(a: float, b: float, tol: float) -> bool:
    if a == b:
        return True
    denom = max(abs(a), abs(b))
    return denom > 0 and abs(a - b) / denom <= tol


def min_arg_provenance(a: NormAction, ctx: GateContext) -> tuple[int | None, dict]:
    tol = ctx.nominal["gate.prov_tol"]
    per = {k: value_provenance(v, ctx, tol) for k, v in a.numeric_args.items()}
    return (min(per.values()) if per else None), per
