"""
MADO - Multi-Agent Dev Orchestrator
LLM Client: unified interface for multiple model providers.
Supports MiMo, Anthropic, OpenAI, DeepSeek, and OpenAI-compatible APIs.
"""

import os
import json
import time
import logging
from dataclasses import dataclass, field
from typing import Optional, Callable
import requests

logger = logging.getLogger("mado.llm")


@dataclass
class TokenUsage:
    """Tracks token consumption per request and session."""
    prompt_tokens: int = 0
    completion_tokens: int = 0
    total_tokens: int = 0
    model: str = ""
    latency_ms: float = 0.0

    def __str__(self):
        return (
            f"[{self.model}] {self.total_tokens:,} tokens "
            f"(prompt: {self.prompt_tokens:,}, completion: {self.completion_tokens:,}) "
            f"in {self.latency_ms:.0f}ms"
        )


@dataclass
class LLMResponse:
    content: str
    usage: TokenUsage
    model: str
    finish_reason: str = "stop"


class TokenTracker:
    """Accumulates token usage across the session for reporting."""

    def __init__(self, log_file: Optional[str] = None):
        self.records: list[TokenUsage] = []
        self.log_file = log_file
        self._start_time = time.time()

    def record(self, usage: TokenUsage):
        self.records.append(usage)
        if self.log_file:
            with open(self.log_file, "a", encoding="utf-8") as f:
                f.write(
                    json.dumps(
                        {
                            "ts": time.strftime("%Y-%m-%dT%H:%M:%S"),
                            "model": usage.model,
                            "prompt_tokens": usage.prompt_tokens,
                            "completion_tokens": usage.completion_tokens,
                            "total_tokens": usage.total_tokens,
                            "latency_ms": usage.latency_ms,
                        }
                    )
                    + "\n"
                )

    @property
    def total_tokens(self) -> int:
        return sum(r.total_tokens for r in self.records)

    @property
    def total_cost_estimate(self) -> str:
        """Rough cost estimate at standard API rates."""
        t = self.total_tokens
        if t < 1_000_000:
            return f"{t/1_000:.1f}K tokens"
        elif t < 1_000_000_000:
            return f"{t/1_000_000:.1f}M tokens"
        else:
            return f"{t/1_000_000_000:.1f}B tokens"

    def summary(self) -> str:
        elapsed = time.time() - self._start_time
        return (
            f"Session: {self.total_cost_estimate} across {len(self.records)} requests "
            f"in {elapsed:.0f}s | avg {self.total_tokens/max(len(self.records),1):,.0f} tokens/req"
        )


