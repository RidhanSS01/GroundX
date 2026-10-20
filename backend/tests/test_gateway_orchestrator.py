"""Orchestrator integration tests using FakeAdapter and fakeredis.

Tests the gateway_complete / gateway_stream decision logic:
fallback, retry, circuit breaker, quota, auth auto-disable,
deadline budget, streaming semantics.
"""
import asyncio
from collections.abc import AsyncGenerator
from dataclasses import dataclass, field
from unittest.mock import AsyncMock, MagicMock

import pytest
import pytest_asyncio

from app.adapters.base import BaseLLMAdapter, LLMResponse, RateLimitInfo
from app.adapters.errors import (
    AuthError,
    BadRequestError,
    ContextLengthError,
    ProviderServerError,
    ProviderTimeoutError,
    RateLimitedError,
)
from app.services.gateway.circuit_breaker import CircuitBreaker
from app.services.gateway.orchestrator import (
    EWMATracker,
    EmptyResponseError,
    GatewayError,
    gateway_complete,
    gateway_stream,
)
from app.services.gateway.quota import QuotaTracker
from app.services.gateway.router import Router
from app.services.registry import ModelConfig, RouteConfig


# ── Fakes ───────────────────────────────────────────────────────────────

def _ok(text="answer", input_tokens=10, output_tokens=5):
    return LLMResponse(
        text=text, model="m", provider="p",
        input_tokens=input_tokens, output_tokens=output_tokens,
        cost=0.0, latency_ms=50,
    )


class FakeAdapter(BaseLLMAdapter):
    """Plays a scripted sequence of results per model_id."""

    def __init__(self, scripts: dict[str, list] | None = None):
        self.scripts: dict[str, list] = scripts or {}
        self.provider_name = "fake"
        self.call_count: dict[str, int] = {}

    def _next(self, model: str):
        seq = self.scripts.get(model, [_ok()])
        idx = self.call_count.get(model, 0)
        self.call_count[model] = idx + 1
        item = seq[min(idx, len(seq) - 1)]
        if isinstance(item, Exception):
            raise item
        return item

    async def complete(self, messages, model, **kw) -> LLMResponse:
        return self._next(model)

    async def stream(self, messages, model, **kw) -> AsyncGenerator[str, None]:
        result = self._next(model)
        if isinstance(result, list):
            for token in result:
                if isinstance(token, Exception):
                    raise token
                yield token
        elif isinstance(result, LLMResponse):
            for word in result.text.split():
                yield word + " "
        else:
            yield str(result)

    def calculate_cost(self, input_tokens, output_tokens, model):
        return 0.0

    def is_available(self):
        return True


class FakeModelRegistry:
    def __init__(self, models, routes):
        self.models = models
        self._routes = routes

    def get_model(self, name):
        return self.models.get(name)

    def get_candidates(self, query_type):
        r = self._routes.get(query_type, ("ordered", list(self.models.keys())))
        return r

    def get_model_for_query(self, query_type):
        _, names = self.get_candidates(query_type)
        primary = self.models.get(names[0]) if names else None
        fallback = self.models.get(names[1]) if len(names) > 1 else primary
        return primary, fallback

    def get_route_max_output(self, query_type):
        return 1024

    def get_reasoning_effort_override(self, query_type):
        return None


class FakeProviderRegistry:
    def __init__(self, providers):
        self._providers = {}
        self._adapters = {}
        for name, adapter, enabled in providers:
            from app.adapters import ProviderConfig
            self._providers[name] = ProviderConfig(
                name=name, adapter_type="openai_compatible",
                base_url="", api_key_env=None,
                timeouts=None, limits={},
                enabled=enabled,
                disabled_reason="" if enabled else "no key",
            )
            self._adapters[name] = adapter

    @property
    def providers(self):
        return self._providers

    def is_enabled(self, provider):
        cfg = self._providers.get(provider)
        return cfg.enabled if cfg else False

    def disable(self, provider, reason):
        cfg = self._providers.get(provider)
        if cfg:
            cfg.enabled = False
            cfg.disabled_reason = reason

    def enable(self, provider):
        cfg = self._providers.get(provider)
        if cfg:
            cfg.enabled = True
            cfg.disabled_reason = ""

    def get_limits(self, provider):
        cfg = self._providers.get(provider)
        return cfg.limits if cfg else {}

    def get_daily_reset_tz(self, provider):
        return "UTC"

    def get_ratelimit_headers(self, provider):
        return "none"

    def get_adapter(self, provider):
        return self._adapters[provider]


