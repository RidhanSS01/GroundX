import json
import time
from collections.abc import AsyncGenerator

import httpx

from app.adapters.base import BaseLLMAdapter, LLMResponse, RateLimitInfo
from app.adapters.errors import (
    AuthError,
    BadRequestError,
    ContextLengthError,
    ProviderConnectionError,
    ProviderServerError,
    ProviderTimeoutError,
    RateLimitedError,
)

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

    def _map_error(self, exc: httpx.HTTPStatusError) -> Exception:
        status = exc.response.status_code
        body = ""
        try:
            body = exc.response.text
        except Exception:
            pass

        if status == 429:
            retry_after = exc.response.headers.get("retry-after")
            retry_s = float(retry_after) if retry_after else None
            return RateLimitedError(
                message=f"429 from anthropic: {body[:200]}",
                retry_after_s=retry_s,
            )
        if status in (401, 403):
            return AuthError(f"Anthropic auth failed: {status}")
        if status in (500, 502, 503, 504):
            return ProviderServerError(status, f"Anthropic {status}: {body[:200]}")
        if status == 400:
            lower = body.lower()
            if "context" in lower or ("token" in lower and "maximum" in lower):
                return ContextLengthError(f"Context too long: {body[:200]}")
            return BadRequestError(f"Anthropic 400: {body[:200]}")
        return ProviderServerError(status, f"Anthropic {status}: {body[:200]}")

    def _map_connection_error(self, exc: Exception) -> Exception:
        if isinstance(exc, httpx.TimeoutException):
            if isinstance(exc, httpx.ConnectTimeout):
                return ProviderTimeoutError("connect", str(exc))
            return ProviderTimeoutError("total", str(exc))
        return ProviderConnectionError(f"Cannot reach Anthropic: {exc}")

    def _parse_rate_limit_headers(self, headers: httpx.Headers) -> RateLimitInfo | None:
        remaining = headers.get("anthropic-ratelimit-requests-remaining")
        if remaining is None:
            return None
        return RateLimitInfo(
            remaining_requests=int(remaining) if remaining else None,
            remaining_tokens=int(headers.get("anthropic-ratelimit-tokens-remaining", 0)) or None,
        )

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

        try:
            async with httpx.AsyncClient(timeout=timeout) as client:
                response = await client.post(
                    f"{self.base_url}/messages",
                    headers=self._headers(),
                    json=body,
                )
                response.raise_for_status()
                data = response.json()
                rate_limit_info = self._parse_rate_limit_headers(response.headers)
        except httpx.HTTPStatusError as exc:
            raise self._map_error(exc) from exc
        except (httpx.TimeoutException, httpx.ConnectError, ConnectionError, OSError) as exc:
            raise self._map_connection_error(exc) from exc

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
            rate_limit_info=rate_limit_info,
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

        try:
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
        except httpx.HTTPStatusError as exc:
            raise self._map_error(exc) from exc
        except (httpx.TimeoutException, httpx.ConnectError, ConnectionError, OSError) as exc:
            raise self._map_connection_error(exc) from exc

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
