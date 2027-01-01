"""Query logging — writes every chat request to the MongoDB `query_log` collection."""
import logging
import uuid
from datetime import datetime, timezone

from motor.motor_asyncio import AsyncIOMotorDatabase

logger = logging.getLogger(__name__)

COLLECTION = "query_log"


def generate_query_id() -> str:
    return str(uuid.uuid4())


def _chunk_entry(source: dict) -> dict:
    file = source.get("source_file", "")
    return {
        "chunk_id": source.get("chunk_id") or f"{file}:{source.get('chunk_index', 0)}",
        "source_file": file,
        "domain": source.get("domain", ""),
        "heading_path": source.get("heading_path", ""),
        "rerank_score": source.get("similarity_score"),
    }


def build_log_record(
    *,
    query_id: str,
    query: str,
    domains: list[str] | None,
    retrieval: dict,
    gateway: dict,
    answer: str,
    sources: list[dict],
    cached: bool = False,
    kb_version: str = "",
    partial: bool = False,
    user_id: str | None = None,
    guest_id: str | None = None,
    extra: dict | None = None,
) -> dict:
    layer = retrieval.get("layer")
    refused = bool(retrieval.get("refused", False))
    top_score = retrieval.get("rerank_top_score")

    matched_intent = None
    if retrieval.get("matched_pattern") is not None:
        matched_intent = {
            "pattern": retrieval.get("matched_pattern"),
            "topic": retrieval.get("topic"),
            "confidence": retrieval.get("confidence"),
        }
    matched_anchor = None
    if retrieval.get("matched_question") is not None:
        matched_anchor = {
            "question": retrieval.get("matched_question"),
            "similarity": retrieval.get("similarity"),
            "topic": retrieval.get("topic"),
        }

    record = {
        "query_id": query_id,
        "user_id": user_id,
        "guest_id": guest_id,
        "query": query,
        "domains": domains,
        "kb_version": kb_version,
        "created_at": datetime.now(timezone.utc),
        "answer": answer,
        "partial": partial,
        "refused": refused,
        "cached": cached,
        "layer": layer,
        "top_rerank_score": top_score,
        "route": {
            "layer": layer,
            "matched_intent": matched_intent,
            "matched_anchor": matched_anchor,
            "anchor_best_similarity": retrieval.get("anchor_best_similarity"),
            "hyde_triggered": bool(retrieval.get("hyde_triggered", False)),
            "refused": refused,
            "cache_hit": bool(retrieval.get("cache_hit", cached)),
        },
        "retrieval": {
            "chunks": [_chunk_entry(s) for s in sources],
            "chunks_used": len(sources),
            "top_rerank_score": top_score,
            "detected_domains": retrieval.get("detected_domains"),
            "retrieval_time_ms": retrieval.get("retrieval_time_ms"),
        },
        "gateway": gateway,
        "feedback_rating": None,
    }
    if extra:
        record.update(extra)
    return record


async def log_query(
    db: AsyncIOMotorDatabase,
    query_id: str,
    query: str,
    domains: list[str] | None,
    retrieval: dict,
    gateway: dict,
    answer: str,
    sources: list[dict],
    cached: bool = False,
    kb_version: str = "",
    partial: bool = False,
    user_id: str | None = None,
    guest_id: str | None = None,
    extra: dict | None = None,
) -> None:
    try:
        record = build_log_record(
            query_id=query_id, query=query, domains=domains,
            retrieval=retrieval, gateway=gateway, answer=answer,
            sources=sources, cached=cached, kb_version=kb_version,
            partial=partial, user_id=user_id, guest_id=guest_id, extra=extra,
        )
        await db[COLLECTION].insert_one(record)
    except Exception:
        logger.warning("Failed to log query %s", query_id, exc_info=True)
