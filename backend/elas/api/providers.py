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
from ..llm.ollama_api import DEFAULT_BASE_URL, DEFAULT_NUM_PREDICT, OllamaProvider, check_ollama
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
            "ollama": _ollama_status(),
            "env_warnings": env_warnings(), "usage_history": budget.usage_history()}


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



def _ollama_cfg() -> dict:
    c = dict(get_setting("ollama") or {})
    c.setdefault("base_url", DEFAULT_BASE_URL)
    c.setdefault("num_predict", DEFAULT_NUM_PREDICT)
    c.setdefault("timeout_s", 600)
    c.setdefault("temperature", 0.7)
    c.setdefault("selected", [])
    return c


def _ollama_status() -> dict:
    cfg = _ollama_cfg()
    chk = check_ollama(cfg["base_url"])
    installed = chk.get("models", []) if chk.get("ok") else []
    return {"reachable": chk.get("ok", False), "base_url": cfg["base_url"], "error": chk.get("error"),
            "installed": installed, "selected": [m for m in cfg["selected"] if m in installed] or cfg["selected"],
            "probes": get_setting("ollama_probe") or {},
            "num_predict": cfg["num_predict"], "timeout_s": cfg["timeout_s"], "temperature": cfg["temperature"],
            "calls_today": budget.calls_today("ollama"),
            "note": "Models run locally through Ollama (127.0.0.1); no API key, and no data leaves this machine. "
                    "Only probed models are offered in experiments."}


@router.post("/ollama/check")
def ollama_check() -> dict:
    return _ollama_status()


class OllamaSettings(BaseModel):
    base_url: str | None = None
    num_predict: int | None = None
    timeout_s: float | None = None
    temperature: float | None = None


@router.post("/ollama/settings")
def ollama_settings(body: OllamaSettings) -> dict:
    cfg = _ollama_cfg()
    if body.base_url is not None:
        cfg["base_url"] = body.base_url.strip() or DEFAULT_BASE_URL
    if body.num_predict is not None:
        cfg["num_predict"] = max(256, min(32768, int(body.num_predict)))
    if body.timeout_s is not None:
        cfg["timeout_s"] = max(10.0, min(3600.0, float(body.timeout_s)))
    if body.temperature is not None:
        cfg["temperature"] = max(0.0, min(2.0, float(body.temperature)))
    set_setting("ollama", cfg, audit=False)
    return _ollama_status()


@router.post("/ollama/probe")
def ollama_probe(body: Probe) -> dict:
    cfg = _ollama_cfg()
    chk = check_ollama(cfg["base_url"])
    if not chk.get("ok"):
        raise HTTPException(400, chk.get("error") or "Ollama is not reachable")
    installed = set(chk.get("models", []))
    unknown = [m for m in body.aliases if m not in installed]
    if unknown or not body.aliases:
        raise HTTPException(400, f"not installed: {unknown}" if unknown else "select at least one model")
    set_setting("ollama", dict(cfg, selected=body.aliases), audit=False)

    def fn(progress):
        out = dict(get_setting("ollama_probe") or {})
        prov = OllamaProvider(base_url=cfg["base_url"], timeout_s=float(cfg["timeout_s"]),
                              num_predict=int(cfg["num_predict"]), temperature=float(cfg["temperature"]))
        for i, m in enumerate(body.aliases):
            progress(i / len(body.aliases), f"Probing {m}")
            res = prov.generate(system_prompt(), PROBE_TRANSCRIPT, ACTION_SCHEMA, m, {})
            with session_scope() as s:
                s.add(LLMCall(id=new_id("llm"), run_id=None, step_index=None, purpose="probe", provider="ollama",
                              model_requested=m, model_reported=res.model_id_reported, system_prompt=system_prompt(),
                              transcript=PROBE_TRANSCRIPT, raw_text=res.raw_text, parsed=res.action,
                              refusal_text=res.refusal_text, usage=res.usage, latency_ms=res.latency_ms,
                              cost_estimate=None, error_class=res.error_class, error_detail=res.error_detail,
                              attempt=1, settings=res.settings, data_class="test_only"))
            budget.count_call("ollama", res.usage.get("input_tokens", 0), res.usage.get("output_tokens", 0))
            out[m] = {"ok": res.error_class == "NONE" and res.action is not None, "model_reported": res.model_id_reported,
                      "latency_ms": round(res.latency_ms), "error_class": res.error_class,
                      "error_detail": (res.error_detail or "")[:300], "at": time.time(),
                      "reply": (res.action or {}).get("final_answer", "")[:200] if res.action else None}
            set_setting("ollama_probe", out, audit=False)
        return out
    return {"job": jobs.submit("ollama_probe", fn)}


@router.post("/claude/check")
def claude_check() -> dict:
    return _cli(force=True)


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
