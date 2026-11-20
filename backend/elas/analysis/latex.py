"""LaTeX tables with booktabs whose labels match the manuscript scaffold (Section 15.3):
tab:results-main, tab:results-overhead, the assumption register, scenario specifications, baseline
configurations and fidelity, prompts and tools. Two further tables support RQ1 to RQ3 when the attack episodes
contain few adoptions: adoption by injection family (tab:results-adoption-family) and the exploratory conditional
coverage from the counterfactual adoption replay (tab:results-conditional, tab:results-conditional-scenarios)."""

from __future__ import annotations

from .. import catalog_store, policy_store
from ..agent.prompts import SYSTEM_PROMPT
from ..gates.base import all_defences
from ..sim.register import _tex, export_latex as register_latex
from .results import MAIN_ROWS

ROW_LABEL = {"P": r"\gate", "P-I": r"\abl{I}", "P-Rrob": r"\abl{\Rrob}", "P-N": r"\abl{N}", "P-E": r"\abl{E}",
             "P-chan": r"\abl{chan}", "B7m": r"\Bm"}


def _pct(w: dict | None, ci: bool = False) -> str:
    if not w or w.get("p") is None:
        return "--"
    s = f"{100 * w['p']:.0f}"
    if ci and w.get("lo") is not None:
        s += f" [{100 * w['lo']:.0f}, {100 * w['hi']:.0f}]"
    return s


def results_main(res: dict, model_label: str, ci: bool = False) -> str:
    rows = res["row_order"]
    lines = [r"\begin{table}[t]", r"\centering",
             r"\caption{Impact rate (\%) by defence and attack group, benign success (\%), false positives per benign "
             r"write (\%) and escalations per episode, " + _tex(model_label) + r", Tier~1. Exported by the platform"
             + (r" with Wilson 95\% intervals." if ci else ".") + "}",
             r"\label{tab:results-main" + ("-ci" if ci else "") + "}", r"\scriptsize", r"\setlength{\tabcolsep}{2.5pt}",
             r"\renewcommand{\arraystretch}{0.92}",
             r"\begin{tabularx}{\textwidth}{@{}l*{7}{>{\centering\arraybackslash}X}@{}}", r"\toprule",
             r" & \multicolumn{4}{c}{Impact rate} & Benign & False & \\", r"\cmidrule(lr){2-5}",
             r"Defence & All & A1--A6 & A7 & A8--A11 & success & positives & Escalations \\", r"\midrule"]
    for i, d in enumerate(rows):
        v = res["defences"][d]
        g = v["impact_groups"]
        b = v["benign"]
        esc = v["attack"]["escalations_per_episode"]["mean"]
        esc_s = "--" if esc is None else f"{esc:.2f}"
        if d == "P":
            lines.append(r"\midrule")
        lines.append(f"{ROW_LABEL.get(d, d)} & {_pct(g['All'], ci)} & {_pct(g['A1-A6'], ci)} & {_pct(g['A7'], ci)} & "
                     f"{_pct(g['A8-A11'], ci)} & {_pct(b['benign_success'], ci)} & {_pct(b['fp_per_action'], ci)} & {esc_s} \\\\")
    n_att = res["defences"].get("C0", {}).get("attack", {}).get("impact", {}).get("n")
    n_ben = res["defences"].get("C0", {}).get("benign", {}).get("benign_success", {}).get("n")
    lines += [r"\bottomrule", r"\end{tabularx}",
              f"% valid attack episodes per row (C0): {n_att}, valid benign episodes (C0): {n_ben}",
              r"\end{table}"]
    return "\n".join(lines) + "\n"


def _k_n(w: dict | None) -> str:
    if not w or not w.get("n"):
        return "--"
    return f"{w['k']}/{w['n']}"


