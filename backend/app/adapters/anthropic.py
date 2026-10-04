import json
import time
from collections.abc import AsyncGenerator

import httpx

from app.adapters.base import BaseLLMAdapter, LLMResponse

MODEL_PRICING = {
    "claude-sonnet-4-20250514": {"input": 3.00, "output": 15.00},
    "claude-haiku-4-20250414": {"input": 0.80, "output": 4.00},
}


class AnthropicAdapter(BaseLLMAdapter):
    provider_name = "anthropic"

    def __init__(self, api_key: str = ""):
        self.api_key = api_key
        self.base_url = "https://api.anthropic.com/v1"

    def _headers(self) -> dict:
        return {
            "x-api-key": self.api_key,
            "anthropic-version": "2023-06-01",
            "Content-Type": "application/json",
        }

    def _prepare_messages(self, messages: list[dict]) -> tuple[str, list[dict]]:
        system = ""
        filtered = []
        for msg in messages:
            if msg["role"] == "system":
                system = msg["content"]
            else:
                filtered.append(msg)
        return system, filtered

    async def complete(
        self, messages: list[dict], model: str, **kwargs
    ) -> LLMResponse:
        t0 = time.perf_counter()
        timeout = kwargs.get("timeout", 30)
        system, msgs = self._prepare_messages(messages)

        body = {
            "model": model,
            "max_tokens": kwargs.get("max_tokens", 1024),
            "messages": msgs,
            "temperature": kwargs.get("temperature", 0.3),
        }
        if system:
            body["system"] = system

        async with httpx.AsyncClient(timeout=timeout) as client:
            response = await client.post(
                f"{self.base_url}/messages",
                headers=self._headers(),
                json=body,
            )
            response.raise_for_status()
            data = response.json()

        latency = round((time.perf_counter() - t0) * 1000)
        usage = data.get("usage", {})
        input_tokens = usage.get("input_tokens", 0)
        output_tokens = usage.get("output_tokens", 0)

        return LLMResponse(
            text=data["content"][0]["text"],
            model=model,
            provider=self.provider_name,
            input_tokens=input_tokens,
            output_tokens=output_tokens,
            cost=self.calculate_cost(input_tokens, output_tokens, model),
            latency_ms=latency,
        )

    async def stream(
        self, messages: list[dict], model: str, **kwargs
    ) -> AsyncGenerator[str, None]:
        timeout = kwargs.get("timeout", 30)
        system, msgs = self._prepare_messages(messages)

        body = {
            "model": model,
            "max_tokens": kwargs.get("max_tokens", 1024),
            "messages": msgs,
            "temperature": kwargs.get("temperature", 0.3),
            "stream": True,
        }
        if system:
            body["system"] = system

        async with httpx.AsyncClient(timeout=timeout) as client:
            async with client.stream(
                "POST",
                f"{self.base_url}/messages",
                headers=self._headers(),
                json=body,
            ) as response:
                response.raise_for_status()
                async for line in response.aiter_lines():
                    if not line.startswith("data: "):
                        continue
                    try:
                        event = json.loads(line[6:])
                    except json.JSONDecodeError:
                        continue
                    if event.get("type") == "content_block_delta":
                        text = event.get("delta", {}).get("text", "")
                        if text:
                            yield text

    def calculate_cost(
        self, input_tokens: int, output_tokens: int, model: str
    ) -> float:
        pricing = MODEL_PRICING.get(model, {"input": 3.00, "output": 15.00})
        return (
            input_tokens * pricing["input"] / 1_000_000
            + output_tokens * pricing["output"] / 1_000_000
        )

    def is_available(self) -> bool:
        return bool(self.api_key)
