"""Per-user limiter: bucket, post-charge debt, daily, concurrency, edge, client IP."""
import asyncio

import fakeredis.aioredis
import pytest
import yaml
from redis.exceptions import ConnectionError as RedisConnectionError

from app.auth.deps import Identity
from app.ratelimit.edge import EdgeLimiter
from app.ratelimit.errors import RateLimited, RateLimitUnavailable
from app.ratelimit.limiter import RateLimiter
from app.ratelimit.plans import PlanLimits, Plans, load_plans

from .auth_helpers import Clock

pytestmark = pytest.mark.asyncio

COSTS = {"cache_hit": 1, "intent": 1, "anchor": 1, "refusal": 1, "full_search": 5, "hyde_extra": 2, "rewrite": 1}


def plans(**guest_overrides):
    guest = dict(bucket_capacity=10, refill_per_minute=2, daily_units=30, max_concurrent_streams=1)
    guest.update(guest_overrides)
    return Plans(
        costs=COSTS,
        plans={
            "guest": PlanLimits(**guest),
            "free": PlanLimits(bucket_capacity=30, refill_per_minute=6, daily_units=300, max_concurrent_streams=2, voice_seconds_daily=900),
            "admin": PlanLimits(unlimited=True),
        },
        guest_ip_daily_units=60, concurrency_stale_s=300,
    )


def guest(n=1):
    return Identity(kind="guest", plan="guest", guest_id=f"g{n}")


def user(uid="u1", plan="free"):
    return Identity(kind="user", plan=plan, user={"_id": uid, "role": "user", "plan": plan})


@pytest.fixture
def clock():
    return Clock(start=1_800_000_000.0)


@pytest.fixture
def redis():
    return fakeredis.aioredis.FakeRedis()


def make(redis, clock, **kw):
    return RateLimiter(redis, plans(**kw), clock=clock)


async def one(limiter, identity, rid="r", ip=None, release=True):
    adm = await limiter.admit(identity, rid, guest_ip=ip)
    if release:
        await limiter.release(adm)
    return adm


class TestBurstBucket:
    async def test_allows_capacity_then_429_with_retry_after(self, redis, clock):
        limiter = make(redis, clock, daily_units=1000)
        for i in range(10):
            await one(limiter, guest(), f"r{i}")
        with pytest.raises(RateLimited) as exc:
            await one(limiter, guest(), "r10")
        assert exc.value.scope == "burst"
        assert exc.value.retry_after_s == pytest.approx(30.0, abs=0.01)  # 1 token at 2/min
        assert exc.value.limit == 10 and exc.value.remaining == 0

    async def test_refills_over_time(self, redis, clock):
        limiter = make(redis, clock, daily_units=1000)
        for i in range(10):
            await one(limiter, guest(), f"r{i}")
        clock.advance(29)
        with pytest.raises(RateLimited):
            await one(limiter, guest(), "x")
        clock.advance(2)
        await one(limiter, guest(), "y")  # one token has refilled

    async def test_refill_is_capped_at_capacity(self, redis, clock):
        limiter = make(redis, clock, daily_units=1000)
        await one(limiter, guest(), "r0")
        clock.advance(10 * 3600)
        u = await limiter.usage(guest())
        assert u["bucket"]["tokens"] == 10

    async def test_buckets_are_per_subject(self, redis, clock):
        limiter = make(redis, clock, daily_units=1000)
        for i in range(10):
            await one(limiter, guest(1), f"r{i}")
        await one(limiter, guest(2), "other")

    async def test_idle_buckets_expire(self, redis, clock):
        limiter = make(redis, clock)
        await one(limiter, guest(), "r0")
        assert 0 < await redis.ttl("rl:bucket:g:g1") <= 10 / (2 / 60) * 2 + 60

    async def test_admission_uses_redis_time_when_no_clock_is_injected(self, redis):
        limiter = RateLimiter(redis, plans(), clock=None)
        await one(limiter, guest(), "r0")
        assert (await limiter.usage(guest()))["bucket"]["tokens"] == pytest.approx(9, abs=0.1)


