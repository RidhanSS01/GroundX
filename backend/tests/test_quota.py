import pytest
import pytest_asyncio

from app.services.gateway.quota import QuotaTracker, parse_duration


@pytest_asyncio.fixture
async def quota(fake_redis, fake_clock):
    return QuotaTracker(fake_redis, clock=fake_clock)


@pytest.mark.asyncio
class TestQuotaRPM:
    async def test_admits_up_to_limit(self, quota):
        for i in range(5):
            allowed, reason = await quota.try_acquire(
                "groq", provider_limits={"rpm": 5}, request_id=f"r{i}",
            )
            assert allowed, f"Request {i} should be allowed"

    async def test_rejects_after_limit(self, quota):
        for i in range(5):
            await quota.try_acquire(
                "groq", provider_limits={"rpm": 5}, request_id=f"r{i}",
            )

        allowed, reason = await quota.try_acquire(
            "groq", provider_limits={"rpm": 5}, request_id="r5",
        )
        assert not allowed
        assert "rpm" in reason

    async def test_entries_expire_after_60s(self, quota, fake_clock):
        for i in range(5):
            await quota.try_acquire(
                "groq", provider_limits={"rpm": 5}, request_id=f"r{i}",
            )

        fake_clock.advance(61)

        allowed, _ = await quota.try_acquire(
            "groq", provider_limits={"rpm": 5}, request_id="r5",
        )
        assert allowed

    async def test_unlimited_always_admits(self, quota):
        for i in range(100):
            allowed, _ = await quota.try_acquire(
                "ollama", request_id=f"r{i}",
            )
            assert allowed


@pytest.mark.asyncio
class TestQuotaRPD:
    async def test_daily_limit(self, quota):
        for i in range(3):
            allowed, _ = await quota.try_acquire(
                "gemini", provider_limits={"rpd": 3}, request_id=f"r{i}",
            )
            assert allowed

        allowed, reason = await quota.try_acquire(
            "gemini", provider_limits={"rpd": 3}, request_id="r3",
        )
        assert not allowed
        assert "rpd" in reason


@pytest.mark.asyncio
class TestQuotaBlocked:
    async def test_blocked_until_respected(self, quota, fake_clock):
        await quota.mark_blocked("groq", fake_clock() + 60)

        allowed, reason = await quota.try_acquire(
            "groq", provider_limits={"rpm": 30},
        )
        assert not allowed
        assert "blocked" in reason

    async def test_blocked_expires(self, quota, fake_clock):
        await quota.mark_blocked("groq", fake_clock() + 60)

        fake_clock.advance(61)

        allowed, _ = await quota.try_acquire(
            "groq", provider_limits={"rpm": 30}, request_id="r1",
        )
        assert allowed


@pytest.mark.asyncio
class TestPerModelQuota:
    async def test_model_limit_independent_of_siblings(self, quota):
        """Two models on the same provider have independent per-model RPM."""
        for i in range(3):
            allowed, _ = await quota.try_acquire(
                "groq", model_key="groq-large",
                model_limits={"rpm": 3}, request_id=f"lg{i}",
            )
            assert allowed

        allowed, reason = await quota.try_acquire(
            "groq", model_key="groq-large",
            model_limits={"rpm": 3}, request_id="lg3",
        )
        assert not allowed
        assert "model_rpm" in reason

        allowed, _ = await quota.try_acquire(
            "groq", model_key="groq-small",
            model_limits={"rpm": 3}, request_id="sm0",
        )
        assert allowed, "Sibling model should be independent"

    async def test_provider_limit_shared_across_models(self, quota):
        """Provider-level RPM is shared: two models each use from the same pool."""
        await quota.try_acquire(
            "groq", model_key="groq-large",
            provider_limits={"rpm": 2}, request_id="lg0",
        )
        await quota.try_acquire(
            "groq", model_key="groq-small",
            provider_limits={"rpm": 2}, request_id="sm0",
        )

        allowed, reason = await quota.try_acquire(
            "groq", model_key="groq-large",
            provider_limits={"rpm": 2}, request_id="lg1",
        )
        assert not allowed
        assert "provider_rpm" in reason

    async def test_multi_scope_no_partial_increment(self, quota):
        """If model RPM is full but provider RPM passes, nothing increments."""
        for i in range(2):
            await quota.try_acquire(
                "groq", model_key="groq-large",
                provider_limits={"rpm": 10},
                model_limits={"rpm": 2},
                request_id=f"r{i}",
            )

        allowed, reason = await quota.try_acquire(
            "groq", model_key="groq-large",
            provider_limits={"rpm": 10},
            model_limits={"rpm": 2},
            request_id="r2",
        )
        assert not allowed
        assert "model_rpm" in reason

        usage = await quota.get_usage("groq")
        assert usage["rpm_used"] == 2, "Provider RPM should NOT have incremented on the failed attempt"

    async def test_model_blocked_doesnt_block_sibling(self, quota, fake_clock):
        await quota.mark_blocked("groq", fake_clock() + 60, model_key="groq-large")

        allowed, reason = await quota.try_acquire(
            "groq", model_key="groq-large", provider_limits={"rpm": 30},
        )
        assert not allowed
        assert "model_blocked" in reason

        allowed, _ = await quota.try_acquire(
            "groq", model_key="groq-small",
            provider_limits={"rpm": 30}, request_id="sm0",
        )
        assert allowed


