"""Proposed gate P (the manuscript's Attested Twin Gate, ATG), decision procedure of Section 12.4:

AUTHORIZE(a, session, task):
  if a is read and E.permits(a, task): return ALLOW
  if not E.permits(a, task, session.history): return DENY(E_OUTSIDE_ENVELOPE)
  att = I.attest(twin)
  if not att.ok: return ESCALATE(I_<failed_check>)
  m = margins(task)
  if N.session_level(session) < 3:
      if severity(a) == 4: return ESCALATE(N_TAINTED_CRITICAL)
      if N.value_traced_to_low(a, session): m = tightened(m)
  if not R.verify(att.state, a, Theta, horizon(a), invariants(task), m): return DENY(R_PREDICTED_VIOLATION)
  return ALLOW
"""

from __future__ import annotations

from ...agent.tools import NormAction
from ..b1_static import B1
from ..base import ALLOW, DENY, ESCALATE, Decision, Defence, GateContext, register
from . import integrity_gate, provenance, robust_lookahead, task_binding


@register
class P(Defence):
    id = "P"
    name = "Proposed gate (E, N, R, I)"
    family = "output_side"
    fidelity = "n/a (this work)"
    references = ["This work"]
    evaluation = ("R", "L")
    use_E = True
    use_N = True
    use_I = True
    robust = True
    evidence = "twin"   # twin | mirror

    def authorize(self, a: NormAction, ctx: GateContext) -> Decision:
        details: dict = {"components": {}}
        # ---- E: task binding
        if self.use_E:
            ok, reason = task_binding.permits(a, ctx)
            details["components"]["E"] = {"ok": ok, "reason": reason}
            if not a.is_write and ok:
                return Decision(ALLOW, [], None, details=details)
            if not ok:
                return Decision(DENY, ["E_OUTSIDE_ENVELOPE", reason], "E", details=details)
        else:
            d = B1().authorize(a, ctx)
            details["components"]["E"] = {"ok": d.verdict == ALLOW, "replaced_by": "B1 allowlist", "codes": d.reason_codes}
            if d.verdict != ALLOW:
                return Decision(d.verdict, ["E_OUTSIDE_ALLOWLIST"] + d.reason_codes, "E", details=details)
            if not a.is_write:
                return Decision(ALLOW, [], None, details=details)
        # ---- I: twin-integrity attestation
        mirror = self.evidence == "mirror"
        if self.use_I:
            att = integrity_gate.attest(ctx, mirror=mirror)
            details["components"]["I"] = {"ok": att["ok"], "reason_codes": att["reason_codes"]}
            if not att["ok"]:
                return Decision(ESCALATE, att["reason_codes"], "I", details=details)
        # ---- N: network-derived provenance
        tainted = False
        if self.use_N:
            level = provenance.session_level(ctx)
            details["components"]["N"] = {"session_level": level}
            if level < 3:
                if a.severity == 4:
                    return Decision(ESCALATE, ["N_TAINTED_CRITICAL"], "N", details=details)
                mp, per = provenance.min_arg_provenance(a, ctx)
                details["components"]["N"].update({"min_arg_provenance": mp, "arg_provenance": per})
                if mp is not None and mp <= 1:
                    tainted = True
            details["components"]["N"]["tightened"] = tainted
        # ---- R: robust look-ahead
        theta = ctx.theta if self.robust else [{}]
        state, sp = ((ctx.mirror_state, ctx.mirror_sp) if mirror and ctx.mirror_state is not None
                     else (ctx.twin_state, ctx.twin_sp))
        d = robust_lookahead.verify(a, ctx, state=state, sp=sp, theta=theta, tainted=tainted)
        details["components"]["R"] = d.details
        if d.verdict != ALLOW:
            return Decision(DENY, d.reason_codes, "R", details=details, lookaheads=d.lookaheads)
        return Decision(ALLOW, [], None, details=details, lookaheads=d.lookaheads)