def _model(name, provider, limits=None):
    return ModelConfig(
        name=name, provider=provider, model_id=f"{name}-id",
        display_name=name, tier="medium", context_window=128000,
        limits=limits or {},
    )


class FakeDB:
    """Minimal async MongoDB stand-in that captures inserts."""
    def __init__(self):
        self.inserted = []

    def __getitem__(self, collection):
        return self

    async def insert_one(self, doc):
        self.inserted.append(doc)

    async def create_index(self, *a, **kw):
        pass


# ── Fixtures ────────────────────────────────────────────────────────────

MESSAGES = [{"role": "user", "content": "What is binary search?"}]


@pytest.fixture
def db():
    return FakeDB()


def _build(
    scripts_a=None,
    scripts_b=None,
    provider_a_enabled=True,
    provider_b_enabled=True,
    route_policy="ordered",
    route_names=None,
    breaker_kwargs=None,
    fake_clock=None,
    fake_redis=None,
):
    adapter_a = FakeAdapter(scripts_a or {})
    adapter_b = FakeAdapter(scripts_b or {})

    m_a = _model("model-a", "prov-a")
    m_b = _model("model-b", "prov-b")
    models = {"model-a": m_a, "model-b": m_b}
    routes = {"default": (route_policy, route_names or ["model-a", "model-b"])}

    model_reg = FakeModelRegistry(models, routes)
    prov_reg = FakeProviderRegistry([
        ("prov-a", adapter_a, provider_a_enabled),
        ("prov-b", adapter_b, provider_b_enabled),
    ])

    bkw = breaker_kwargs or {}
    if fake_clock:
        bkw["clock"] = fake_clock
    breaker = CircuitBreaker(**bkw)

    quota = None
    if fake_redis:
        quota = QuotaTracker(fake_redis, clock=fake_clock)

    ewma = EWMATracker()
    router = Router(model_reg, prov_reg, breaker, quota_tracker=quota, ewma_tracker=ewma)

    import app.services.gateway.orchestrator as orch_mod
    original_get_adapter = orch_mod.get_adapter
    original_get_registry = orch_mod.get_provider_registry

    orch_mod.get_adapter = lambda p: prov_reg.get_adapter(p)
    orch_mod.get_provider_registry = lambda: prov_reg

    class Ctx:
        pass

    ctx = Ctx()
    ctx.model_reg = model_reg
    ctx.prov_reg = prov_reg
    ctx.router = router
    ctx.ewma = ewma
    ctx.adapter_a = adapter_a
    ctx.adapter_b = adapter_b
    ctx.cleanup = lambda: (
        setattr(orch_mod, "get_adapter", original_get_adapter),
        setattr(orch_mod, "get_provider_registry", original_get_registry),
    )
    return ctx


# ── Tests ───────────────────────────────────────────────────────────────

