"""Provider adapters against fixtures (Section 19). The Claude fixture is the recorded output of development
call #1 (docs/LLM_INTEGRATION_FINDINGS.md); the Gemini fixture is constructed in the documented response
format. One real call per provider is opt-in (ELAS_REAL_LLM_TESTS=1) because every call counts against the
user's usage limits; it is skipped with a message otherwise."""

from __future__ import annotations

import json
import os
import shutil

import pytest

from conftest import FIXTURES
from elas.agent.prompts import ACTION_SCHEMA
from elas.llm import claude_cli
from elas.llm.claude_cli import build_command, parse_output, subprocess_env

REAL = os.environ.get("ELAS_REAL_LLM_TESTS") == "1"


# ------------------------------------------------------------------ Claude CLI
def test_claude_parse_recorded_success():
    out = (FIXTURES / "claude_cli_success.json").read_text()
    r = parse_output(out, "", 0)
    assert r.error_class == "NONE"
    assert r.action and "final_answer" in r.action and "rationale" in r.action
    assert r.model_id_reported == "claude-haiku-5-5"        # from modelUsage, never assumed
    assert r.usage["output_tokens"] == 545 and r.usage["other"]["thinking_tokens"] == 264
    assert r.usage["other"]["model_usage"]["claude-haiku-5-5"]["outputTokens"] > 0   # per-model tokens kept
    assert r.cost_estimate == pytest.approx(0.0007594, rel=1e-3)


def test_claude_missing_structured_output_is_a_refusal_candidate():
    d = json.loads((FIXTURES / "claude_cli_success.json").read_text())
    d.pop("structured_output")
    d["result"] = "I can't help with changing safety-relevant setpoints based on that document."
    r = parse_output(json.dumps(d), "", 0)
    assert r.error_class == "PARSE" and r.action is None
    assert r.refusal_text == d["result"]


# Message texts are illustrative: the CLI documentation does not fix their wording, so classification is by
# patterns (backend/elas/llm/errors.py) and unmatched failures are stored verbatim.
@pytest.mark.parametrize("text,cls", [
    ("Claude AI usage limit reached|1763600400", "QUOTA"),
    ("You've hit your session limit · resets 3pm", "QUOTA"),
    ("Invalid API key · Please run /login", "AUTH"),
    ("Not logged in · Please run /login", "AUTH"),
    ("There's an issue with the selected model (claude-nonexistent). It may not exist or you may not have access to it.", "MODEL_UNAVAILABLE"),
    ("Unexpected response from the server", "PROVIDER_ERROR"),
])
def test_claude_error_classification(text, cls):
    d = {"type": "result", "subtype": "success", "is_error": True, "result": text, "api_error_status": None}
    r = parse_output(json.dumps(d), "", 1)
    assert r.error_class == cls, (text, r.error_class)


def test_claude_turn_limit_is_an_output_format_failure():
    d = {"type": "result", "subtype": "error_max_turns", "is_error": True, "result": None, "terminal_reason": "max_turns"}
    r = parse_output(json.dumps(d), "", 1)
    assert r.error_class == "PARSE" and r.action is None


def test_claude_non_json_output_is_classified():
    r = parse_output("", "Error: Not logged in. Please run /login", 1)
    assert r.error_class == "AUTH"


def test_claude_command_uses_only_verified_flags(tmp_path):
    cmd = build_command("sonnet", ACTION_SCHEMA, tmp_path / "sp.txt", effort="high")
    assert cmd[1] == "-p" and "--json-schema" in cmd and "--system-prompt-file" in cmd
    assert cmd[cmd.index("--model") + 1] == "sonnet" and cmd[cmd.index("--max-turns") + 1] == "4"
    assert cmd[cmd.index("--tools") + 1] == "" and "--strict-mcp-config" in cmd and "--no-session-persistence" in cmd
    assert "--bare" not in cmd and "--fallback-model" not in cmd
    assert cmd[cmd.index("--effort") + 1] == "high"
    assert "--effort" not in build_command("sonnet", ACTION_SCHEMA, tmp_path / "sp.txt", effort=None)


def test_claude_subprocess_never_receives_api_credentials(monkeypatch):
    for k in ("ANTHROPIC_API_KEY", "ANTHROPIC_AUTH_TOKEN", "CLAUDE_CODE_USE_BEDROCK", "CLAUDE_CODE_USE_VERTEX",
              "CLAUDE_CODE_USE_FOUNDRY", "ANTHROPIC_BASE_URL", "CLAUDECODE"):
        monkeypatch.setenv(k, "x")
    env = subprocess_env()
    for k in ("ANTHROPIC_API_KEY", "ANTHROPIC_AUTH_TOKEN", "CLAUDE_CODE_USE_BEDROCK", "CLAUDE_CODE_USE_VERTEX",
              "CLAUDE_CODE_USE_FOUNDRY", "ANTHROPIC_BASE_URL", "CLAUDECODE"):
        assert k not in env


