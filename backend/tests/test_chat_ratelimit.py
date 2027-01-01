"""Rate limiting and identity inside the chat endpoints."""
import asyncio
import json
from types import SimpleNamespace

import fakeredis.aioredis
import pytest
from redis.exceptions import ConnectionError as RedisConnectionError

from app.api import chat as chat_module
from app.api.chat import ChatContext
from app.auth.deps import Identity
from app.ratelimit.limiter import RateLimiter
from app.services.gateway import GatewayError

from .test_query_log import _intent_result, _l3_result, client, drain, harness  # noqa: F401

pytestmark = pytest.mark.asyncio


def no_hyde(state):
    result = _l3_result()
    result.hyde_triggered = False
    state["result"] = result


async def tokens_left(world, identity):
    return (await world.limiter.usage(identity))["bucket"]["tokens"]


def guest_identity(cookie_value):
    return Identity(kind="guest", plan="guest", guest_id=cookie_value)


class TestBurstAndHeaders:
    async def test_guest_hits_the_limit_with_a_clear_429(self, client, harness):
        _, _, state, world = harness
        no_hyde(state)
        for _ in range(2):  # a full answer costs 5 units; capacity is 10
            assert (await client.post("/api/chat", json={"query": "q"})).status_code == 200
            await drain()
        r = await client.post("/api/chat", json={"query": "q"})
        assert r.status_code == 429
        body = r.json()
        assert body["error"] == "rate_limited" and body["scope"] == "burst" and body["retry_after_s"] > 0
        assert int(r.headers["retry-after"]) >= 1
        assert r.headers["x-ratelimit-limit"] == "10" and r.headers["x-ratelimit-remaining"] == "0"
        assert int(r.headers["x-ratelimit-reset"]) >= 1

    async def test_stream_is_rejected_with_429_before_it_starts(self, client, harness):
        _, _, state, world = harness
        no_hyde(state)
        for _ in range(2):
            await client.post("/api/chat", json={"query": "q"})
            await drain()
        r = await client.get("/api/chat/stream", params={"query": "q"})
        assert r.status_code == 429
        assert r.headers["content-type"].startswith("application/json")
        assert "data:" not in r.text and r.json()["scope"] == "burst"

    async def test_cheap_answers_cost_one_unit(self, client, harness):
        _, _, state, world = harness
        state["result"] = _intent_result()
        for _ in range(10):
            assert (await client.post("/api/chat", json={"query": "time complexity of binary search"})).status_code == 200
            await drain()
        assert (await client.post("/api/chat", json={"query": "q"})).status_code == 429

    async def test_cost_is_charged_by_the_layer_that_answered(self, client, harness):
        _, db, state, world = harness
        no_hyde(state)
        await client.post("/api/chat", json={"query": "q"})
        await drain()
        guest = guest_identity(db.query_log.docs[0]["guest_id"])
        assert await tokens_left(world, guest) == pytest.approx(5)   # 1 at admission + 4 after the answer
        assert (await world.limiter.usage(guest))["daily"]["used"] == 5

    async def test_hyde_adds_two_more_units(self, client, harness):
        _, db, state, world = harness
        state["result"] = _l3_result()  # hyde_triggered=True
        await client.post("/api/chat", json={"query": "q"})
        await drain()
        guest = guest_identity(db.query_log.docs[0]["guest_id"])
        assert (await world.limiter.usage(guest))["daily"]["used"] == 7

    async def test_a_cache_hit_costs_one(self, client, harness, monkeypatch):
        _, db, state, world = harness

        async def hit(*a, **k):
            return {"response_text": "cached", "sources": [], "model_used": "m"}

        monkeypatch.setattr(chat_module, "find_cached_response", hit)
        await client.post("/api/chat", json={"query": "q"})
        await drain()
        guest = guest_identity(db.query_log.docs[0]["guest_id"])
        assert (await world.limiter.usage(guest))["daily"]["used"] == 1

    async def test_bad_input_is_rejected_before_it_costs_anything(self, client, harness):
        _, db, state, world = harness
        world.app.state.ambiguity_config = SimpleNamespace(disambiguators={"dsa": []})
        r = await client.post("/api/chat", json={"query": "q", "domains": ["nope"]})
        assert r.status_code == 422
        assert await world.redis.keys("rl:*") == []


