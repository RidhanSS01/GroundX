"""Redis-backed quota tracker with per-provider and per-model limits.

Supports RPM, RPD, TPM, and TPD at both provider and model scope. All
scopes for a single request are checked and incremented atomically in
one Lua script — either every scope admits the request or none are
incremented.

TPM uses reserve-then-reconcile: estimated tokens are reserved before the
call, swapped with actual usage after success, or released on failure.

Daily windows (RPD/TPD) support per-provider timezone via daily_reset_tz
so Gemini's midnight-Pacific reset is handled correctly.
"""
import re
import time
from datetime import datetime, timedelta, timezone
from zoneinfo import ZoneInfo

import redis.asyncio as aioredis

_DURATION_RE = re.compile(r"(\d+\.?\d*)([hms])")

# Atomic multi-scope acquire.
# Phase 1: check every scope (read-only).
# Phase 2: increment all (only if every check passed).
#
# KEYS[1..N] = one Redis key per scope
# ARGV[1]    = now (seconds, float)
# ARGV[2]    = request_id
# ARGV[3]    = num_scopes
# Per scope i (5 ARGV values starting at 4 + i*5):
#   type   : "sw" (sliding window) | "ctr" (counter)
#   name   : string for error reporting
#   limit  : int   (<=0 → unlimited, skip)
#   amount : int   (1 for requests, token-count for tokens)
#   window : int   (window seconds for sw, TTL for ctr)
ACQUIRE_SCRIPT = """
local now     = tonumber(ARGV[1])
local rid     = ARGV[2]
local nscopes = tonumber(ARGV[3])
local base    = 4

local work = {}

for i = 0, nscopes - 1 do
    local off   = base + i * 5
    local stype = ARGV[off]
    local sname = ARGV[off + 1]
    local limit = tonumber(ARGV[off + 2])
    local amt   = tonumber(ARGV[off + 3])
    local wttl  = tonumber(ARGV[off + 4])
    local key   = KEYS[i + 1]

    if limit > 0 then
        if stype == "sw" then
            redis.call('ZREMRANGEBYSCORE', key, '-inf', now - wttl)
            if amt == 1 then
                local cnt = redis.call('ZCARD', key)
                if cnt >= limit then return {0, sname} end
            else
                local ms = redis.call('ZRANGEBYSCORE', key, '-inf', '+inf')
                local total = 0
                for _, m in ipairs(ms) do
                    local c = string.find(m, ":", 1, true)
                    if c then total = total + tonumber(string.sub(m, c + 1)) end
                end
                if total + amt > limit then return {0, sname} end
            end
        elseif stype == "ctr" then
            local cur = tonumber(redis.call('GET', key) or "0")
            if cur + amt > limit then return {0, sname} end
        end
        work[#work + 1] = {i + 1, stype, amt, wttl}
    end
end

for _, w in ipairs(work) do
    local idx, stype, amt, wttl = w[1], w[2], w[3], w[4]
    local key = KEYS[idx]
    if stype == "sw" then
        local member = (amt == 1) and rid or (rid .. ":" .. tostring(amt))
        redis.call('ZADD', key, now, member)
        redis.call('EXPIRE', key, wttl + 10)
    elseif stype == "ctr" then
        local nv = redis.call('INCRBY', key, amt)
        if nv == amt then redis.call('EXPIRE', key, wttl) end
    end
end

return {1, ""}
"""

RECONCILE_SCRIPT = """
local now      = tonumber(ARGV[1])
local nkeys    = tonumber(ARGV[2])
local rid      = ARGV[3]
local reserved = tonumber(ARGV[4])
local actual   = tonumber(ARGV[5])

for i = 1, nkeys do
    local key = KEYS[i]
    redis.call('ZREM', key, rid .. ":" .. tostring(reserved))
    if actual > 0 then
        redis.call('ZADD', key, now, rid .. ":" .. tostring(actual))
    end
end
return 1
"""

RELEASE_SCRIPT = """
local nkeys    = tonumber(ARGV[1])
local rid      = ARGV[2]
local reserved = tonumber(ARGV[3])

for i = 1, nkeys do
    redis.call('ZREM', KEYS[i], rid .. ":" .. tostring(reserved))
end
return 1
"""

RECONCILE_CTR_SCRIPT = """
local nkeys    = tonumber(ARGV[1])
local reserved = tonumber(ARGV[2])
local actual   = tonumber(ARGV[3])

local diff = actual - reserved
for i = 1, nkeys do
    if diff ~= 0 then
        redis.call('INCRBY', KEYS[i], diff)
    end
end
return 1
"""


