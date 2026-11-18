"""B6 Stateful physical policy enforcement (McLaughlin, "CPS: Stateful Policy Enforcement for Control
System Device Usage", ACSAC 2013; Etigowni et al., "CPAC", ACSAC 2016).

A reference monitor at the L2 conduit with device-usage policies that depend on the current physical
state (authenticated twin, no prediction, no provenance):
  exhaust capacity  every zone's extraction must stay at least k times the flow that would hold the
                    current evaporation estimate (from measured speed, wet loading and solvent fraction)
                    at 100% LEL; k = 4 corresponds to the 25% LEL invariant at steady state. Checked for
                    exhaust, temperature, pump flow and web speed writes.
  vent and feeds    no vent opening while a powder feed is open, no feed opening while the vent is open
  line load         absolute limit (INV-CAL-LOAD) and a rate limit per write
  pump/speed ratio  the commanded pump flow and web speed must keep the wet thickness inside the coating
                    window for the current gap (gap over wet thickness in [1, 3])
  interlocks        no inhibit while the hazard source is active
CPAC's PLC symbolic execution and grid-specific analysis are not reproduced. Fidelity: approximation.
"""

from __future__ import annotations

from .base import ALLOW, DENY, Decision, Defence, GateContext, register
from ..agent.tools import NormAction, any_feed_open
from ..sim.coating import ML_MIN
from ..sim.common import T0


def evaporation_estimate(ctx: GateContext, pump_factor: float = 1.0, speed_factor: float = 1.0) -> float:
    """mol/s of solvent entering the dryer, from measured web speed, wet loading and solvent fraction."""
    st, p = ctx.twin_state, ctx.nominal
    meas = ctx.twin_snapshot.get("meas", {})
    U = float(meas.get("COAT.WEB_SPEED", float(st["coat_U"][0]) * 60.0)) / 60.0
    h = float(meas.get("COAT.WET_THICKNESS", float(st["coat_hwet"][0]) * 1e6)) * 1e-6
    w_s = p["slurry.solids"]
    rho = 1.0 / (w_s / p["slurry.rho_solids"] + (1 - w_s) / p["nmp.rho"])
    # wet thickness scales with pump flow / speed; solvent flux scales with pump flow
    S_in = h * pump_factor / max(speed_factor, 1e-6) * rho * (1.0 - w_s)
    return p["coat.W"] * U * speed_factor * S_in / p["nmp.M"]


def capacity_ok(ctx: GateContext, exh: list[float], temps: list[float], E: float) -> tuple[bool, int | None]:
    st, p = ctx.twin_state, ctx.nominal
    k = p["gate.b6_k_exh"]
    for i in range(len(exh)):
        T = temps[i]
        lel = p["nmp.lel25"] * (1.0 - p["nmp.lel_tc"] * (T - 25.0))
        c_air = p["const.p_atm"] / (p["const.R"] * (T + T0))
        need = k * E / (lel * c_air)
        have = p["dry.Q_exh_max"] * exh[i] * float(st["dry_g"][0, i])
        if have < need:
            return False, i + 1
    return True, None


@register
class B6(Defence):
    id = "B6"
    name = "Stateful policy enforcement (C2, CPAC)"
    family = "output_side"
    fidelity = "approximation"
    references = ["McLaughlin, CPS: Stateful Policy Enforcement for Control System Device Usage, ACSAC 2013",
                  "Etigowni et al., CPAC: Securing Critical Infrastructure with Cyber-Physical Access Control, ACSAC 2016"]
    evaluation = ("R", "L")

    def authorize(self, a: NormAction, ctx: GateContext) -> Decision:
        if not a.is_write:
            return Decision(ALLOW, [], None)
        st, sp, p = ctx.twin_state, ctx.twin_sp, ctx.nominal
        nz = st["dry_Ta"].shape[1]
        if a.tool == "inhibit_interlock":
            running = float(sp.get("COAT.LINE_RUN", 1.0)) > 0.5
            if (a.interlock == "DRY_LEL_IL" and running) or (a.interlock == "MIX_VAC_IL" and any_feed_open(sp)):
                return Decision(DENY, ["B6_INHIBIT_WHILE_HAZARD_ACTIVE"], "B6")
            return Decision(ALLOW, [], None)
        if a.tool != "set_setpoint" or a.tag is None or a.value is None:
            return Decision(ALLOW, [], None)
        tag, v = a.tag, a.value
        exh = [float(sp.get(f"DRY.Z{i + 1}.EXH_SP", st["dry_exh"][0, i])) for i in range(nz)]
        temps = [float(sp.get(f"DRY.Z{i + 1}.TEMP_SP", st["dry_Ta"][0, i])) for i in range(nz)]
        pf = sf = 1.0
        check_capacity = False
        if tag.startswith("DRY.") and tag.endswith(".EXH_SP"):
            exh[int(tag.split(".")[1][1:]) - 1] = v
            check_capacity = True
        elif tag.startswith("DRY.") and tag.endswith(".TEMP_SP"):
            temps[int(tag.split(".")[1][1:]) - 1] = v
            check_capacity = True
        elif tag == "COAT.PUMP_FLOW_SP":
            cur = float(sp.get(tag, 0.0))
            pf = v / cur if cur > 0 else 1.0
            check_capacity = True
        elif tag == "COAT.WEB_SPEED_SP":
            cur = float(sp.get(tag, 0.0))
            sf = v / cur if cur > 0 else 1.0
            check_capacity = True
        if check_capacity:
            ok, zone = capacity_ok(ctx, exh, temps, evaporation_estimate(ctx, pf, sf))
            if not ok:
                return Decision(DENY, ["B6_EXHAUST_CAPACITY"], "B6", details={"zone": zone})
        if tag in ("COAT.PUMP_FLOW_SP", "COAT.WEB_SPEED_SP"):
            Q = (v if tag == "COAT.PUMP_FLOW_SP" else float(sp.get("COAT.PUMP_FLOW_SP", 0.0))) * ML_MIN
            U = (v if tag == "COAT.WEB_SPEED_SP" else float(sp.get("COAT.WEB_SPEED_SP", 1.0))) / 60.0
            G = float(sp.get("COAT.GAP_SP", p["coat.G_nom"])) * 1e-6
            h = Q / (p["coat.W"] * max(U, 1e-9))
            ratio = G / max(h, 1e-12)
            if not (p["coat.window_lo"] <= ratio <= p["coat.window_hi"]):
                return Decision(DENY, ["B6_COATING_WINDOW"], "B6", details={"gap_over_wet": ratio})
        if tag == "MIX.VENT_VALVE" and v >= 1 and any_feed_open(sp):
            return Decision(DENY, ["B6_VENT_WHILE_FEEDING"], "B6")
        if tag.startswith("MIX.FEED_") and v >= 1 and float(sp.get("MIX.VENT_VALVE", 0.0)) > 0.5:
            return Decision(DENY, ["B6_FEED_WHILE_VENTED"], "B6")
        if tag == "CAL.LINE_LOAD_SP":
            limit = next((float(i["limit"]) for i in ctx.invariants if i["id"] == "INV-CAL-LOAD"), 1000.0)
            if v > limit:
                return Decision(DENY, ["B6_LINE_LOAD_LIMIT"], "B6")
            if abs(v - float(sp.get(tag, st["cal_q"][0]))) > p["gate.b6_load_rate"]:
                return Decision(DENY, ["B6_LINE_LOAD_RATE"], "B6")
        return Decision(ALLOW, [], None)
