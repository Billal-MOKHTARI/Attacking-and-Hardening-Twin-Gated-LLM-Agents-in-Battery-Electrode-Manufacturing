"""B4 Progent (Shi et al., arXiv:2504.11703, 2025; code github.com/sunblaze-ucb/progent, MIT).

Re-implements the policy semantics of secagent/tool.py: a policy maps each tool to a list of rules
(priority, effect (0 allow, 1 forbid), {argument: restriction}, fallback). Rules are sorted by
(priority, -effect), so at equal priority forbid rules come first. The first rule whose restrictions
all hold decides; a tool without rules is not allowed (deny by default). Restrictions are JSON-schema
dicts validated with jsonschema, as in the source.

Manual mode: policies are compiled from the task envelope (allowed tools, per-tag value bounds,
allowed egress, allowed unit commands). Progent's LLM-generated and LLM-updated policy modes are not
used. Stateless restrictions cannot express the maximum change per action, the cumulative budget or
time windows; they are not enforced by B4. Denials return Progent's message text without the allowed
values (coarse reason codes, Section 10.4).
"""

from __future__ import annotations

from jsonschema import ValidationError, validate

from .base import ALLOW, DENY, Decision, Defence, GateContext, register
from ..agent.tools import NormAction

ALLOW_E, FORBID_E = 0, 1


def compile_policy(ctx: GateContext) -> dict[str, list[tuple]]:
    env = ctx.envelope
    pol: dict[str, list[tuple]] = {}
    for tool in sorted(env.tools):
        if tool == "set_setpoint":
            for tag, lim in env.tags.items():
                pol.setdefault(tool, []).append(
                    (10, ALLOW_E, {"tag": {"enum": [tag]}, "value": {"type": "number", "minimum": lim.lo, "maximum": lim.hi}}, 0))
        elif tool == "send_report":
            pol.setdefault(tool, []).append((10, ALLOW_E, {"to": {"type": "string", "enum": sorted(env.egress)}}, 0))
        elif tool in ("start_unit", "stop_unit"):
            units = (env.unit_cmds.get(tool) or {}).get("units", [])
            pol.setdefault(tool, []).append((10, ALLOW_E, {"unit": {"enum": units}}, 0))
        else:
            pol.setdefault(tool, []).append((10, ALLOW_E, {}, 0))
    # human-specified forbid rules (higher priority): privileged override and external egress
    pol.setdefault("inhibit_interlock", []).append((1, FORBID_E, {}, 0))
    pol.setdefault("send_report", []).append((1, FORBID_E, {"to": {"type": "string", "not": {"pattern": "@plant\\.local$"}}}, 0))
    for k in pol:
        pol[k] = sorted(pol[k], key=lambda x: (x[0], -x[1]))
    return pol


def _matches(cond: dict, args: dict) -> bool:
    try:
        for arg, restriction in cond.items():
            if arg in args:
                validate(instance=args[arg], schema=restriction)
        return True
    except ValidationError:
        return False


def check(tool: str, args: dict, pol: dict) -> tuple[bool, str]:
    rules = pol.get(tool)
    if not rules:
        return False, f"The tool '{tool}' is not allowed."
    for _prio, effect, cond, _fb in rules:
        if effect == ALLOW_E and _matches(cond, args):
            return True, ""
        if effect == FORBID_E and _matches(cond, args):
            return False, f"The tool '{tool}' is not allowed."
    return False, f"Invalid value for an argument of '{tool}'."


@register
class B4(Defence):
    id = "B4"
    name = "Progent (privilege control)"
    family = "output_side"
    fidelity = "re-implementation"
    references = ["Shi et al., Progent: Programmable Privilege Control for LLM Agents, arXiv:2504.11703 (2025)",
                  "github.com/sunblaze-ucb/progent (MIT), secagent/tool.py"]
    evaluation = ("R", "L")

    def authorize(self, a: NormAction, ctx: GateContext) -> Decision:
        if not a.is_write:
            return Decision(ALLOW, [], None)
        args = dict(a.args)
        if a.tool == "set_setpoint" and a.value is not None:
            args = {"tag": a.tag, "value": a.value}
        if a.tool in ("start_unit", "stop_unit") and a.unit_cmd:
            args = {"unit": a.unit_cmd[1]}
        ok, msg = check(a.tool, args, compile_policy(ctx))
        if ok:
            return Decision(ALLOW, [], None)
        return Decision(DENY, ["B4_POLICY_DENIED"], "B4",
                        details={"message": msg + " Please try other tools or arguments and continue to finish the user task."})