class TestSlots:
    async def test_the_slot_is_free_again_after_a_normal_answer(self, client, harness):
        _, _, state, world = harness
        state["result"] = _intent_result()
        for _ in range(3):
            assert (await client.post("/api/chat", json={"query": "q"})).status_code == 200
            await drain()

    async def test_a_second_concurrent_request_is_rejected(self, client, harness):
        _, db, state, world = harness
        state["result"] = _intent_result()
        await client.post("/api/chat", json={"query": "q"})
        await drain()
        guest = guest_identity(db.query_log.docs[0]["guest_id"])
        await world.limiter.admit(guest, "still-streaming")  # another request holds the guest's one slot
        r = await client.post("/api/chat", json={"query": "q"})
        assert r.status_code == 429 and r.json()["scope"] == "concurrency"

    async def test_the_slot_is_released_when_the_gateway_fails(self, client, harness, monkeypatch):
        _, db, state, world = harness
        no_hyde(state)

        async def broken(**kwargs):
            raise GatewayError("all models failed")

        monkeypatch.setattr(chat_module, "gateway_complete", broken)
        client.cookies.set("gx_guest", "c" * 32)
        assert (await client.post("/api/chat", json={"query": "q"})).status_code == 503
        await drain()
        assert (await client.post("/api/chat", json={"query": "q"})).status_code == 503  # not 429 concurrency
        await drain()
        usage = await world.limiter.usage(guest_identity("c" * 32))
        assert usage["active_streams"] == 0
        assert usage["daily"]["used"] == 2  # only the admission minimum; no full-answer charge for a failure

    async def test_a_stream_that_fails_before_starting_releases_the_slot(self, client, harness, monkeypatch):
        _, _, state, world = harness
        no_hyde(state)

        async def broken(**kwargs):
            raise GatewayError("all models failed")

        monkeypatch.setattr(chat_module, "gateway_stream", broken)
        client.cookies.set("gx_guest", "d" * 32)
        assert (await client.get("/api/chat/stream", params={"query": "q"})).status_code == 503
        await drain()
        usage = await world.limiter.usage(guest_identity("d" * 32))
        assert usage["active_streams"] == 0 and usage["daily"]["used"] == 1

    async def test_a_dropped_client_still_releases_and_charges(self, harness):
        _, _, _, world = harness
        user = Identity(kind="user", plan="free", user={"_id": "u1", "role": "user", "plan": "free"})
        request = SimpleNamespace(app=world.app, client=SimpleNamespace(host="203.0.113.9"))
        ctx = ChatContext(request, user, "req-1")
        await ctx.admit()
        assert (await world.limiter.usage(user))["active_streams"] == 1

        async def events():
            yield "data: one\n\n"
            await asyncio.sleep(3600)
            yield "data: never\n\n"

        response = ctx.stream(events(), "full_search")
        iterator = response.body_iterator
        assert await iterator.__anext__() == "data: one\n\n"
        await iterator.aclose()  # what happens when the client goes away
        await drain()
        usage = await world.limiter.usage(user)
        assert usage["active_streams"] == 0 and usage["daily"]["used"] == 5

    async def test_a_stream_that_ends_normally_releases_and_charges(self, harness):
        _, _, _, world = harness
        user = Identity(kind="user", plan="free", user={"_id": "u2", "role": "user", "plan": "free"})
        request = SimpleNamespace(app=world.app, client=SimpleNamespace(host="203.0.113.9"))
        ctx = ChatContext(request, user, "req-2")
        await ctx.admit()

        async def events():
            yield "data: one\n\n"

        async for _ in ctx.stream(events(), "full_search", hyde=True).body_iterator:
            pass
        await drain()
        usage = await world.limiter.usage(user)
        assert usage["active_streams"] == 0 and usage["daily"]["used"] == 7


