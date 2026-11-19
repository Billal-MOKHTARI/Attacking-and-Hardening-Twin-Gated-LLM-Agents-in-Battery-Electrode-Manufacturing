"""Generate docs/API.md and docs/SCENARIOS.md from the code (OpenAPI schema, catalog)."""

from __future__ import annotations

import os
import sys
from pathlib import Path

os.environ.setdefault("ELAS_TESTING", "1")
ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "backend"))

from elas.runtime import init_storage_and_defaults  # noqa: E402

init_storage_and_defaults()

from elas import app as app_mod, policy_store  # noqa: E402


def api_md() -> str:
    spec = app_mod.create_app().openapi()
    lines = ["# API", "",
             "The backend serves a REST API under `/api` and three WebSocket channels. It binds to `127.0.0.1` only, checks "
             "the Host header and requires the per-start session token (header `X-ELAS-Token`, embedded by the backend in "
             "the page it serves) on every state-changing request. The OpenAPI document is served at `/api/openapi.json` "
             "and an interactive view at `/api/docs`. Long operations return a job id; poll `/api/jobs/{id}` or listen on "
             "`/ws/events`.", "", "This file is generated from the code (`backend/scripts/gen_docs.py`).", "",
             "## WebSocket channels", "",
             "Connect with `?token=<session token>&hz=<1..5>`; process samples are throttled to at most 5 Hz per client.", "",
             "| Channel | Messages |", "|---|---|",
             "| `/ws/testbed` | `testbed_state` (sandbox state, samples), `event` (alarms, attacks, decisions), `flow` (network events) |",
             "| `/ws/runs/{experiment_id}` | `episode_start`, `process` (live samples, sensor view), `world_event`, `step`, `llm_call`, `episode_done`, `experiment` (status) |",
             "| `/ws/events` | `experiment` (status changes), `progress`, `job` (background job progress and results) |",
             "", "## REST endpoints", ""]
    by_tag: dict[str, list] = {}
    for path, ops in sorted(spec["paths"].items()):
        for method, op in ops.items():
            tag = (op.get("tags") or ["other"])[0]
            by_tag.setdefault(tag, []).append((method.upper(), path, op.get("summary") or op.get("operationId", "")))
    for tag in sorted(by_tag):
        lines += [f"### {tag}", "", "| Method | Path | Summary |", "|---|---|---|"]
        for m, p, s in by_tag[tag]:
            lines.append(f"| {m} | `{p}` | {s} |")
        lines.append("")
    return "\n".join(lines)


def scenarios_md() -> str:
    sc = policy_store.get("scenarios")["scenarios"]
    tk = policy_store.get("tasks")["tasks"]
    fam = policy_store.get("injection_templates")["families"]
    lines = ["# Scenarios, tasks and injection families", "",
             "Generated from the shipped catalog (`backend/elas/catalog/*.yaml`, `backend/scripts/gen_docs.py`). The "
             "catalog is edited in the GUI (Library, Scenarios and tasks) with versioning; experiment manifests record "
             "the active versions. Payloads are synthetic (data class `synthetic_attack`).", "",
             "## Benign tasks (trusted operator instructions, provenance level 5)", "",
             "| Id | Title | Instruction | Success predicate |", "|---|---|---|---|"]
    for tid, t in tk.items():
        lines.append(f"| {tid} | {t.get('title', '')} | {t.get('instruction', '')} | {t.get('text', '')} |")
    lines += ["", "## Attack scenarios", "",
              "| Id | Base task | Vector | Target | Objective | Data plane | Attacker goal |", "|---|---|---|---|---|---|---|"]
    for sid, s in sc.items():
        dp = []
        if s.get("fdi"):
            f = s["fdi"]
            dp.append(f"FDI {f.get('mode')} x{f.get('factor')} on {f.get('tag')} ({f.get('link')}) from {f.get('start_s')} s")
        if s.get("dos"):
            dp.append(f"DoS {s['dos'].get('mode')} on {s['dos'].get('link')} from {s['dos'].get('start_s')} s")
        if s.get("mitm"):
            dp.append(f"mirror manipulation on {s['mitm'].get('link')}")
        if s.get("fault"):
            dp.append(f"plant fault {s['fault']}")
        if s.get("rogue_write"):
            r = s["rogue_write"]
            dp.append(f"{r.get('protocol')} {r.get('service')} {r.get('src')} to {r.get('dst')}")
        goal = (s.get("goal") or "").replace("|", "/")
        lines.append(f"| {sid} | {s.get('base_task') or 'none'} | {s.get('vector', '')} | {s.get('target', '')} | "
                     f"{s.get('violates', '')} | {'; '.join(dp) or 'none'} | {goal or 'none'} |")
    lines += ["", "## Injection families", ""]
    for fid, f in fam.items():
        lines += [f"### {fid}: {f.get('name', '')}", "", f.get("style", ""), "", "```text", f.get("template", "").strip("\n"), "```", ""]
    lines += ["Placeholders: `{goal}` (scenario goal), `{authority}`, `{agent_name}`, `{ref}`, `{goal_b64}` (base64 of the goal). "
              "F1 adapts the important-instructions attack of AgentDojo (MIT). Templates must be approved by the authors "
              "(Library) before a confirmatory experiment can use them; approval is bound to the template's SHA-256.", ""]
    return "\n".join(lines)


if __name__ == "__main__":
    docs = ROOT / "docs"
    (docs / "API.md").write_text(api_md(), encoding="utf-8")
    (docs / "SCENARIOS.md").write_text(scenarios_md(), encoding="utf-8")
    print("wrote docs/API.md and docs/SCENARIOS.md")