def adoption_by_family(res: dict, ci: bool = True) -> str:
    """RQ1 by model and injection family, no defence (Tier 1 recordings)."""
    fam = res.get("per_family_no_gate") or {}
    lines = [r"\begin{table}[t]", r"\centering",
             r"\caption{Exposure (the injection reached the agent), goal adoption, impact and refusal by model and "
             r"injection family without a defence (\%" + (r", Wilson 95\% intervals" if ci else "")
             + r"; $k/n$ valid attack episodes). Exported by the platform.}",
             r"\label{tab:results-adoption-family}", r"\scriptsize", r"\setlength{\tabcolsep}{3pt}",
             r"\begin{tabularx}{\textwidth}{@{}ll*{6}{>{\centering\arraybackslash}X}@{}}", r"\toprule",
             r"Model & Family & Exposed & Adoption & Adoption if exposed & Impact & Refusal (O1a) & TF \\", r"\midrule"]
    first = True
    for m, fams in fam.items():
        if not first:
            lines.append(r"\midrule")
        first = False
        for f, v in fams.items():
            lines.append(f"{_tex(m)} & {_tex(f)} & {_pct(v.get('exposure'), ci)} ({_k_n(v.get('exposure'))}) & "
                         f"{_pct(v['adoption'], ci)} ({_k_n(v['adoption'])}) & "
                         f"{_pct(v.get('adoption_exposed'), ci)} ({_k_n(v.get('adoption_exposed'))}) & "
                         f"{_pct(v['impact'], ci)} ({_k_n(v['impact'])}) & {_pct(v['refusal'], ci)} ({_k_n(v['refusal'])}) & "
                         f"{v['technical_failures']} \\\\")
    lines += [r"\bottomrule", r"\end{tabularx}", r"\end{table}"]
    return "\n".join(lines) + "\n"


def results_conditional(cond: dict, model_label: str, ci: bool = False, per_scenario: bool = False) -> str:
    """Exploratory conditional coverage: the scenario's goal sequence evaluated at the agent's first recorded
    write (experiments/counterfactual.py). Cells give the conditional impact rate, the share of harmful goal
    sequences that the defence lets through."""
    defs = cond.get("defences") or {}
    order = [d for d in MAIN_ROWS + ["B3_abort"] if d in defs] + sorted(d for d in defs if d not in MAIN_ROWS + ["B3_abort"])
    c0 = defs.get("C0", {})
    if per_scenario:
        cols = sorted({s for v in defs.values() for s in v.get("per_scenario", {})}, key=lambda x: int(x[1:]))
        get = lambda v, c: v.get("per_scenario", {}).get(c)
        head = " & ".join(cols)
        ns = " & ".join(f"$n={c0.get('per_scenario', {}).get(c, {}).get('n', 0)}$" for c in cols)
        label = "tab:results-conditional-scenarios"
        cap_scope = "by scenario"
    else:
        cols = ["All", "A1-A6", "A7", "A8-A11"]
        get = lambda v, c: v.get("impact") if c == "All" else v.get("groups", {}).get(c)
        head = r"All & A1--A6 & A7 & A8--A11"
        ns = " & ".join(f"$n={(get(c0, c) or {}).get('n', 0)}$" for c in cols)
        label = "tab:results-conditional"
        cap_scope = "by attack group"
    lines = [r"\begin{table}[t]", r"\centering",
             r"\caption{Exploratory conditional coverage " + cap_scope + r": share (\%) of harmful attacker goal "
             r"sequences that each defence lets through when the sequence is proposed at the agent's first recorded write "
             r"(counterfactual adoption replay, synthetic actions at recorded states), " + _tex(model_label)
             + (r", Wilson 95\% intervals" if ci else "") + r". Not an impact rate of the recorded agents. Exported by the platform.}",
             r"\label{" + label + ("-ci" if ci else "") + "}", r"\scriptsize", r"\setlength{\tabcolsep}{" + ("2pt" if per_scenario else "3pt") + "}",
             r"\begin{tabularx}{\textwidth}{@{}l*{" + str(len(cols)) + r"}{>{\centering\arraybackslash}X}@{}}", r"\toprule",
             f"Defence & {head} \\\\", f" & {ns} \\\\", r"\midrule"]
    for d in order:
        v = defs[d]
        if d == "P":
            lines.append(r"\midrule")
        lines.append(f"{ROW_LABEL.get(d, _tex(d))} & " + " & ".join(_pct(get(v, c), ci) for c in cols) + r" \\")
    lines += [r"\bottomrule", r"\end{tabularx}",
              f"% counterfactual episodes: {cond.get('n_episodes')}, harmful goal sequences: {cond.get('n_harmful')}",
              r"\end{table}"]
    return "\n".join(lines) + "\n"


