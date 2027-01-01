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
    ModelNotFoundError,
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
        self.last_kwargs: dict[str, dict] = {}
        self.usage_to_report: dict | None = None

    def _next(self, model: str):
        seq = self.scripts.get(model, [_ok()])
        idx = self.call_count.get(model, 0)
        self.call_count[model] = idx + 1
        item = seq[min(idx, len(seq) - 1)]
        if isinstance(item, Exception):
            raise item
        return item

    async def complete(self, messages, model, **kw) -> LLMResponse:
        self.last_kwargs[model] = kw
        return self._next(model)

    async def stream(self, messages, model, **kw) -> AsyncGenerator[str, None]:
        self.last_kwargs[model] = kw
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
        if self.usage_to_report and "usage_out" in kw:
            kw["usage_out"].update(self.usage_to_report)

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

    def disable_model(self, name, reason):
        model = self.models.get(name)
        if model:
            model.available = False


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
            with pytest.raises(ProviderServerError):
                async for t in gen:
                    tokens.append(t)
            assert tokens == ["partial "]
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
class TestHalfOpenSingleTrial:
    async def test_half_open_exactly_one_attempt(self, db, fake_clock):
        """In HALF_OPEN with retries, exactly one attempt reaches the provider."""
        ctx = _build(
            scripts_a={"model-a-id": [ProviderServerError(500)] * 10},
            scripts_b={"model-b-id": [_ok("fallback")]},
            breaker_kwargs={"failure_threshold": 1, "cooldown_s": 10.0},
            fake_clock=fake_clock,
        )
        try:
            # Trip the circuit on prov-a
            await gateway_complete(
                MESSAGES, ctx.model_reg, db, query_text="test",
                router=ctx.router, ewma=ctx.ewma, deadline_s=10,
                retry_base_s=0.001, retry_cap_s=0.001,
            )
            assert ctx.router.breaker.get_state("prov-a")["status"] == "open"

            # Advance past cooldown → half_open
            fake_clock.advance(11)
            assert ctx.router.breaker.get_state("prov-a")["status"] == "half_open"

            # Reset call count
            ctx.adapter_a.call_count.clear()

            # This request should make exactly 1 attempt on prov-a, then fall back
            resp, _ = await gateway_complete(
                MESSAGES, ctx.model_reg, db, query_text="test",
                router=ctx.router, ewma=ctx.ewma, deadline_s=10,
                retry_base_s=0.001, retry_cap_s=0.001,
            )
            assert resp.text == "fallback"
            assert ctx.adapter_a.call_count.get("model-a-id", 0) == 1
        finally:
            ctx.cleanup()

    async def test_half_open_two_candidates_same_provider_one_attempt(self, db, fake_clock):
        """Two candidates on the same half-open provider: only one gets an attempt."""
        adapter = FakeAdapter({"m1-id": [ProviderServerError(500)] * 5, "m2-id": [_ok("m2")]})
        adapter_b = FakeAdapter({"model-b-id": [_ok("fb")]})
        m1 = _model("m1", "prov-a")
        m1.model_id = "m1-id"
        m2 = _model("m2", "prov-a")
        m2.model_id = "m2-id"
        m_b = _model("model-b", "prov-b")
        models = {"m1": m1, "m2": m2, "model-b": m_b}
        routes = {"default": ("ordered", ["m1", "m2", "model-b"])}
        model_reg = FakeModelRegistry(models, routes)
        prov_reg = FakeProviderRegistry([
            ("prov-a", adapter, True),
            ("prov-b", adapter_b, True),
        ])
        breaker = CircuitBreaker(failure_threshold=1, cooldown_s=10.0, clock=fake_clock)
        router = Router(model_reg, prov_reg, breaker)

        import app.services.gateway.orchestrator as orch_mod
        orig_get = orch_mod.get_adapter
        orig_reg = orch_mod.get_provider_registry
        orch_mod.get_adapter = lambda p: prov_reg.get_adapter(p)
        orch_mod.get_provider_registry = lambda: prov_reg

        try:
            # Trip circuit on prov-a
            await gateway_complete(
                MESSAGES, model_reg, db, query_text="test",
                router=router, deadline_s=10,
                retry_base_s=0.001, retry_cap_s=0.001,
            )
            assert breaker.get_state("prov-a")["status"] == "open"

            # Advance past cooldown
            fake_clock.advance(11)
            adapter.call_count.clear()

            resp, _ = await gateway_complete(
                MESSAGES, model_reg, db, query_text="test",
                router=router, deadline_s=10,
                retry_base_s=0.001, retry_cap_s=0.001,
            )
            # prov-a should have been attempted exactly once (first candidate),
            # second candidate on same provider skipped
            total_prov_a = sum(
                v for k, v in adapter.call_count.items()
            )
            assert total_prov_a == 1
        finally:
            orch_mod.get_adapter = orig_get
            orch_mod.get_provider_registry = orig_reg

    async def test_circuit_opening_mid_request_stops_further_attempts(self, db, fake_clock):
        """When circuit opens after first candidate fails, second candidate on same
        provider is skipped."""
        adapter = FakeAdapter({"m1-id": [ProviderServerError(500)] * 5, "m2-id": [_ok("m2")]})
        adapter_b = FakeAdapter({"model-b-id": [_ok("fb")]})
        m1 = _model("m1", "prov-a")
        m1.model_id = "m1-id"
        m2 = _model("m2", "prov-a")
        m2.model_id = "m2-id"
        m_b = _model("model-b", "prov-b")
        models = {"m1": m1, "m2": m2, "model-b": m_b}
        routes = {"default": ("ordered", ["m1", "m2", "model-b"])}
        model_reg = FakeModelRegistry(models, routes)
        prov_reg = FakeProviderRegistry([
            ("prov-a", adapter, True),
            ("prov-b", adapter_b, True),
        ])
        breaker = CircuitBreaker(failure_threshold=1, cooldown_s=30.0, clock=fake_clock)
        router = Router(model_reg, prov_reg, breaker)

        import app.services.gateway.orchestrator as orch_mod
        orig_get = orch_mod.get_adapter
        orig_reg = orch_mod.get_provider_registry
        orch_mod.get_adapter = lambda p: prov_reg.get_adapter(p)
        orch_mod.get_provider_registry = lambda: prov_reg

        try:
            resp, _ = await gateway_complete(
                MESSAGES, model_reg, db, query_text="test",
                router=router, deadline_s=10,
                retry_base_s=0.001, retry_cap_s=0.001,
            )
            # m1 fails → circuit opens → m2 skipped → falls through to model-b
            assert resp.text == "fb"
            assert adapter.call_count.get("m2-id", 0) == 0
        finally:
            orch_mod.get_adapter = orig_get
            orch_mod.get_provider_registry = orig_reg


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