class TestPostChargeDebt:
    async def test_full_search_charges_the_rest_and_hyde_more(self, redis, clock):
        limiter = make(redis, clock)
        adm = await limiter.admit(user(), "r1")
        assert (await limiter.usage(user()))["bucket"]["tokens"] == 29
        await limiter.post_charge(adm, "full_search")
        assert (await limiter.usage(user()))["bucket"]["tokens"] == 25
        assert (await limiter.usage(user()))["daily"]["used"] == 5
        adm2 = await limiter.admit(user(), "r2")
        await limiter.post_charge(adm2, "full_search", hyde=True)
        assert (await limiter.usage(user()))["bucket"]["tokens"] == pytest.approx(25 - 1 - 6, abs=0.01)
        assert (await limiter.usage(user()))["daily"]["used"] == 5 + 7

    async def test_cheap_answers_charge_nothing_extra(self, redis, clock):
        limiter = make(redis, clock)
        for kind in ("cache_hit", "intent", "anchor", "refusal"):
            adm = await limiter.admit(user(), kind)
            await limiter.post_charge(adm, kind)
            await limiter.release(adm)
        assert (await limiter.usage(user()))["daily"]["used"] == 4

    async def test_debt_delays_the_next_request(self, redis, clock):
        limiter = make(redis, clock)
        for i in range(29):  # drain the bucket to 1 token
            await one(limiter, user(), f"r{i}")
        adm = await limiter.admit(user(), "last")
        await limiter.post_charge(adm, "full_search")  # tokens: 1 - 1 - 4 = -4
        await limiter.release(adm)
        assert (await limiter.usage(user()))["bucket"]["tokens"] == pytest.approx(-4, abs=0.01)
        with pytest.raises(RateLimited) as exc:
            await one(limiter, user(), "next")
        assert exc.value.scope == "burst"
        assert exc.value.retry_after_s == pytest.approx((1 + 4) / 0.1, abs=0.1)  # 6/min = 0.1/s
        clock.advance(50)
        await one(limiter, user(), "later")

    async def test_debt_is_floored_at_minus_capacity(self, redis, clock):
        limiter = make(redis, clock)
        adm = await limiter.admit(user(), "r")
        for _ in range(20):
            adm.charged = 1
            await limiter.post_charge(adm, "full_search", hyde=True)
        assert (await limiter.usage(user()))["bucket"]["tokens"] == pytest.approx(-30, abs=0.01)

    async def test_skipped_and_unlimited_admissions_charge_nothing(self, redis, clock):
        limiter = make(redis, clock)
        adm = await limiter.admit(user("root", "admin"), "r")
        await limiter.post_charge(adm, "full_search")
        assert await redis.keys("rl:*") == []


class TestDailyCap:
    async def test_cap_then_429_until_utc_midnight(self, redis, clock):
        limiter = make(redis, clock, bucket_capacity=1000, refill_per_minute=1000, daily_units=30)
        for i in range(30):
            await one(limiter, guest(), f"r{i}")
        with pytest.raises(RateLimited) as exc:
            await one(limiter, guest(), "over")
        assert exc.value.scope == "daily"
        secs_to_midnight = 86400 - (clock() % 86400)
        assert exc.value.retry_after_s == pytest.approx(secs_to_midnight, abs=1)

    async def test_resets_on_the_next_utc_day(self, redis, clock):
        limiter = make(redis, clock, bucket_capacity=1000, refill_per_minute=1000, daily_units=3)
        for i in range(3):
            await one(limiter, guest(), f"r{i}")
        clock.advance(86400 - (clock() % 86400) + 1)
        await one(limiter, guest(), "new-day")

    async def test_post_charge_counts_toward_the_daily_cap(self, redis, clock):
        limiter = make(redis, clock, bucket_capacity=1000, refill_per_minute=1000, daily_units=12)
        for i in range(2):
            adm = await limiter.admit(guest(), f"r{i}")
            await limiter.post_charge(adm, "full_search")
            await limiter.release(adm)
        with pytest.raises(RateLimited) as exc:  # 10 used, 12 limit... next needs 1 => allowed once more
            for i in range(3):
                await one(limiter, guest(), f"x{i}")
        assert exc.value.scope == "daily"

    async def test_guests_behind_one_ip_share_a_daily_budget(self, redis, clock):
        limiter = make(redis, clock, bucket_capacity=1000, refill_per_minute=1000, daily_units=1000)
        for i in range(60):
            await one(limiter, guest(i), f"r{i}", ip="198.51.100.7")  # a fresh cookie each time
        with pytest.raises(RateLimited) as exc:
            await one(limiter, guest(999), "r-over", ip="198.51.100.7")
        assert exc.value.scope == "daily"
        await one(limiter, guest(1000), "other-ip", ip="198.51.100.8")

    async def test_signed_in_users_ignore_the_guest_ip_budget(self, redis, clock):
        limiter = make(redis, clock)
        for i in range(61):
            adm = await limiter.admit(user(f"u{i}"), f"r{i}", guest_ip="198.51.100.7")
            await limiter.release(adm)


