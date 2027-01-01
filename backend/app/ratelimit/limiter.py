"""Per-user rate limiting: cost-aware token bucket + daily cap + concurrency cap, in Redis.

Admission (one atomic Lua script, all-or-nothing) checks the daily cap, the concurrency cap and
the burst bucket, and charges the minimum cost (1) because the answer layer is not known yet.
After the answer a second script charges the rest (full search costs more than a cache hit);
the bucket may go into debt down to -capacity so the next request simply waits. This is the same
reserve-then-reconcile idea the provider TPM quotas use.
"""
import logging
import math
import time
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone

from app.ratelimit.errors import RateLimited, RateLimitUnavailable
from app.ratelimit.plans import PlanLimits, Plans
from app.ratelimit.stats import record_denial

logger = logging.getLogger(__name__)

ADMIT_SCRIPT = """
-- KEYS: 1 bucket, 2 daily, 3 concurrency, 4 guest-ip daily
-- ARGV: 1 now_override, 2 capacity, 3 rate_per_s, 4 cost, 5 daily_limit, 6 daily_ttl,
--       7 conc_limit, 8 conc_stale_s, 9 request_id, 10 ip_daily_limit
local now
if ARGV[1] ~= '' then
  now = tonumber(ARGV[1])
else
  local t = redis.call('TIME')
  now = tonumber(t[1]) + tonumber(t[2]) / 1000000
end
local capacity    = tonumber(ARGV[2])
local rate        = tonumber(ARGV[3])
local cost        = tonumber(ARGV[4])
local daily_limit = tonumber(ARGV[5])
local daily_ttl   = tonumber(ARGV[6])
local conc_limit  = tonumber(ARGV[7])
local stale       = tonumber(ARGV[8])
local rid         = ARGV[9]
local ip_limit    = tonumber(ARGV[10])

-- bucket refill
local data   = redis.call('HMGET', KEYS[1], 'tokens', 'ts')
local tokens = tonumber(data[1])
local ts     = tonumber(data[2])
if tokens == nil then tokens = capacity; ts = now end
tokens = math.min(capacity, tokens + math.max(0, now - ts) * rate)

-- 1. daily caps (hard stop: queueing would not help)
local used = tonumber(redis.call('GET', KEYS[2]) or '0')
if daily_limit > 0 and used + cost > daily_limit then
  return {0, 'daily', '0', tostring(tokens), tostring(used)}
end
if ip_limit > 0 then
  local ip_used = tonumber(redis.call('GET', KEYS[4]) or '0')
  if ip_used + cost > ip_limit then
    return {0, 'daily', '0', tostring(tokens), tostring(used)}
  end
end

-- 2. concurrency: forget slots left behind by crashed requests, then count
redis.call('ZREMRANGEBYSCORE', KEYS[3], '-inf', now - stale)
local active = redis.call('ZCARD', KEYS[3])
if conc_limit > 0 and active >= conc_limit then
  return {0, 'concurrency', '2', tostring(tokens), tostring(used)}
end

-- 3. burst bucket
if tokens < cost then
  return {0, 'burst', tostring((cost - tokens) / rate), tostring(tokens), tostring(used)}
end

-- all checks passed: apply every change
tokens = tokens - cost
redis.call('HSET', KEYS[1], 'tokens', tostring(tokens), 'ts', tostring(now))
redis.call('EXPIRE', KEYS[1], math.ceil(capacity / rate * 2) + 60)
redis.call('INCRBY', KEYS[2], cost)
redis.call('EXPIRE', KEYS[2], daily_ttl)
if ip_limit > 0 then
  redis.call('INCRBY', KEYS[4], cost)
  redis.call('EXPIRE', KEYS[4], daily_ttl)
end
redis.call('ZADD', KEYS[3], now, rid)
redis.call('EXPIRE', KEYS[3], math.ceil(stale) + 60)
return {1, '', '0', tostring(tokens), tostring(used + cost)}
"""