@pytest.mark.asyncio
class TestModelNotFound:
    async def test_model_not_found_disables_model_and_falls_back(self, db):
        """ModelNotFoundError disables that model, falls back to next candidate."""
        ctx = _build(
            scripts_a={"model-a-id": [ModelNotFoundError("model-a-id", "prov-a")]},
            scripts_b={"model-b-id": [_ok("fallback")]},
        )
        try:
            resp, _ = await gateway_complete(
                MESSAGES, ctx.model_reg, db, query_text="test",
                router=ctx.router, ewma=ctx.ewma, deadline_s=10,
            )
            assert resp.text == "fallback"
            assert ctx.model_reg.models["model-a"].available is False
            assert ctx.model_reg.models["model-b"].available is True
        finally:
            ctx.cleanup()

    async def test_model_not_found_does_not_open_circuit(self, db):
        """ModelNotFoundError should not trip the circuit breaker for the provider."""
        ctx = _build(
            scripts_a={"model-a-id": [ModelNotFoundError("model-a-id", "prov-a")]},
            scripts_b={"model-b-id": [_ok("ok")]},
        )
        try:
            await gateway_complete(
                MESSAGES, ctx.model_reg, db, query_text="test",
                router=ctx.router, ewma=ctx.ewma, deadline_s=10,
            )
            state = ctx.router.breaker.get_state("prov-a")
            assert state["status"] == "closed"
            assert state["consecutive_failures"] == 0
        finally:
            ctx.cleanup()

    async def test_model_not_found_is_not_retried(self, db):
        """ModelNotFoundError is permanent — no retry attempts."""
        ctx = _build(
            scripts_a={"model-a-id": [
                ModelNotFoundError("model-a-id", "prov-a"),
                _ok("should not reach"),
            ]},
            scripts_b={"model-b-id": [_ok("ok")]},
        )
        try:
            await gateway_complete(
                MESSAGES, ctx.model_reg, db, query_text="test",
                router=ctx.router, ewma=ctx.ewma, deadline_s=10,
            )
            assert ctx.adapter_a.call_count.get("model-a-id", 0) == 1
        finally:
            ctx.cleanup()

    async def test_disabled_model_skipped_by_router(self, db):
        """Once a model is disabled, the router skips it on subsequent requests."""
        ctx = _build(
            scripts_a={"model-a-id": [ModelNotFoundError("model-a-id", "prov-a")]},
            scripts_b={"model-b-id": [_ok("first"), _ok("second")]},
        )
        try:
            await gateway_complete(
                MESSAGES, ctx.model_reg, db, query_text="test",
                router=ctx.router, ewma=ctx.ewma, deadline_s=10,
            )
            assert ctx.model_reg.models["model-a"].available is False

            resp2, _ = await gateway_complete(
                MESSAGES, ctx.model_reg, db, query_text="test",
                router=ctx.router, ewma=ctx.ewma, deadline_s=10,
            )
            assert resp2.text == "second"
            assert ctx.adapter_a.call_count.get("model-a-id", 0) == 1
        finally:
            ctx.cleanup()


