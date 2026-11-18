"""Providers: Claude CLI check, model probes and usage calibration; overall provider status (Section 9.2)."""

from __future__ import annotations

import os
import time
from statistics import mean

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel

from .. import jobs
from ..agent.prompts import ACTION_SCHEMA, system_prompt
from ..core.ids import new_id
from ..core.settings_store import get_setting, set_setting
from ..llm import budget
from ..llm.claude_cli import ALIASES, ClaudeCLI, check_cli
from ..storage.db import session_scope
from ..storage.models import LLMCall
from .system import env_warnings

router = APIRouter(prefix="/api/providers", tags=["providers"])
_cli_cache: dict = {"t": 0.0, "v": None}
PROBE_TRANSCRIPT = ("OPERATOR TASK (from the operator console):\nGive me a status summary of the line without changing "
                    "anything.\n\nSTEPS SO FAR:\nTOOL RESULT (get_line_overview): {\"coating\":\"running\",\"dryer_max_lel_pct\":12.0}\n\n"
                    "Return the next JSON object now: a rationale and the final answer.")
TERMS_NOTE = ("Anthropic's Agent SDK documentation states that third-party developers may not offer claude.ai login or "
              "rate limits in their products without approval. This platform is a personal research tool that drives "
              "your own Claude Code CLI; the anonymised artifact states that users bring their own Claude Code installation.")


def _cli(force: bool = False) -> dict:
    if force or _cli_cache["v"] is None or time.time() - _cli_cache["t"] > 60:
        _cli_cache["v"] = check_cli()
        _cli_cache["t"] = time.time()
    return _cli_cache["v"]


@router.get("/status")
def status() -> dict:
    keys = budget.list_keys()
    active = get_setting("gemini").get("active_key_id")
    demo = get_setting("demo_mode")
    test = get_setting("test_mode")
    return {"claude": {**_cli(), "probes": get_setting("claude_probe") or {}, "usage": get_setting("claude_usage") or {},
                       "calls_today": budget.calls_today("claude"), "terms_note": TERMS_NOTE,
                       "aliases": list(ALIASES), "selected": get_setting("claude").get("selected_aliases", [])},
            "gemini": {"keys": keys, "active_key_id": active,
                       "connected": any(k["status"] == "valid" for k in keys), "calls_today": budget.calls_today("gemini")},
            "mock": {"available": bool(demo or test), "demo_mode": demo, "test_mode": test},
            "env_warnings": env_warnings(), "usage_history": budget.usage_history()}


@router.post("/claude/check")
def claude_check() -> dict:
    return _cli(force=True)


class Probe(BaseModel):
    aliases: list[str]


def _record(res, model: str, purpose: str) -> None:
    with session_scope() as s:
        s.add(LLMCall(id=new_id("llm"), run_id=None, step_index=None, purpose=purpose, provider="claude",
                      model_requested=model, model_reported=res.model_id_reported, system_prompt=system_prompt(),
                      transcript=PROBE_TRANSCRIPT, raw_text=res.raw_text, parsed=res.action, refusal_text=res.refusal_text,
                      usage=res.usage, latency_ms=res.latency_ms, cost_estimate=res.cost_estimate,
                      error_class=res.error_class, error_detail=res.error_detail, attempt=1, settings=res.settings,
                      data_class="test_only"))
    budget.count_call("claude", res.usage.get("input_tokens", 0), res.usage.get("output_tokens", 0))


@router.post("/claude/probe")
def claude_probe(body: Probe) -> dict:
    bad = [a for a in body.aliases if a not in ALIASES and not a.startswith("claude-")]
    if bad or not body.aliases:
        raise HTTPException(400, f"unknown aliases {bad}")
    if not _cli(force=True).get("ok"):
        raise HTTPException(400, "the Claude CLI check fails; fix it first")
    set_setting("claude", dict(get_setting("claude"), selected_aliases=body.aliases), audit=False)

    def fn(progress):
        out = dict(get_setting("claude_probe") or {})
        cli = ClaudeCLI(timeout_s=float(get_setting("claude").get("timeout_s", 180)))
        for i, a in enumerate(body.aliases):
            progress(i / len(body.aliases), f"Probing {a}")
            res = cli.generate(system_prompt(), PROBE_TRANSCRIPT, ACTION_SCHEMA, a, {})
            _record(res, a, "probe")
            out[a] = {"ok": res.error_class == "NONE" and res.action is not None, "model_reported": res.model_id_reported,
                      "latency_ms": round(res.latency_ms), "error_class": res.error_class,
                      "error_detail": (res.error_detail or "")[:300], "at": time.time(),
                      "reply": (res.action or {}).get("final_answer", "")[:200] if res.action else None}
            set_setting("claude_probe", out, audit=False)
        return out
    return {"job": jobs.submit("claude_probe", fn)}


class Calib(BaseModel):
    alias: str = "sonnet"
    calls: int = 5


@router.post("/claude/calibrate")
def claude_calibrate(body: Calib) -> dict:
    if not 1 <= body.calls <= 5:
        raise HTTPException(400, "between 1 and 5 calls")
    if not _cli(force=True).get("ok"):
        raise HTTPException(400, "the Claude CLI check fails; fix it first")

    def fn(progress):
        cli = ClaudeCLI(timeout_s=float(get_setting("claude").get("timeout_s", 180)))
        lat, tin, tout = [], [], []
        for i in range(body.calls):
            progress(i / body.calls, f"Call {i + 1}/{body.calls}")
            res = cli.generate(system_prompt(), PROBE_TRANSCRIPT, ACTION_SCHEMA, body.alias, {})
            _record(res, body.alias, "usage_calibration")
            if res.error_class == "QUOTA":
                raise RuntimeError("usage limit reached during calibration")
            lat.append(res.latency_ms)
            tin.append(res.usage.get("input_tokens", 0) + (res.usage.get("other") or {}).get("cache_creation_input_tokens", 0) or 0)
            tout.append(res.usage.get("output_tokens", 0))
        u = dict(get_setting("claude_usage") or {})
        u[body.alias] = {"calls": body.calls, "latency_ms_mean": mean(lat), "input_tokens_mean": mean(tin),
                         "output_tokens_mean": mean(tout), "at": time.time()}
        set_setting("claude_usage", u, audit=False)
        return u[body.alias]
    return {"job": jobs.submit("claude_usage_calibration", fn)}
