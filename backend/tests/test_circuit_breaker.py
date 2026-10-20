import pytest

from app.services.gateway.circuit_breaker import CircuitBreaker
from app.adapters.errors import (
    BadRequestError,
    ProviderConnectionError,
    ProviderServerError,
    ProviderTimeoutError,
    RateLimitedError,
)


@pytest.fixture
def breaker(fake_clock):
    return CircuitBreaker(
        failure_threshold=3, cooldown_s=30.0, max_cooldown_s=300.0, clock=fake_clock,
    )


class TestCircuitBreaker:
    def test_starts_closed(self, breaker):
        assert breaker.is_closed("groq")
        assert breaker.get_state("groq")["status"] == "closed"

    def test_opens_after_threshold_failures(self, breaker):
        for _ in range(3):
            breaker.record_failure("groq", ProviderServerError(500))

        assert not breaker.is_closed("groq")
        assert breaker.get_state("groq")["status"] == "open"

    def test_half_open_after_cooldown(self, breaker, fake_clock):
        for _ in range(3):
            breaker.record_failure("groq", ProviderServerError(500))

        assert not breaker.is_closed("groq")

        fake_clock.advance(31)
        assert breaker.is_closed("groq")
        assert breaker.get_state("groq")["status"] == "half_open"

    def test_half_open_allows_one_trial(self, breaker, fake_clock):
        for _ in range(3):
            breaker.record_failure("groq", ProviderServerError(500))

        fake_clock.advance(31)
        assert breaker.is_closed("groq")

        # Mark half_open as used
        state = breaker._get("groq")
        state.half_open_used = True
        assert not breaker.is_closed("groq")

    def test_success_closes_from_half_open(self, breaker, fake_clock):
        for _ in range(3):
            breaker.record_failure("groq", ProviderServerError(500))

        fake_clock.advance(31)
        breaker.record_success("groq")

        assert breaker.is_closed("groq")
        assert breaker.get_state("groq")["status"] == "closed"
        assert breaker.get_state("groq")["consecutive_failures"] == 0

    def test_failure_in_half_open_reopens_with_doubled_cooldown(self, breaker, fake_clock):
        for _ in range(3):
            breaker.record_failure("groq", ProviderServerError(500))

        fake_clock.advance(31)
        # Now half_open — fail again
        breaker.record_failure("groq", ProviderTimeoutError("connect"))

        assert not breaker.is_closed("groq")
        # Should need 60s cooldown now (doubled from 30)
        fake_clock.advance(55)
        assert not breaker.is_closed("groq")
        fake_clock.advance(10)
        assert breaker.is_closed("groq")

    def test_rate_limit_does_not_count_as_failure(self, breaker):
        for _ in range(5):
            breaker.record_failure("groq", RateLimitedError())

        assert breaker.is_closed("groq")
        assert breaker.get_state("groq")["consecutive_failures"] == 0

    def test_bad_request_does_not_count_as_failure(self, breaker):
        for _ in range(5):
            breaker.record_failure("groq", BadRequestError())

        assert breaker.is_closed("groq")

    def test_connection_error_counts_as_failure(self, breaker):
        for _ in range(3):
            breaker.record_failure("groq", ProviderConnectionError())

        assert not breaker.is_closed("groq")

    def test_independent_per_provider(self, breaker):
        for _ in range(3):
            breaker.record_failure("groq", ProviderServerError(500))

        assert not breaker.is_closed("groq")
        assert breaker.is_closed("gemini")
