"""Edge limits on auth endpoints and trusted-proxy client IP handling."""
from types import SimpleNamespace

import pytest

from app.api.auth import router as auth_router
from app.core.client_ip import client_ip, parse_trusted

from .auth_helpers import PASSWORD, World

pytestmark = pytest.mark.asyncio


def fake_request(peer, forwarded=None):
    headers = {"x-forwarded-for": forwarded} if forwarded else {}
    return SimpleNamespace(client=SimpleNamespace(host=peer), headers=headers)


class TestClientIp:
    async def test_header_is_ignored_when_no_proxy_is_trusted(self):
        assert client_ip(fake_request("203.0.113.9", "1.2.3.4"), []) == "203.0.113.9"

    async def test_header_is_ignored_from_an_untrusted_peer(self):
        trusted = parse_trusted("10.0.0.0/8")
        assert client_ip(fake_request("203.0.113.9", "1.2.3.4"), trusted) == "203.0.113.9"

    async def test_header_is_used_from_a_trusted_proxy(self):
        trusted = parse_trusted("10.0.0.5")
        assert client_ip(fake_request("10.0.0.5", "198.51.100.7"), trusted) == "198.51.100.7"

    async def test_chain_is_walked_from_the_right_past_our_own_proxies(self):
        trusted = parse_trusted("10.0.0.0/8")
        # the client claimed 1.1.1.1 itself; our edge appended the address it actually saw
        assert client_ip(fake_request("10.0.0.5", "1.1.1.1, 198.51.100.7, 10.0.0.9"), trusted) == "198.51.100.7"

    async def test_trusted_peer_without_header_falls_back_to_the_peer(self):
        assert client_ip(fake_request("10.0.0.5"), parse_trusted("10.0.0.5")) == "10.0.0.5"

    async def test_garbage_peer_is_not_trusted(self):
        assert client_ip(fake_request("not-an-ip", "1.2.3.4"), parse_trusted("10.0.0.0/8")) == "not-an-ip"

    async def test_empty_setting_means_no_proxies(self):
        assert parse_trusted("") == [] and parse_trusted(" , ") == []


async def login(w, c, email="a@example.com", password="wrong password!!"):
    return await w.post(c, "/api/auth/login", {"email": email, "password": password})


class TestLoginLimits:
    async def test_five_attempts_per_email_then_429(self):
        w = World([auth_router])
        async with w.client() as c:
            for _ in range(5):
                assert (await login(w, c)).status_code == 401
            r = await login(w, c)
        assert r.status_code == 429 and r.json()["scope"] == "edge"
        assert int(r.headers["retry-after"]) > 0 and "x-ratelimit-reset" in r.headers

    async def test_limit_counts_attempts_not_just_failures_and_covers_unknown_emails(self):
        w = World([auth_router])
        async with w.client() as c:
            for _ in range(5):
                await login(w, c, email="ghost@example.com")
            assert (await login(w, c, email="ghost@example.com")).status_code == 429
            assert (await login(w, c, email="other@example.com")).status_code == 401

    async def test_window_is_fifteen_minutes(self):
        w = World([auth_router])
        async with w.client() as c:
            for _ in range(5):
                await login(w, c)
            w.clock.advance(15 * 60 + 1)
            assert (await login(w, c)).status_code == 401

    async def test_twenty_attempts_per_ip_across_emails(self):
        w = World([auth_router])
        async with w.client() as c:
            for i in range(20):
                assert (await login(w, c, email=f"user{i}@example.com")).status_code == 401
            assert (await login(w, c, email="user99@example.com")).status_code == 429

    async def test_a_forged_forwarded_header_does_not_dodge_the_ip_limit(self):
        w = World([auth_router])  # TRUSTED_PROXIES is empty by default
        async with w.client() as c:
            for i in range(20):
                await w.post(c, "/api/auth/login", {"email": f"u{i}@example.com", "password": "wrong password!!"},
                             headers={"X-Forwarded-For": f"9.9.9.{i}"})
            r = await w.post(c, "/api/auth/login", {"email": "x@example.com", "password": "wrong password!!"},
                             headers={"X-Forwarded-For": "8.8.8.8"})
        assert r.status_code == 429

    async def test_behind_a_trusted_proxy_each_real_client_has_its_own_budget(self):
        w = World([auth_router], TRUSTED_PROXIES="10.0.0.0/8")
        async with w.client(peer=("10.0.0.5", 1)) as c:
            for i in range(20):
                await w.post(c, "/api/auth/login", {"email": f"u{i}@example.com", "password": "wrong password!!"},
                             headers={"X-Forwarded-For": "198.51.100.1"})
            blocked = await w.post(c, "/api/auth/login", {"email": "x@example.com", "password": "wrong password!!"},
                                   headers={"X-Forwarded-For": "198.51.100.1"})
            other = await w.post(c, "/api/auth/login", {"email": "x@example.com", "password": "wrong password!!"},
                                 headers={"X-Forwarded-For": "198.51.100.2"})
        assert blocked.status_code == 429 and other.status_code == 401


class TestSignupAndResetLimits:
    async def test_five_signups_per_hour_per_ip(self):
        w = World([auth_router])
        async with w.client() as c:
            for i in range(5):
                assert (await w.signup(c, email=f"user{i}@example.com")).status_code == 201
            r = await w.signup(c, email="user5@example.com")
            assert r.status_code == 429
            w.clock.advance(3601)
            assert (await w.signup(c, email="user6@example.com")).status_code == 201

    async def test_three_reset_requests_per_hour_per_email(self):
        w = World([auth_router])
        async with w.client() as c:
            for _ in range(3):
                assert (await w.post(c, "/api/auth/password-reset/request", {"email": "a@example.com"})).status_code == 202
            assert (await w.post(c, "/api/auth/password-reset/request", {"email": "a@example.com"})).status_code == 429
            assert (await w.post(c, "/api/auth/password-reset/request", {"email": "b@example.com"})).status_code == 202


class TestFailClosed:
    async def test_login_is_503_when_the_limiter_store_is_down(self):
        from redis.exceptions import ConnectionError as RedisConnectionError

        class Broken:
            def __getattr__(self, name):
                async def boom(*a, **k):
                    raise RedisConnectionError("down")
                return boom

        w = World([auth_router])
        w.app.state.edge_limiter.redis = Broken()
        w.app.state.edge_limiter._sha = None
        async with w.client() as c:
            r = await login(w, c, password=PASSWORD)
        assert r.status_code == 503 and r.json()["error"] == "rate_limit_unavailable"