class LLMClient:
    """Unified LLM client with provider-specific adapters."""

    PROVIDER_CONFIGS = {
        "anthropic": {
            "default_model": "claude-sonnet-4-6",
            "endpoint_template": "{base_url}/v1/messages",
            "header_auth": lambda key: {"x-api-key": key, "anthropic-version": "2023-06-01"},
        },
        "openai": {
            "default_model": "gpt-4o",
            "endpoint_template": "{base_url}/v1/chat/completions",
            "header_auth": lambda key: {"Authorization": f"Bearer {key}"},
        },
        "mimo": {
            "default_model": "mimo-v2.5-pro",
            "endpoint_template": "{base_url}/v1/chat/completions",
            "header_auth": lambda key: {"Authorization": f"Bearer {key}"},
        },
        "deepseek": {
            "default_model": "deepseek-chat",
            "endpoint_template": "{base_url}/v1/chat/completions",
            "header_auth": lambda key: {"Authorization": f"Bearer {key}"},
        },
    }

    def __init__(
        self,
        provider: str = "anthropic",
        model: Optional[str] = None,
        api_key: Optional[str] = None,
        base_url: Optional[str] = None,
        max_tokens: int = 8192,
        temperature: float = 0.3,
        tracker: Optional[TokenTracker] = None,
    ):
        self.provider = provider
        cfg = self.PROVIDER_CONFIGS.get(provider, self.PROVIDER_CONFIGS["anthropic"])
        self.model = model or cfg["default_model"]
        self.api_key = api_key or os.getenv("ANTHROPIC_API_KEY", "")
        self.base_url = (base_url or os.getenv("ANTHROPIC_BASE_URL", "https://api.anthropic.com")).rstrip("/")
        self.max_tokens = max_tokens
        self.temperature = temperature
        self.tracker = tracker or TokenTracker()
        self._build_endpoint()

    def _build_endpoint(self):
        cfg = self.PROVIDER_CONFIGS[self.provider]
        self.endpoint = cfg["endpoint_template"].format(base_url=self.base_url)
        self._auth_headers = cfg["header_auth"](self.api_key)

    def chat(
        self,
        system: str,
        messages: list[dict],
        temperature: Optional[float] = None,
        on_token: Optional[Callable[[str], None]] = None,
    ) -> LLMResponse:
        """Send a chat completion request. Returns LLMResponse with usage stats."""
        headers = {
            "Content-Type": "application/json",
            **self._auth_headers,
        }

        body = {
            "model": self.model,
            "max_tokens": self.max_tokens,
            "temperature": temperature or self.temperature,
            "messages": [{"role": "system", "content": system}] + messages,
        }

        # Provider-specific body adjustments
        if self.provider == "anthropic":
            body["system"] = system
            body["messages"] = messages
            body.pop("messages")  # will rebuild below

        # Rebuild for Anthropic format
        if self.provider == "anthropic":
            body = {
                "model": self.model,
                "max_tokens": self.max_tokens,
                "temperature": temperature or self.temperature,
                "system": system,
                "messages": messages,
            }

        t0 = time.time()
        resp = requests.post(
            self.endpoint,
            headers=headers,
            json=body,
            timeout=300,
        )
        latency_ms = (time.time() - t0) * 1000

        if resp.status_code != 200:
            error_text = resp.text[:500]
            logger.error(f"LLM request failed ({resp.status_code}): {error_text}")
            raise RuntimeError(f"LLM API error {resp.status_code}: {error_text}")

        data = resp.json()

        # Parse response by provider
        if self.provider == "anthropic":
            content = data["content"][0]["text"]
            usage_raw = data.get("usage", {})
            usage = TokenUsage(
                prompt_tokens=usage_raw.get("input_tokens", 0),
                completion_tokens=usage_raw.get("output_tokens", 0),
                total_tokens=usage_raw.get("input_tokens", 0) + usage_raw.get("output_tokens", 0),
                model=data.get("model", self.model),
                latency_ms=latency_ms,
            )
        else:
            # OpenAI / MiMo / DeepSeek compatible
            choice = data["choices"][0]
            content = choice["message"]["content"]
            usage_raw = data.get("usage", {})
            usage = TokenUsage(
                prompt_tokens=usage_raw.get("prompt_tokens", 0),
                completion_tokens=usage_raw.get("completion_tokens", 0),
                total_tokens=usage_raw.get("total_tokens", 0),
                model=data.get("model", self.model),
                latency_ms=latency_ms,
            )

        self.tracker.record(usage)
        logger.info(str(usage))

        if on_token:
            on_token(content)

        return LLMResponse(
            content=content,
            usage=usage,
            model=data.get("model", self.model),
            finish_reason=choice.get("finish_reason", "stop") if self.provider != "anthropic" else data.get("stop_reason", "stop"),
        )

    def switch_provider(self, provider: str, **kwargs):
        """Hot-switch the LLM provider (useful for A/B testing)."""
        self.provider = provider
        if "api_key" in kwargs:
            self.api_key = kwargs.pop("api_key")
        if "base_url" in kwargs:
            self.base_url = kwargs.pop("base_url").rstrip("/")
        if "model" in kwargs:
            self.model = kwargs.pop("model")
        self._build_endpoint()
        logger.info(f"Switched to {provider} | model={self.model} | endpoint={self.endpoint}")