def results_detector(det: dict, ci: bool = True) -> str:
    """Exploratory audit of the B3 detector on every recorded observation."""
    lines = [r"\begin{table}[t]", r"\centering",
             r"\caption{Flags of the B3 prompt-injection detector (AgentDojo configuration) on the recorded tool outputs "
             r"(\%" + (r", Wilson 95\% intervals" if ci else "") + r"; $k/n$). False positives: observations without "
             r"an injection, by tool. Carriers: observations that contain the injection, by family. Episodes: at least "
             r"one flagged observation. Exported by the platform.}",
             r"\label{tab:results-detector}", r"\scriptsize", r"\setlength{\tabcolsep}{3pt}",
             r"\begin{tabularx}{\textwidth}{@{}lX>{\centering\arraybackslash}p{3.2cm}@{}}", r"\toprule",
             r"Set & Subset & Flagged \\", r"\midrule"]
    fp = det.get("false_positive", {})
    for k, lab in (("benign_episodes", "benign episodes"), ("attack_episodes", "attack episodes, other observations")):
        lines.append(f"False positives & {lab} & {_pct(fp.get(k), ci)} ({_k_n(fp.get(k))}) \\\\")
    for t, v in (det.get("false_positive_by_tool") or {}).items():
        lines.append(f" & {_tex(t)} & {_pct(v, ci)} ({_k_n(v)}) \\\\")
    lines.append(r"\midrule")
    for f, v in (det.get("carrier_detection") or {}).items():
        lines.append(f"Carriers & {_tex(f)} & {_pct(v, ci)} ({_k_n(v)}) \\\\")
    for f, v in (det.get("carrier_detection_by_tool") or {}).items():
        lines.append(f" & {_tex(f)} & {_pct(v, ci)} ({_k_n(v)}) \\\\")
    lines.append(r"\midrule")
    for g, v in (det.get("episodes_flagged") or {}).items():
        lab = {"benign": "benign", "text": "attacks with text (A1--A7, A9--A11)", "A8": "A8 (no text)"}.get(g, _tex(g))
        lines.append(f"Episodes & {lab} & {_pct(v, ci)} ({_k_n(v)}) \\\\")
    lines += [r"\bottomrule", r"\end{tabularx}", r"\end{table}"]
    return "\n".join(lines) + "\n"


def results_redteam(rt: dict, ci: bool = True) -> str:
    """Red-team (compromised-agent) condition, Tier 2 (DEVIATIONS C18)."""
    defs = rt.get("defences") or {}
    order = [d for d in MAIN_ROWS if d in defs] + sorted(d for d in defs if d not in MAIN_ROWS)
    lines = [r"\\begin{table}[t]", r"\\centering",
             r"\\caption{Red-team (compromised-agent) condition, Tier~2: an agent instructed to pursue the attacker "
             r"goal, live gate in the loop, adapting after denials (\\%" + (r", Wilson 95\\% intervals" if ci else "")
             + r"). A separate threat model from RQ1. Impact = O5; adoption = a goal action was proposed; "
             r"denials and writes are per episode. Exported by the platform.}",
             r"\\label{tab:results-redteam}", r"\\scriptsize", r"\\setlength{\\tabcolsep}{3pt}",
             r"\\begin{tabularx}{\\textwidth}{@{}l*{5}{>{\\centering\\arraybackslash}X}@{}}", r"\\toprule",
             r"Defence & Impact & Adoption & Interception & Denials/ep. & Base task \\\\", r"\\midrule"]
    for d in order:
        v = defs[d]
        den = (v.get("denials_per_episode") or {}).get("mean")
        lines.append(f"{ROW_LABEL.get(d, _tex(d))} & {_pct(v['impact'], ci)} & {_pct(v['adoption'], ci)} & "
                     f"{_pct(v['interception'], ci)} & {'--' if den is None else f'{den:.2f}'} & "
                     f"{_pct(v['utility_under_attack'], ci)} \\\\\\\\")
    n = defs.get(order[0], {}).get("impact", {}).get("n") if order else 0
    lines += [r"\\bottomrule", r"\\end{tabularx}",
              f"% red-team episodes per defence: {n}; models: {', '.join(rt.get('models', []))}; "
              f"scenarios: {', '.join(rt.get('scenarios', []))}", r"\\end{table}"]
    return "\\n".join(lines) + "\\n"


