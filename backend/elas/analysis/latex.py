"""LaTeX tables with booktabs whose labels match the manuscript scaffold (Section 15.3):
tab:results-main, tab:results-overhead, the assumption register, scenario specifications, baseline
configurations and fidelity, prompts and tools."""

from __future__ import annotations

from .. import catalog_store, policy_store
from ..agent.prompts import SYSTEM_PROMPT
from ..gates.base import all_defences
from ..sim.register import _tex, export_latex as register_latex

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
    return out
