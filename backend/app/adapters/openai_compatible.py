"""Single adapter for all OpenAI-compatible providers.

Configured per provider from providers.yaml — base_url, api_key, timeouts,
extra headers. Handles rate-limit header parsing, error mapping, and
streaming with TTFT tracking.
"""
import asyncio
import json
import re
import time
from collections.abc import AsyncGenerator
from dataclasses import dataclass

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

_DURATION_RE = re.compile(r"(\d+\.?\d*)([hms])")


@dataclass
class ProviderTimeouts:
    connect_s: float = 5.0
    first_token_s: float = 15.0
    total_s: float = 60.0


def parse_duration(val: str | None) -> float | None:
    """Parse duration strings like '2m59.56s', '7.66s', '4h15m30s' to seconds."""
    if not val:
        return None
    total = 0.0
    for match in _DURATION_RE.finditer(val):
        value, unit = float(match.group(1)), match.group(2)
        if unit == "h":
            total += value * 3600
        elif unit == "m":
            total += value * 60
        else:
            total += value
    if total > 0:
        return total
    try:
        return float(val.rstrip("s"))
    except (ValueError, AttributeError):
        return None


def _inline_tags(reasoning: dict | None) -> list[str]:
    from app.adapters.think_filter import DEFAULT_TAGS

    return list((reasoning or {}).get("inline_tags") or DEFAULT_TAGS)