def parse_duration(val: str | None) -> float | None:
    if not val:
        return None
    total = 0.0
    for match in _DURATION_RE.finditer(val):
        value, unit = float(match.group(1)), match.group(2)
        if unit == "h":
            total += value * 3600
        elif unit == "m":
            total += value * 60
        else:
            total += value
    if total > 0:
        return total
    try:
        return float(val.rstrip("s"))
    except (ValueError, AttributeError):
        return None


class QuotaTracker:
    def __init__(self, redis_client: aioredis.Redis, clock=None):
        self.redis = redis_client
        self._clock = clock or time.time
        self._acquire_sha: str | None = None
        self._reconcile_sha: str | None = None
        self._release_sha: str | None = None
        self._reconcile_ctr_sha: str | None = None

    async def _ensure_scripts(self) -> None:
        if self._acquire_sha is None:
            self._acquire_sha = await self.redis.script_load(ACQUIRE_SCRIPT)
        if self._reconcile_sha is None:
            self._reconcile_sha = await self.redis.script_load(RECONCILE_SCRIPT)
        if self._release_sha is None:
            self._release_sha = await self.redis.script_load(RELEASE_SCRIPT)
        if self._reconcile_ctr_sha is None:
            self._reconcile_ctr_sha = await self.redis.script_load(RECONCILE_CTR_SCRIPT)

    def _daily_info(self, now: float, tz_name: str = "UTC") -> tuple[str, int]:
        tz = ZoneInfo(tz_name) if tz_name != "UTC" else timezone.utc
        dt = datetime.fromtimestamp(now, tz=tz)
        date_key = dt.strftime("%Y-%m-%d")
        midnight = dt.replace(hour=0, minute=0, second=0, microsecond=0)
        next_mid = midnight + timedelta(days=1)
        ttl = max(1, int((next_mid - dt).total_seconds()))
        return date_key, ttl

    async def try_acquire(
        self,
        provider: str,
        model_key: str | None = None,
        provider_limits: dict | None = None,
        model_limits: dict | None = None,
        estimated_tokens: int = 0,
        request_id: str = "",
        daily_reset_tz: str = "UTC",
    ) -> tuple[bool, str]:
        now = self._clock()
        if not request_id:
            request_id = str(now)

        blocked = await self.redis.get(f"quota:{provider}:blocked_until")
        if blocked and now < float(blocked):
            return False, "provider_blocked"
        elif blocked:
            await self.redis.delete(f"quota:{provider}:blocked_until")

        if model_key:
            blocked_m = await self.redis.get(
                f"quota:{provider}:{model_key}:blocked_until",
            )
            if blocked_m and now < float(blocked_m):
                return False, "model_blocked"
            elif blocked_m:
                await self.redis.delete(
                    f"quota:{provider}:{model_key}:blocked_until",
                )

        prov_lim = provider_limits or {}
        mod_lim = model_limits or {}
        day_key, day_ttl = self._daily_info(now, daily_reset_tz)

        scopes: list[tuple[str, str, str, int, int, int]] = []

        def _add(prefix: str, lim: dict, label: str) -> None:
            rpm = lim.get("rpm")
            if rpm and rpm > 0:
                scopes.append((
                    f"quota:{prefix}:rpm", "sw",
                    f"quota_{label}_rpm_exhausted", rpm, 1, 60,
                ))
            rpd = lim.get("rpd")
            if rpd and rpd > 0:
                scopes.append((
                    f"quota:{prefix}:rpd:{day_key}", "ctr",
                    f"quota_{label}_rpd_exhausted", rpd, 1, day_ttl,
                ))
            tpm = lim.get("tpm")
            if tpm and tpm > 0 and estimated_tokens > 0:
                scopes.append((
                    f"quota:{prefix}:tpm", "sw",
                    f"quota_{label}_tpm_exhausted", tpm, estimated_tokens, 60,
                ))
            tpd = lim.get("tpd")
            if tpd and tpd > 0 and estimated_tokens > 0:
                scopes.append((
                    f"quota:{prefix}:tpd:{day_key}", "ctr",
                    f"quota_{label}_tpd_exhausted", tpd, estimated_tokens, day_ttl,
                ))

        _add(provider, prov_lim, "provider")
        if model_key:
            _add(f"{provider}:{model_key}", mod_lim, "model")

        if not scopes:
            return True, "ok"

        await self._ensure_scripts()

        keys = [s[0] for s in scopes]
        argv: list[str] = [str(now), request_id, str(len(scopes))]
        for s in scopes:
            argv.extend([s[1], s[2], str(s[3]), str(s[4]), str(s[5])])

        result = await self.redis.evalsha(
            self._acquire_sha, len(keys), *keys, *argv,
        )
        allowed = int(result[0])
        if not allowed:
            reason = result[1]
            if isinstance(reason, bytes):
                reason = reason.decode()
            return False, reason

        return True, "ok"

    async def reconcile_tokens(
        self,
        provider: str,
        model_key: str | None = None,
        request_id: str = "",
        reserved_tokens: int = 0,
        actual_tokens: int = 0,
        daily_reset_tz: str = "UTC",
    ) -> None:
        if reserved_tokens <= 0:
            return
        await self._ensure_scripts()
        now = self._clock()

        sw_keys = [f"quota:{provider}:tpm"]
        if model_key:
            sw_keys.append(f"quota:{provider}:{model_key}:tpm")

        await self.redis.evalsha(
            self._reconcile_sha, len(sw_keys), *sw_keys,
            str(now), str(len(sw_keys)), request_id,
            str(reserved_tokens), str(actual_tokens),
        )

        day_key, _ = self._daily_info(now, daily_reset_tz)
        ctr_keys = [f"quota:{provider}:tpd:{day_key}"]
        if model_key:
            ctr_keys.append(f"quota:{provider}:{model_key}:tpd:{day_key}")

        if reserved_tokens != actual_tokens:
            await self.redis.evalsha(
                self._reconcile_ctr_sha, len(ctr_keys), *ctr_keys,
                str(len(ctr_keys)), str(reserved_tokens), str(actual_tokens),
            )

    async def release_tokens(
        self,
        provider: str,
        model_key: str | None = None,
        request_id: str = "",
        reserved_tokens: int = 0,
    ) -> None:
        if reserved_tokens <= 0:
            return
        await self._ensure_scripts()

        sw_keys = [f"quota:{provider}:tpm"]
        if model_key:
            sw_keys.append(f"quota:{provider}:{model_key}:tpm")

        await self.redis.evalsha(
            self._release_sha, len(sw_keys), *sw_keys,
            str(len(sw_keys)), request_id, str(reserved_tokens),
        )

        day_key, _ = self._daily_info(self._clock())
        ctr_keys = [f"quota:{provider}:tpd:{day_key}"]
        if model_key:
            ctr_keys.append(f"quota:{provider}:{model_key}:tpd:{day_key}")

        await self.redis.evalsha(
            self._reconcile_ctr_sha, len(ctr_keys), *ctr_keys,
            str(len(ctr_keys)), str(reserved_tokens), str(0),
        )

    async def mark_blocked(
        self,
        provider: str,
        until_ts: float,
        model_key: str | None = None,
    ) -> None:
        if model_key:
            key = f"quota:{provider}:{model_key}:blocked_until"
        else:
            key = f"quota:{provider}:blocked_until"
        ttl = max(1, int(until_ts - self._clock()) + 10)
        await self.redis.set(key, str(until_ts), ex=ttl)

    async def get_usage(
        self, provider: str, model_key: str | None = None,
    ) -> dict:
        now = self._clock()

        rpm_key = f"quota:{provider}:rpm"
        await self.redis.zremrangebyscore(rpm_key, "-inf", now - 60)
        rpm_used = await self.redis.zcard(rpm_key)

        day_key, _ = self._daily_info(now)
        rpd_raw = await self.redis.get(f"quota:{provider}:rpd:{day_key}")
        rpd_used = int(rpd_raw) if rpd_raw else 0

        blocked = await self.redis.get(f"quota:{provider}:blocked_until")
        blocked_until = float(blocked) if blocked and float(blocked) > now else None

        result = {
            "rpm_used": rpm_used,
            "rpd_used": rpd_used,
            "blocked_until": blocked_until,
        }

        if model_key:
            m_rpm_key = f"quota:{provider}:{model_key}:rpm"
            await self.redis.zremrangebyscore(m_rpm_key, "-inf", now - 60)
            result["model_rpm_used"] = await self.redis.zcard(m_rpm_key)

            m_rpd_raw = await self.redis.get(
                f"quota:{provider}:{model_key}:rpd:{day_key}",
            )
            result["model_rpd_used"] = int(m_rpd_raw) if m_rpd_raw else 0

            m_blocked = await self.redis.get(
                f"quota:{provider}:{model_key}:blocked_until",
            )
            result["model_blocked_until"] = (
                float(m_blocked) if m_blocked and float(m_blocked) > now else None
            )

        return result
