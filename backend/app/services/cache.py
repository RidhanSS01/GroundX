from datetime import datetime, timezone

import numpy as np
from motor.motor_asyncio import AsyncIOMotorDatabase

COLLECTION = "response_cache"


def _cosine_similarity(a: list[float], b: list[float]) -> float:
    a_arr = np.array(a)
    b_arr = np.array(b)
    dot = np.dot(a_arr, b_arr)
    norm = np.linalg.norm(a_arr) * np.linalg.norm(b_arr)
    if norm == 0:
        return 0.0
    return float(dot / norm)


async def find_cached_response(
    db: AsyncIOMotorDatabase,
    query_embedding: list[float],
    threshold: float = 0.92,
    embedding_model: str | None = None,
    kb_version: str | None = None,
    domains: list[str] | None = None,
    style: str = "text",
) -> dict | None:
    """`style` keeps spoken answers (short, plain) apart from written ones: an entry made for one is never
    served to the other. Entries from before styles existed count as written."""
    query_filter = {}
    if embedding_model:
        query_filter["embedding_model"] = embedding_model
    if kb_version:
        query_filter["kb_version"] = kb_version
    query_filter["domains"] = domains or None
    query_filter["style"] = {"$in": ["text", None]} if style == "text" else style

    cursor = db[COLLECTION].find(
        query_filter,
        {"query_embedding": 1, "response_text": 1, "sources": 1,
         "model_used": 1, "tokens_used": 1, "_id": 1},
    )

    best_match = None
    best_score = 0.0

    async for doc in cursor:
        score = _cosine_similarity(query_embedding, doc["query_embedding"])
        if score > best_score:
            best_score = score
            best_match = doc

    if best_match and best_score >= threshold:
        await db[COLLECTION].update_one(
            {"_id": best_match["_id"]},
            {
                "$inc": {"hit_count": 1},
                "$set": {"last_hit_at": datetime.now(timezone.utc)},
            },
        )
        return {
            "response_text": best_match["response_text"],
            "sources": best_match["sources"],
            "model_used": best_match["model_used"],
            "tokens_used": best_match["tokens_used"],
            "similarity": round(best_score, 4),
        }

    return None


async def store_response(
    db: AsyncIOMotorDatabase,
    query_text: str,
    query_embedding: list[float],
    response_text: str,
    sources: list[dict],
    model_used: str,
    tokens_used: dict,
    embedding_model: str = "",
    kb_version: str = "",
    domains: list[str] | None = None,
    style: str = "text",
) -> None:
    await db[COLLECTION].insert_one({
        "query_text": query_text,
        "query_embedding": query_embedding,
        "response_text": response_text,
        "sources": sources,
        "model_used": model_used,
        "tokens_used": tokens_used,
        "embedding_model": embedding_model,
        "kb_version": kb_version,
        "domains": domains,
        "style": style,
        "created_at": datetime.now(timezone.utc),
        "hit_count": 0,
        "last_hit_at": None,
    })


async def get_cache_stats(db: AsyncIOMotorDatabase) -> dict:
    total = await db[COLLECTION].count_documents({})
    if total == 0:
        return {
            "total_entries": 0,
            "total_hits": 0,
            "cache_hit_rate": 0.0,
            "oldest_entry": None,
            "newest_entry": None,
        }

    pipeline = [
        {"$group": {
            "_id": None,
            "total_hits": {"$sum": "$hit_count"},
            "oldest": {"$min": "$created_at"},
            "newest": {"$max": "$created_at"},
        }}
    ]
    result = await db[COLLECTION].aggregate(pipeline).to_list(1)
    stats = result[0]
    total_hits = stats["total_hits"]

    return {
        "total_entries": total,
        "total_hits": total_hits,
        "cache_hit_rate": round(total_hits / (total_hits + total), 4) if (total_hits + total) > 0 else 0.0,
        "oldest_entry": stats["oldest"].isoformat() if stats["oldest"] else None,
        "newest_entry": stats["newest"].isoformat() if stats["newest"] else None,
    }


async def clear_cache(db: AsyncIOMotorDatabase) -> int:
    result = await db[COLLECTION].delete_many({})
    return result.deleted_count
