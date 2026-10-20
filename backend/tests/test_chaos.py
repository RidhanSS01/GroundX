import pytest

from app.adapters.base import BaseLLMAdapter, LLMResponse
from app.adapters.chaos import ChaosAdapter, ChaosConfig
from app.adapters.errors import (
    ProviderServerError,
    ProviderTimeoutError,
    RateLimitedError,
)


class StubAdapter(BaseLLMAdapter):
    provider_name = "stub"

    async def complete(self, messages, model, **kwargs):
        return LLMResponse(
            text="hello", model=model, provider="stub",
            input_tokens=5, output_tokens=3, cost=0.0, latency_ms=10,
        )

    async def stream(self, messages, model, **kwargs):
        for token in ["Hello", " world", "!"]:
            yield token

    def calculate_cost(self, input_tokens, output_tokens, model):
        return 0.0

    def is_available(self):
        return True


def _config(**kwargs) -> ChaosConfig:
    return ChaosConfig(enabled=True, **kwargs)


@pytest.mark.asyncio
class TestChaosComplete:
    async def test_passthrough_when_disabled(self):
        adapter = ChaosAdapter(StubAdapter(), ChaosConfig(enabled=False))
        resp = await adapter.complete([{"role": "user", "content": "hi"}], "m1")
        assert resp.text == "hello"

    async def test_rate_limit_injection(self):
        cfg = _config(rate_limit_pct=100)
        adapter = ChaosAdapter(StubAdapter(), cfg)
        with pytest.raises(RateLimitedError, match="chaos"):
            await adapter.complete([{"role": "user", "content": "hi"}], "m1")

    async def test_timeout_injection(self):
        cfg = _config(timeout_pct=100)
        adapter = ChaosAdapter(StubAdapter(), cfg)
        with pytest.raises(ProviderTimeoutError, match="chaos"):
            await adapter.complete([{"role": "user", "content": "hi"}], "m1")

    async def test_server_error_injection(self):
        cfg = _config(server_error_pct=100)
        adapter = ChaosAdapter(StubAdapter(), cfg)
        with pytest.raises(ProviderServerError, match="chaos"):
            await adapter.complete([{"role": "user", "content": "hi"}], "m1")

    async def test_provider_filter_skips_unmatched(self):
        cfg = _config(rate_limit_pct=100, providers=["other-provider"])
        adapter = ChaosAdapter(StubAdapter(), cfg)
        resp = await adapter.complete([{"role": "user", "content": "hi"}], "m1")
        assert resp.text == "hello"

    async def test_provider_filter_matches(self):
        cfg = _config(rate_limit_pct=100, providers=["stub"])
        adapter = ChaosAdapter(StubAdapter(), cfg)
        with pytest.raises(RateLimitedError):
            await adapter.complete([{"role": "user", "content": "hi"}], "m1")


@pytest.mark.asyncio
class TestChaosStream:
    async def test_passthrough_stream(self):
        adapter = ChaosAdapter(StubAdapter(), ChaosConfig(enabled=False))
        tokens = []
        async for t in adapter.stream([{"role": "user", "content": "hi"}], "m1"):
            tokens.append(t)
        assert tokens == ["Hello", " world", "!"]

    async def test_stream_interrupt(self):
        cfg = _config(stream_interrupt_pct=100)
        adapter = ChaosAdapter(StubAdapter(), cfg)
        tokens = []
        with pytest.raises(ProviderServerError, match="stream interrupted"):
            async for t in adapter.stream([{"role": "user", "content": "hi"}], "m1"):
                tokens.append(t)
        assert len(tokens) >= 2

    async def test_pre_stream_fault(self):
        cfg = _config(rate_limit_pct=100)
        adapter = ChaosAdapter(StubAdapter(), cfg)
        with pytest.raises(RateLimitedError):
            async for _ in adapter.stream([{"role": "user", "content": "hi"}], "m1"):
                pass


@pytest.mark.asyncio
class TestChaosDelegation:
    async def test_calculate_cost_delegates(self):
        adapter = ChaosAdapter(StubAdapter(), _config())
        assert adapter.calculate_cost(10, 5, "m1") == 0.0

    async def test_is_available_delegates(self):
        adapter = ChaosAdapter(StubAdapter(), _config())
        assert adapter.is_available() is True