CHARGE_SCRIPT = """
-- KEYS: 1 bucket, 2 daily, 3 guest-ip daily
-- ARGV: 1 now_override, 2 capacity, 3 rate_per_s, 4 extra_cost, 5 daily_ttl, 6 use_ip
local now
if ARGV[1] ~= '' then
  now = tonumber(ARGV[1])
else
  local t = redis.call('TIME')
  now = tonumber(t[1]) + tonumber(t[2]) / 1000000
end
local capacity = tonumber(ARGV[2])
local rate     = tonumber(ARGV[3])
local extra    = tonumber(ARGV[4])
local data   = redis.call('HMGET', KEYS[1], 'tokens', 'ts')
local tokens = tonumber(data[1])
local ts     = tonumber(data[2])
if tokens == nil then tokens = capacity; ts = now end
tokens = math.min(capacity, tokens + math.max(0, now - ts) * rate)
-- debt is allowed, but only down to -capacity
tokens = math.max(-capacity, tokens - extra)
redis.call('HSET', KEYS[1], 'tokens', tostring(tokens), 'ts', tostring(now))
redis.call('EXPIRE', KEYS[1], math.ceil(capacity / rate * 2) + 60)
redis.call('INCRBY', KEYS[2], extra)
redis.call('EXPIRE', KEYS[2], tonumber(ARGV[5]))
if ARGV[6] == '1' then
  redis.call('INCRBY', KEYS[3], extra)
  redis.call('EXPIRE', KEYS[3], tonumber(ARGV[5]))
end
return {tostring(tokens)}
"""


VOICE_SESSION_SCRIPT = """
-- KEYS: 1 the person's voice-session set. ARGV: 1 now, 2 stale_s, 3 limit, 4 session id
-- Same leak-proof idea as the stream slots: a session that vanished without releasing (crash, network
-- drop) is forgotten once it is older than `stale_s`, so it can never hold a slot forever.
local now, stale, limit = tonumber(ARGV[1]), tonumber(ARGV[2]), tonumber(ARGV[3])
redis.call('ZREMRANGEBYSCORE', KEYS[1], '-inf', now - stale)
if redis.call('ZCARD', KEYS[1]) >= limit then return 0 end
redis.call('ZADD', KEYS[1], now, ARGV[4])
redis.call('EXPIRE', KEYS[1], math.ceil(stale) + 60)
return 1
"""


@dataclass
class Admission:
    subject: str
    request_id: str
    limits: PlanLimits | None
    charged: int = 0
    unlimited: bool = False
    skipped: bool = False  # limiter unavailable and the caller was let through (users only)
    guest_ip: str | None = None


