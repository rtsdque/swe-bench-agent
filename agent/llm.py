"""Thin wrapper around the Anthropic API: retries, exact token counting, cost accounting.

Kept deliberately thin (no framework) so every request/response can be logged verbatim
by logging_/trajectory.py and the loop's behavior stays traceable to the raw API.
"""
from __future__ import annotations

import os
from dataclasses import dataclass, field
from pathlib import Path

import anthropic
import yaml
from dotenv import load_dotenv
from tenacity import retry, retry_if_exception_type, stop_after_attempt, wait_exponential

_CONFIG_PATH = Path(__file__).resolve().parent.parent / "configs" / "model.yaml"
_ENV_PATH = Path(__file__).resolve().parent.parent / ".env"
load_dotenv(_ENV_PATH)  # explicit path, not cwd-relative -- works regardless of where a script is invoked from

# USD per million tokens. Update if pricing changes; kept explicit (not looked up at
# runtime) so cost figures in a report are reproducible from this file alone.
PRICING_PER_MTOK = {
    "claude-sonnet-5": {"input": 3.00, "output": 15.00},
}


def load_config() -> dict:
    with open(_CONFIG_PATH, "r", encoding="utf-8") as f:
        return yaml.safe_load(f)


@dataclass
class Usage:
    input_tokens: int = 0
    output_tokens: int = 0
    cache_creation_input_tokens: int = 0
    cache_read_input_tokens: int = 0

    def cost_usd(self, model_id: str) -> float:
        prices = PRICING_PER_MTOK.get(model_id)
        if prices is None:
            raise ValueError(f"No pricing entry for model {model_id!r}; add one to PRICING_PER_MTOK.")
        return (
            self.input_tokens * prices["input"]
            + self.output_tokens * prices["output"]
        ) / 1_000_000


@dataclass
class LLMResponse:
    raw: anthropic.types.Message
    usage: Usage
    cost_usd: float
    stop_reason: str
    content: list  # raw content blocks (text / tool_use)


class LLMClient:
    """Wraps one pinned model + its API key. One instance per run for reproducibility."""

    def __init__(self, config: dict | None = None, api_key: str | None = None):
        self.config = config or load_config()
        self.model_id = self.config["model"]["id"]
        self.max_tokens = self.config["model"]["max_tokens"]
        self._client = anthropic.Anthropic(api_key=api_key or os.environ["ANTHROPIC_API_KEY"])
        self.cumulative_cost_usd = 0.0

    @retry(
        retry=retry_if_exception_type((anthropic.APIConnectionError, anthropic.RateLimitError, anthropic.InternalServerError)),
        wait=wait_exponential(multiplier=1, min=2, max=60),
        stop=stop_after_attempt(6),
        reraise=True,
    )
    def call(self, system: str, messages: list, tools: list) -> LLMResponse:
        # Note: `temperature` is deliberately not passed. The API rejects an explicit
        # value for claude-sonnet-5 ("temperature is deprecated for this model") --
        # confirmed live, not a guess. Reproducibility for this model class rests on
        # the pinned model id + checked-in prompts + pinned dataset revision, not on
        # a fixed temperature; runs are not bit-for-bit deterministic as a result.
        response = self._client.messages.create(
            model=self.model_id,
            system=system,
            messages=messages,
            tools=tools,
            max_tokens=self.max_tokens,
        )
        usage = Usage(
            input_tokens=response.usage.input_tokens,
            output_tokens=response.usage.output_tokens,
            cache_creation_input_tokens=getattr(response.usage, "cache_creation_input_tokens", 0) or 0,
            cache_read_input_tokens=getattr(response.usage, "cache_read_input_tokens", 0) or 0,
        )
        cost = usage.cost_usd(self.model_id)
        self.cumulative_cost_usd += cost
        return LLMResponse(
            raw=response,
            usage=usage,
            cost_usd=cost,
            stop_reason=response.stop_reason,
            content=response.content,
        )

    def count_tokens(self, system: str, messages: list, tools: list) -> int:
        """Exact token count via the Anthropic count_tokens endpoint (not a local approximation)."""
        result = self._client.messages.count_tokens(
            model=self.model_id,
            system=system,
            messages=messages,
            tools=tools,
        )
        return result.input_tokens
