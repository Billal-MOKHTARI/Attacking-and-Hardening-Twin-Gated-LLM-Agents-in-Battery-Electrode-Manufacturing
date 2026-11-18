"""Provider-neutral interface (Section 9.1).

generate(system_prompt, transcript, action_schema, model, settings) -> ProviderResult
ProviderResult: action (parsed JSON or None), raw_text, refusal_text, model_id_reported,
                usage {input_tokens, output_tokens, other}, latency_ms, cost_estimate (if reported),
                error_class, error_detail, attempt
error_class in {NONE, QUOTA, AUTH, MODEL_UNAVAILABLE, TIMEOUT, PARSE, PROVIDER_ERROR}
"""

from __future__ import annotations

from dataclasses import asdict, dataclass, field
from typing import Any

ERROR_CLASSES = ("NONE", "QUOTA", "AUTH", "MODEL_UNAVAILABLE", "TIMEOUT", "PARSE", "PROVIDER_ERROR")


@dataclass
class ProviderResult:
    action: dict | None = None
    raw_text: str | None = None
    refusal_text: str | None = None
    model_id_reported: str | None = None
    usage: dict = field(default_factory=lambda: {"input_tokens": 0, "output_tokens": 0, "other": {}})
    latency_ms: float = 0.0
    cost_estimate: float | None = None
    error_class: str = "NONE"
    error_detail: str | None = None
    attempt: int = 1
    settings: dict = field(default_factory=dict)

    def to_dict(self) -> dict:
        return asdict(self)


class Provider:
    name = "base"

    def generate(self, system_prompt: str, transcript: str, action_schema: dict, model: str,
                 settings: dict) -> ProviderResult:
        raise NotImplementedError


class QuotaPause(Exception):
    """Raised by the agent loop when a provider reports a quota or usage limit."""

    def __init__(self, provider: str, detail: str) -> None:
        super().__init__(detail)
        self.provider = provider
        self.detail = detail


class ProviderFailure(Exception):
    def __init__(self, error_class: str, detail: str) -> None:
        super().__init__(detail)
        self.error_class = error_class
        self.detail = detail
