import math

from fastapi import Request
from fastapi.responses import JSONResponse


class RateLimited(Exception):
    def __init__(self, scope: str, retry_after_s: float, limit: int | None = None,
                 remaining: int | None = 0, reset_s: float | None = None):
        self.scope = scope
        self.retry_after_s = max(0.0, retry_after_s)
        self.limit = limit
        self.remaining = remaining
        self.reset_s = reset_s if reset_s is not None else self.retry_after_s


class RateLimitUnavailable(Exception):
    """Redis is unreachable and the policy for this caller is to fail closed."""


def rate_limit_headers(exc: RateLimited) -> dict:
    headers = {"Retry-After": str(max(1, math.ceil(exc.retry_after_s)))}
    if exc.limit is not None:
        headers["X-RateLimit-Limit"] = str(exc.limit)
    if exc.remaining is not None:
        headers["X-RateLimit-Remaining"] = str(max(0, int(exc.remaining)))
    headers["X-RateLimit-Reset"] = str(max(1, math.ceil(exc.reset_s)))
    return headers


async def rate_limited_handler(request: Request, exc: RateLimited) -> JSONResponse:
    return JSONResponse(
        status_code=429,
        content={"error": "rate_limited", "scope": exc.scope, "retry_after_s": round(exc.retry_after_s, 1)},
        headers=rate_limit_headers(exc),
    )


async def rate_limit_unavailable_handler(request: Request, exc: RateLimitUnavailable) -> JSONResponse:
    return JSONResponse(
        status_code=503,
        content={"error": "rate_limit_unavailable", "detail": "Try again shortly."},
        headers={"Retry-After": "5"},
    )
