"""Double-submit CSRF protection.

Every POST/PUT/PATCH/DELETE under /api must send X-CSRF-Token equal to the gx_csrf cookie.
This includes login and signup (login CSRF). GET/HEAD/OPTIONS never change state, so they pass.
Implemented as a pure ASGI middleware (not BaseHTTPMiddleware) so SSE responses stream untouched.
"""
import hmac
import json
from http.cookies import SimpleCookie

UNSAFE_METHODS = {"POST", "PUT", "PATCH", "DELETE"}


def _cookie(headers: list[tuple[bytes, bytes]], name: str) -> str | None:
    for key, value in headers:
        if key == b"cookie":
            jar = SimpleCookie()
            try:
                jar.load(value.decode("latin-1"))
            except Exception:
                return None
            if name in jar:
                return jar[name].value
    return None


def _header(headers: list[tuple[bytes, bytes]], name: bytes) -> str | None:
    for key, value in headers:
        if key == name:
            return value.decode("latin-1")
    return None


class CSRFMiddleware:
    def __init__(self, app, cookie_name: str = "gx_csrf", header_name: str = "x-csrf-token"):
        self.app = app
        self.cookie_name = cookie_name
        self.header_name = header_name.lower().encode()

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http" or scope["method"] not in UNSAFE_METHODS:
            return await self.app(scope, receive, send)

        headers = scope.get("headers", [])
        cookie = _cookie(headers, self.cookie_name)
        sent = _header(headers, self.header_name)
        if cookie and sent and hmac.compare_digest(cookie.encode(), sent.encode()):
            return await self.app(scope, receive, send)

        body = json.dumps({"detail": "CSRF token missing or invalid", "error": "csrf"}).encode()
        await send({
            "type": "http.response.start", "status": 403,
            "headers": [(b"content-type", b"application/json"), (b"content-length", str(len(body)).encode())],
        })
        await send({"type": "http.response.body", "body": body})
