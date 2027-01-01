"""One place that wires auth/rate-limit state and middleware, shared by main.py and the tests."""
import logging
import time

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.auth.csrf import CSRFMiddleware
from app.auth.email import ConsoleEmailSender
from app.auth.guest import GuestCookieMiddleware
from app.auth.tokens import resolve_jwt_secret
from app.core.client_ip import parse_trusted
from app.ratelimit.edge import EdgeLimiter
from app.ratelimit.errors import (
    RateLimited, RateLimitUnavailable, rate_limit_unavailable_handler, rate_limited_handler,
)

logger = logging.getLogger(__name__)


def cors_origins(settings) -> list[str]:
    origins = [o.strip() for o in settings.CORS_ORIGINS.split(",") if o.strip()]
    if "*" in origins:
        # Credentialed requests with a wildcard origin are rejected by browsers and unsafe anyway.
        raise RuntimeError("CORS_ORIGINS must list explicit origins, never '*'")
    return origins


def configure_security(app: FastAPI, settings) -> None:
    """Middleware and error handlers. Call before the app starts serving."""
    app.add_exception_handler(RateLimited, rate_limited_handler)
    app.add_exception_handler(RateLimitUnavailable, rate_limit_unavailable_handler)
    # Added first = inner. CORS is added last so it wraps CSRF and a 403 still carries CORS headers.
    app.add_middleware(CSRFMiddleware, cookie_name=settings.COOKIE_CSRF)
    app.add_middleware(
        GuestCookieMiddleware, cookie_name=settings.COOKIE_GUEST,
        access_cookie=settings.COOKIE_ACCESS, secure=settings.COOKIE_SECURE,
    )
    app.add_middleware(
        CORSMiddleware,
        allow_origins=cors_origins(settings),
        allow_credentials=True,
        allow_methods=["GET", "POST", "PUT", "PATCH", "DELETE", "OPTIONS"],
        allow_headers=["Content-Type", "X-CSRF-Token"],
        # Without Content-Disposition a cross-origin page cannot read a download's filename.
        expose_headers=[
            "Retry-After", "X-RateLimit-Limit", "X-RateLimit-Remaining", "X-RateLimit-Reset",
            "Content-Disposition", "X-Candidate-Count",
        ],
    )


def init_auth_state(app: FastAPI, *, settings, db, redis, clock=time.time, email_sender=None, jwt_secret: str | None = None) -> None:
    app.state.settings = settings
    app.state.mongodb = db
    app.state.redis = redis
    app.state.clock = clock
    app.state.jwt_secret = jwt_secret or resolve_jwt_secret(settings.JWT_SECRET, settings.ENV, logger.warning)
    app.state.email_sender = email_sender or ConsoleEmailSender(settings.ENV)
    app.state.trusted_proxies = parse_trusted(settings.TRUSTED_PROXIES)
    app.state.edge_limiter = EdgeLimiter(redis, clock)
