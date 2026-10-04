import asyncio
import logging
import time
from collections.abc import AsyncGenerator
from datetime import datetime, timezone

from motor.motor_asyncio import AsyncIOMotorDatabase

from app.adapters import get_adapter
from app.adapters.base import LLMResponse
from app.services.classifier import Classification, classify_query
from app.services.registry import ModelRegistry

logger = logging.getLogger(__name__)

TRANSIENT_STATUS_CODES = {429, 500, 502, 503, 504}

USAGE_COLLECTION = "llm_usage_log"


class GatewayError(Exception):
    pass


async def _log_usage(
    db: AsyncIOMotorDatabase,
    query_type: str,
    model: str,
    provider: str,
    input_tokens: int,
    output_tokens: int,
    cost: float,
    latency_ms: float,
    was_fallback: bool,
    cache_hit: bool,
) -> None:
    try:
        await db[USAGE_COLLECTION].insert_one({
            "timestamp": datetime.now(timezone.utc),
            "query_type": query_type,
            "model": model,
            "provider": provider,
            "input_tokens": input_tokens,
            "output_tokens": output_tokens,
            "cost": cost,
            "latency_ms": latency_ms,
            "was_fallback": was_fallback,
            "cache_hit": cache_hit,
        })
    except Exception:
        logger.warning("Failed to log LLM usage")


def _is_transient(exc: Exception) -> bool:
    if hasattr(exc, "response") and hasattr(exc.response, "status_code"):
        return exc.response.status_code in TRANSIENT_STATUS_CODES
    return isinstance(exc, (asyncio.TimeoutError, ConnectionError, OSError))


async def gateway_complete(
    messages: list[dict],
    registry: ModelRegistry,
    db: AsyncIOMotorDatabase,
    query_text: str = "",
    query_type: str | None = None,
) -> tuple[LLMResponse, Classification]:
    classification = classify_query(query_text) if not query_type else Classification(
        query_type=query_type, matched_rule="explicit", confidence="high"
    )

    primary_model, fallback_model = registry.get_model_for_query(
        classification.query_type
    )

    for attempt, model_cfg in enumerate([primary_model, fallback_model]):
        if not model_cfg or not model_cfg.available:
            continue

        adapter = get_adapter(model_cfg.provider)
        if not adapter.is_available():
            continue

        try:
            if attempt == 1:
                logger.info(
                    "Falling back from %s to %s",
                    primary_model.name, model_cfg.name,
                )

            response = await adapter.complete(messages, model_cfg.name)

            asyncio.create_task(_log_usage(
                db=db,
                query_type=classification.query_type,
                model=model_cfg.name,
                provider=model_cfg.provider,
                input_tokens=response.input_tokens,
                output_tokens=response.output_tokens,
                cost=response.cost,
                latency_ms=response.latency_ms,
                was_fallback=attempt > 0,
                cache_hit=False,
            ))

            return response, classification

        except Exception as exc:
            logger.warning(
                "Model %s failed: %s", model_cfg.name, exc
            )
            if attempt == 0 and _is_transient(exc):
                await asyncio.sleep(1)

    raise GatewayError("All models failed")


async def gateway_stream(
    messages: list[dict],
    registry: ModelRegistry,
    db: AsyncIOMotorDatabase,
    query_text: str = "",
    query_type: str | None = None,
) -> tuple[AsyncGenerator[str, None], Classification, str, str]:
    classification = classify_query(query_text) if not query_type else Classification(
        query_type=query_type, matched_rule="explicit", confidence="high"
    )

    primary_model, fallback_model = registry.get_model_for_query(
        classification.query_type
    )

    last_error = None
    for attempt, model_cfg in enumerate([primary_model, fallback_model]):
        if not model_cfg or not model_cfg.available:
            continue

        adapter = get_adapter(model_cfg.provider)
        if not adapter.is_available():
            continue

        try:
            if attempt == 1:
                logger.info(
                    "Falling back from %s to %s",
                    primary_model.name, model_cfg.name,
                )

            token_gen = adapter.stream(messages, model_cfg.name)

            async def wrapped_stream(
                gen=token_gen, m=model_cfg, cls=classification, att=attempt
            ):
                t0 = time.perf_counter()
                async for token in gen:
                    yield token
                latency = round((time.perf_counter() - t0) * 1000)
                asyncio.create_task(_log_usage(
                    db=db,
                    query_type=cls.query_type,
                    model=m.name,
                    provider=m.provider,
                    input_tokens=0,
                    output_tokens=0,
                    cost=0.0,
                    latency_ms=latency,
                    was_fallback=att > 0,
                    cache_hit=False,
                ))

            was_fallback = attempt > 0
            return (
                wrapped_stream(),
                classification,
                model_cfg.name,
                model_cfg.provider,
            )

        except Exception as exc:
            last_error = exc
            logger.warning("Model %s failed: %s", model_cfg.name, exc)
            if attempt == 0 and _is_transient(exc):
                await asyncio.sleep(1)

    raise GatewayError(f"All models failed: {last_error}")


async def get_cost_stats(
    db: AsyncIOMotorDatabase, period: str = "today"
) -> dict:
    if period == "today":
        start = datetime.now(timezone.utc).replace(
            hour=0, minute=0, second=0, microsecond=0
        )
    elif period == "week":
        now = datetime.now(timezone.utc)
        start = (now.replace(hour=0, minute=0, second=0, microsecond=0))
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
                "$sum": {"$cond": ["$was_fallback", 1, 0]}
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
        "by_query_type": [
            {"query_type": t["_id"], "requests": t["requests"],
             "cost": round(t["cost"], 6)}
            for t in by_type
        ],
    }
