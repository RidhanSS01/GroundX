"""Sliding-window limits at the edge: login, signup, password reset, guest-per-IP.

Same ZSET sliding-window approach as the provider RPM quota (gateway/quota.py), as a small
standalone script: count the window, deny with a precise retry_after, else record the hit.
"""
import uuid

from fastapi import Request

from app.core.client_ip import client_ip, parse_trusted
from app.ratelimit.errors import RateLimited, RateLimitUnavailable
from app.ratelimit.stats import record_denial

SLIDING_SCRIPT = """
local key    = KEYS[1]
local now    = tonumber(ARGV[1])
local window = tonumber(ARGV[2])
local limit  = tonumber(ARGV[3])
local member = ARGV[4]
local amount = tonumber(ARGV[5])
redis.call('ZREMRANGEBYSCORE', key, '-inf', now - window)
local count = redis.call('ZCARD', key)
if count + amount > limit then
  local oldest = redis.call('ZRANGE', key, 0, 0, 'WITHSCORES')
  local retry = window
  if oldest[2] then retry = tonumber(oldest[2]) + window - now end
  return {0, tostring(retry), count}
end
for i = 1, amount do
  redis.call('ZADD', key, now, member .. ':' .. i)
end
redis.call('EXPIRE', key, math.ceil(window) + 10)
return {1, "0", count + amount}
"""


class EdgeLimiter:
    def __init__(self, redis, clock):
        self.redis = redis
        self.clock = clock
        self._sha: str | None = None

    async def hit(self, name: str, subject: str, limit: int, window_s: int, amount: int = 1):
        """Record `amount` events; return (allowed, retry_after_s, count_after)."""
        if self._sha is None:
            self._sha = await self.redis.script_load(SLIDING_SCRIPT)
        res = await self.redis.evalsha(
            self._sha, 1, f"rl:edge:{name}:{subject}",
            str(self.clock()), str(window_s), str(limit), uuid.uuid4().hex, str(amount),
        )
        return bool(int(res[0])), float(res[1]), int(res[2])


def configured(request: Request, key: str, default_limit: int, default_window_s: int) -> tuple[int, int]:
    """(limit, window_s) for an edge limit, from the `edge:` section of config/plans.yaml.

    The defaults apply when the key (or the whole plans config) is absent, so a missing entry can
    never turn a limit off."""
    plans = getattr(request.app.state, "plans", None)
    entry = (getattr(plans, "edge", None) or {}).get(key) or {}
    try:
        limit, window = int(entry.get("limit", default_limit)), int(entry.get("window_s", default_window_s))
    except (TypeError, ValueError):
        return default_limit, default_window_s
    return (limit, window) if limit > 0 and window > 0 else (default_limit, default_window_s)


async def edge_guard(request: Request, name: str, subject: str, limit: int, window_s: int) -> None:
    """Raise RateLimited when over the limit.

    Fails closed (503) if Redis is down: these endpoints are anonymous and are exactly what
    password-guessing and signup abuse target, so losing the limiter must not remove the protection.
    """
    limiter: EdgeLimiter | None = getattr(request.app.state, "edge_limiter", None)
    if limiter is None:
        return
    try:
        allowed, retry_after, _ = await limiter.hit(name, subject, limit, window_s)
    except Exception as exc:  # redis.exceptions.RedisError and connection failures
        raise RateLimitUnavailable() from exc
    if not allowed:
        await record_denial(limiter.redis, "edge", limiter.clock())
        raise RateLimited("edge", retry_after, limit=limit, remaining=0)


def request_ip(request: Request) -> str:
    trusted = getattr(request.app.state, "trusted_proxies", None)
    if trusted is None:
        trusted = parse_trusted(request.app.state.settings.TRUSTED_PROXIES)
    return client_ip(request, trusted)