class OpenAICompatibleAdapter(BaseLLMAdapter):
    def __init__(
        self,
        provider_name: str,
        base_url: str,
        api_key: str = "",
        timeouts: ProviderTimeouts | None = None,
        extra_headers: dict | None = None,
        cost_per_million_input: float = 0.0,
        cost_per_million_output: float = 0.0,
        ratelimit_header_style: str = "openai_style",
        stream_usage: bool = True,
    ):
        self.provider_name = provider_name
        self.base_url = base_url.rstrip("/")
        self.api_key = api_key
        self.timeouts = timeouts or ProviderTimeouts()
        self.extra_headers = extra_headers or {}
        self.cost_per_million_input = cost_per_million_input
        self.cost_per_million_output = cost_per_million_output
        self.ratelimit_header_style = ratelimit_header_style
        self.stream_usage = stream_usage
        self._default_timeout = httpx.Timeout(
            connect=self.timeouts.connect_s, read=self.timeouts.total_s, write=10.0, pool=10.0,
        )
        self._client = self.client            # created now, at startup, and reused by every call

    def _headers(self) -> dict:
        headers = {"Content-Type": "application/json"}
        if self.api_key:
            headers["Authorization"] = f"Bearer {self.api_key}"
        headers.update(self.extra_headers)
        return headers

    def _parse_rate_limit_headers(self, headers: httpx.Headers) -> RateLimitInfo | None:
        if self.ratelimit_header_style == "none":
            return None

        remaining_req = headers.get("x-ratelimit-remaining-requests")
        remaining_tok = headers.get("x-ratelimit-remaining-tokens")
        reset_req = headers.get("x-ratelimit-reset-requests")
        reset_tok = headers.get("x-ratelimit-reset-tokens")

        if not any([remaining_req, remaining_tok, reset_req, reset_tok]):
            return None

        if self.ratelimit_header_style == "groq_style":
            req_scope = "day"
            tok_scope = "minute"
        else:
            req_scope = "minute"
            tok_scope = "minute"

        return RateLimitInfo(
            remaining_requests=int(remaining_req) if remaining_req else None,
            remaining_tokens=int(remaining_tok) if remaining_tok else None,
            reset_requests_s=parse_duration(reset_req),
            reset_tokens_s=parse_duration(reset_tok),
            requests_scope=req_scope,
            tokens_scope=tok_scope,
        )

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
            scope = None
            if "per day" in body.lower() or "daily" in body.lower():
                scope = "day"
            elif "per minute" in body.lower() or "rpm" in body.lower():
                scope = "minute"
            return RateLimitedError(
                message=f"429 from {self.provider_name}: {body[:200]}",
                retry_after_s=retry_s,
                scope=scope,
            )

        if status in (401, 403):
            return AuthError(f"Auth failed for {self.provider_name}: {status}")

        if status in (500, 502, 503, 504):
            return ProviderServerError(status, f"{self.provider_name} {status}: {body[:200]}")

        if status == 400 or status == 422:
            lower = body.lower()
            if "context" in lower or "token" in lower and "maximum" in lower:
                return ContextLengthError(f"Context too long: {body[:200]}")
            return BadRequestError(f"{self.provider_name} {status}: {body[:200]}")

        if status == 404:
            from app.adapters.errors import ModelNotFoundError
            return ModelNotFoundError(
                model_id="unknown",
                provider=self.provider_name,
                message=f"Model not found at {self.provider_name}: {body[:200]}",
            )

        return ProviderServerError(status, f"{self.provider_name} {status}: {body[:200]}")

    def _map_connection_error(self, exc: Exception) -> Exception:
        if isinstance(exc, httpx.TimeoutException):
            if isinstance(exc, httpx.ConnectTimeout):
                return ProviderTimeoutError("connect", str(exc))
            if isinstance(exc, httpx.ReadTimeout):
                return ProviderTimeoutError("total", str(exc))
            return ProviderTimeoutError("total", str(exc))
        if isinstance(exc, (httpx.ConnectError, ConnectionError, OSError)):
            return ProviderConnectionError(f"Cannot reach {self.provider_name}: {exc}")
        return ProviderConnectionError(str(exc))

    @staticmethod
    def _apply_system_prompt_mode(messages: list[dict], mode: str) -> list[dict]:
        if mode != "user" or not messages:
            return messages
        result = []
        system_parts = []
        for msg in messages:
            if msg.get("role") == "system":
                system_parts.append(msg.get("content", ""))
            else:
                result.append(msg)
        if system_parts and result:
            first = result[0]
            if first.get("role") == "user":
                merged = "\n\n".join(system_parts) + "\n\n" + first.get("content", "")
                result[0] = {**first, "content": merged}
            else:
                result.insert(0, {"role": "user", "content": "\n\n".join(system_parts)})
        elif system_parts:
            result.insert(0, {"role": "user", "content": "\n\n".join(system_parts)})
        return result

    @staticmethod
    def _apply_reasoning_params(body: dict, reasoning: dict) -> None:
        if not reasoning:
            return
        effort = reasoning.get("effort")
        if effort is not None:
            body["reasoning_effort"] = effort
        if "include_reasoning" in reasoning:
            body["include_reasoning"] = reasoning["include_reasoning"]
        if "format" in reasoning:
            body["reasoning_format"] = reasoning["format"]

    async def complete(
        self, messages: list[dict], model: str, **kwargs
    ) -> LLMResponse:
        t0 = time.perf_counter()
        timeout = httpx.Timeout(
            connect=self.timeouts.connect_s,
            read=self.timeouts.total_s,
            write=10.0,
            pool=10.0,
        )
        if "timeout" in kwargs:
            timeout = httpx.Timeout(
                connect=self.timeouts.connect_s,
                read=kwargs["timeout"],
                write=10.0,
                pool=10.0,
            )

        reasoning = kwargs.get("reasoning", {})
        system_prompt_mode = kwargs.get("system_prompt_mode", "system")
        prepared_messages = self._apply_system_prompt_mode(messages, system_prompt_mode)

        body = {
            "model": model,
            "messages": prepared_messages,
            "temperature": kwargs.get("temperature", 0.3),
        }
        if "max_tokens" in kwargs:
            body["max_tokens"] = kwargs["max_tokens"]
        self._apply_reasoning_params(body, reasoning)

        try:
            response = await self.client.post(
                f"{self.base_url}/chat/completions",
                headers=self._headers(),
                json=body,
                timeout=timeout,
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
        input_tokens = usage.get("prompt_tokens", 0)
        output_tokens = usage.get("completion_tokens", 0)
        tokens_estimated = False

        message_data = data["choices"][0]["message"]
        raw_text = message_data.get("content", "") or ""
        reasoning_text = message_data.get("reasoning", "") or message_data.get("reasoning_content", "") or ""

        reasoning_tokens = 0
        completion_details = usage.get("completion_tokens_details") or {}
        reasoning_tokens = completion_details.get("reasoning_tokens", 0)

        if input_tokens == 0 and output_tokens == 0:
            prompt_text = " ".join(m.get("content", "") for m in messages)
            input_tokens = max(1, len(prompt_text) // 4)
            output_tokens = max(1, len(raw_text) // 4)
            tokens_estimated = True

        from app.adapters.citation_normalizer import CitationNormalizer
        from app.adapters.think_filter import ThinkTagFilter
        text = CitationNormalizer.normalize_once(
            ThinkTagFilter.strip_once(raw_text, _inline_tags(reasoning)),
        )

        return LLMResponse(
            text=text,
            model=model,
            provider=self.provider_name,
            input_tokens=input_tokens,
            output_tokens=output_tokens,
            cost=self.calculate_cost(input_tokens, output_tokens, model),
            latency_ms=latency,
            tokens_estimated=tokens_estimated,
            rate_limit_info=rate_limit_info,
            reasoning_tokens=reasoning_tokens,
        )

    async def stream(
        self, messages: list[dict], model: str, **kwargs
    ) -> AsyncGenerator[str, None]:
        timeout = httpx.Timeout(
            connect=self.timeouts.connect_s,
            read=self.timeouts.total_s,
            write=10.0,
            pool=10.0,
        )
        if "timeout" in kwargs:
            timeout = httpx.Timeout(
                connect=self.timeouts.connect_s,
                read=kwargs["timeout"],
                write=10.0,
                pool=10.0,
            )

        reasoning = kwargs.get("reasoning", {})
        system_prompt_mode = kwargs.get("system_prompt_mode", "system")
        prepared_messages = self._apply_system_prompt_mode(messages, system_prompt_mode)

        body = {
            "model": model,
            "messages": prepared_messages,
            "temperature": kwargs.get("temperature", 0.3),
            "stream": True,
        }
        if self.stream_usage:
            body["stream_options"] = {"include_usage": True}
        if "max_tokens" in kwargs:
            body["max_tokens"] = kwargs["max_tokens"]
        self._apply_reasoning_params(body, reasoning)

        from app.adapters.citation_normalizer import CitationNormalizer
        from app.adapters.think_filter import ThinkTagFilter
        filt = ThinkTagFilter(_inline_tags(reasoning))
        citations = CitationNormalizer()

        try:
            async with self.client.stream(
                "POST",
                f"{self.base_url}/chat/completions",
                headers=self._headers(),
                json=body,
                timeout=timeout,
            ) as response:
                response.raise_for_status()
                async for line in response.aiter_lines():
                    if not line.startswith("data: "):
                        continue
                    payload = line[6:]
                    if payload.strip() == "[DONE]":
                        break
                    try:
                        chunk = json.loads(payload)
                    except json.JSONDecodeError:
                        continue
                    usage = chunk.get("usage")
                    usage_out = kwargs.get("usage_out")
                    if usage and usage_out is not None:
                        details = usage.get("completion_tokens_details") or {}
                        usage_out.update(
                            input_tokens=usage.get("prompt_tokens", 0),
                            output_tokens=usage.get("completion_tokens", 0),
                            reasoning_tokens=details.get("reasoning_tokens", 0),
                        )
                    delta = (chunk.get("choices") or [{}])[0].get("delta", {})
                    # Skip reasoning content in delta (separate field)
                    if delta.get("reasoning") or delta.get("reasoning_content"):
                        continue
                    content = delta.get("content")
                    if content:
                        visible = citations.feed(filt.feed(content))
                        if visible:
                            yield visible
                # Release text the filters were holding back (e.g. a trailing "<").
                tail = citations.feed(filt.flush()) + citations.flush()
                if tail:
                    yield tail
        except httpx.HTTPStatusError as exc:
            raise self._map_error(exc) from exc
        except (httpx.TimeoutException, httpx.ConnectError, ConnectionError, OSError) as exc:
            raise self._map_connection_error(exc) from exc

    def calculate_cost(
        self, input_tokens: int, output_tokens: int, model: str
    ) -> float:
        return (
            input_tokens * self.cost_per_million_input / 1_000_000
            + output_tokens * self.cost_per_million_output / 1_000_000
        )

    def is_available(self) -> bool:
        return True
