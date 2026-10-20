import pytest
import pytest_asyncio

from app.services.gateway.circuit_breaker import CircuitBreaker
from app.services.gateway.router import Router
from app.services.gateway import EWMATracker
from app.services.registry import ModelConfig, ModelRegistry
from app.adapters import ProviderConfig, ProviderRegistry
from app.adapters.errors import ProviderServerError


class FakeModelRegistry:
    def __init__(self, models, routes):
        self.models = models
        self._routes = routes

    def get_model(self, name):
        return self.models.get(name)

    def get_candidates(self, query_type):
        r = self._routes.get(query_type, self._routes.get("default", ("ordered", [])))
        return r


class FakeProviderRegistry:
    def __init__(self, providers):
        self.providers = {
            name: ProviderConfig(
                name=name, adapter_type="openai_compatible",
                base_url="", api_key_env=None,
                timeouts=None, limits=limits,
                enabled=enabled,
                disabled_reason="" if enabled else "no key",
            )
            for name, enabled, limits in providers
        }

    def is_enabled(self, provider):
        cfg = self.providers.get(provider)
        return cfg.enabled if cfg else False

    def get_limits(self, provider):
        cfg = self.providers.get(provider)
        return cfg.limits if cfg else {}


def _model(name, provider, tier="medium", context_window=128000):
    return ModelConfig(
        name=name, provider=provider, model_id=f"{name}-id",
        display_name=name, tier=tier, context_window=context_window,
    )


@pytest.fixture
def models():
    return {
        "groq-large": _model("groq-large", "groq", "large"),
        "gemini-flash": _model("gemini-flash", "gemini", "large", 1000000),
        "local-llama": _model("local-llama", "ollama", "small", 8192),
        "disabled-model": _model("disabled-model", "cerebras", "large"),
    }


@pytest.fixture
def routes():
    return {
        "default": ("ordered", ["groq-large", "gemini-flash", "local-llama"]),
        "simple": ("fastest", ["groq-large", "gemini-flash", "local-llama"]),
    }


@pytest.fixture
def providers():
    return FakeProviderRegistry([
        ("groq", True, {"rpm": 30, "rpd": 1000}),
        ("gemini", True, {"rpm": 10, "rpd": 1500}),
        ("ollama", True, {}),
        ("cerebras", False, {}),
    ])


@pytest.fixture
def breaker(fake_clock):
    return CircuitBreaker(failure_threshold=3, cooldown_s=30, clock=fake_clock)


@pytest.mark.asyncio
class TestRouter:
    async def test_filters_disabled_provider(self, models, routes, providers, breaker):
        models["disabled-model"] = _model("disabled-model", "cerebras", "large")
        routes["test"] = ("ordered", ["disabled-model", "local-llama"])
        model_reg = FakeModelRegistry(models, routes)

        router = Router(model_reg, providers, breaker)
        candidates, skipped = await router.select_candidates("test")

        assert len(candidates) == 1
        assert candidates[0].name == "local-llama"
        assert any("disabled" in s["reason"] for s in skipped)

    async def test_filters_open_circuit(self, models, routes, providers, breaker):
        for _ in range(3):
            breaker.record_failure("groq", ProviderServerError(500))

        model_reg = FakeModelRegistry(models, routes)
        router = Router(model_reg, providers, breaker)
        candidates, skipped = await router.select_candidates("default")

        model_names = [c.name for c in candidates]
        assert "groq-large" not in model_names
        assert any("circuit" in s["reason"] for s in skipped)

    async def test_filters_context_window(self, models, routes, providers, breaker):
        model_reg = FakeModelRegistry(models, routes)
        router = Router(model_reg, providers, breaker)

        candidates, skipped = await router.select_candidates(
            "default", estimated_tokens=10000,
        )
        model_names = [c.name for c in candidates]
        assert "local-llama" not in model_names

    async def test_ordered_keeps_yaml_order(self, models, routes, providers, breaker):
        model_reg = FakeModelRegistry(models, routes)
        router = Router(model_reg, providers, breaker)

        candidates, _ = await router.select_candidates("default")
        names = [c.name for c in candidates]
        assert names == ["groq-large", "gemini-flash", "local-llama"]

    async def test_fastest_sorts_by_ewma(self, models, routes, providers, breaker):
        ewma = EWMATracker()
        ewma.record("groq-large", 500.0, 2000.0)
        ewma.record("gemini-flash", 200.0, 3000.0)
        ewma.record("local-llama", 100.0, 5000.0)

        model_reg = FakeModelRegistry(models, routes)
        router = Router(model_reg, providers, breaker, ewma_tracker=ewma)

        candidates, _ = await router.select_candidates("simple")
        names = [c.name for c in candidates]
        assert names[0] == "local-llama"
        assert names[1] == "gemini-flash"

    async def test_all_filtered_returns_empty(self, models, routes, providers, breaker):
        for p in ["groq", "gemini", "ollama"]:
            for _ in range(3):
                breaker.record_failure(p, ProviderServerError(500))

        model_reg = FakeModelRegistry(models, routes)
        router = Router(model_reg, providers, breaker)
        candidates, skipped = await router.select_candidates("default")

        assert len(candidates) == 0
        assert len(skipped) == 3
