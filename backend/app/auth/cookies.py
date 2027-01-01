"""Auth cookies. Names, lifetimes and the Secure flag come from settings."""
import secrets

from fastapi import Response

REFRESH_COOKIE_PATH = "/api/auth"
GUEST_COOKIE_MAX_AGE = 365 * 24 * 3600


def _common(settings) -> dict:
    return {"secure": settings.COOKIE_SECURE, "samesite": "lax"}


def new_csrf_token() -> str:
    return secrets.token_urlsafe(32)


def set_csrf_cookie(response: Response, settings, token: str | None = None) -> str:
    token = token or new_csrf_token()
    # Not httpOnly on purpose: the page's JS reads it and echoes it in X-CSRF-Token (double submit).
    response.set_cookie(
        settings.COOKIE_CSRF, token, max_age=settings.REFRESH_TOKEN_TTL_S,
        path="/", httponly=False, **_common(settings),
    )
    return token


def set_session_cookies(response: Response, settings, access: str, refresh: str, refresh_max_age: int) -> None:
    # JS cannot read the access token, so XSS cannot steal it; the browser sends it on fetch/SSE.
    response.set_cookie(
        settings.COOKIE_ACCESS, access, max_age=settings.ACCESS_TOKEN_TTL_S,
        path="/", httponly=True, **_common(settings),
    )
    # Scoped to /api/auth so the long-lived token only travels to the endpoints that use it.
    response.set_cookie(
        settings.COOKIE_REFRESH, refresh, max_age=max(1, refresh_max_age),
        path=REFRESH_COOKIE_PATH, httponly=True, **_common(settings),
    )


def clear_session_cookies(response: Response, settings) -> None:
    response.delete_cookie(settings.COOKIE_ACCESS, path="/", httponly=True, **_common(settings))
    response.delete_cookie(settings.COOKIE_REFRESH, path=REFRESH_COOKIE_PATH, httponly=True, **_common(settings))


def set_guest_cookie(response: Response, settings, guest_id: str) -> None:
    response.set_cookie(
        settings.COOKIE_GUEST, guest_id, max_age=GUEST_COOKIE_MAX_AGE,
        path="/", httponly=True, **_common(settings),
    )
