from abc import ABC, abstractmethod
from collections.abc import AsyncGenerator
from dataclasses import dataclass, field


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


class BaseLLMAdapter(ABC):
    provider_name: str = ""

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
