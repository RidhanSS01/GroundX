import json
import time
from collections.abc import AsyncGenerator

import httpx

from app.adapters.base import BaseLLMAdapter, LLMResponse


class OllamaAdapter(BaseLLMAdapter):
    provider_name = "ollama"

    def __init__(self, base_url: str = "http://localhost:11434"):
        self.base_url = base_url

    async def complete(
        self, messages: list[dict], model: str, **kwargs
    ) -> LLMResponse:
        t0 = time.perf_counter()
        timeout = kwargs.get("timeout", 120)

        async with httpx.AsyncClient(timeout=timeout) as client:
            response = await client.post(
                f"{self.base_url}/v1/chat/completions",
                json={
                    "model": model,
                    "messages": messages,
                    "temperature": kwargs.get("temperature", 0.3),
                },
            )
            response.raise_for_status()
            data = response.json()

        latency = round((time.perf_counter() - t0) * 1000)
        usage = data.get("usage", {})
        input_tokens = usage.get("prompt_tokens", 0)
        output_tokens = usage.get("completion_tokens", 0)

        return LLMResponse(
            text=data["choices"][0]["message"]["content"],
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
        timeout = kwargs.get("timeout", 120)

        async with httpx.AsyncClient(timeout=timeout) as client:
            async with client.stream(
                "POST",
                f"{self.base_url}/v1/chat/completions",
                json={
                    "model": model,
                    "messages": messages,
                    "temperature": kwargs.get("temperature", 0.3),
                    "stream": True,
                },
            ) as response:
                response.raise_for_status()
                async for line in response.aiter_lines():
                    if not line.startswith("data: "):
                        continue
                    payload = line[6:]
                    if payload.strip() == "[DONE]":
                        return
                    try:
                        chunk = json.loads(payload)
                    except json.JSONDecodeError:
                        continue
                    delta = chunk.get("choices", [{}])[0].get("delta", {})
                    content = delta.get("content")
                    if content:
                        yield content

    def calculate_cost(
        self, input_tokens: int, output_tokens: int, model: str
    ) -> float:
        return 0.0

    def is_available(self) -> bool:
        return True
