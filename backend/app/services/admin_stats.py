"""Numbers for the admin overview, computed from `query_log` and `feedback`.

Counts use `count_documents` on `created_at` (indexed). Percentiles use a sorted lookup of the
single value at the wanted rank, so no query loads the whole window into memory.
"""
import math
from datetime import datetime, timedelta

QUERY_LOG = "query_log"
FEEDBACK = "feedback"

RANGES = {"today": None, "7d": 7}


def range_start(range_name: str, now: datetime) -> datetime:
    days = RANGES[range_name]
    if days is None:
        return now.replace(hour=0, minute=0, second=0, microsecond=0)
    return now - timedelta(days=days)


def share(part: int, whole: int) -> float | None:
    return round(part / whole, 4) if whole else None


async def _percentile(db, base_filter: dict, n: int, fraction: float, field: str = "gateway.ttft_ms") -> float | None:
    """Value at rank ceil(fraction * n) (nearest-rank method) among rows that have `field`."""
    if n == 0:
        return None
    rank = min(n, max(1, math.ceil(fraction * n)))
    rows = await db[QUERY_LOG].find(base_filter, {field: 1}).sort(field, 1).skip(rank - 1).limit(1).to_list(length=1)
    if not rows:
        return None
    value = rows[0]
    for part in field.split("."):
        value = value[part]
    return value


async def overview(db, range_name: str, now: datetime) -> dict:
    since = range_start(range_name, now)
    window = {"created_at": {"$gte": since}}

    total = await db[QUERY_LOG].count_documents(window)
    without_llm = await db[QUERY_LOG].count_documents({
        **window, "$or": [{"cached": True}, {"layer": {"$in": ["intent", "anchor"]}}, {"refused": True}],
    })
    llm_answered = await db[QUERY_LOG].count_documents({**window, "gateway.final_model": {"$ne": None}})
    fallbacks = await db[QUERY_LOG].count_documents({**window, "gateway.was_fallback": True})

    ttft_filter = {**window, "gateway.ttft_ms": {"$gt": 0}}
    ttft_n = await db[QUERY_LOG].count_documents(ttft_filter)

    voice_questions = await db[QUERY_LOG].count_documents({**window, "channel": "voice"})
    ttfa_filter = {**window, "voice.ttfa_ms": {"$gt": 0}}
    ttfa_n = await db[QUERY_LOG].count_documents(ttfa_filter)

    down = await db[FEEDBACK].count_documents({"rating": "down", "created_at": {"$gte": since}})
    untriaged = await db[FEEDBACK].count_documents({"rating": "down", "status": {"$ne": "triaged"}})

    return {
        "range": range_name,
        "since": since,
        "questions": total,
        "answered_without_llm": {"count": without_llm, "share": share(without_llm, total)},
        "fallback": {"count": fallbacks, "of": llm_answered, "rate": share(fallbacks, llm_answered)},
        "thumbs_down": {"count": down, "untriaged": untriaged},
        "first_token_ms": {
            "p50": await _percentile(db, ttft_filter, ttft_n, 0.50),
            "p95": await _percentile(db, ttft_filter, ttft_n, 0.95),
            "n": ttft_n,
        },
        # Voice: from the person stopping speaking to the first audio frame leaving the server.
        "voice": {
            "questions": voice_questions,
            "ttfa_ms": {
                "p50": await _percentile(db, ttfa_filter, ttfa_n, 0.50, "voice.ttfa_ms"),
                "p95": await _percentile(db, ttfa_filter, ttfa_n, 0.95, "voice.ttfa_ms"),
                "n": ttfa_n,
            },
        },
    }
