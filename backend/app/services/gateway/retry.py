"""Retries with exponential backoff + full jitter.

Full jitter: delay = random.uniform(0, min(cap, base * 2^attempt))

Why full jitter over equal jitter or decorrelated jitter: it provides the
widest spread of retry times, minimizing the chance of correlated retries
from multiple callers (thundering herd). The tradeoff is slightly higher
average delay, but at our volumes (free-tier) this is negligible.

Rules:
- Retry the SAME model at most once
- Only retry: ProviderServerError, ProviderTimeoutError(connect),
  ProviderConnectionError
- RateLimitedError with retry_after ≤ 2s and budget allows: wait + retry once
- Permanent errors (AuthError, BadRequestError, ContextLengthError): never retry
"""
import asyncio
import random

from app.adapters.errors import (
    AuthError,
    BadRequestError,
    ContextLengthError,
    ModelNotFoundError,
    ProviderConnectionError,
    ProviderServerError,
    ProviderTimeoutError,
    RateLimitedError,
)

RETRYABLE = (ProviderServerError, ProviderTimeoutError, ProviderConnectionError)
PERMANENT = (AuthError, BadRequestError, ContextLengthError, ModelNotFoundError)


def is_retryable(error: Exception) -> bool:
    if isinstance(error, ProviderTimeoutError) and error.phase == "total":
        return False
    return isinstance(error, RETRYABLE)


def is_permanent(error: Exception) -> bool:
    return isinstance(error, PERMANENT)


def compute_delay(attempt: int, base_s: float = 0.5, cap_s: float = 4.0) -> float:
    max_delay = min(cap_s, base_s * (2 ** attempt))
    return random.uniform(0, max_delay)


async def retry_once(
    error: Exception,
    attempt: int,
    remaining_budget_s: float,
    base_s: float = 0.5,
    cap_s: float = 4.0,
) -> bool:
    """Decide whether to retry and sleep if so. Returns True if we should retry."""
    if attempt > 0:
        return False

    if isinstance(error, RateLimitedError):
        if error.retry_after_s and error.retry_after_s <= 2.0:
            if remaining_budget_s > error.retry_after_s + 2.0:
                await asyncio.sleep(error.retry_after_s)
                return True
        return False

    if not is_retryable(error):
        return False

    delay = compute_delay(attempt, base_s, cap_s)
    if remaining_budget_s < delay + 2.0:
        return False

    await asyncio.sleep(delay)
    return True