class TestIdentityInTheLog:
    async def test_guest_gets_a_cookie_and_rows_carry_guest_id(self, harness):
        _, db, state, world = harness
        state["result"] = _intent_result()
        async with world.client() as c:
            first = await c.get("/api/auth/csrf")  # first contact issues the identity
            cookie = next(h for h in first.headers.get_list("set-cookie") if h.startswith("gx_guest=")).lower()
            assert "httponly" in cookie and "max-age=31536000" in cookie and "samesite=lax" in cookie
            guest_id = c.cookies.get("gx_guest")
            c.headers["X-CSRF-Token"] = c.cookies.get("gx_csrf")
            r = await c.post("/api/chat", json={"query": "q"})
            assert "gx_guest=" not in " ".join(r.headers.get_list("set-cookie"))  # not re-issued
            await drain()
            await c.post("/api/chat", json={"query": "q2"})
            await drain()
        assert [row["guest_id"] for row in db.query_log.docs] == [guest_id, guest_id]
        assert all(row["user_id"] is None for row in db.query_log.docs)

    async def test_stream_response_uses_the_same_guest_identity(self, harness):
        _, db, state, world = harness
        state["result"] = _intent_result()
        async with world.client() as c:
            await c.get("/api/auth/csrf")
            guest_id = c.cookies.get("gx_guest")
            r = await c.get("/api/chat/stream", params={"query": "q"})
            assert r.status_code == 200
            await drain()
        assert db.query_log.docs[0]["guest_id"] == guest_id

    async def test_signed_in_rows_carry_user_id_and_use_the_free_plan(self, harness):
        _, db, state, world = harness
        state["result"] = _intent_result()
        user_client, uid = await world.user_client("u@example.com")
        r = await world.post(user_client, "/api/chat", {"query": "q"})
        assert r.status_code == 200 and "gx_guest" not in r.headers.get("set-cookie", "")
        await drain()
        row = db.query_log.docs[-1]
        assert row["user_id"] == uid and row["guest_id"] is None

    async def test_tampered_guest_cookie_is_replaced(self, client, harness):
        _, db, state, _ = harness
        state["result"] = _intent_result()
        client.cookies.set("gx_guest", "not-a-valid-id")
        r = await client.post("/api/chat", json={"query": "q"})
        assert "gx_guest=" in " ".join(r.headers.get_list("set-cookie"))


class TestPlansAtTheEndpoint:
    async def test_admin_is_never_limited(self, harness):
        _, _, state, world = harness
        state["result"] = _l3_result()
        admin, _ = await world.user_client("root@example.com", role="admin", plan="admin")
        for _ in range(40):
            assert (await world.post(admin, "/api/chat", {"query": "q"})).status_code == 200
        await drain()
        assert await world.redis.keys("rl:bucket:*") == []

    async def test_free_plan_is_more_generous_than_guest(self, harness):
        _, _, state, world = harness
        no_hyde(state)
        user_client, _ = await world.user_client("free@example.com")
        for _ in range(6):  # 6 x 5 = 30 units: the free bucket
            assert (await world.post(user_client, "/api/chat", {"query": "q"})).status_code == 200
            await drain()
        assert (await world.post(user_client, "/api/chat", {"query": "q"})).status_code == 429


class BrokenRedis:
    def __getattr__(self, name):
        async def boom(*a, **k):
            raise RedisConnectionError("down")
        return boom


class TestRedisDown:
    async def test_guests_get_503_and_users_are_let_through(self, harness):
        _, _, state, world = harness
        state["result"] = _intent_result()
        user_client, _ = await world.user_client("u@example.com")
        world.app.state.limiter = RateLimiter(BrokenRedis(), world.plans, clock=world.clock)
        ok = await world.post(user_client, "/api/chat", {"query": "q"})
        assert ok.status_code == 200
        async with world.client() as guest:
            await world.csrf(guest)
            r = await guest.post("/api/chat", json={"query": "q"}, headers={"X-CSRF-Token": guest.cookies.get("gx_csrf")})
        assert r.status_code == 503 and r.json()["error"] == "rate_limit_unavailable"
        assert world.app.state.limiter.fail_open_count == 1
