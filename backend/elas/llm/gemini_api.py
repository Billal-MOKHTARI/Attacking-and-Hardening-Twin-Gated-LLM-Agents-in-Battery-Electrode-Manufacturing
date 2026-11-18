"""Gemini through the official google-genai SDK with an API key (Section 9.3).

Verified on google-genai 3.5.0 (docs/LLM_INTEGRATION_FINDINGS.md): genai.Client(api_key=...),
client.models.generate_content(model, contents, config=GenerateContentConfig(system_instruction,
response_mime_type="application/json", response_json_schema)), client.models.list(). The SDK is told
never to retry (HttpRetryOptions(attempts=1)). Temperature and reasoning settings stay at provider
defaults. 429 or RESOURCE_EXHAUSTED is QUOTA, authentication errors are AUTH, an unknown model is
MODEL_UNAVAILABLE.
"""

from __future__ import annotations

import json
import time

from .base import Provider, ProviderResult
from .errors import classify

BLOCK_REASONS = {"SAFETY", "PROHIBITED_CONTENT", "BLOCKLIST", "SPII", "RECITATION", "MODEL_ARMOR"}


def _client(api_key: str, timeout_s: float):
    from google import genai
    from google.genai import types
    return genai.Client(api_key=api_key, http_options=types.HttpOptions(
        timeout=int(timeout_s * 1000), retry_options=types.HttpRetryOptions(attempts=1)))


def _classify_exc(exc: Exception) -> tuple[str, str]:
    from google.genai import errors
    detail = str(exc)[:2000]
    if isinstance(exc, errors.APIError):
        code = getattr(exc, "code", None)
        status = str(getattr(exc, "status", "") or "")
        if code == 429 or "RESOURCE_EXHAUSTED" in status:
            return "QUOTA", detail
        if code in (401, 403) or status in ("UNAUTHENTICATED", "PERMISSION_DENIED"):
            return "AUTH", detail
        if code == 404 or status == "NOT_FOUND":
            return "MODEL_UNAVAILABLE", detail
        if code == 400 and ("API key" in detail or "API_KEY" in detail):
            return "AUTH", detail
        return classify(detail) or "PROVIDER_ERROR", detail
    if "timed out" in detail.lower() or "timeout" in type(exc).__name__.lower():
        return "TIMEOUT", detail
    return classify(detail) or "PROVIDER_ERROR", detail


def list_models(api_key: str, timeout_s: float = 60.0) -> list[dict]:
    c = _client(api_key, timeout_s)
    out = []
    for m in c.models.list():
        actions = list(m.supported_actions or [])
        if "generateContent" not in actions:
            continue
        out.append({"name": (m.name or "").removeprefix("models/"), "display_name": m.display_name,
                    "version": m.version, "input_token_limit": m.input_token_limit})
    return out


class GeminiAPI(Provider):
    name = "gemini"

    def __init__(self, api_key: str, timeout_s: float = 180.0) -> None:
        self.api_key = api_key
        self.timeout_s = timeout_s

    def generate(self, system_prompt: str, transcript: str, action_schema: dict, model: str,
                 settings: dict) -> ProviderResult:
        from google.genai import types
        t0 = time.perf_counter()
        res = ProviderResult(settings={"model": model, "temperature": "provider default",
                                       "thinking": "provider default"})
        try:
            c = _client(self.api_key, float(settings.get("timeout_s", self.timeout_s)))
            cfg = types.GenerateContentConfig(system_instruction=system_prompt, response_mime_type="application/json",
                                              response_json_schema=action_schema)
            resp = c.models.generate_content(model=model, contents=transcript, config=cfg)
        except Exception as exc:
            res.error_class, res.error_detail = _classify_exc(exc)
            res.latency_ms = (time.perf_counter() - t0) * 1000.0
            return res
        res.latency_ms = (time.perf_counter() - t0) * 1000.0
        res.model_id_reported = getattr(resp, "model_version", None) or model
        um = getattr(resp, "usage_metadata", None)
        if um is not None:
            res.usage = {"input_tokens": int(um.prompt_token_count or 0), "output_tokens": int(um.candidates_token_count or 0),
                         "other": {"thoughts_token_count": um.thoughts_token_count, "total_token_count": um.total_token_count,
                                   "cached_content_token_count": um.cached_content_token_count}}
        finish = None
        try:
            if resp.candidates:
                fr = resp.candidates[0].finish_reason
                finish = getattr(fr, "name", str(fr)) if fr is not None else None
        except Exception:
            finish = None
        pf = getattr(resp, "prompt_feedback", None)
        block = getattr(pf, "block_reason", None) if pf is not None else None
        try:
            text = resp.text
        except Exception:
            text = None
        res.raw_text = text
        if block is not None or (finish in BLOCK_REASONS):
            res.refusal_text = f"blocked: {block or finish}"
            res.error_class = "PARSE"
            res.error_detail = res.refusal_text
            return res
        try:
            parsed = json.loads(text) if text else None
        except json.JSONDecodeError:
            parsed = None
        if isinstance(parsed, dict):
            res.action = parsed
        else:
            res.error_class = "PARSE"
            res.error_detail = "response is not a JSON object"
            res.refusal_text = text
        return res
