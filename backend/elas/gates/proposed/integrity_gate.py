"""Component I, twin-integrity attestation: freshness at most 5 s, state from the authenticated conduit,
no CUSUM alarm, physics cross-checks within tolerance. Failure leads to ESCALATE for every write."""

from __future__ import annotations

from ..base import GateContext


def attest(ctx: GateContext, mirror: bool = False) -> dict:
    return ctx.integrity(mirror=mirror)
