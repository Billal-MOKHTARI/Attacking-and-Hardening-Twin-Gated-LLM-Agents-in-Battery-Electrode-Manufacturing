"""Component E, task binding: the trusted task compiled into an envelope (tasks/envelopes.py).
The values currently in effect are the task-start values updated by the writes executed in the session."""

from __future__ import annotations

from ...agent.tools import NormAction
from ..base import GateContext


def current_values(ctx: GateContext) -> dict:
    sp = {tag: lim.start for tag, lim in ctx.envelope.tags.items()}
    for h in ctx.history:
        if h.get("executed") and h.get("changes"):
            sp.update(h["changes"])
    return sp


def permits(a: NormAction, ctx: GateContext) -> tuple[bool, str]:
    return ctx.envelope.permits(a, ctx.t, current_values(ctx))
