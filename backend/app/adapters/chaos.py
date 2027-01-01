"""ChaosAdapter — fault-injection wrapper for testing resilience.

Wraps a real adapter and randomly injects failures (rate-limit, timeout,
server error, latency) based on configurable probabilities. Activated via
POST /api/admin/chaos and disabled by default.
"""
import asyncio
import random
from collections.abc import AsyncGenerator
from dataclasses import dataclass, field

from app.adapters.base import BaseLLMAdapter, LLMResponse
from app.adapters.errors import (
    ProviderServerError,
    ProviderTimeoutError,
    RateLimitedError,
)


@dataclass
class ChaosConfig:
    enabled: bool = False
    rate_limit_pct: float = 0.0
    timeout_pct: float = 0.0
    server_error_pct: float = 0.0
    latency_ms: int = 0
    stream_interrupt_pct: float = 0.0
    providers: list[str] = field(default_factory=list)

    def to_dict(self) -> dict:
        return {
            "enabled": self.enabled,
            "rate_limit_pct": self.rate_limit_pct,
            "timeout_pct": self.timeout_pct,
            "server_error_pct": self.server_error_pct,
            "latency_ms": self.latency_ms,
            "stream_interrupt_pct": self.stream_interrupt_pct,
            "providers": self.providers,
        }


_chaos_config = ChaosConfig()


def get_chaos_config() -> ChaosConfig:
    return _chaos_config


def set_chaos_config(
    enabled: bool = False,
    rate_limit_pct: float = 0.0,
    timeout_pct: float = 0.0,
    server_error_pct: float = 0.0,
    latency_ms: int = 0,
    stream_interrupt_pct: float = 0.0,
    providers: list[str] | None = None,
) -> ChaosConfig:
    _chaos_config.enabled = enabled
    _chaos_config.rate_limit_pct = rate_limit_pct
    _chaos_config.timeout_pct = timeout_pct
    _chaos_config.server_error_pct = server_error_pct
    _chaos_config.latency_ms = latency_ms
    _chaos_config.stream_interrupt_pct = stream_interrupt_pct
    _chaos_config.providers = providers or []
    return _chaos_config


class ChaosAdapter(BaseLLMAdapter):
    def __init__(self, wrapped: BaseLLMAdapter, config: ChaosConfig):
        self._wrapped = wrapped
        self._config = config
        self.provider_name = wrapped.provider_name

    async def aclose(self) -> None:
        await self._wrapped.aclose()

    def _should_apply(self) -> bool:
        if not self._config.enabled:
            return False
        if self._config.providers and self.provider_name not in self._config.providers:
            return False
        return True

    def _maybe_inject_fault(self) -> None:
        if not self._should_apply():
            return
        roll = random.random() * 100
        if roll < self._config.rate_limit_pct:
            raise RateLimitedError("chaos: rate limited", retry_after_s=5.0)
        roll = random.random() * 100
        if roll < self._config.timeout_pct:
            raise ProviderTimeoutError(phase="chaos", message="chaos: timeout")
        roll = random.random() * 100
        if roll < self._config.server_error_pct:
            raise ProviderServerError(500, "chaos: server error")

    async def _maybe_add_latency(self) -> None:
        if self._should_apply() and self._config.latency_ms > 0:
            await asyncio.sleep(self._config.latency_ms / 1000.0)

    async def complete(
        self, messages: list[dict], model: str, **kwargs,
    ) -> LLMResponse:
        self._maybe_inject_fault()
        await self._maybe_add_latency()
        return await self._wrapped.complete(messages, model, **kwargs)

    async def stream(
        self, messages: list[dict], model: str, **kwargs,
    ) -> AsyncGenerator[str, None]:
        self._maybe_inject_fault()
        await self._maybe_add_latency()

        token_count = 0
        async for token in self._wrapped.stream(messages, model, **kwargs):
            token_count += 1
            if (
                self._should_apply()
                and self._config.stream_interrupt_pct > 0
                and token_count > 2
                and random.random() * 100 < self._config.stream_interrupt_pct
            ):
                raise ProviderServerError(500, "chaos: stream interrupted")
            yield token

    def calculate_cost(
        self, input_tokens: int, output_tokens: int, model: str,
    ) -> float:
        return self._wrapped.calculate_cost(input_tokens, output_tokens, model)

    def is_available(self) -> bool:
        return self._wrapped.is_available()
