from abc import ABC, abstractmethod
from collections.abc import AsyncGenerator
from dataclasses import dataclass


@dataclass
class LLMResponse:
    text: str
    model: str
    provider: str
    input_tokens: int
    output_tokens: int
    cost: float
    latency_ms: float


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
