"""Cost aggregation queries for the admin dashboard."""
from datetime import datetime, timezone

from motor.motor_asyncio import AsyncIOMotorDatabase

USAGE_COLLECTION = "llm_usage_log"


async def get_cost_stats(
    db: AsyncIOMotorDatabase, period: str = "today",
) -> dict:
    if period == "today":
        start = datetime.now(timezone.utc).replace(
            hour=0, minute=0, second=0, microsecond=0,
        )
    elif period == "week":
        now = datetime.now(timezone.utc)
        start = now.replace(hour=0, minute=0, second=0, microsecond=0)
        start = start.replace(day=now.day - now.weekday())
    else:
        start = datetime.min.replace(tzinfo=timezone.utc)

    match_stage = {"timestamp": {"$gte": start}}

    pipeline = [
        {"$match": match_stage},
        {"$group": {
            "_id": None,
            "total_requests": {"$sum": 1},
            "total_cost": {"$sum": "$cost"},
            "total_input_tokens": {"$sum": "$input_tokens"},
            "total_output_tokens": {"$sum": "$output_tokens"},
            "avg_latency_ms": {"$avg": "$latency_ms"},
            "fallback_count": {
                "$sum": {"$cond": ["$was_fallback", 1, 0]},
            },
        }},
    ]
    result = await db[USAGE_COLLECTION].aggregate(pipeline).to_list(1)

    by_model_pipeline = [
        {"$match": match_stage},
        {"$group": {
            "_id": "$model",
            "requests": {"$sum": 1},
            "cost": {"$sum": "$cost"},
            "avg_latency_ms": {"$avg": "$latency_ms"},
        }},
    ]
    by_model = await db[USAGE_COLLECTION].aggregate(by_model_pipeline).to_list(50)

    by_provider_pipeline = [
        {"$match": match_stage},
        {"$group": {
            "_id": "$provider",
            "requests": {"$sum": 1},
            "cost": {"$sum": "$cost"},
            "avg_latency_ms": {"$avg": "$latency_ms"},
            "fallback_count": {
                "$sum": {"$cond": ["$was_fallback", 1, 0]},
            },
        }},
    ]
    by_provider = await db[USAGE_COLLECTION].aggregate(by_provider_pipeline).to_list(50)

    by_type_pipeline = [
        {"$match": match_stage},
        {"$group": {
            "_id": "$query_type",
            "requests": {"$sum": 1},
            "cost": {"$sum": "$cost"},
        }},
    ]
    by_type = await db[USAGE_COLLECTION].aggregate(by_type_pipeline).to_list(50)

    if not result:
        return {
            "period": period,
            "total_requests": 0,
            "total_cost": 0.0,
            "by_model": [],
            "by_provider": [],
            "by_query_type": [],
        }

    stats = result[0]
    return {
        "period": period,
        "total_requests": stats["total_requests"],
        "total_cost": round(stats["total_cost"], 6),
        "total_input_tokens": stats["total_input_tokens"],
        "total_output_tokens": stats["total_output_tokens"],
        "avg_latency_ms": round(stats["avg_latency_ms"], 1),
        "fallback_count": stats["fallback_count"],
        "by_model": [
            {"model": m["_id"], "requests": m["requests"],
             "cost": round(m["cost"], 6), "avg_latency_ms": round(m["avg_latency_ms"], 1)}
            for m in by_model
        ],
        "by_provider": [
            {"provider": p["_id"], "requests": p["requests"],
             "cost": round(p["cost"], 6), "fallback_count": p["fallback_count"]}
            for p in by_provider
        ],
        "by_query_type": [
            {"query_type": t["_id"], "requests": t["requests"],
             "cost": round(t["cost"], 6)}
            for t in by_type
        ],
    }
