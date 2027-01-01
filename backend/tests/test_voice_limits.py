"""Voice limits: concurrent session slots (leak-proof) and the daily voice-seconds allowance."""
import pytest

from app.auth.deps import Identity
from app.ratelimit.errors import RateLimited, RateLimitUnavailable
from app.ratelimit.stats import read_stats

from .auth_helpers import World

pytestmark = pytest.mark.asyncio

GUEST = Identity(kind="guest", plan="guest", guest_id="a" * 32)
USER = Identity(kind="user", plan="free", user={"_id": "u1", "plan": "free"})
ADMIN = Identity(kind="user", plan="admin", user={"_id": "ad", "plan": "admin", "role": "admin"})


@pytest.fixture
def w():
    return World([])


class BrokenRedis:
    def __getattr__(self, name):
        async def boom(*a, **k):
            raise ConnectionError("redis down")
        return boom


class TestSessionSlots:
    async def test_one_session_at_a_time_and_a_release_frees_the_slot(self, w):
        assert await w.limiter.acquire_voice_session(USER, "s1", 1, 960)
        assert not await w.limiter.acquire_voice_session(USER, "s2", 1, 960)
        await w.limiter.release_voice_session(USER, "s1")
        assert await w.limiter.acquire_voice_session(USER, "s2", 1, 960)

    async def test_two_sessions_are_allowed_when_the_limit_is_two(self, w):
        assert await w.limiter.acquire_voice_session(USER, "s1", 2, 960)
        assert await w.limiter.acquire_voice_session(USER, "s2", 2, 960)
        assert not await w.limiter.acquire_voice_session(USER, "s3", 2, 960)

    async def test_slots_are_per_person(self, w):
        assert await w.limiter.acquire_voice_session(USER, "s1", 1, 960)
        assert await w.limiter.acquire_voice_session(GUEST, "s2", 1, 960)

    async def test_a_session_that_vanished_without_releasing_is_forgotten_after_the_stale_time(self, w):
        assert await w.limiter.acquire_voice_session(USER, "ghost", 1, 960)
        w.clock.advance(959)
        assert not await w.limiter.acquire_voice_session(USER, "new", 1, 960)
        w.clock.advance(2)
        assert await w.limiter.acquire_voice_session(USER, "new", 1, 960)

    async def test_a_denied_session_is_counted_in_the_admin_rate_limit_stats(self, w):
        await w.limiter.acquire_voice_session(USER, "s1", 1, 960)
        await w.limiter.acquire_voice_session(USER, "s2", 1, 960)
        stats = await read_stats(w.redis, 1, w.clock())
        assert stats["totals"]["voice"] == 1

    async def test_redis_down_rejects_guests_and_lets_signed_in_users_through(self, w):
        w.limiter.redis = BrokenRedis()
        with pytest.raises(RateLimitUnavailable):
            await w.limiter.acquire_voice_session(GUEST, "g", 1, 960)
        assert await w.limiter.acquire_voice_session(USER, "u", 1, 960) is True
        assert w.limiter.fail_open_count == 1

    async def test_release_never_raises(self, w):
        w.limiter.redis = BrokenRedis()
        await w.limiter.release_voice_session(USER, "x")


class TestVoiceSeconds:
    async def test_under_the_allowance_is_fine_and_at_it_is_refused_with_the_time_to_midnight(self, w):
        await w.limiter.check_voice_seconds(GUEST)
        await w.limiter.add_voice_seconds(GUEST, 59.5)
        await w.limiter.check_voice_seconds(GUEST)                      # 59.5 of 60
        await w.limiter.add_voice_seconds(GUEST, 1.0)
        with pytest.raises(RateLimited) as err:
            await w.limiter.check_voice_seconds(GUEST)
        assert err.value.scope == "voice" and err.value.limit == 60
        assert 0 < err.value.retry_after_s <= 86400
        assert err.value.retry_after_s == pytest.approx(86400 - (w.clock() % 86400), abs=1)

    async def test_free_users_get_fifteen_minutes(self, w):
        await w.limiter.add_voice_seconds(USER, 899)
        await w.limiter.check_voice_seconds(USER)
        await w.limiter.add_voice_seconds(USER, 2)
        with pytest.raises(RateLimited):
            await w.limiter.check_voice_seconds(USER)

    async def test_admins_are_unlimited_and_nothing_is_recorded_for_them(self, w):
        await w.limiter.add_voice_seconds(ADMIN, 100000)
        await w.limiter.check_voice_seconds(ADMIN)
        assert await w.limiter.voice_seconds_used(ADMIN) == 0

    async def test_the_allowance_resets_with_the_next_utc_day(self, w):
        await w.limiter.add_voice_seconds(GUEST, 61)
        with pytest.raises(RateLimited):
            await w.limiter.check_voice_seconds(GUEST)
        w.clock.advance(86400)
        await w.limiter.check_voice_seconds(GUEST)

    async def test_usage_reports_voice_seconds(self, w):
        await w.limiter.add_voice_seconds(USER, 12.34)
        usage = await w.limiter.usage(USER)
        assert usage["voice"] == {"used_s": 12.3, "limit_s": 900}

    async def test_nonpositive_amounts_are_ignored(self, w):
        await w.limiter.add_voice_seconds(GUEST, 0)
        await w.limiter.add_voice_seconds(GUEST, -5)
        assert await w.limiter.voice_seconds_used(GUEST) == 0

    async def test_a_redis_failure_when_checking_follows_the_guest_user_policy(self, w):
        w.limiter.redis = BrokenRedis()
        with pytest.raises(RateLimitUnavailable):
            await w.limiter.check_voice_seconds(GUEST)
        await w.limiter.check_voice_seconds(USER)                     # fails open


class TestGuestIpVoiceAllowance:
    async def test_a_new_guest_identity_on_the_same_ip_does_not_get_a_fresh_allowance(self, w):
        ip = "203.0.113.7"
        first = Identity(kind="guest", plan="guest", guest_id="1" * 32)
        for n in range(3):                       # three cookie-less visits of 60 s each use the IP's 180 s
            guest = Identity(kind="guest", plan="guest", guest_id=f"{n:032d}")
            await w.limiter.check_voice_seconds(guest, ip)
            await w.limiter.add_voice_seconds(guest, 59.5, ip)
        fresh = Identity(kind="guest", plan="guest", guest_id="f" * 32)
        await w.limiter.add_voice_seconds(fresh, 3, ip)                  # 181.5 s on this IP
        with pytest.raises(RateLimited) as err:
            await w.limiter.check_voice_seconds(Identity(kind="guest", plan="guest", guest_id="e" * 32), ip)
        assert err.value.limit == 180
        await w.limiter.check_voice_seconds(first, "198.51.100.1")       # a different IP is fine

    async def test_the_ip_allowance_does_not_apply_to_signed_in_users(self, w):
        await w.limiter.add_voice_seconds(USER, 100, "203.0.113.7")
        assert [k async for k in w.redis.scan_iter("rl:voice:ip:*")] == []          # nothing is tracked per IP for signed-in users
        await w.limiter.check_voice_seconds(USER, "203.0.113.7")
