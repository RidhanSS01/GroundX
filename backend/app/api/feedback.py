"""Feedback and query log endpoints."""
import logging
from datetime import datetime, timezone
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException, Query as QParam, Request
from pydantic import BaseModel, model_validator

from app.auth.deps import Identity, get_identity, require_user

router = APIRouter(prefix="/api")
logger = logging.getLogger(__name__)

QUERY_LOG = "query_log"
FEEDBACK = "feedback"

Reason = Literal["wrong", "incomplete", "wrong_sources", "should_refuse", "other"]
LayerName = Literal["intent", "anchor", "full_search", "cache"]


class FeedbackRequest(BaseModel):
    rating: Literal["up", "down"]
    reason: Reason | None = None
    note: str = ""

    @model_validator(mode="after")
    def _reason_rules(self):
        if self.rating == "down" and self.reason is None:
            raise ValueError("reason is required when rating is 'down'")
        if self.rating == "up" and self.reason is not None:
            raise ValueError("reason is only allowed when rating is 'down'")
        return self


def owns(identity: Identity, doc: dict) -> bool:
    if identity.kind == "user":
        return doc.get("user_id") == identity.user_id
    return bool(identity.guest_id) and doc.get("guest_id") == identity.guest_id


async def migrate_legacy_feedback(db) -> int:
    """Convert -1/1 ratings (Phase 7A) to the up/down + reason schema. Idempotent."""
    converted = 0
    legacy = {1: ("up", None), -1: ("down", "other")}

    async for doc in db[QUERY_LOG].find({"feedback_rating": {"$in": [1, -1]}}, {"query_id": 1, "feedback_rating": 1, "feedback": 1}):
        rating, reason = legacy[doc["feedback_rating"]]
        update: dict = {"$unset": {"feedback_rating": ""}}
        if not doc.get("feedback"):
            update["$set"] = {"feedback": {
                "rating": rating, "reason": reason, "note": "",
                "created_at": datetime.now(timezone.utc),
            }}
        await db[QUERY_LOG].update_one({"query_id": doc["query_id"]}, update)
        converted += 1

    async for doc in db[FEEDBACK].find({"rating": {"$in": [1, -1]}}):
        rating, reason = legacy[doc["rating"]]
        await db[FEEDBACK].update_one(
            {"_id": doc["_id"]},
            {"$set": {"rating": rating, "reason": doc.get("reason") or reason}},
        )
        converted += 1

    newest: dict[str, dict] = {}
    duplicates: list = []
    async for doc in db[FEEDBACK].find({}):
        qid = doc.get("query_id")
        prev = newest.get(qid)
        if prev is None:
            newest[qid] = doc
        elif (doc.get("created_at") or datetime.min.replace(tzinfo=timezone.utc)) >= (
            prev.get("created_at") or datetime.min.replace(tzinfo=timezone.utc)
        ):
            duplicates.append(prev["_id"])
            newest[qid] = doc
        else:
            duplicates.append(doc["_id"])
    for _id in duplicates:
        await db[FEEDBACK].delete_one({"_id": _id})
        converted += 1

    if converted:
        logger.info("Migrated %d legacy feedback records", converted)
    return converted


@router.post("/feedback/{query_id}")
async def submit_feedback(
    query_id: str, body: FeedbackRequest, request: Request,
    identity: Identity = Depends(get_identity),
):
    db = request.app.state.mongodb

    doc = await db[QUERY_LOG].find_one({"query_id": query_id})
    # Only the person who asked can rate an answer. Someone else's query looks exactly like a
    # missing one, so ids cannot be probed.
    if not doc or not owns(identity, doc):
        raise HTTPException(404, f"Query {query_id} not found")

    now = datetime.now(timezone.utc)
    feedback = {
        "rating": body.rating,
        "reason": body.reason,
        "note": body.note,
        "created_at": now,
    }

    await db[FEEDBACK].update_one(
        {"query_id": query_id},
        {"$set": {"query_id": query_id, "user_id": identity.user_id, "guest_id": identity.guest_id, **feedback}},
        upsert=True,
    )
    await db[QUERY_LOG].update_one(
        {"query_id": query_id},
        {"$set": {"feedback": feedback}},
    )

    return {"status": "saved", "query_id": query_id}


LIST_PROJECTION = {
    "_id": 0, "query_id": 1, "query": 1, "domains": 1, "layer": 1,
    "refused": 1, "partial": 1, "cached": 1, "top_rerank_score": 1,
    "gateway.final_model": 1, "gateway.query_type": 1,
    "answer": 1, "answer_preview": 1, "feedback": 1, "created_at": 1,
}

PREVIEW_CHARS = 240


def build_log_filter(
    user_id: str | None = None,
    rating: str | None = None,
    layer: str | None = None,
    refused: bool | None = None,
    min_top_score: float | None = None,
    max_top_score: float | None = None,
) -> dict:
    query_filter: dict = {}
    if user_id is not None:
        query_filter["user_id"] = user_id
    if rating is not None:
        query_filter["feedback.rating"] = rating
    if layer is not None:
        query_filter["layer"] = layer
    if refused is not None:
        query_filter["refused"] = refused
    if min_top_score is not None or max_top_score is not None:
        score_filter: dict = {}
        if min_top_score is not None:
            score_filter["$gte"] = min_top_score
        if max_top_score is not None:
            score_filter["$lte"] = max_top_score
        query_filter["top_rerank_score"] = score_filter
    return query_filter


@router.get("/logs")
async def list_logs(
    request: Request,
    limit: int = QParam(20, ge=1, le=100),
    skip: int = QParam(0, ge=0),
    rating: Literal["up", "down"] | None = QParam(None),
    layer: LayerName | None = QParam(None),
    refused: bool | None = QParam(None),
    min_top_score: float | None = QParam(None),
    max_top_score: float | None = QParam(None),
    all: bool = QParam(False, description="admins only: include every user's rows"),
    identity: Identity = Depends(require_user),
):
    db = request.app.state.mongodb
    if all and not identity.is_admin:
        raise HTTPException(403, detail="admin only")
    query_filter = build_log_filter(
        None if all else identity.user_id, rating, layer, refused, min_top_score, max_top_score,
    )

    cursor = db[QUERY_LOG].find(query_filter, LIST_PROJECTION).sort("created_at", -1).skip(skip).limit(limit)
    logs = await cursor.to_list(length=limit)
    for log in logs:
        text = log.pop("answer", None) or log.pop("answer_preview", "") or ""
        log.pop("answer_preview", None)
        log["answer_preview"] = text[:PREVIEW_CHARS]
    total = await db[QUERY_LOG].count_documents(query_filter)

    return {"logs": logs, "total": total, "skip": skip, "limit": limit}


@router.get("/logs/{query_id}")
async def get_log(query_id: str, request: Request, identity: Identity = Depends(require_user)):
    db = request.app.state.mongodb
    doc = await db[QUERY_LOG].find_one({"query_id": query_id}, {"_id": 0})
    if not doc or not (identity.is_admin or owns(identity, doc)):
        raise HTTPException(404, f"Query {query_id} not found")
    if "answer" not in doc:
        doc["answer"] = doc.get("answer_preview", "")
    return doc
