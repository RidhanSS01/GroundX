"""Per-day counts of rate-limit denials (429s) by scope, for the admin dashboard.

`rl:stats:{UTC date}:{scope}` is a plain counter that expires after 8 days. Counting must never
break a request, so every Redis error here is swallowed.
"""
import logging
from datetime import datetime, timedelta, timezone

logger = logging.getLogger(__name__)

SCOPES = ("burst", "daily", "concurrency", "edge", "voice")
RETENTION_S = 8 * 86400


def _day(ts: float) -> str:
    return datetime.fromtimestamp(ts, tz=timezone.utc).strftime("%Y-%m-%d")


async def record_denial(redis, scope: str, now: float) -> None:
    key = f"rl:stats:{_day(now)}:{scope}"
    try:
        await redis.incr(key)
        await redis.expire(key, RETENTION_S)
    except Exception as exc:
        logger.warning("Could not count a rate-limit denial (%s)", type(exc).__name__)


async def read_stats(redis, days: int, now: float) -> dict:
    today = datetime.fromtimestamp(now, tz=timezone.utc).replace(hour=0, minute=0, second=0, microsecond=0)
    dates = [today - timedelta(days=n) for n in range(days - 1, -1, -1)]
    rows, totals = [], dict.fromkeys(SCOPES, 0)
    for d in dates:
        keys = [f"rl:stats:{d.strftime('%Y-%m-%d')}:{scope}" for scope in SCOPES]
        values = await redis.mget(keys)
        counts = {scope: int(v.decode() if isinstance(v, bytes) else v) if v is not None else 0 for scope, v in zip(SCOPES, values)}
        for scope, n in counts.items():
            totals[scope] += n
        rows.append({"date": d.strftime("%Y-%m-%d"), **counts, "total": sum(counts.values())})
    return {"days": rows, "totals": {**totals, "total": sum(totals.values())}}