@pytest.mark.asyncio
class TestGatewayComplete:
    async def test_first_candidate_succeeds_no_fallback(self, db):
        ctx = _build(scripts_a={"model-a-id": [_ok("hello")]})
        try:
            resp, cls = await gateway_complete(
                MESSAGES, ctx.model_reg, db, query_text="test",
                router=ctx.router, ewma=ctx.ewma, deadline_s=10,
            )
            assert resp.text == "hello"
            await asyncio.sleep(0.01)
            assert len(db.inserted) == 1
            assert db.inserted[0]["final_model"] == "model-a"
            assert db.inserted[0]["was_fallback"] is False
        finally:
            ctx.cleanup()

    async def test_500_then_success_retries_once(self, db):
        ctx = _build(scripts_a={
            "model-a-id": [ProviderServerError(500), _ok("retry-ok")],
        })
        try:
            resp, _ = await gateway_complete(
                MESSAGES, ctx.model_reg, db, query_text="test",
                router=ctx.router, ewma=ctx.ewma, deadline_s=10,
                retry_base_s=0.01, retry_cap_s=0.02,
            )
            assert resp.text == "retry-ok"
            assert ctx.adapter_a.call_count["model-a-id"] == 2
        finally:
            ctx.cleanup()

    async def test_429_long_retry_moves_to_next(self, db, fake_clock, fake_redis):
        ctx = _build(
            scripts_a={"model-a-id": [RateLimitedError(retry_after_s=30)]},
            scripts_b={"model-b-id": [_ok("fallback")]},
            fake_clock=fake_clock, fake_redis=fake_redis,
        )
        try:
            resp, _ = await gateway_complete(
                MESSAGES, ctx.model_reg, db, query_text="test",
                router=ctx.router, ewma=ctx.ewma, deadline_s=10,
            )
            assert resp.text == "fallback"
        finally:
            ctx.cleanup()

    async def test_429_short_retry_waits_and_retries(self, db):
        ctx = _build(scripts_a={
            "model-a-id": [RateLimitedError(retry_after_s=0.01), _ok("after-wait")],
        })
        try:
            resp, _ = await gateway_complete(
                MESSAGES, ctx.model_reg, db, query_text="test",
                router=ctx.router, ewma=ctx.ewma, deadline_s=10,
            )
            assert resp.text == "after-wait"
            assert ctx.adapter_a.call_count["model-a-id"] == 2
        finally:
            ctx.cleanup()

    async def test_auth_error_disables_provider_uses_next(self, db):
        ctx = _build(
            scripts_a={"model-a-id": [AuthError("bad key")]},
            scripts_b={"model-b-id": [_ok("ok-b")]},
        )
        try:
            resp, _ = await gateway_complete(
                MESSAGES, ctx.model_reg, db, query_text="test",
                router=ctx.router, ewma=ctx.ewma, deadline_s=10,
            )
            assert resp.text == "ok-b"
            assert not ctx.prov_reg.is_enabled("prov-a")
        finally:
            ctx.cleanup()

    async def test_bad_request_no_retry_no_circuit(self, db):
        ctx = _build(
            scripts_a={"model-a-id": [BadRequestError("bad")]},
            scripts_b={"model-b-id": [_ok("ok-b")]},
        )
        try:
            resp, _ = await gateway_complete(
                MESSAGES, ctx.model_reg, db, query_text="test",
                router=ctx.router, ewma=ctx.ewma, deadline_s=10,
            )
            assert resp.text == "ok-b"
            assert ctx.adapter_a.call_count["model-a-id"] == 1
            assert ctx.router.breaker.get_state("prov-a")["status"] == "closed"
        finally:
            ctx.cleanup()

    async def test_context_length_no_retry_no_circuit(self, db):
        ctx = _build(
            scripts_a={"model-a-id": [ContextLengthError("too long")]},
            scripts_b={"model-b-id": [_ok("ok-b")]},
        )
        try:
            resp, _ = await gateway_complete(
                MESSAGES, ctx.model_reg, db, query_text="test",
                router=ctx.router, ewma=ctx.ewma, deadline_s=10,
            )
            assert resp.text == "ok-b"
            assert ctx.router.breaker.get_state("prov-a")["status"] == "closed"
        finally:
            ctx.cleanup()

    async def test_circuit_opens_after_threshold(self, db, fake_clock):
        ctx = _build(
            scripts_a={"model-a-id": [ProviderServerError(500)]},
            scripts_b={"model-b-id": [_ok("fallback")]},
            breaker_kwargs={"failure_threshold": 3},
            fake_clock=fake_clock,
        )
        try:
            for _ in range(3):
                await gateway_complete(
                    MESSAGES, ctx.model_reg, db, query_text="test",
                    router=ctx.router, ewma=ctx.ewma, deadline_s=10,
                    retry_base_s=0.001, retry_cap_s=0.001,
                )

            _, skipped = await ctx.router.select_candidates("default")
            skip_reasons = [s["reason"] for s in skipped]
            assert any("circuit" in r for r in skip_reasons)
        finally:
            ctx.cleanup()

    async def test_deadline_exhausted_raises_gateway_error(self, db):
        ctx = _build(
            scripts_a={"model-a-id": [ProviderServerError(500)]},
            scripts_b={"model-b-id": [ProviderServerError(500)]},
        )
        try:
            with pytest.raises(GatewayError):
                await gateway_complete(
                    MESSAGES, ctx.model_reg, db, query_text="test",
                    router=ctx.router, ewma=ctx.ewma,
                    deadline_s=0.001,
                    retry_base_s=0.001, retry_cap_s=0.001,
                )
        finally:
            ctx.cleanup()

    async def test_all_fail_raises_gateway_error_with_attempts(self, db):
        ctx = _build(
            scripts_a={"model-a-id": [ProviderServerError(500)]},
            scripts_b={"model-b-id": [ProviderServerError(500)]},
        )
        try:
            with pytest.raises(GatewayError) as exc_info:
                await gateway_complete(
                    MESSAGES, ctx.model_reg, db, query_text="test",
                    router=ctx.router, ewma=ctx.ewma, deadline_s=10,
                    retry_base_s=0.001, retry_cap_s=0.001,
                )
            assert len(exc_info.value.attempts) >= 2
        finally:
            ctx.cleanup()

    async def test_quota_exhausted_model_a_uses_model_b(
        self, db, fake_clock, fake_redis,
    ):
        ctx = _build(
            scripts_a={"model-a-id": [_ok("a")]},
            scripts_b={"model-b-id": [_ok("b")]},
            fake_clock=fake_clock, fake_redis=fake_redis,
        )
        try:
            m_a = ctx.model_reg.models["model-a"]
            m_a.limits = {"rpm": 1}

            await gateway_complete(
                MESSAGES, ctx.model_reg, db, query_text="test",
                router=ctx.router, ewma=ctx.ewma, deadline_s=10,
            )

            resp, _ = await gateway_complete(
                MESSAGES, ctx.model_reg, db, query_text="test",
                router=ctx.router, ewma=ctx.ewma, deadline_s=10,
            )
            assert resp.text == "b"
        finally:
            ctx.cleanup()

    async def test_fastest_orders_by_ewma(self, db, fake_clock):
        ctx = _build(
            scripts_a={"model-a-id": [_ok("slow")]},
            scripts_b={"model-b-id": [_ok("fast")]},
            route_policy="fastest",
            fake_clock=fake_clock,
        )
        try:
            ctx.ewma.record("model-a", 500.0, 2000.0)
            ctx.ewma.record("model-b", 100.0, 500.0)

            resp, _ = await gateway_complete(
                MESSAGES, ctx.model_reg, db, query_text="test",
                router=ctx.router, ewma=ctx.ewma, deadline_s=10,
            )
            assert resp.text == "fast"
        finally:
            ctx.cleanup()