class TestConcurrency:
    async def test_second_stream_is_rejected_until_the_first_releases(self, redis, clock):
        limiter = make(redis, clock, daily_units=1000)
        first = await limiter.admit(guest(), "s1")
        with pytest.raises(RateLimited) as exc:
            await limiter.admit(guest(), "s2")
        assert exc.value.scope == "concurrency"
        await limiter.release(first)
        await limiter.admit(guest(), "s3")

    async def test_free_plan_allows_two(self, redis, clock):
        limiter = make(redis, clock)
        await limiter.admit(user(), "a")
        await limiter.admit(user(), "b")
        with pytest.raises(RateLimited) as exc:
            await limiter.admit(user(), "c")
        assert exc.value.scope == "concurrency"
        assert (await limiter.usage(user()))["active_streams"] == 2

    async def test_a_crashed_request_cannot_hold_a_slot_forever(self, redis, clock):
        limiter = make(redis, clock, daily_units=1000)
        await limiter.admit(guest(), "crashed")  # never released
        clock.advance(299)
        with pytest.raises(RateLimited):
            await limiter.admit(guest(), "s2")
        clock.advance(2)  # older than 5 minutes
        await limiter.admit(guest(), "s3")

    async def test_rejected_admissions_take_no_slot_and_no_tokens(self, redis, clock):
        limiter = make(redis, clock, daily_units=1000)
        await limiter.admit(guest(), "s1")
        before = await limiter.usage(guest())
        with pytest.raises(RateLimited):
            await limiter.admit(guest(), "s2")
        after = await limiter.usage(guest())
        assert after["bucket"]["tokens"] == before["bucket"]["tokens"] and after["active_streams"] == 1
        assert after["daily"]["used"] == before["daily"]["used"]

    async def test_release_is_idempotent(self, redis, clock):
        limiter = make(redis, clock, daily_units=1000)
        adm = await limiter.admit(guest(), "s1")
        await limiter.release(adm)
        await limiter.release(adm)
        assert (await limiter.usage(guest()))["active_streams"] == 0


class TestAtomicity:
    async def test_two_simultaneous_admissions_cannot_both_take_the_last_token(self, redis, clock):
        limiter = make(redis, clock, bucket_capacity=1, refill_per_minute=1, daily_units=100, max_concurrent_streams=5)
        results = await asyncio.gather(
            limiter.admit(guest(), "a"), limiter.admit(guest(), "b"), return_exceptions=True,
        )
        ok = [r for r in results if not isinstance(r, Exception)]
        denied = [r for r in results if isinstance(r, RateLimited)]
        assert len(ok) == 1 and len(denied) == 1 and denied[0].scope == "burst"

    async def test_many_concurrent_admissions_never_exceed_capacity(self, redis, clock):
        limiter = make(redis, clock, bucket_capacity=5, refill_per_minute=1, daily_units=100, max_concurrent_streams=50)
        results = await asyncio.gather(*(limiter.admit(guest(), f"r{i}") for i in range(20)), return_exceptions=True)
        assert sum(not isinstance(r, Exception) for r in results) == 5


class TestPlans:
    async def test_admin_is_unlimited(self, redis, clock):
        limiter = make(redis, clock)
        for i in range(500):
            await limiter.admit(user("root", "admin"), f"r{i}")
        assert await redis.keys("rl:*") == []
        assert (await limiter.usage(user("root", "admin"))) == {"plan": "admin", "unlimited": True}

    async def test_plans_yaml_matches_the_spec(self):
        loaded = load_plans("../config/plans.yaml")
        assert loaded.costs == COSTS
        assert loaded.plans["guest"] == PlanLimits(bucket_capacity=10, refill_per_minute=2, daily_units=30, max_concurrent_streams=1, voice_seconds_daily=60)
        assert loaded.plans["free"] == PlanLimits(bucket_capacity=30, refill_per_minute=6, daily_units=300, max_concurrent_streams=2, voice_seconds_daily=900)
        assert loaded.plans["admin"].unlimited
        assert loaded.guest_ip_daily_units == 60 and loaded.concurrency_stale_s == 300
        assert loaded.edge["login_per_email"] == {"limit": 5, "window_s": 900}

    async def test_unknown_plan_falls_back_to_free(self):
        assert plans().for_plan("mystery").bucket_capacity == 30


class BrokenRedis:
    def __getattr__(self, name):
        async def boom(*a, **k):
            raise RedisConnectionError("redis is down")
        return boom


class TestRedisDown:
    async def test_guests_fail_closed(self, clock):
        limiter = RateLimiter(BrokenRedis(), plans(), clock=clock)
        with pytest.raises(RateLimitUnavailable):
            await limiter.admit(guest(), "r")

    async def test_signed_in_users_fail_open_and_are_counted(self, clock, caplog):
        limiter = RateLimiter(BrokenRedis(), plans(), clock=clock)
        adm = await limiter.admit(user(), "r")
        assert adm.skipped and limiter.fail_open_count == 1
        assert "fail-open" in caplog.text
        await limiter.post_charge(adm, "full_search")  # no-ops, no exception
        await limiter.release(adm)

    async def test_admins_never_touch_redis(self, clock):
        limiter = RateLimiter(BrokenRedis(), plans(), clock=clock)
        adm = await limiter.admit(user("root", "admin"), "r")
        assert adm.unlimited and limiter.fail_open_count == 0


