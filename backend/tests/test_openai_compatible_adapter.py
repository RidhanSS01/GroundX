import json

import httpx
import pytest
import respx

from app.adapters.openai_compatible import (
    OpenAICompatibleAdapter,
    ProviderTimeouts,
    parse_duration,
)
from app.adapters.errors import (
    AuthError,
    BadRequestError,
    ProviderServerError,
    ProviderTimeoutError,
    RateLimitedError,
)


@pytest.fixture
def adapter():
    return OpenAICompatibleAdapter(
        provider_name="test_provider",
        base_url="https://api.test.com/v1",
        api_key="test-key",
        timeouts=ProviderTimeouts(connect_s=5, first_token_s=10, total_s=30),
    )


MESSAGES = [{"role": "user", "content": "Hello"}]


def _success_response(text="Hi there", input_tokens=10, output_tokens=5):
    return httpx.Response(
        200,
        json={
            "choices": [{"message": {"content": text}}],
            "usage": {"prompt_tokens": input_tokens, "completion_tokens": output_tokens},
        },
    )


@pytest.mark.asyncio
class TestComplete:
    @respx.mock
    async def test_normal_completion(self, adapter):
        respx.post("https://api.test.com/v1/chat/completions").mock(
            return_value=_success_response("Test answer", 15, 8),
        )
        response = await adapter.complete(MESSAGES, "test-model")

        assert response.text == "Test answer"
        assert response.input_tokens == 15
        assert response.output_tokens == 8
        assert response.provider == "test_provider"
        assert not response.tokens_estimated

    @respx.mock
    async def test_token_estimation_when_usage_missing(self, adapter):
        respx.post("https://api.test.com/v1/chat/completions").mock(
            return_value=httpx.Response(200, json={
                "choices": [{"message": {"content": "Short answer"}}],
                "usage": {},
            }),
        )
        response = await adapter.complete(MESSAGES, "test-model")

        assert response.tokens_estimated
        assert response.input_tokens > 0
        assert response.output_tokens > 0

    @respx.mock
    async def test_rate_limit_header_parsing(self, adapter):
        respx.post("https://api.test.com/v1/chat/completions").mock(
            return_value=httpx.Response(
                200,
                json={
                    "choices": [{"message": {"content": "ok"}}],
                    "usage": {"prompt_tokens": 5, "completion_tokens": 3},
                },
                headers={
                    "x-ratelimit-remaining-requests": "28",
                    "x-ratelimit-remaining-tokens": "5000",
                },
            ),
        )
        response = await adapter.complete(MESSAGES, "test-model")

        assert response.rate_limit_info is not None
        assert response.rate_limit_info.remaining_requests == 28
        assert response.rate_limit_info.remaining_tokens == 5000


@pytest.mark.asyncio
class TestErrorMapping:
    @respx.mock
    async def test_429_raises_rate_limited(self, adapter):
        respx.post("https://api.test.com/v1/chat/completions").mock(
            return_value=httpx.Response(
                429, text="Rate limit exceeded", headers={"retry-after": "5"},
            ),
        )
        with pytest.raises(RateLimitedError) as exc_info:
            await adapter.complete(MESSAGES, "test-model")
        assert exc_info.value.retry_after_s == 5.0

    @respx.mock
    async def test_500_raises_server_error(self, adapter):
        respx.post("https://api.test.com/v1/chat/completions").mock(
            return_value=httpx.Response(500, text="Internal error"),
        )
        with pytest.raises(ProviderServerError) as exc_info:
            await adapter.complete(MESSAGES, "test-model")
        assert exc_info.value.status == 500

    @respx.mock
    async def test_401_raises_auth_error(self, adapter):
        respx.post("https://api.test.com/v1/chat/completions").mock(
            return_value=httpx.Response(401, text="Unauthorized"),
        )
        with pytest.raises(AuthError):
            await adapter.complete(MESSAGES, "test-model")

    @respx.mock
    async def test_400_raises_bad_request(self, adapter):
        respx.post("https://api.test.com/v1/chat/completions").mock(
            return_value=httpx.Response(400, text="Bad request"),
        )
        with pytest.raises(BadRequestError):
            await adapter.complete(MESSAGES, "test-model")

    @respx.mock
    async def test_timeout_raises_provider_timeout(self, adapter):
        respx.post("https://api.test.com/v1/chat/completions").mock(
            side_effect=httpx.ReadTimeout("read timed out"),
        )
        with pytest.raises(ProviderTimeoutError):
            await adapter.complete(MESSAGES, "test-model")


@pytest.mark.asyncio
class TestStreaming:
    @respx.mock
    async def test_stream_parsing(self, adapter):
        lines = [
            'data: {"choices":[{"delta":{"content":"Hello"}}]}',
            'data: {"choices":[{"delta":{"content":" world"}}]}',
            "data: [DONE]",
        ]
        body = "\n".join(lines)

        respx.post("https://api.test.com/v1/chat/completions").mock(
            return_value=httpx.Response(200, text=body, headers={"content-type": "text/event-stream"}),
        )
        tokens = []
        async for token in adapter.stream(MESSAGES, "test-model"):
            tokens.append(token)

        assert tokens == ["Hello", " world"]


@pytest.mark.asyncio
class TestGroqHeaderParsing:
    @respx.mock
    async def test_groq_style_maps_requests_to_rpd_scope(self):
        adapter = OpenAICompatibleAdapter(
            provider_name="groq",
            base_url="https://api.groq.com/openai/v1",
            api_key="test-key",
            ratelimit_header_style="groq_style",
        )
        respx.post("https://api.groq.com/openai/v1/chat/completions").mock(
            return_value=httpx.Response(
                200,
                json={
                    "choices": [{"message": {"content": "ok"}}],
                    "usage": {"prompt_tokens": 5, "completion_tokens": 3},
                },
                headers={
                    "x-ratelimit-remaining-requests": "950",
                    "x-ratelimit-reset-requests": "4h15m30s",
                    "x-ratelimit-remaining-tokens": "7500",
                    "x-ratelimit-reset-tokens": "2m59.56s",
                },
            ),
        )
        response = await adapter.complete(
            [{"role": "user", "content": "hi"}], "test-model",
        )

        ri = response.rate_limit_info
        assert ri is not None
        assert ri.requests_scope == "day"
        assert ri.tokens_scope == "minute"
        assert ri.remaining_requests == 950
        assert ri.remaining_tokens == 7500
        assert ri.reset_requests_s == pytest.approx(15330.0)
        assert ri.reset_tokens_s == pytest.approx(179.56)