@pytest.mark.asyncio
class TestGatewayTrace:
    async def test_complete_fills_trace_with_fallback(self, db):
        ctx = _build(
            scripts_a={"model-a-id": [ProviderServerError(500), ProviderServerError(500)]},
            scripts_b={"model-b-id": [_ok("fallback")]},
        )
        try:
            trace: dict = {}
            resp, _ = await gateway_complete(
                MESSAGES, ctx.model_reg, db, query_text="test",
                router=ctx.router, ewma=ctx.ewma, deadline_s=10,
                retry_base_s=0.01, retry_cap_s=0.02, trace=trace,
            )
            assert resp.text == "fallback"
            assert trace["was_fallback"] is True
            outcomes = [(a["model"], a["outcome"]) for a in trace["attempts"]]
            assert outcomes[-1] == ("model-b", "success")
            assert all(m == "model-a" for m, o in outcomes[:-1])
            assert "skipped" in trace
        finally:
            ctx.cleanup()

    async def test_complete_without_trace_still_works(self, db):
        ctx = _build(scripts_a={"model-a-id": [_ok("hello")]})
        try:
            resp, _ = await gateway_complete(
                MESSAGES, ctx.model_reg, db, query_text="test",
                router=ctx.router, ewma=ctx.ewma, deadline_s=10,
            )
            assert resp.text == "hello"
        finally:
            ctx.cleanup()

    async def test_stream_trace_gets_success_attempt_with_ttft_after_drain(self, db):
        ctx = _build(
            scripts_a={"model-a-id": [ProviderServerError(500)]},
            scripts_b={"model-b-id": [["hello ", "world"]]},
        )
        try:
            trace: dict = {}
            gen, _, model, _ = await gateway_stream(
                MESSAGES, ctx.model_reg, db, query_text="test",
                router=ctx.router, ewma=ctx.ewma, deadline_s=10, trace=trace,
            )
            assert model == "model-b"
            assert trace["was_fallback"] is True
            async for _ in gen:
                pass
            last = trace["attempts"][-1]
            assert last["model"] == "model-b" and last["outcome"] == "success"
            assert last["ttft_ms"] >= 0
        finally:
            ctx.cleanup()


@pytest.mark.asyncio
class TestMaxTokensAndStreamUsage:
    async def test_complete_sends_route_max_output_as_max_tokens(self, db):
        ctx = _build(scripts_a={"model-a-id": [_ok("hello")]})
        try:
            await gateway_complete(
                MESSAGES, ctx.model_reg, db, query_text="test",
                router=ctx.router, ewma=ctx.ewma, deadline_s=10,
            )
            assert ctx.adapter_a.last_kwargs["model-a-id"]["max_tokens"] == 1024
        finally:
            ctx.cleanup()

    async def test_stream_sends_route_max_output_as_max_tokens(self, db):
        ctx = _build(scripts_a={"model-a-id": [["hi ", "there"]]})
        try:
            trace: dict = {}
            gen, *_ = await gateway_stream(
                MESSAGES, ctx.model_reg, db, query_text="test",
                router=ctx.router, ewma=ctx.ewma, deadline_s=10, trace=trace,
            )
            async for _ in gen:
                pass
            assert ctx.adapter_a.last_kwargs["model-a-id"]["max_tokens"] == 1024
            assert isinstance(ctx.adapter_a.last_kwargs["model-a-id"]["usage_out"], dict)
        finally:
            ctx.cleanup()

    async def test_stream_uses_provider_usage_when_reported(self, db):
        ctx = _build(scripts_a={"model-a-id": [["hi ", "there"]]})
        ctx.adapter_a.usage_to_report = {"input_tokens": 321, "output_tokens": 45, "reasoning_tokens": 7}
        try:
            trace: dict = {}
            gen, *_ = await gateway_stream(
                MESSAGES, ctx.model_reg, db, query_text="test",
                router=ctx.router, ewma=ctx.ewma, deadline_s=10, trace=trace,
            )
            async for _ in gen:
                pass
            last = trace["attempts"][-1]
            assert (last["input_tokens"], last["output_tokens"], last["reasoning_tokens"]) == (321, 45, 7)
            assert last["tokens_estimated"] is False
        finally:
            ctx.cleanup()

    async def test_stream_falls_back_to_estimate_without_usage(self, db):
        ctx = _build(scripts_a={"model-a-id": [["x" * 400]]})
        try:
            trace: dict = {}
            gen, *_ = await gateway_stream(
                MESSAGES, ctx.model_reg, db, query_text="test",
                router=ctx.router, ewma=ctx.ewma, deadline_s=10, trace=trace,
            )
            async for _ in gen:
                pass
            last = trace["attempts"][-1]
            assert last["tokens_estimated"] is True
            assert last["output_tokens"] == 100
        finally:
            ctx.cleanup()
