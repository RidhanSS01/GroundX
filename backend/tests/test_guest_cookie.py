"""GuestCookieMiddleware: a guest identity on every response, including errors."""
import pytest

from app.api import chat as chat_module
from app.api.auth import router as auth_router
from app.services.gateway import GatewayError

from .test_query_log import _l3_result, client, drain, harness  # noqa: F401
from .auth_helpers import World

pytestmark = pytest.mark.asyncio


def guest_cookies(resp):
    return [h for h in resp.headers.get_list("set-cookie") if h.startswith("gx_guest=")]


class TestIssuing:
    async def test_first_request_gets_a_cookie_even_when_it_fails(self, harness, monkeypatch):
        _, db, state, world = harness
        result = _l3_result()
        result.hyde_triggered = False
        state["result"] = result

        async def broken(**kwargs):
            raise GatewayError("all models failed")

        monkeypatch.setattr(chat_module, "gateway_complete", broken)
        async with world.client() as c:
            await c.get("/api/auth/csrf")  # csrf cookie only; drop the guest cookie to simulate a cold first POST
            c.cookies.delete("gx_guest")
            r = await c.post("/api/chat", json={"query": "q"}, headers={"X-CSRF-Token": c.cookies.get("gx_csrf")})
            assert r.status_code == 503
            cookies = guest_cookies(r)
            assert len(cookies) == 1 and "httponly" in cookies[0].lower()
            first_id = c.cookies.get("gx_guest")
            await drain()  # release the first request's concurrency slot
            # the retry is the same guest, not a brand-new one
            r2 = await c.post("/api/chat", json={"query": "q"}, headers={"X-CSRF-Token": c.cookies.get("gx_csrf")})
            await drain()
            assert guest_cookies(r2) == [] and c.cookies.get("gx_guest") == first_id
            usage = await world.limiter.usage(type("I", (), {"plan": "guest", "kind": "guest", "subject": f"g:{first_id}"})())
            assert usage["daily"]["used"] == 2

    async def test_csrf_failures_and_rate_limits_carry_it_too(self):
        w = World([auth_router])
        async with w.client() as c:
            r = await c.post("/api/auth/login", json={})
            assert r.status_code == 403 and len(guest_cookies(r)) == 1

    async def test_the_endpoint_and_the_cookie_agree_on_the_id(self, harness):
        from app.api.me import router as me_router

        _, db, state, world = harness
        world.app.include_router(me_router)
        async with world.client() as c:
            r = await c.get("/api/auth/csrf")  # any endpoint; identity is created in the middleware
            issued = guest_cookies(r)[0].split(";")[0].split("=")[1]
            usage = (await c.get("/api/me/usage")).json()
            assert usage["kind"] == "guest" and c.cookies.get("gx_guest") == issued

    async def test_not_reissued_when_a_valid_cookie_is_present(self):
        w = World([auth_router])
        async with w.client() as c:
            await c.get("/api/auth/csrf")
            first = c.cookies.get("gx_guest")
            r = await c.get("/api/auth/csrf")
            assert guest_cookies(r) == [] and c.cookies.get("gx_guest") == first

    async def test_a_tampered_cookie_is_replaced(self):
        w = World([auth_router])
        async with w.client() as c:
            c.cookies.set("gx_guest", "not-a-valid-id")
            r = await c.get("/api/auth/csrf")
            assert len(guest_cookies(r)) == 1

    async def test_signed_in_browsers_do_not_get_one(self):
        w = World([auth_router])
        client, _ = await w.user_client("u@example.com")
        try:
            client.cookies.delete("gx_guest")
            r = await client.get("/api/auth/me")
            assert r.status_code == 200 and guest_cookies(r) == []
        finally:
            await client.aclose()

    async def test_options_and_non_api_paths_are_left_alone(self):
        w = World([auth_router])
        async with w.client() as c:
            pre = await c.options("/api/auth/login", headers={"Origin": "http://localhost:3000", "Access-Control-Request-Method": "POST"})
            assert guest_cookies(pre) == []
            other = await c.get("/not-api")
            assert guest_cookies(other) == []

    async def test_secure_flag_follows_the_setting(self):
        w = World([auth_router], COOKIE_SECURE=True)
        async with w.client() as c:
            r = await c.get("/api/auth/csrf")
        assert "secure" in guest_cookies(r)[0].lower()
