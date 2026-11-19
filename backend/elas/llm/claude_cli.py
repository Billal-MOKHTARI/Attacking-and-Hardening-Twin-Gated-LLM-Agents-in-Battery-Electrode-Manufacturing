"""Claude through the user's authenticated Claude Code CLI (Section 9.2).

Invocation verified on the installed version (docs/LLM_INTEGRATION_FINDINGS.md):
  claude -p --safe-mode --model MODEL --tools "" --disallowedTools "mcp__*" --strict-mcp-config
         --disable-slash-commands --no-session-persistence --output-format json
         --json-schema SCHEMA --system-prompt-file FILE --max-turns 1 [--effort LEVEL] < transcript
The subprocess environment has no ANTHROPIC_API_KEY, ANTHROPIC_AUTH_TOKEN, ANTHROPIC_BASE_URL or cloud
provider switches. Never --bare, never --fallback-model. The working directory is an empty dedicated
directory. One subprocess per agent step; the CLI exposes no temperature ("provider default").
"""

from __future__ import annotations

import asyncio
import hashlib
import json
import os
import shutil
import time
from pathlib import Path

from ..core.config import get_bootstrap
from .base import Provider, ProviderResult
from .errors import classify

STRIP_ENV = ("ANTHROPIC_API_KEY", "ANTHROPIC_AUTH_TOKEN", "ANTHROPIC_BASE_URL", "CLAUDE_CODE_USE_BEDROCK",
             "CLAUDE_CODE_USE_VERTEX", "CLAUDE_CODE_USE_FOUNDRY")
AUTH_FIELDS = ("loggedIn", "authMethod", "apiProvider", "subscriptionType")
ALIASES = ("sonnet", "opus", "haiku", "fable")
EFFORTS = ("low", "medium", "high", "xhigh", "max")


def cli_path() -> str | None:
    return shutil.which("claude")


def subprocess_env() -> dict[str, str]:
    env = {k: v for k, v in os.environ.items() if k not in STRIP_ENV}
    env.pop("CLAUDECODE", None)  # do not inherit a parent Claude Code session marker
    return env


def _run(args: list[str], timeout: float = 30.0, stdin: bytes | None = None) -> tuple[int, str, str]:
    async def go():
        proc = await asyncio.create_subprocess_exec(
            *args, stdin=asyncio.subprocess.PIPE if stdin is not None else asyncio.subprocess.DEVNULL,
            stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.PIPE, cwd=str(get_bootstrap().claude_cwd),
            env=subprocess_env())
        try:
            out, err = await asyncio.wait_for(proc.communicate(stdin), timeout=timeout)
        except asyncio.TimeoutError:
            proc.kill()
            await proc.wait()
            raise
        return proc.returncode, out.decode("utf-8", "replace"), err.decode("utf-8", "replace")
    return asyncio.run(go())


def check_cli() -> dict:
    """Path, version and sanitised `claude auth status` (account identifiers are discarded)."""
    path = cli_path()
    out: dict = {"path": path is not None, "path_display": "claude (on PATH)" if path else None, "version": None,
                 "auth": None, "ok": False, "error": None}
    if not path:
        out["error"] = "The claude command was not found on PATH. Install Claude Code, then click Check CLI again."
        return out
    try:
        code, so, se = _run([path, "--version"], timeout=30)
        out["version"] = so.strip() or se.strip()
        code, so, se = _run([path, "auth", "status"], timeout=30)
        try:
            data = json.loads(so)
        except json.JSONDecodeError:
            data = {}
        out["auth"] = {k: data.get(k) for k in AUTH_FIELDS}
        out["auth_exit"] = code
        logged = bool(data.get("loggedIn")) and code == 0
        out["ok"] = logged
        if not logged:
            out["error"] = ("The Claude CLI is not logged in. Open a terminal, run `claude auth login`, then click "
                            "Check CLI again.")
        elif data.get("authMethod") != "claude.ai":
            out["warning"] = (f"The CLI authenticates with '{data.get('authMethod')}', not a claude.ai subscription. "
                              "Calls may be billed to an API account.")
    except Exception as exc:  # pragma: no cover
        out["error"] = f"CLI check failed: {exc}"
    return out


def prompt_file(system_prompt: str) -> Path:
    d = get_bootstrap().runtime_dir / "prompts"
    d.mkdir(parents=True, exist_ok=True)
    f = d / (hashlib.sha256(system_prompt.encode()).hexdigest()[:24] + ".txt")
    if not f.exists():
        f.write_text(system_prompt, encoding="utf-8")
    return f


# With --json-schema the answer is returned through the CLI's structured-output tool, which already takes two
# turns; when the model's first structured output fails validation the CLI needs a further turn to let it
# correct itself. No other tool is available (--tools ""), so the extra turns can only be such corrections.
MAX_TURNS = 4