class RateLimiter:
    def __init__(self, redis, plans: Plans, clock=None):
        """`clock` is for tests; in production the bucket reads Redis TIME so every app server
        shares one clock."""
        self.redis = redis
        self.plans = plans
        self.clock = clock
        self.fail_open_count = 0
        self._admit_sha: str | None = None
        self._charge_sha: str | None = None

    def _now_arg(self) -> str:
        return "" if self.clock is None else str(self.clock())

    def _wall(self) -> float:
        return time.time() if self.clock is None else self.clock()

    def _day(self) -> tuple[str, int]:
        now = datetime.fromtimestamp(self._wall(), tz=timezone.utc)
        midnight = (now + timedelta(days=1)).replace(hour=0, minute=0, second=0, microsecond=0)
        return now.strftime("%Y-%m-%d"), int((midnight - now).total_seconds())

    def _keys(self, subject: str, guest_ip: str | None):
        day, _ = self._day()
        return (
            f"rl:bucket:{subject}", f"rl:day:{subject}:{day}", f"rl:conc:{subject}",
            f"rl:day:ip:{guest_ip or '-'}:{day}",
        )

    async def _scripts(self):
        if self._admit_sha is None:
            self._admit_sha = await self.redis.script_load(ADMIT_SCRIPT)
            self._charge_sha = await self.redis.script_load(CHARGE_SCRIPT)

    async def admit(self, identity, request_id: str, guest_ip: str | None = None) -> Admission:
        limits = self.plans.for_plan(identity.plan)
        if limits.unlimited:
            return Admission(identity.subject, request_id, limits, unlimited=True)

        is_guest = identity.kind == "guest"
        ip_limit = self.plans.guest_ip_daily_units if is_guest and guest_ip else 0
        cost = 1
        bucket, day, conc, ip_day = self._keys(identity.subject, guest_ip)
        _, ttl_to_midnight = self._day()
        try:
            await self._scripts()
            res = await self.redis.evalsha(
                self._admit_sha, 4, bucket, day, conc, ip_day,
                self._now_arg(), limits.bucket_capacity, limits.refill_per_second, cost,
                limits.daily_units, ttl_to_midnight + self.plans.counter_retention_s, limits.max_concurrent_streams,
                self.plans.concurrency_stale_s, request_id, ip_limit,
            )
        except Exception as exc:
            return self._unavailable(identity, request_id, limits, exc)

        allowed, scope, retry, tokens, used = int(res[0]), _s(res[1]), float(_s(res[2])), float(_s(res[3])), int(float(_s(res[4])))
        if not allowed:
            if scope == "daily":
                retry = float(ttl_to_midnight)
            await record_denial(self.redis, scope, self._wall())
            raise RateLimited(
                scope, retry, limit=limits.bucket_capacity,
                remaining=max(0, math.floor(tokens)), reset_s=retry,
            )
        return Admission(identity.subject, request_id, limits, charged=cost, guest_ip=guest_ip if ip_limit else None)

    def _unavailable(self, identity, request_id, limits, exc) -> Admission:
        # Redis is down. Guests fail CLOSED: anonymous traffic is where abuse comes from, and an
        # outage must not become a free-for-all. Signed-in users fail OPEN: they are accountable
        # accounts, and refusing paying/regular users because our cache is down punishes the wrong
        # people. The fail-open count is exposed on /api/admin/providers so it is not silent.
        if identity.kind == "guest":
            logger.error("Rate limiter unavailable (%s): rejecting guest request", type(exc).__name__)
            raise RateLimitUnavailable() from exc
        self.fail_open_count += 1
        logger.error("Rate limiter unavailable (%s): letting signed-in user through (fail-open #%d)",
                     type(exc).__name__, self.fail_open_count)
        return Admission(identity.subject, request_id, limits, skipped=True)

    async def post_charge(self, admission: Admission, kind: str, hyde: bool = False, rewrite: bool = False) -> None:
        if admission.unlimited or admission.skipped or admission.limits is None:
            return
        extra = self.plans.cost(kind, hyde, rewrite) - admission.charged
        if extra <= 0:
            return
        limits = admission.limits
        bucket, day, _, ip_day = self._keys(admission.subject, admission.guest_ip)
        _, ttl_to_midnight = self._day()
        try:
            await self._scripts()
            await self.redis.evalsha(
                self._charge_sha, 3, bucket, day, ip_day,
                self._now_arg(), limits.bucket_capacity, limits.refill_per_second, extra,
                ttl_to_midnight + self.plans.counter_retention_s, "1" if admission.guest_ip else "0",
            )
            admission.charged += extra
        except Exception as exc:
            logger.error("Rate limiter post-charge failed (%s)", type(exc).__name__)

    # -- voice ---------------------------------------------------------------------------
    def _voice_keys(self, subject: str) -> tuple[str, str]:
        day, _ = self._day()
        return f"rl:voice:sessions:{subject}", f"rl:voice:{subject}:{day}"

    async def acquire_voice_session(self, identity, session_id: str, limit: int, stale_s: float) -> bool:
        """One slot per concurrent voice session. False when the person already has `limit` sessions."""
        sessions_key, _ = self._voice_keys(identity.subject)
        try:
            if not hasattr(self, "_voice_sha"):
                self._voice_sha = await self.redis.script_load(VOICE_SESSION_SCRIPT)
            ok = await self.redis.evalsha(self._voice_sha, 1, sessions_key, self._wall(), stale_s, limit, session_id)
        except Exception as exc:
            return self._voice_unavailable(identity, exc)
        if not int(ok):
            await record_denial(self.redis, "voice", self._wall())
        return bool(int(ok))

    def _voice_unavailable(self, identity, exc) -> bool:
        # Same policy as streams: anonymous callers fail closed, signed-in users fail open.
        if identity.kind == "guest":
            logger.error("Voice limiter unavailable (%s): rejecting guest voice session", type(exc).__name__)
            raise RateLimitUnavailable() from exc
        self.fail_open_count += 1
        logger.error("Voice limiter unavailable (%s): letting signed-in user through", type(exc).__name__)
        return True

    async def release_voice_session(self, identity, session_id: str) -> None:
        try:
            await self.redis.zrem(self._voice_keys(identity.subject)[0], session_id)
        except Exception as exc:
            logger.error("Voice session release failed (%s); the slot expires on its own", type(exc).__name__)

    async def voice_seconds_used(self, identity) -> float:
        _, key = self._voice_keys(identity.subject)
        return int(await self.redis.get(key) or 0) / 1000

    def _voice_ip_key(self, guest_ip: str) -> str:
        day, _ = self._day()
        return f"rl:voice:ip:{guest_ip}:{day}"

    async def check_voice_seconds(self, identity, guest_ip: str | None = None) -> None:
        """Raise RateLimited (scope "voice") when today's speech allowance is used up. Admins have none.

        Guests are also held to a per-IP allowance, so clearing cookies for a fresh identity does not
        reset it."""
        limits = self.plans.for_plan(identity.plan)
        if limits.unlimited or limits.voice_seconds_daily <= 0:
            return
        try:
            used = await self.voice_seconds_used(identity)
            ip_limit = self.plans.guest_ip_voice_seconds_daily if identity.kind == "guest" and guest_ip else 0
            ip_used = int(await self.redis.get(self._voice_ip_key(guest_ip)) or 0) / 1000 if ip_limit else 0
        except Exception as exc:
            self._voice_unavailable(identity, exc)
            return
        over_person = used >= limits.voice_seconds_daily
        over_ip = bool(ip_limit) and ip_used >= ip_limit
        if over_person or over_ip:
            _, ttl = self._day()
            await record_denial(self.redis, "voice", self._wall())
            raise RateLimited("voice", float(ttl), limit=limits.voice_seconds_daily if over_person else ip_limit, remaining=0, reset_s=float(ttl))

    async def add_voice_seconds(self, identity, seconds: float, guest_ip: str | None = None) -> None:
        if self.plans.for_plan(identity.plan).unlimited or seconds <= 0:
            return
        _, key = self._voice_keys(identity.subject)
        _, ttl = self._day()
        try:
            await self.redis.incrby(key, int(seconds * 1000))
            await self.redis.expire(key, ttl + self.plans.counter_retention_s)
            if identity.kind == "guest" and guest_ip and self.plans.guest_ip_voice_seconds_daily:
                await self.redis.incrby(self._voice_ip_key(guest_ip), int(seconds * 1000))
                await self.redis.expire(self._voice_ip_key(guest_ip), ttl + self.plans.counter_retention_s)
        except Exception as exc:
            logger.error("Could not record voice seconds (%s)", type(exc).__name__)

    async def release(self, admission: Admission) -> None:
        if admission.unlimited or admission.skipped:
            return
        try:
            await self.redis.zrem(f"rl:conc:{admission.subject}", admission.request_id)
        except Exception as exc:
            logger.error("Rate limiter release failed (%s); the slot expires on its own", type(exc).__name__)

    async def usage(self, identity) -> dict:
        limits = self.plans.for_plan(identity.plan)
        if limits.unlimited:
            return {"plan": identity.plan, "unlimited": True}
        bucket, day, conc, _ = self._keys(identity.subject, None)
        data = await self.redis.hmget(bucket, "tokens", "ts")
        if self.clock is None:
            sec, usec = await self.redis.time()
            now = sec + usec / 1_000_000
        else:
            now = self.clock()
        tokens = float(limits.bucket_capacity)
        if data[0] is not None:
            tokens = min(
                float(limits.bucket_capacity),
                float(_s(data[0])) + max(0.0, now - float(_s(data[1]))) * limits.refill_per_second,
            )
        used = int(await self.redis.get(day) or 0)
        history = await self._history(identity.subject)
        await self.redis.zremrangebyscore(conc, "-inf", now - self.plans.concurrency_stale_s)
        return {
            "plan": identity.plan,
            "unlimited": False,
            "bucket": {
                "tokens": round(tokens, 2), "capacity": limits.bucket_capacity,
                "refill_per_minute": limits.refill_per_minute,
            },
            "daily": {"used": used, "limit": limits.daily_units},
            "active_streams": int(await self.redis.zcard(conc)),
            "max_concurrent_streams": limits.max_concurrent_streams,
            "history": history,
            "voice": {"used_s": round(await self.voice_seconds_used(identity), 1), "limit_s": limits.voice_seconds_daily},
        }

    async def _history(self, subject: str) -> list[dict]:
        """Units used per UTC day for the last `usage_history_days` days including today, oldest first."""
        today = datetime.fromtimestamp(self._wall(), tz=timezone.utc).replace(hour=0, minute=0, second=0, microsecond=0)
        days = [today - timedelta(days=n) for n in range(self.plans.usage_history_days - 1, -1, -1)]
        keys = [f"rl:day:{subject}:{d.strftime('%Y-%m-%d')}" for d in days]
        values = await self.redis.mget(keys)
        return [{"date": d.strftime("%Y-%m-%d"), "used": int(_s(v)) if v is not None else 0} for d, v in zip(days, values)]


def _s(value) -> str:
    return value.decode() if isinstance(value, bytes) else str(value)
