"""One long-lived HTTP client per provider: reused by every call, closed on shutdown."""
import json

import httpx
import pytest
import respx

from app.adapters import ProviderRegistry, close_adapters
from app.adapters.anthropic import AnthropicAdapter
from app.adapters.chaos import ChaosAdapter, ChaosConfig
from app.adapters.fake import FakeAdapter
from app.adapters.openai_compatible import OpenAICompatibleAdapter, ProviderTimeouts
from app.core.config import Settings

pytestmark = pytest.mark.asyncio

URL = "https://api.test.com/v1/chat/completions"
MESSAGES = [{"role": "user", "content": "Hello"}]


def ok(text="hi"):
    return httpx.Response(200, json={"choices": [{"message": {"content": text}}], "usage": {"prompt_tokens": 3, "completion_tokens": 2}})


def make(name="p", **kw):
    return OpenAICompatibleAdapter(name, "https://api.test.com/v1", "k", ProviderTimeouts(connect_s=5, first_token_s=10, total_s=30), **kw)


def sse(*chunks):
    body = "".join(f"data: {json.dumps({'choices': [{'delta': {'content': c}}]})}\n\n" for c in chunks) + "data: [DONE]\n\n"
    return httpx.Response(200, content=body.encode(), headers={"content-type": "text/event-stream"})


class TestOneClientPerProvider:
    async def test_the_client_exists_from_construction_and_is_always_the_same_object(self):
        a = make()
        first = a.client
        assert first is a._client and a.client is first and not first.is_closed

    async def test_each_provider_has_its_own_client(self):
        a, b = make("a"), make("b")
        assert a.client is not b.client
        assert AnthropicAdapter("k").client is not a.client

    async def test_the_registry_builds_one_client_per_provider(self, tmp_path):
        path = tmp_path / "providers.yaml"
        path.write_text("providers:\n  one: {adapter: openai_compatible, base_url: http://x/v1}\n  two: {adapter: openai_compatible, base_url: http://y/v1}\n  claude: {adapter: anthropic, base_url: http://z, api_key_env: NOPE_KEY}\n")
        reg = ProviderRegistry()
        reg.load(str(path), Settings())
        clients = [a.client for a in reg.adapters.values()]
        assert len(clients) == 3 and len({id(c) for c in clients}) == 3

    async def test_keep_alive_limits_and_the_provider_timeouts_are_applied(self):
        a = OpenAICompatibleAdapter("p", "https://x/v1", "k", ProviderTimeouts(connect_s=3, first_token_s=9, total_s=41))
        t = a.client.timeout
        assert (t.connect, t.read) == (3, 41)
        pool = a.client._transport._pool
        assert pool._max_connections == 20 and pool._max_keepalive_connections == 10


class TestReuse:
    @respx.mock
    async def test_many_calls_create_no_new_client(self, monkeypatch):
        a = make()
        respx.post(URL).mock(return_value=ok())
        created = []
        original = httpx.AsyncClient.__init__
        monkeypatch.setattr(httpx.AsyncClient, "__init__", lambda self, *x, **y: (created.append(1), original(self, *x, **y))[1])
        client = a.client
        for _ in range(5):
            assert (await a.complete(MESSAGES, "m")).text == "hi"
        assert created == [] and a.client is client

    @respx.mock
    async def test_streaming_uses_the_shared_client(self):
        a = make()
        client = a.client
        respx.post(URL).mock(return_value=sse("Hel", "lo"))
        assert "".join([t async for t in a.stream(MESSAGES, "m")]) == "Hello"
        assert a.client is client and not client.is_closed

    @respx.mock
    async def test_the_per_call_timeout_still_applies_through_the_shared_client(self):
        a = make()
        route = respx.post(URL).mock(return_value=ok())
        await a.complete(MESSAGES, "m", timeout=7)
        assert route.calls.last.request.extensions["timeout"]["read"] == 7
        await a.complete(MESSAGES, "m")
        assert route.calls.last.request.extensions["timeout"]["read"] == 30       # the provider default

    @respx.mock
    async def test_errors_are_still_mapped(self):
        from app.adapters.errors import RateLimitedError
        a = make()
        respx.post(URL).mock(return_value=httpx.Response(429, headers={"retry-after": "3"}, json={}))
        with pytest.raises(RateLimitedError):
            await a.complete(MESSAGES, "m")
        respx.post(URL).mock(return_value=ok("after"))
        assert (await a.complete(MESSAGES, "m")).text == "after"       # the same client carries on after an error


class TestShutdown:
    @respx.mock
    async def test_closing_the_registry_closes_every_client_and_a_later_call_recreates_one(self, tmp_path):
        path = tmp_path / "providers.yaml"
        path.write_text("providers:\n  one: {adapter: openai_compatible, base_url: https://api.test.com/v1}\n  two: {adapter: openai_compatible, base_url: https://api.test.com/v1}\n")
        reg = ProviderRegistry()
        reg.load(str(path), Settings())
        clients = [a.client for a in reg.adapters.values()]
        await reg.aclose()
        assert all(c.is_closed for c in clients)
        respx.post(URL).mock(return_value=ok("still works"))
        assert (await reg.get_adapter("one").complete(MESSAGES, "m")).text == "still works"
        assert not reg.get_adapter("one").client.is_closed

    async def test_close_is_idempotent_and_fake_adapters_have_nothing_to_close(self):
        a = make()
        await a.aclose()
        await a.aclose()
        await FakeAdapter().aclose()

    async def test_a_chaos_wrapper_closes_the_client_it_wraps(self):
        inner = make()
        client = inner.client
        await ChaosAdapter(inner, ChaosConfig()).aclose()
        assert client.is_closed

    async def test_close_adapters_survives_one_failing(self):
        class Bad:
            provider_name = "bad"

            async def aclose(self):
                raise RuntimeError("boom")

        good = make()
        client = good.client
        await close_adapters([Bad(), good])
        assert client.is_closed