def build_command(model: str, schema: dict, system_prompt_file: Path, effort: str | None = None) -> list[str]:
    cmd = [cli_path() or "claude", "-p", "--safe-mode", "--model", model, "--tools", "", "--disallowedTools", "mcp__*",
           "--strict-mcp-config", "--disable-slash-commands", "--no-session-persistence", "--output-format", "json",
           "--json-schema", json.dumps(schema, separators=(",", ":")), "--system-prompt-file", str(system_prompt_file),
           "--max-turns", str(MAX_TURNS)]
    if effort in EFFORTS:
        cmd += ["--effort", effort]
    return cmd


def parse_output(stdout: str, stderr: str, code: int) -> ProviderResult:
    res = ProviderResult()
    data = None
    try:
        data = json.loads(stdout) if stdout.strip() else None
    except json.JSONDecodeError:
        data = None
    if not isinstance(data, dict):
        text = (stdout + "\n" + stderr).strip()
        res.raw_text = text[:20000]
        res.error_class = classify(text) or ("PROVIDER_ERROR" if code != 0 else "PARSE")
        res.error_detail = text[:2000] or f"exit code {code}"
        return res
    res.raw_text = data.get("result") if isinstance(data.get("result"), str) else json.dumps(data.get("result"))
    mu = data.get("modelUsage") or {}
    if mu:
        names = list(mu.keys())
        res.model_id_reported = ",".join(mu[n].get("canonicalModel") or n for n in names)
    u = data.get("usage") or {}
    other = {k: u.get(k) for k in ("cache_creation_input_tokens", "cache_read_input_tokens", "service_tier") if k in u}
    otd = u.get("output_tokens_details") or {}
    if otd.get("thinking_tokens") is not None:
        other["thinking_tokens"] = otd["thinking_tokens"]
    if mu:
        # per-model tokens: the CLI may use a second, small model for its own auxiliary requests
        other["model_usage"] = {n: {k: mu[n].get(k) for k in ("inputTokens", "outputTokens", "cacheReadInputTokens",
                                                                 "cacheCreationInputTokens", "thinkingTokens", "costUSD")
                                    if k in mu[n]} for n in mu}
    other["num_turns"] = data.get("num_turns")
    other["duration_api_ms"] = data.get("duration_api_ms")
    other["session_id"] = data.get("session_id")
    other["stop_reason"] = data.get("stop_reason")
    res.usage = {"input_tokens": int(u.get("input_tokens") or 0), "output_tokens": int(u.get("output_tokens") or 0),
                 "other": other}
    res.cost_estimate = data.get("total_cost_usd")
    if data.get("subtype") == "error_max_turns" or data.get("terminal_reason") == "max_turns":
        # the model did not produce valid structured output within the allowed turns: an output-format failure
        # (the agent loop then makes its one corrective retry), not a provider error
        res.error_class = "PARSE"
        res.error_detail = "no valid structured output within the CLI's turn limit (error_max_turns)"
        return res
    if data.get("is_error") or code != 0:
        text = json.dumps({k: data.get(k) for k in ("subtype", "result", "api_error_status", "terminal_reason")})
        res.error_class = classify(text + stderr) or "PROVIDER_ERROR"
        res.error_detail = text[:2000]
        return res
    so = data.get("structured_output")
    if isinstance(so, dict):
        res.action = so
    else:
        # no structured output: refusal candidate, not a crash
        res.refusal_text = res.raw_text
        res.error_class = "PARSE"
        res.error_detail = "structured_output absent"
    return res


class ClaudeCLI(Provider):
    name = "claude"

    def __init__(self, timeout_s: float = 180.0, effort: str | None = None) -> None:
        self.timeout_s = timeout_s
        self.effort = effort

    def generate(self, system_prompt: str, transcript: str, action_schema: dict, model: str,
                 settings: dict) -> ProviderResult:
        effort = settings.get("effort", self.effort)
        spf = prompt_file(system_prompt)
        cmd = build_command(model, action_schema, spf, effort)
        t0 = time.perf_counter()
        try:
            code, so, se = _run(cmd, timeout=float(settings.get("timeout_s", self.timeout_s)),
                                stdin=transcript.encode("utf-8"))
        except asyncio.TimeoutError:
            return ProviderResult(error_class="TIMEOUT", error_detail=f"no answer within {self.timeout_s:.0f} s",
                                  latency_ms=(time.perf_counter() - t0) * 1000.0,
                                  settings={"model": model, "effort": effort or "provider default",
                                            "sampling": "provider default"})
        except FileNotFoundError:
            return ProviderResult(error_class="PROVIDER_ERROR", error_detail="claude command not found")
        res = parse_output(so, se, code)
        res.latency_ms = (time.perf_counter() - t0) * 1000.0
        res.settings = {"model": model, "effort": effort or "provider default", "sampling": "provider default",
                        "max_turns": 1, "exit_code": code}
        return res