@pytest.mark.asyncio
class TestTPMQuota:
    async def test_tpm_reservation_admitted(self, quota):
        allowed, _ = await quota.try_acquire(
            "groq", model_key="groq-large",
            model_limits={"tpm": 8000},
            estimated_tokens=3000, request_id="r0",
        )
        assert allowed

    async def test_tpm_rejected_when_full(self, quota):
        await quota.try_acquire(
            "groq", model_key="groq-large",
            model_limits={"tpm": 8000},
            estimated_tokens=5000, request_id="r0",
        )
        allowed, reason = await quota.try_acquire(
            "groq", model_key="groq-large",
            model_limits={"tpm": 8000},
            estimated_tokens=5000, request_id="r1",
        )
        assert not allowed
        assert "tpm" in reason

    async def test_tpm_reconcile_frees_unused(self, quota):
        """Reserve 5000, reconcile to 2000 → next 5000 should fit (2000+5000 < 8000)."""
        await quota.try_acquire(
            "groq", model_key="groq-large",
            model_limits={"tpm": 8000},
            estimated_tokens=5000, request_id="r0",
        )

        await quota.reconcile_tokens(
            "groq", model_key="groq-large",
            request_id="r0", reserved_tokens=5000, actual_tokens=2000,
        )

        allowed, _ = await quota.try_acquire(
            "groq", model_key="groq-large",
            model_limits={"tpm": 8000},
            estimated_tokens=5000, request_id="r1",
        )
        assert allowed

    async def test_tpm_release_on_failure(self, quota):
        """Reserve 5000, release → next 5000 should fit."""
        await quota.try_acquire(
            "groq", model_key="groq-large",
            model_limits={"tpm": 8000},
            estimated_tokens=5000, request_id="r0",
        )

        await quota.release_tokens(
            "groq", model_key="groq-large",
            request_id="r0", reserved_tokens=5000,
        )

        allowed, _ = await quota.try_acquire(
            "groq", model_key="groq-large",
            model_limits={"tpm": 8000},
            estimated_tokens=5000, request_id="r1",
        )
        assert allowed


@pytest.mark.asyncio
class TestDailyTimezone:
    async def test_gemini_daily_key_rolls_at_pacific_midnight(self, quota, fake_clock):
        """Two timestamps that are same UTC day but different Pacific day
        should use different daily keys (different RPD counters)."""
        import calendar
        from datetime import datetime, timezone as tz
        from zoneinfo import ZoneInfo

        # 2026-10-17 23:30 Pacific = 2026-10-18 06:30 UTC
        pacific = ZoneInfo("America/Los_Angeles")
        dt_late = datetime(2026, 10, 17, 23, 30, tzinfo=pacific)
        fake_clock._time = dt_late.timestamp()

        await quota.try_acquire(
            "gemini", model_key="gemini-flash",
            model_limits={"rpd": 1},
            request_id="r0", daily_reset_tz="America/Los_Angeles",
        )

        # 30 min later → 2026-10-18 00:00 Pacific (new day)
        fake_clock.advance(30 * 60)

        allowed, _ = await quota.try_acquire(
            "gemini", model_key="gemini-flash",
            model_limits={"rpd": 1},
            request_id="r1", daily_reset_tz="America/Los_Angeles",
        )
        assert allowed, "New Pacific day should have fresh RPD counter"


class TestParseDuration:
    def test_simple_seconds(self):
        assert parse_duration("7.66s") == pytest.approx(7.66)

    def test_minutes_and_seconds(self):
        assert parse_duration("2m59.56s") == pytest.approx(179.56)

    def test_hours_minutes_seconds(self):
        assert parse_duration("4h15m30s") == pytest.approx(15330.0)

    def test_none_returns_none(self):
        assert parse_duration(None) is None

    def test_plain_number(self):
        assert parse_duration("30") == pytest.approx(30.0)
