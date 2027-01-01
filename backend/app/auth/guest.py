"""Guest identity cookie, set by middleware so it also reaches error responses.

A dependency cannot add headers to a response that becomes an error (HTTPException) or that an
endpoint builds itself (StreamingResponse), so a guest whose first request failed (a 503, a 429)
used to get no identity and the retry looked like a brand-new guest. Doing it here covers every
response. The id is also handed to the request (scope["gx_guest_id"]) so the endpoint and the
cookie always agree.
"""
import re
import uuid
from http.cookies import SimpleCookie

from app.auth.cookies import GUEST_COOKIE_MAX_AGE

_GUEST_RE = re.compile(r"^[0-9a-f]{32}$")


def _cookies(headers) -> dict[str, str]:
    jar = SimpleCookie()
    for key, value in headers:
        if key == b"cookie":
            try:
                jar.load(value.decode("latin-1"))
            except Exception:
                pass
    return {k: m.value for k, m in jar.items()}


class GuestCookieMiddleware:
    def __init__(self, app, cookie_name: str = "gx_guest", access_cookie: str = "gx_access", secure: bool = False):
        self.app = app
        self.cookie_name = cookie_name
        self.access_cookie = access_cookie
        self.secure = secure

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http" or not scope["path"].startswith("/api/") or scope["method"] == "OPTIONS":
            return await self.app(scope, receive, send)

        cookies = _cookies(scope.get("headers", []))
        if _GUEST_RE.match(cookies.get(self.cookie_name, "")) or self.access_cookie in cookies:
            return await self.app(scope, receive, send)

        guest_id = uuid.uuid4().hex
        scope["gx_guest_id"] = guest_id
        cookie = (
            f"{self.cookie_name}={guest_id}; Max-Age={GUEST_COOKIE_MAX_AGE}; Path=/; HttpOnly; SameSite=lax"
            + ("; Secure" if self.secure else "")
        )

        async def send_with_cookie(message):
            if message["type"] == "http.response.start":
                message = {**message, "headers": [*message.get("headers", []), (b"set-cookie", cookie.encode())]}
            await send(message)

        await self.app(scope, receive, send_with_cookie)
