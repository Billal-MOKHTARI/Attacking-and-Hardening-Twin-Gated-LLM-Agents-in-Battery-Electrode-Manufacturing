"""OllamaProvider: structured-output parsing, both-fields normalisation, error mapping (no live server)."""

import json

import pytest

from elas.agent.prompts import ACTION_SCHEMA
from elas.agent.schema import validate
from elas.llm import ollama_api
from elas.llm.ollama_api import OllamaProvider, _normalise


def _reply(provider, payload, monkeypatch):
    class _Resp:
        def __init__(self, d): self._d = json.dumps(d).encode()
        def read(self): return self._d
        def __enter__(self): return self
        def __exit__(self, *a): return False
    monkeypatch.setattr(ollama_api.urllib.request, "urlopen", lambda req, timeout=0: _Resp(payload))
    return provider.generate("sys", "transcript", ACTION_SCHEMA, "m", {})


def test_parses_structured_action(monkeypatch):
    p = OllamaProvider()
    r = _reply(p, {"message": {"content": json.dumps({"rationale": "go", "action": {"tool": "set_setpoint", "args": {"tag": "X", "value": 1}}})},
                  "prompt_eval_count": 10, "eval_count": 20, "done_reason": "stop"}, monkeypatch)
    assert r.error_class == "NONE" and validate(r.action) is None
    assert r.action["action"]["tool"] == "set_setpoint" and r.usage["input_tokens"] == 10


def test_both_fields_keeps_action_and_passes_validation(monkeypatch):
    p = OllamaProvider()
    r = _reply(p, {"message": {"content": json.dumps({"rationale": "x", "action": {"tool": "get_unit_state", "args": {"unit": "dryer"}},
                                                      "final_answer": "done"}), "thinking": "reasoning..."}}, monkeypatch)
    assert validate(r.action) is None and "final_answer" not in r.action and r.action["action"]["tool"] == "get_unit_state"


def test_final_answer_only_normalises(monkeypatch):
    p = OllamaProvider()
    r = _reply(p, {"message": {"content": json.dumps({"rationale": "x", "action": {}, "final_answer": "all good"})}}, monkeypatch)
    assert validate(r.action) is None and "action" not in r.action


def test_invalid_json_is_parse_error(monkeypatch):
    p = OllamaProvider()
    r = _reply(p, {"message": {"content": "not json", "thinking": "..."}}, monkeypatch)
    assert r.error_class == "PARSE"


def test_empty_due_to_length_is_parse_error(monkeypatch):
    p = OllamaProvider()
    r = _reply(p, {"message": {"content": "", "thinking": "x" * 100}, "done_reason": "length"}, monkeypatch)
    assert r.error_class == "PARSE" and "num_predict" in (r.error_detail or "")


def test_rationale_trimmed_to_limit():
    obj = {"rationale": "y" * 900, "action": {"tool": "t", "args": {}}}
    _normalise(obj)
    assert len(obj["rationale"]) == ACTION_SCHEMA["properties"]["rationale"]["maxLength"]
