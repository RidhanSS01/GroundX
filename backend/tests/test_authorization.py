"""Roles, guests, admin lock-down, usage endpoint."""
from types import SimpleNamespace

import jwt
import pytest

from app.api.admin import router as admin_router
from app.api.auth import router as auth_router
from app.api.cache import router as cache_router
from app.api.me import router as me_router
from app.auth import repo
from app.auth.tokens import create_access_token

from .auth_helpers import SECRET, World

pytestmark = pytest.mark.asyncio

ADMIN_ROUTES = sorted(
    {(method, route.path) for router in (admin_router, cache_router) for route in router.routes for method in route.methods}
)


@pytest.fixture
def w():
    world = World([auth_router, admin_router, cache_router, me_router])
    world.app.state.registry = SimpleNamespace(routes_to_dict=lambda: {"ok": True})
    return world


async def test_route_list_covers_every_admin_endpoint():
    paths = {path for _, path in ADMIN_ROUTES}
    assert {"/api/admin/providers", "/api/admin/chaos", "/api/admin/reload-config",
            "/api/admin/rebuild-bm25", "/api/cache", "/api/cache/stats"} <= paths
    assert len(ADMIN_ROUTES) >= 9


async def call(w, client, method, path):
    token = client.cookies.get("gx_csrf") or await w.csrf(client)
    return await client.request(method, path, headers={"X-CSRF-Token": token}, json={} if method != "GET" else None)


class TestAdminLockdown:
    @pytest.mark.parametrize("method,path", ADMIN_ROUTES)
    async def test_guest_gets_401(self, w, method, path):
        async with w.client() as c:
            assert (await call(w, c, method, path)).status_code == 401

    @pytest.mark.parametrize("method,path", ADMIN_ROUTES)
    async def test_non_admin_user_gets_403(self, w, method, path):
        c, _ = await w.user_client("user@example.com")
        try:
            assert (await call(w, c, method, path)).status_code == 403
        finally:
            await c.aclose()

    async def test_admin_is_let_through(self, w):
        c, _ = await w.user_client("root@example.com", role="admin", plan="admin")
        try:
            r = await c.get("/api/admin/routing")
            assert r.status_code == 200 and r.json() == {"routing": {"ok": True}}
        finally:
            await c.aclose()

    async def test_role_comes_from_the_database_not_the_token(self, w):
        c, uid = await w.user_client("root@example.com", role="admin", plan="admin")
        try:
            assert (await c.get("/api/admin/routing")).status_code == 200
            w.db.users.docs[0]["role"] = "user"  # demoted; the 15-minute JWT still says admin
            assert (await c.get("/api/admin/routing")).status_code == 403
        finally:
            await c.aclose()

    async def test_a_forged_admin_claim_is_worthless(self, w):
        c, uid = await w.user_client("user@example.com")
        try:
            forged = create_access_token(
                SECRET, user_id=uid, role="admin", plan="admin", now=w.clock(), ttl_s=900,
                issuer="groundx", audience="groundx-api",
            )
            c.cookies.set("gx_access", forged)
            assert (await c.get("/api/admin/routing")).status_code == 403
            wrong_key = jwt.encode(
                {"sub": uid, "role": "admin", "plan": "admin", "iat": int(w.clock()), "exp": int(w.clock()) + 900,
                 "jti": "x", "iss": "groundx", "aud": "groundx-api", "typ": "access"},
                "attacker-key-" + "z" * 40, algorithm="HS256",
            )
            c.cookies.set("gx_access", wrong_key)
            assert (await c.get("/api/admin/routing")).status_code == 401
        finally:
            await c.aclose()

    async def test_disabled_users_lose_access_immediately(self, w):
        c, _ = await w.user_client("root@example.com", role="admin", plan="admin")
        try:
            assert (await c.get("/api/admin/routing")).status_code == 200
            w.db.users.docs[0]["status"] = "disabled"
            assert (await c.get("/api/admin/routing")).status_code == 401
            assert (await c.get("/api/auth/me")).status_code == 401
        finally:
            await c.aclose()

    async def test_a_token_for_a_deleted_user_is_a_guest(self, w):
        c, _ = await w.user_client("gone@example.com")
        try:
            w.db.users.docs.clear()
            assert (await c.get("/api/auth/me")).status_code == 401
        finally:
            await c.aclose()


class TestPromoteToAdmin:
    async def test_promote_existing_user(self, w):
        c, _ = await w.user_client("future@example.com")
        await c.aclose()
        assert await repo.promote_to_admin(w.db, " Future@Example.com ") is True
        user = w.db.users.docs[0]
        assert (user["role"], user["plan"]) == ("admin", "admin")

    async def test_unknown_email(self, w):
        assert await repo.promote_to_admin(w.db, "nobody@example.com") is False


class TestUsageEndpoint:
    async def test_guest_usage(self, w):
        async with w.client() as g:
            r = await g.get("/api/me/usage")
        assert r.status_code == 200
        body = r.json()
        assert body["kind"] == "guest" and body["plan"] == "guest" and body["unlimited"] is False
        assert body["bucket"] == {"tokens": 10.0, "capacity": 10, "refill_per_minute": 2.0}
        assert body["daily"] == {"used": 0, "limit": 30} and body["active_streams"] == 0

    async def test_user_usage_reflects_spending(self, w):
        c, uid = await w.user_client("u@example.com")
        try:
            identity = SimpleNamespace(kind="user", plan="free", subject=f"u:{uid}", user_id=uid)
            adm = await w.limiter.admit(identity, "r1")
            await w.limiter.post_charge(adm, "full_search")
            body = (await c.get("/api/me/usage")).json()
            assert body["plan"] == "free" and body["kind"] == "user"
            assert body["bucket"]["tokens"] == 25.0 and body["daily"]["used"] == 5 and body["active_streams"] == 1
            w.clock.advance(30)  # 6 per minute => +3 tokens, still under the cap of 30
            assert (await c.get("/api/me/usage")).json()["bucket"]["tokens"] == pytest.approx(28.0)
        finally:
            await c.aclose()

    async def test_admin_usage_is_unlimited(self, w):
        c, _ = await w.user_client("root@example.com", role="admin", plan="admin")
        try:
            assert (await c.get("/api/me/usage")).json()["unlimited"] is True
        finally:
            await c.aclose()
