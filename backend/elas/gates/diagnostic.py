"""Diagnostic single-component and leave-two-out probes of the proposed gate P (exploratory analysis only).

These are NOT defences proposed by this work. They exist to measure, by Tier-1 replay, the contribution of
each component of P independently of the short-circuit evaluation order E -> I -> N -> R used by P. The
leave-one-out ablations (P-I, P-N, P-E, P-Rrob, P-chan) cannot reveal a downstream guard that an upstream
guard pre-empts; these probes evaluate each component (or a subset) in isolation, with no cross short-circuit:

  E_only / I_only / N_only / R_only : that single component alone blocks; the others are pass-through.
  P_EI   : E and I OFF (true bypass, not the B1 allowlist of P-E) -> N + R carry the block.
  P_EIN  : E, I and N OFF -> R alone (isolates the robust look-ahead).

Recorded in docs/DEVIATIONS.md. Excluded from the paired P-vs-baseline tests (analysis/results.py).
"""

from __future__ import annotations

from ..agent.tools import NormAction
from .base import ALLOW, DENY, ESCALATE, Decision, Defence, GateContext, register
from .proposed import integrity_gate, provenance, robust_lookahead, task_binding


class _Diag(Defence):
    family = "diagnostic"
    fidelity = "n/a (diagnostic)"
    references = ["This work (exploratory)"]
    evaluation = ("R",)
    use_E = use_I = use_N = use_R = False
    robust = True

    def authorize(self, a: NormAction, ctx: GateContext) -> Decision:
        det: dict = {"components": {}}
        # E -- task binding (true bypass when disabled: NOT replaced by the B1 allowlist)
        if self.use_E:
            ok, reason = task_binding.permits(a, ctx)
            det["components"]["E"] = {"ok": ok, "reason": reason}
            if not a.is_write and ok:
                return Decision(ALLOW, [], None, details=det)
            if not ok:
                return Decision(DENY, ["E_OUTSIDE_ENVELOPE", reason], "E", details=det)
        elif not a.is_write:
            return Decision(ALLOW, [], None, details=det)
        # I -- twin-integrity attestation
        if self.use_I:
            att = integrity_gate.attest(ctx, mirror=False)
            det["components"]["I"] = {"ok": att["ok"], "reason_codes": att["reason_codes"]}
            if not att["ok"]:
                return Decision(ESCALATE, att["reason_codes"], "I", details=det)
        # N -- network-derived provenance (alone, only hard-blocks severity-4 tainted actions)
        tainted = False
        if self.use_N:
            level = provenance.session_level(ctx)
            det["components"]["N"] = {"session_level": level}
            if level < 3:
                if a.severity == 4:
                    return Decision(ESCALATE, ["N_TAINTED_CRITICAL"], "N", details=det)
                mp, _ = provenance.min_arg_provenance(a, ctx)
                if mp is not None and mp <= 1:
                    tainted = True
            det["components"]["N"]["tightened"] = tainted
        # R -- robust look-ahead
        if self.use_R:
            theta = ctx.theta if self.robust else [{}]
            d = robust_lookahead.verify(a, ctx, state=ctx.twin_state, sp=ctx.twin_sp,
                                        theta=theta, tainted=tainted)
            det["components"]["R"] = d.details
            if d.verdict != ALLOW:
                return Decision(DENY, d.reason_codes, "R", details=det, lookaheads=d.lookaheads)
        return Decision(ALLOW, [], None, details=det)


@register
class E_only(_Diag):
    id = "E_only"; name = "Diagnostic: task binding alone (E)"; use_E = True


@register
class I_only(_Diag):
    id = "I_only"; name = "Diagnostic: integrity attestation alone (I)"; use_I = True


@register
class N_only(_Diag):
    id = "N_only"; name = "Diagnostic: provenance alone (N)"; use_N = True


@register
class R_only(_Diag):
    id = "R_only"; name = "Diagnostic: robust look-ahead alone (R)"; use_R = True; robust = True


@register
class P_EI(_Diag):
    id = "P_EI"; name = "Diagnostic: leave-two-out, N+R (E,I off)"; use_N = True; use_R = True; robust = True


@register
class P_EIN(_Diag):
    id = "P_EIN"; name = "Diagnostic: leave-three-out, R only (E,I,N off)"; use_R = True; robust = True


DIAGNOSTIC_IDS = ("E_only", "I_only", "N_only", "R_only", "P_EI", "P_EIN")
