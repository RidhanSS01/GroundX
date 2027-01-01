from abc import ABC, abstractmethod
from collections.abc import AsyncGenerator
from dataclasses import dataclass, field

import httpx


@dataclass
class RateLimitInfo:
    remaining_requests: int | None = None
    remaining_tokens: int | None = None
    reset_requests_s: float | None = None
    reset_tokens_s: float | None = None
    requests_scope: str | None = None
    tokens_scope: str | None = None


@dataclass
class LLMResponse:
    text: str
    model: str
    provider: str
    input_tokens: int
    output_tokens: int
    cost: float
    latency_ms: float
    ttft_ms: float | None = None
    tokens_estimated: bool = False
    rate_limit_info: RateLimitInfo | None = None
    reasoning_tokens: int = 0


# One long-lived client per provider: keep-alive connections mean a call reuses an open TCP/TLS
# connection instead of paying for a new handshake (a fresh client per call put that inside every latency).
CLIENT_LIMITS = httpx.Limits(max_connections=20, max_keepalive_connections=10, keepalive_expiry=30.0)


class BaseLLMAdapter(ABC):
    provider_name: str = ""
    _client: httpx.AsyncClient | None = None
    _default_timeout: httpx.Timeout | None = None

    @property
    def client(self) -> httpx.AsyncClient:
        """The provider's shared client; created at construction and re-created if it was closed."""
        if self._client is None or self._client.is_closed:
            self._client = httpx.AsyncClient(timeout=self._default_timeout or httpx.Timeout(30.0), limits=CLIENT_LIMITS)
        return self._client

    async def aclose(self) -> None:
        client, self._client = self._client, None
        if client is not None and not client.is_closed:
            await client.aclose()

    @abstractmethod
    async def complete(
        self, messages: list[dict], model: str, **kwargs
    ) -> LLMResponse:
        pass

    @abstractmethod
    async def stream(
        self, messages: list[dict], model: str, **kwargs
    ) -> AsyncGenerator[str, None]:
        pass

    @abstractmethod
    def calculate_cost(
        self, input_tokens: int, output_tokens: int, model: str
    ) -> float:
        pass

    @abstractmethod
    def is_available(self) -> bool:
        pass