class TestEdgeLimiter:
    async def test_login_limit_five_per_fifteen_minutes(self, redis, clock):
        edge = EdgeLimiter(redis, clock)
        for _ in range(5):
            assert (await edge.hit("login_email", "a@x.com", 5, 900))[0]
        allowed, retry, _ = await edge.hit("login_email", "a@x.com", 5, 900)
        assert not allowed and retry == pytest.approx(900, abs=1)
        assert (await edge.hit("login_email", "b@x.com", 5, 900))[0]
        clock.advance(901)
        assert (await edge.hit("login_email", "a@x.com", 5, 900))[0]

    async def test_window_slides(self, redis, clock):
        edge = EdgeLimiter(redis, clock)
        await edge.hit("w", "k", 2, 100)
        clock.advance(60)
        await edge.hit("w", "k", 2, 100)
        assert not (await edge.hit("w", "k", 2, 100))[0]
        clock.advance(41)  # first hit is now 101 s old
        assert (await edge.hit("w", "k", 2, 100))[0]


class TestRewriteCharge:
    async def test_a_rewrite_adds_one_unit_to_any_answer_kind(self, redis, clock):
        limiter = make(redis, clock)
        adm = await limiter.admit(user(), "r1")
        await limiter.post_charge(adm, "anchor", rewrite=True)  # 1 at admission + 1 for the rewrite call
        assert (await limiter.usage(user()))["daily"]["used"] == 2
        adm2 = await limiter.admit(user(), "r2")
        await limiter.post_charge(adm2, "full_search", hyde=True, rewrite=True)  # 5 + 2 + 1
        assert (await limiter.usage(user()))["daily"]["used"] == 2 + 8

    async def test_no_rewrite_no_extra(self, redis, clock):
        limiter = make(redis, clock)
        adm = await limiter.admit(user(), "r1")
        await limiter.post_charge(adm, "anchor", rewrite=False)
        assert (await limiter.usage(user()))["daily"]["used"] == 1


class TestEdgeLimitsComeFromYaml:
    """Edge limits (login, signup, reset, reports, password change) are read from plans.yaml, not code."""

    async def test_configured_reads_the_edge_section_and_falls_back_to_defaults(self):
        from types import SimpleNamespace
        from app.ratelimit.edge import configured

        def req(edge):
            plans = SimpleNamespace(edge=edge)
            return SimpleNamespace(app=SimpleNamespace(state=SimpleNamespace(plans=plans)))

        assert configured(req({"login_per_ip": {"limit": 7, "window_s": 60}}), "login_per_ip", 20, 900) == (7, 60)
        assert configured(req({}), "login_per_ip", 20, 900) == (20, 900)                   # missing key: default
        assert configured(req({"login_per_ip": {"limit": 0, "window_s": 60}}), "login_per_ip", 20, 900) == (20, 900)   # 0 cannot switch a limit off
        assert configured(req({"login_per_ip": {"limit": "x"}}), "login_per_ip", 20, 900) == (20, 900)
        no_plans = SimpleNamespace(app=SimpleNamespace(state=SimpleNamespace()))
        assert configured(no_plans, "login_per_ip", 20, 900) == (20, 900)

    async def test_the_shipped_yaml_defines_every_edge_limit_the_code_asks_for(self):
        from app.ratelimit.plans import load_plans
        from .auth_helpers import PLANS_PATH
        edge = load_plans(str(PLANS_PATH)).edge
        for key in ("login_per_email", "login_per_ip", "signup_per_ip", "reset_per_email",
                    "password_change_per_user", "kb_report_per_person", "kb_report_per_ip"):
            assert edge[key]["limit"] > 0 and edge[key]["window_s"] > 0, key

    @pytest.mark.asyncio
    async def test_lowering_the_yaml_value_lowers_the_real_endpoint_limit(self):
        from app.api.auth import router as auth_router
        from app.ratelimit.plans import Plans, PlanLimits
        from .auth_helpers import World

        w = World([auth_router])
        w.app.state.plans = Plans(costs={}, plans={"free": PlanLimits()}, edge={"login_per_email": {"limit": 2, "window_s": 60}})
        async with w.client() as c:
            codes = [(await w.post(c, "/api/auth/login", {"email": "nobody@example.com", "password": "x" * 12})).status_code for _ in range(3)]
        assert codes == [401, 401, 429]