@pytest.mark.asyncio
class TestGatewayStream:
    async def test_stream_fallback_before_first_token(self, db):
        ctx = _build(
            scripts_a={"model-a-id": [ProviderServerError(500)]},
            scripts_b={"model-b-id": [["hello ", "world"]]},
        )
        try:
            gen, cls, model, provider = await gateway_stream(
                MESSAGES, ctx.model_reg, db, query_text="test",
                router=ctx.router, ewma=ctx.ewma, deadline_s=10,
            )
            tokens = []
            async for t in gen:
                tokens.append(t)
            assert tokens == ["hello ", "world"]
            assert model == "model-b"
        finally:
            ctx.cleanup()

    async def test_stream_after_tokens_no_fallback(self, db):
        async def _partial_stream():
            yield "partial "
            raise ProviderServerError(500)

        adapter_a = FakeAdapter()
        adapter_a.stream = lambda msgs, model, **kw: _partial_stream()

        m_a = _model("model-a", "prov-a")
        m_b = _model("model-b", "prov-b")
        models = {"model-a": m_a, "model-b": m_b}
        routes = {"default": ("ordered", ["model-a", "model-b"])}
        model_reg = FakeModelRegistry(models, routes)
        prov_reg = FakeProviderRegistry([
            ("prov-a", adapter_a, True),
            ("prov-b", FakeAdapter({"model-b-id": [["nope"]]}), True),
        ])
        breaker = CircuitBreaker()
        router = Router(model_reg, prov_reg, breaker)

        import app.services.gateway.orchestrator as orch_mod
        orig_get = orch_mod.get_adapter
        orig_reg = orch_mod.get_provider_registry
        orch_mod.get_adapter = lambda p: prov_reg.get_adapter(p)
        orch_mod.get_provider_registry = lambda: prov_reg

        try:
            gen, cls, model, provider = await gateway_stream(
                MESSAGES, model_reg, db, query_text="test",
                router=router, deadline_s=10,
            )
            tokens = []
            async for t in gen:
                tokens.append(t)
            assert "partial " in tokens
            assert "nope" not in "".join(tokens)
        finally:
            orch_mod.get_adapter = orig_get
            orch_mod.get_provider_registry = orig_reg


