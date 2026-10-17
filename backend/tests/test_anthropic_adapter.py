import httpx
import pytest
import respx

from app.adapters.anthropic import AnthropicAdapter
from app.adapters.errors import AuthError, ProviderServerError, RateLimitedError


@pytest.fixture
def adapter():
    return AnthropicAdapter(api_key="test-key")


MESSAGES = [
    {"role": "system", "content": "Be helpful"},
    {"role": "user", "content": "Hello"},
]


@pytest.mark.asyncio
class TestAnthropicComplete:
    @respx.mock
    async def test_system_message_moved_to_system_field(self, adapter):
        route = respx.post("https://api.anthropic.com/v1/messages")
        route.mock(return_value=httpx.Response(200, json={
            "content": [{"text": "Hi"}],
            "usage": {"input_tokens": 10, "output_tokens": 5},
        }))

        await adapter.complete(MESSAGES, "claude-sonnet-4-20250514")

        sent = route.calls[0].request
        body = sent.read()
        import json
        data = json.loads(body)
        assert data["system"] == "Be helpful"
        assert all(m["role"] != "system" for m in data["messages"])

    @respx.mock
    async def test_error_mapping_429(self, adapter):
        respx.post("https://api.anthropic.com/v1/messages").mock(
            return_value=httpx.Response(429, text="Rate limited"),
        )
        with pytest.raises(RateLimitedError):
            await adapter.complete(MESSAGES, "claude-sonnet-4-20250514")

    @respx.mock
    async def test_error_mapping_500(self, adapter):
        respx.post("https://api.anthropic.com/v1/messages").mock(
            return_value=httpx.Response(500, text="Server error"),
        )
        with pytest.raises(ProviderServerError):
            await adapter.complete(MESSAGES, "claude-sonnet-4-20250514")

    @respx.mock
    async def test_error_mapping_401(self, adapter):
        respx.post("https://api.anthropic.com/v1/messages").mock(
            return_value=httpx.Response(401, text="Unauthorized"),
        )
        with pytest.raises(AuthError):
            await adapter.complete(MESSAGES, "claude-sonnet-4-20250514")


@pytest.mark.asyncio
class TestAnthropicStream:
    @respx.mock
    async def test_stream_event_parsing(self, adapter):
        lines = [
            'data: {"type":"content_block_start","index":0}',
            'data: {"type":"content_block_delta","delta":{"text":"Hello"}}',
            'data: {"type":"content_block_delta","delta":{"text":" world"}}',
            'data: {"type":"message_stop"}',
        ]
        body = "\n".join(lines)

        respx.post("https://api.anthropic.com/v1/messages").mock(
            return_value=httpx.Response(200, text=body, headers={"content-type": "text/event-stream"}),
        )
        tokens = []
        async for token in adapter.stream(MESSAGES, "claude-sonnet-4-20250514"):
            tokens.append(token)

        assert tokens == ["Hello", " world"]