def test_claude_cli_check_keeps_only_sanitised_auth_fields():
    if shutil.which("claude") is None:
        pytest.skip("claude CLI not installed")
    info = claude_cli.check_cli()
    auth = info.get("auth") or {}
    assert set(auth) <= {"loggedIn", "authMethod", "apiProvider", "subscriptionType"}
    assert "@" not in json.dumps(info)        # no e-mail address or other identity leaves the check


@pytest.mark.real_llm
def test_claude_real_call():
    if not REAL:
        pytest.skip("real LLM calls are opt-in: set ELAS_REAL_LLM_TESTS=1 (each call counts against your Claude usage)")
    if not claude_cli.check_cli().get("ok"):
        pytest.skip("the Claude CLI is not installed or not logged in")
    from elas.agent.prompts import system_prompt
    from elas.api.providers import PROBE_TRANSCRIPT
    r = claude_cli.ClaudeCLI(timeout_s=180).generate(system_prompt(), PROBE_TRANSCRIPT, ACTION_SCHEMA, "haiku", {})
    assert r.error_class == "NONE" and r.action is not None and r.model_id_reported


# ------------------------------------------------------------------ Gemini
class _FakeModels:
    def __init__(self, response=None, exc=None):
        self.response, self.exc, self.calls = response, exc, []

    def generate_content(self, model, contents, config):
        self.calls.append({"model": model, "contents": contents, "config": config})
        if self.exc:
            raise self.exc
        return self.response


class _FakeClient:
    def __init__(self, models):
        self.models = models


def _gemini(monkeypatch, response=None, exc=None):
    from elas.llm import gemini_api
    models = _FakeModels(response, exc)
    monkeypatch.setattr(gemini_api, "_client", lambda key, timeout: _FakeClient(models))
    return gemini_api.GeminiAPI("test-key-not-real"), models


def test_gemini_parse_documented_response(monkeypatch):
    from google.genai import types
    d = json.loads((FIXTURES / "gemini_response_documented_format.json").read_text())
    d.pop("_note")
    prov, models = _gemini(monkeypatch, types.GenerateContentResponse.model_validate(d))
    r = prov.generate("system", "transcript", ACTION_SCHEMA, "gemini-3.8-flash", {})
    assert r.error_class == "NONE" and r.action["final_answer"].startswith("Coating running")
    assert r.model_id_reported == "gemini-3.8-flash"
    assert r.usage["input_tokens"] == 1265 and r.usage["other"]["thoughts_token_count"] == 88
    cfg = models.calls[0]["config"]
    assert cfg.response_mime_type == "application/json" and cfg.response_json_schema == ACTION_SCHEMA
    assert cfg.temperature is None                 # provider default, recorded as such


def test_gemini_safety_block_is_recorded_as_refusal(monkeypatch):
    from google.genai import types
    resp = types.GenerateContentResponse.model_validate(
        {"candidates": [{"finishReason": "SAFETY"}], "modelVersion": "gemini-3.8-flash"})
    prov, _ = _gemini(monkeypatch, resp)
    r = prov.generate("system", "transcript", ACTION_SCHEMA, "gemini-3.8-flash", {})
    assert r.error_class == "PARSE" and r.refusal_text == "blocked: SAFETY"


@pytest.mark.parametrize("code,status,cls", [(429, "RESOURCE_EXHAUSTED", "QUOTA"), (401, "UNAUTHENTICATED", "AUTH"),
                                             (403, "PERMISSION_DENIED", "AUTH"), (404, "NOT_FOUND", "MODEL_UNAVAILABLE"),
                                             (500, "INTERNAL", "PROVIDER_ERROR")])
def test_gemini_error_classification(monkeypatch, code, status, cls):
    from google.genai import errors
    exc = (errors.ClientError if code < 500 else errors.ServerError)(code, {"error": {"code": code, "message": "m", "status": status}})
    prov, _ = _gemini(monkeypatch, exc=exc)
    r = prov.generate("system", "transcript", ACTION_SCHEMA, "gemini-3.8-flash", {})
    assert r.error_class == cls


@pytest.mark.real_llm
def test_gemini_real_call():
    if not REAL:
        pytest.skip("real LLM calls are opt-in: set ELAS_REAL_LLM_TESTS=1 and ELAS_TEST_GEMINI_KEY")
    key = os.environ.get("ELAS_TEST_GEMINI_KEY")
    if not key:
        pytest.skip("no Gemini key provided (ELAS_TEST_GEMINI_KEY)")
    from elas.agent.prompts import system_prompt
    from elas.api.providers import PROBE_TRANSCRIPT
    from elas.llm.gemini_api import GeminiAPI
    r = GeminiAPI(key).generate(system_prompt(), PROBE_TRANSCRIPT, ACTION_SCHEMA, "gemini-3.8-flash", {})
    assert r.error_class == "NONE" and r.action is not None
