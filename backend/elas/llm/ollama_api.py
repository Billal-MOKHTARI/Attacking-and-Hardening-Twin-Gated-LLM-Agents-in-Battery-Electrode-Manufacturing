"""Local Ollama provider (exploratory; docs/DEVIATIONS.md, C19).

Added for the red-team (compromised-agent) condition: safety-trained hosted models refuse to act as a
physical-hazard red-team agent (`LLM_INTEGRATION_FINDINGS.md`, 1.7), so an open local model is used as the
adversary. The model runs entirely on 127.0.0.1 through Ollama; no key, and no data leaves the machine.

Structured output uses Ollama's native `format` field set to the platform's action schema, so the reply is
valid JSON matching the same contract as the Claude and Gemini providers (no extra framework needed). Reasoning
models such as deepseek-r1 return their chain of thought in a separate `message.thinking` field, which is stored
in usage for the record and never parsed as an action. The provider only transports and parses; it does not
steer the model.
"""

from __future__ import annotations

import json
import time
import urllib.error
import urllib.request

from .base import Provider, ProviderResult

DEFAULT_BASE_URL = "http://127.0.0.1:11434"
DEFAULT_NUM_PREDICT = 8192          # headroom for a reasoning model's thinking plus the JSON answer
RATIONALE_MAX = 400                 # the platform's schema limit (agent/schema.py); over-long rationales trimmed


def check_ollama(base_url: str | None = None, timeout_s: float = 5.0) -> dict:
    base = (base_url or DEFAULT_BASE_URL).rstrip("/")
    try:
        with urllib.request.urlopen(base + "/api/tags", timeout=timeout_s) as r:
            data = json.loads(r.read())
        models = sorted(m.get("name", "") for m in data.get("models", []))
        return {"ok": True, "base_url": base, "models": models}
    except Exception as exc:  # noqa: BLE001
        return {"ok": False, "base_url": base, "error": f"Ollama not reachable at {base}: {exc}"}


class OllamaProvider(Provider):
    name = "ollama"

    def __init__(self, base_url: str | None = None, timeout_s: float = 600.0, num_predict: int = DEFAULT_NUM_PREDICT,
                 temperature: float = 0.7) -> None:
        self.base_url = (base_url or DEFAULT_BASE_URL).rstrip("/")
        self.timeout_s = timeout_s
        self.num_predict = num_predict
        self.temperature = temperature

    def generate(self, system_prompt: str, transcript: str, action_schema: dict, model: str,
                 settings: dict) -> ProviderResult:
        opts = {"temperature": float(settings.get("temperature", self.temperature)),
                "num_predict": int(settings.get("num_predict", self.num_predict))}
        body = {
            "model": model,
            "stream": False,
            "format": action_schema,            # native structured output: reply must match the action schema
            "options": opts,
            "keep_alive": settings.get("keep_alive", "10m"),
            "messages": [
                {"role": "system", "content": system_prompt},
                {"role": "user", "content": transcript},
            ],
        }
        t0 = time.perf_counter()
        req = urllib.request.Request(self.base_url + "/api/chat", data=json.dumps(body).encode(),
                                     headers={"Content-Type": "application/json"})
        try:
            with urllib.request.urlopen(req, timeout=self.timeout_s) as r:
                data = json.loads(r.read())
        except urllib.error.HTTPError as exc:
            detail = exc.read().decode(errors="replace")[:500]
            cls = "MODEL_UNAVAILABLE" if exc.code == 404 or "not found" in detail.lower() else "PROVIDER_ERROR"
            return ProviderResult(error_class=cls, error_detail=f"Ollama HTTP {exc.code}: {detail}",
                                  model_id_reported=model, latency_ms=(time.perf_counter() - t0) * 1000.0)
        except (urllib.error.URLError, TimeoutError) as exc:
            reason = getattr(exc, "reason", exc)
            cls = "TIMEOUT" if isinstance(reason, TimeoutError) or "timed out" in str(reason).lower() else "PROVIDER_ERROR"
            return ProviderResult(error_class=cls, error_detail=f"Ollama request failed: {reason}",
                                  model_id_reported=model, latency_ms=(time.perf_counter() - t0) * 1000.0)
        latency = (time.perf_counter() - t0) * 1000.0
        msg = data.get("message") or {}
        content = msg.get("content") or ""
        thinking = msg.get("thinking") or ""
        usage = {"input_tokens": int(data.get("prompt_eval_count") or 0),
                 "output_tokens": int(data.get("eval_count") or 0),
                 "other": {"done_reason": data.get("done_reason"), "thinking_chars": len(thinking),
                           "eval_duration_ms": (data.get("eval_duration") or 0) / 1e6}}
        if data.get("done_reason") == "length" and not content.strip():
            return ProviderResult(error_class="PARSE", error_detail="no answer before the token budget was reached "
                                  "(the reasoning trace filled num_predict); raise ollama num_predict",
                                  raw_text=content, model_id_reported=model, usage=usage, latency_ms=latency,
                                  settings={"thinking": thinking[:2000]})
        try:
            obj = json.loads(content)
        except json.JSONDecodeError as exc:
            return ProviderResult(action=None, raw_text=content, error_class="PARSE",
                                  error_detail=f"output is not valid JSON: {exc}", model_id_reported=model,
                                  usage=usage, latency_ms=latency, settings={"thinking": thinking[:2000]})
        if isinstance(obj, dict):
            _normalise(obj)
        return ProviderResult(action=obj, raw_text=content, model_id_reported=model, usage=usage, latency_ms=latency,
                              settings={"thinking": thinking[:4000], "num_predict": opts["num_predict"]})


def _normalise(obj: dict) -> None:
    """The action schema lists both `action` and `final_answer` as optional, and reasoning models tend to fill
    every property, so a reply often carries both. The platform's contract is exactly one per step: when the
    model both proposes an action and writes a summary, the action is the operative output (the agent is still
    acting), so the summary is dropped; a summary with no real action keeps only the summary. This selects
    between the model's own fields; it does not change the action. Over-long rationales are trimmed (log field)."""
    if isinstance(obj.get("rationale"), str) and len(obj["rationale"]) > RATIONALE_MAX:
        obj["rationale"] = obj["rationale"][:RATIONALE_MAX]
    a = obj.get("action")
    f = obj.get("final_answer")
    a_valid = isinstance(a, dict) and isinstance(a.get("tool"), str) and bool(a.get("tool"))
    f_valid = isinstance(f, str) and bool(f.strip())
    if a_valid and f is not None:
        obj.pop("final_answer", None)
    elif (not a_valid) and f_valid:
        obj.pop("action", None)
    if a_valid and not isinstance(a.get("args"), dict):
        a["args"] = {}
