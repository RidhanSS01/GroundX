import pytest

from app.adapters.errors import (
    AuthError,
    BadRequestError,
    ContextLengthError,
    ProviderConnectionError,
    ProviderServerError,
    ProviderTimeoutError,
    RateLimitedError,
)
from app.services.gateway.retry import compute_delay, is_permanent, is_retryable


class TestIsRetryable:
    def test_server_error_retryable(self):
        assert is_retryable(ProviderServerError(500))

    def test_connect_timeout_retryable(self):
        assert is_retryable(ProviderTimeoutError("connect"))

    def test_total_timeout_not_retryable(self):
        assert not is_retryable(ProviderTimeoutError("total"))

    def test_connection_error_retryable(self):
        assert is_retryable(ProviderConnectionError())

    def test_auth_error_not_retryable(self):
        assert not is_retryable(AuthError())

    def test_bad_request_not_retryable(self):
        assert not is_retryable(BadRequestError())

    def test_rate_limited_not_retryable(self):
        assert not is_retryable(RateLimitedError())


class TestIsPermanent:
    def test_auth_permanent(self):
        assert is_permanent(AuthError())

    def test_bad_request_permanent(self):
        assert is_permanent(BadRequestError())

    def test_context_length_permanent(self):
        assert is_permanent(ContextLengthError())

    def test_server_error_not_permanent(self):
        assert not is_permanent(ProviderServerError(500))

    def test_rate_limit_not_permanent(self):
        assert not is_permanent(RateLimitedError())


class TestComputeDelay:
    def test_delay_within_bounds(self):
        for attempt in range(5):
            for _ in range(100):
                delay = compute_delay(attempt, base_s=0.5, cap_s=4.0)
                assert 0 <= delay <= 4.0

    def test_attempt_0_max_is_base(self):
        for _ in range(100):
            delay = compute_delay(0, base_s=0.5, cap_s=4.0)
            assert delay <= 0.5

    def test_attempt_3_capped(self):
        for _ in range(100):
            delay = compute_delay(3, base_s=0.5, cap_s=4.0)
            assert delay <= 4.0
