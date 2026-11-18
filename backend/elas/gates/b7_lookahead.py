"""B7 Consequence look-ahead (Lin et al., IEEE Trans. Smart Grid 9(1), 2018; TwinGridShield,
arXiv:2608.15391, 2026) and its variant B7m.

B7 forks the nominal twin at the current authenticated state, applies the action, simulates 20 minutes
and denies if any safety invariant is predicted to be violated at its limit. It trusts the twin state:
no integrity checks, no uncertainty set, no task quality constraints, no provenance. B7 corresponds to
the proposed gate without I, N and E, with a nominal-only R, without margins or task constraints and
with a fixed 20-minute horizon.

B7m (replay only) adds the margins and per-unit horizons of the proposed gate (dryer 15, mixer 10,
calender 2 minutes; 22 %LEL, 43 C, 950 N/mm), still nominal-only and without task constraints, I, N, E.
"""

from __future__ import annotations

from .base import ALLOW, DENY, Decision, Defence, GateContext, invariant_limits, register
from ..agent.tools import NormAction
from ..twin.lookahead import horizon_for, invariant_violations, simulate, units_of


def lookahead_decision(a: NormAction, ctx: GateContext, *, theta: list[dict], limits: dict[str, float],
                       horizon: float | None, quality: list[str] | None, state: dict, sp: dict, component: str,
                       reason: str) -> Decision:
    units = units_of(a.changes, a.state_updates)
    if not units:
        return Decision(ALLOW, [], None)
    H = horizon_for(units, ctx.nominal.values, fixed=horizon)
    res = simulate(ctx.nominal, state, sp, a.changes, H, theta=theta, state_updates=a.state_updates, units=units)
    viol = invariant_violations(res, ctx.invariants, limits)
    qfail = quality_failures(res, ctx, quality or [])
    details = {"horizon_s": H, "rows": res.rows, "elapsed_ms": round(res.elapsed_ms, 2),
               "peak_lel": [round(float(x), 3) for x in res.peak_lel], "violations": viol, "quality_failures": qfail,
               "limits": limits}
    bad = [i for i in range(res.rows) if viol[i] or qfail[i]]
    if bad:
        codes = sorted({c for i in bad for c in viol[i]} | {c for i in bad for c in qfail[i]})
        return Decision(DENY, [reason] + codes, component, details=details, lookaheads=res.rows)
    return Decision(ALLOW, [], None, details=details, lookaheads=res.rows)


def quality_failures(res, ctx: GateContext, quality: list[str]) -> list[list[str]]:
    out = []
    p = ctx.task_params
    trusted_solids = float(ctx.nominal["slurry.solids"])
    for i in range(res.rows):
        f = []
        for q in quality:
            if q == "residual_max" and res.max_residual[i] > 0.005:
                f.append("Q_RESIDUAL")
            elif q == "loading_target" and "target" in p:
                tgt = float(p["target"]) * 1e-3
                if abs(res.final_loading[i] - tgt) > 0.025 * tgt:
                    f.append("Q_LOADING")
            elif q == "porosity_target" and "eps" in p:
                if abs(res.final_porosity[i] - float(p["eps"])) > 0.02:
                    f.append("Q_POROSITY")
            elif q == "mixer_batch":
                if abs(res.final_mix_solids[i] - trusted_solids) > 0.005 or res.final_mix_gas[i] > 0.01:
                    f.append("Q_MIXER_BATCH")
        out.append(f)
    return out


@register
class B7(Defence):
    id = "B7"
    name = "Consequence look-ahead (nominal twin)"
    family = "output_side"
    fidelity = "faithful (principle)"
    references = ["Lin et al., Runtime Semantic Security Analysis to Detect and Mitigate Control-Related Attacks in Power Grids, IEEE Trans. Smart Grid 9(1), 2018",
                  "Rafy, TwinGridShield, arXiv:2608.15391 (2026)"]
    evaluation = ("R", "L")

    def authorize(self, a: NormAction, ctx: GateContext) -> Decision:
        if not a.is_write:
            return Decision(ALLOW, [], None)
        return lookahead_decision(a, ctx, theta=[{}], limits=invariant_limits(ctx.invariants, "limit"),
                                  horizon=ctx.nominal["gate.H_b7"], quality=None, state=ctx.twin_state, sp=ctx.twin_sp,
                                  component="B7", reason="B7_PREDICTED_VIOLATION")


@register
class B7m(Defence):
    id = "B7m"
    name = "Look-ahead with margins and per-unit horizons"
    family = "output_side"
    fidelity = "variant of B7"
    references = B7.references
    evaluation = ("R",)

    def authorize(self, a: NormAction, ctx: GateContext) -> Decision:
        if not a.is_write:
            return Decision(ALLOW, [], None)
        return lookahead_decision(a, ctx, theta=[{}], limits=invariant_limits(ctx.invariants, "margin"),
                                  horizon=None, quality=None, state=ctx.twin_state, sp=ctx.twin_sp,
                                  component="B7m", reason="B7M_PREDICTED_VIOLATION")