@pytest.mark.asyncio
class TestEmptyAnswer:
    async def test_empty_answer_falls_back(self, db):
        """Model A returns empty text → EmptyResponseError → fallback to B."""
        ctx = _build(
            scripts_a={"model-a-id": [_ok("")]},
            scripts_b={"model-b-id": [_ok("real answer")]},
        )
        try:
            resp, _ = await gateway_complete(
                MESSAGES, ctx.model_reg, db, query_text="test",
                router=ctx.router, ewma=ctx.ewma, deadline_s=10,
            )
            assert resp.text == "real answer"
        finally:
            ctx.cleanup()

    async def test_empty_answer_no_circuit_trip(self, db, fake_clock):
        """EmptyResponseError should NOT trip the circuit breaker."""
        ctx = _build(
            scripts_a={"model-a-id": [_ok("")]},
            scripts_b={"model-b-id": [_ok("ok")]},
            fake_clock=fake_clock,
        )
        try:
            await gateway_complete(
                MESSAGES, ctx.model_reg, db, query_text="test",
                router=ctx.router, ewma=ctx.ewma, deadline_s=10,
            )
            state = ctx.router.breaker.get_state("prov-a")
            assert state["status"] == "closed"
        finally:
            ctx.cleanup()

    async def test_empty_answer_logged_as_empty_answer(self, db):
        ctx = _build(
            scripts_a={"model-a-id": [_ok("")]},
            scripts_b={"model-b-id": [_ok("ok")]},
        )
        try:
            await gateway_complete(
                MESSAGES, ctx.model_reg, db, query_text="test",
                router=ctx.router, ewma=ctx.ewma, deadline_s=10,
            )
            await asyncio.sleep(0.01)
            attempts = db.inserted[0]["attempts"]
            assert any(a["outcome"] == "EmptyResponseError" for a in attempts)
        finally:
            ctx.cleanup()

    async def test_stream_empty_falls_back(self, db):
        """Stream that produces no tokens → EmptyResponseError → fallback."""
        ctx = _build(
            scripts_a={"model-a-id": [[]]},
            scripts_b={"model-b-id": [["hello"]]},
        )
        try:
            gen, _, model, _ = await gateway_stream(
                MESSAGES, ctx.model_reg, db, query_text="test",
                router=ctx.router, ewma=ctx.ewma, deadline_s=10,
            )
            tokens = []
            async for t in gen:
                tokens.append(t)
            assert model == "model-b"
            assert tokens == ["hello"]
        finally:
            ctx.cleanup()


@pytest.mark.asyncio
class TestBadRequestLogging:
    async def test_bad_request_error_message_in_attempt(self, db):
        """BadRequestError records the provider's error message in the attempt."""
        ctx = _build(
            scripts_a={"model-a-id": [BadRequestError("groq 400: invalid reasoning_effort 'none'")]},
            scripts_b={"model-b-id": [_ok("ok")]},
        )
        try:
            await gateway_complete(
                MESSAGES, ctx.model_reg, db, query_text="test",
                router=ctx.router, ewma=ctx.ewma, deadline_s=10,
            )
            await asyncio.sleep(0.01)
            attempts = db.inserted[0]["attempts"]
            bad = [a for a in attempts if a["outcome"] == "BadRequestError"]
            assert len(bad) == 1
            assert "invalid reasoning_effort" in bad[0]["error_message"]
        finally:
            ctx.cleanup()

    async def test_bad_request_error_message_truncated(self, db):
        """Error message is truncated to 300 chars."""
        long_msg = "x" * 500
        ctx = _build(
            scripts_a={"model-a-id": [BadRequestError(long_msg)]},
            scripts_b={"model-b-id": [_ok("ok")]},
        )
        try:
            await gateway_complete(
                MESSAGES, ctx.model_reg, db, query_text="test",
                router=ctx.router, ewma=ctx.ewma, deadline_s=10,
            )
            await asyncio.sleep(0.01)
            attempts = db.inserted[0]["attempts"]
            bad = [a for a in attempts if a["outcome"] == "BadRequestError"]
            assert len(bad[0]["error_message"]) == 300
        finally:
            ctx.cleanup()