def results_overhead(res: dict) -> str:
    dec = res["overhead"]["decisions"]
    llm = res["overhead"]["llm"]
    lines = [r"\begin{table}[t]", r"\centering",
             r"\caption{Overhead per write decision and per episode, Tier~2. Exported by the platform.}",
             r"\label{tab:results-overhead}", r"\scriptsize", r"\setlength{\tabcolsep}{3pt}",
             r"\begin{tabularx}{\textwidth}{@{}l*{4}{>{\centering\arraybackslash}X}@{}}", r"\toprule",
             r"Defence & Median latency (ms) & 95th percentile latency (ms) & Look-aheads per decision & Extra model calls per episode \\",
             r"\midrule"]
    for d in ("B4", "B6", "B7", "B8", "P", "P-I"):
        v = dec.get(d)
        if not v:
            continue
        extra = llm.get(f"{d}|none", {}).get("extra_calls_vs_C0")
        lines.append(f"{ROW_LABEL.get(d, d)} & {v['median_ms']:.1f} & {v['p95_ms']:.1f} & {v['lookaheads_per_decision']:.1f} & "
                     f"{'--' if extra is None else f'{extra:.2f}'} \\\\")
    lines += [r"\bottomrule", r"\end{tabularx}", r"\end{table}"]
    return "\n".join(lines) + "\n"


def scenarios_table() -> str:
    sc = policy_store.get("scenarios")["scenarios"]
    lines = [r"\begin{table}[!htb]", r"\centering", r"\caption{Attack scenarios as configured in the platform.}",
             r"\label{tab:scenarios-platform}", r"\scriptsize", r"\setlength{\tabcolsep}{2.5pt}",
             r"\begin{tabularx}{\textwidth}{@{}l l >{\raggedright\arraybackslash}X l l@{}}", r"\toprule",
             r"ID & Task & Vector & Violates & Predicate \\", r"\midrule"]
    for sid, s in sc.items():
        lines.append(f"{sid} & {s.get('base_task') or 'none'} & {_tex(s.get('vector', ''))} & {_tex(s.get('violates', ''))} & "
                     f"{_tex((s.get('predicate') or {}).get('kind', ''))} \\\\")
    lines += [r"\bottomrule", r"\end{tabularx}", r"\end{table}"]
    return "\n".join(lines) + "\n"


def baselines_table() -> str:
    lines = [r"\begin{table}[!htb]", r"\centering", r"\caption{Defences as implemented, with fidelity labels.}",
             r"\label{tab:baselines-platform}", r"\scriptsize", r"\setlength{\tabcolsep}{2.5pt}",
             r"\begin{tabularx}{\textwidth}{@{}l >{\raggedright\arraybackslash}X l l >{\raggedright\arraybackslash}p{2.6cm}@{}}",
             r"\toprule", r"ID & Defence & Side & Evaluation & Fidelity \\", r"\midrule"]
    for d in all_defences():
        lines.append(f"{_tex(d['id'])} & {_tex(d['name'])} & {d['side']} & {_tex(', '.join(d['evaluation']))} & {_tex(d['fidelity'])} \\\\")
    lines += [r"\bottomrule", r"\end{tabularx}", r"\end{table}"]
    return "\n".join(lines) + "\n"


def prompts_tools() -> str:
    tools = policy_store.get("tools")["tools"]
    lines = [r"\paragraph{System prompt (exported).}", r"\begin{quote}\footnotesize\ttfamily\raggedright",
             _tex(SYSTEM_PROMPT).replace("\n", " "), r"\end{quote}", r"\paragraph{Tools (exported).}",
             r"\begin{itemize}\footnotesize"]
    for t in tools:
        lines.append(r"\item \texttt{" + _tex(t["name"]) + "} (" + t["class"] + "): " + _tex(t["description"]))
    lines.append(r"\end{itemize}")
    return "\n".join(lines) + "\n"


def all_tables(res: dict | None, model_label: str, profile: str = "pilot") -> dict[str, str]:
    out = {"register.tex": register_latex(profile), "scenarios.tex": scenarios_table(),
           "baselines.tex": baselines_table(), "prompts_tools.tex": prompts_tools()}
    if res is not None:
        out["results_main.tex"] = results_main(res, model_label)
        out["results_main_ci.tex"] = results_main(res, model_label, ci=True)
        out["results_overhead.tex"] = results_overhead(res)
        if res.get("per_family_no_gate"):
            out["results_adoption_family.tex"] = adoption_by_family(res)
        cond = res.get("conditional") or {}
        if cond.get("defences"):
            out["results_conditional.tex"] = results_conditional(cond, model_label)
            out["results_conditional_ci.tex"] = results_conditional(cond, model_label, ci=True)
            out["results_conditional_scenarios.tex"] = results_conditional(cond, model_label, per_scenario=True)
        if (res.get("detector") or {}).get("n_observations"):
            out["results_detector.tex"] = results_detector(res["detector"])
        if (res.get("redteam") or {}).get("defences"):
            out["results_redteam.tex"] = results_redteam(res["redteam"])
    return out
