"""Admin dashboard API: overview, feedback and KB-report triage, rate-limit counts, users, KB card.

Every route here needs an admin session (the router-level dependency), and none returns a
password hash, token or cookie.
"""
import asyncio
import re
from datetime import datetime, timezone
from typing import Literal

import yaml
from fastapi import APIRouter, Depends, HTTPException, Query, Request
from fastapi.responses import Response
from pydantic import BaseModel, Field

from app.api.kb import KB_REPORTS, get_library, load_domains_config
from app.auth import repo, sessions
from app.auth.deps import Identity, require_admin
from app.core.config import get_settings
from app.ratelimit.stats import read_stats
from app.services import admin_stats, conversations as conv_svc
from app.services.eval_export import build_eval_candidates

router = APIRouter(prefix="/api/admin", dependencies=[Depends(require_admin)])

Status = Literal["untriaged", "triaged"]


def _now() -> datetime:
    return datetime.now(timezone.utc)


def _page(docs: list[dict], limit: int, id_field: str, ts_field: str = "created_at") -> tuple[list[dict], str | None]:
    page = docs[:limit]
    cursor = conv_svc.encode_cursor(page[-1][ts_field], page[-1][id_field]) if len(docs) > limit and page else None
    return page, cursor


# --------------------------------------------------------------------------- overview


@router.get("/overview")
async def get_overview(request: Request, range: Literal["today", "7d"] = Query("today")):
    return await admin_stats.overview(request.app.state.mongodb, range, _now())


# --------------------------------------------------------------------------- feedback triage


class TriagePatch(BaseModel):
    status: Status | None = None
    admin_note: str | None = Field(None, max_length=2000)


class ExportRequest(BaseModel):
    ids: list[str] = Field(min_length=1, max_length=200)      # query ids of the selected feedback rows


def _status_filter(status: Status | None) -> dict:
    if status == "triaged":
        return {"status": "triaged"}
    if status == "untriaged":
        return {"status": {"$ne": "triaged"}}
    return {}


@router.get("/feedback")
async def list_feedback(
    request: Request,
    status: Status | None = Query(None),
    reason: str | None = Query(None, max_length=40),
    rating: Literal["down", "up", "any"] = Query("down"),
    limit: int = Query(25, ge=1, le=100),
    cursor: str | None = Query(None),
):
    db = request.app.state.mongodb
    flt: dict = _status_filter(status)
    if rating != "any":
        flt["rating"] = rating
    if reason:
        flt["reason"] = reason
    if cursor:
        try:
            ts, last_id = conv_svc.decode_cursor(cursor)
        except ValueError:
            raise HTTPException(422, detail="invalid cursor")
        flt["$and"] = [{"$or": [{"created_at": {"$lt": ts}}, {"created_at": ts, "query_id": {"$lt": last_id}}]}]
    docs = await db["feedback"].find(flt).sort([("created_at", -1), ("query_id", -1)]).limit(limit + 1).to_list(length=limit + 1)
    page, next_cursor = _page(docs, limit, "query_id")

    ids = [d["query_id"] for d in page]
    logs = {d["query_id"]: d for d in await db["query_log"].find({"query_id": {"$in": ids}}).to_list(length=None)}
    user_ids = [d["user_id"] for d in page if d.get("user_id")]
    users = {u["_id"]: u for u in await db[repo.USERS].find({"_id": {"$in": user_ids}}).to_list(length=None)} if user_ids else {}

    items = []
    for d in page:
        log = logs.get(d["query_id"], {})
        user = users.get(d.get("user_id"))
        items.append({
            "query_id": d["query_id"], "rating": d.get("rating"), "reason": d.get("reason"), "note": d.get("note", ""),
            "created_at": conv_svc.as_utc(d.get("created_at")),
            "status": d.get("status", "untriaged"), "admin_note": d.get("admin_note", ""),
            "triaged_at": conv_svc.as_utc(d.get("triaged_at")),
            "question": log.get("query"), "answer_preview": (log.get("answer") or log.get("answer_preview") or "")[:400],
            "layer": log.get("layer"), "refused": bool(log.get("refused")), "top_rerank_score": log.get("top_rerank_score"),
            "who": user["email"] if user else ("guest" if d.get("guest_id") else "unknown"),
        })
    return {"items": items, "next_cursor": next_cursor}


@router.patch("/feedback/{query_id}")
async def triage_feedback(query_id: str, body: TriagePatch, request: Request, admin: Identity = Depends(require_admin)):
    if body.status is None and body.admin_note is None:
        raise HTTPException(422, detail="send status and/or admin_note")
    db = request.app.state.mongodb
    update: dict = {}
    if body.status is not None:
        update["status"] = body.status
        update["triaged_at"] = _now() if body.status == "triaged" else None
        update["triaged_by"] = admin.user_id if body.status == "triaged" else None
    if body.admin_note is not None:
        update["admin_note"] = body.admin_note.strip()
    result = await db["feedback"].update_one({"query_id": query_id}, {"$set": update})
    if not result or result.matched_count != 1:
        raise HTTPException(404, detail="feedback not found")
    return {"query_id": query_id, **{k: v for k, v in update.items() if k in ("status", "admin_note")}}


@router.post("/feedback/export")
async def export_feedback(body: ExportRequest, request: Request):
    """Eval-query candidates for the selected feedback rows, as YAML to review and merge by hand
    (the same exporter as `scripts/export_eval_candidates.py`; nothing is written to the eval set)."""
    db = request.app.state.mongodb
    rows = await db["query_log"].find({"query_id": {"$in": body.ids}}, {"_id": 0}).to_list(length=None)
    feedback = {f["query_id"]: f for f in await db["feedback"].find({"query_id": {"$in": body.ids}}).to_list(length=None)}
    for row in rows:       # the log row carries the rating when feedback was submitted normally; fall back to the feedback row
        if not row.get("feedback") and row["query_id"] in feedback:
            f = feedback[row["query_id"]]
            row["feedback"] = {"rating": f.get("rating"), "reason": f.get("reason"), "note": f.get("note", "")}
    candidates = build_eval_candidates(rows)
    text = yaml.safe_dump({"eval_queries": candidates}, sort_keys=False, allow_unicode=True)
    day = _now().strftime("%Y-%m-%d")
    return Response(
        text, media_type="application/x-yaml",
        headers={"Content-Disposition": f'attachment; filename="eval-candidates-{day}.yaml"', "X-Candidate-Count": str(len(candidates))},
    )


# --------------------------------------------------------------------------- KB reports


@router.get("/kb-reports")
async def list_kb_reports(
    request: Request,
    status: Status | None = Query(None),
    reason: Literal["incorrect", "outdated", "unclear", "missing"] | None = Query(None),
    limit: int = Query(25, ge=1, le=100),
    cursor: str | None = Query(None),
):
    db = request.app.state.mongodb
    flt: dict = _status_filter(status)
    if reason:
        flt["reason"] = reason
    if cursor:
        try:
            ts, last_id = conv_svc.decode_cursor(cursor)
        except ValueError:
            raise HTTPException(422, detail="invalid cursor")
        flt["$and"] = [{"$or": [{"created_at": {"$lt": ts}}, {"created_at": ts, "_id": {"$lt": last_id}}]}]
    docs = await db[KB_REPORTS].find(flt).sort([("created_at", -1), ("_id", -1)]).limit(limit + 1).to_list(length=limit + 1)
    page, next_cursor = _page(docs, limit, "_id")
    user_ids = [d["user_id"] for d in page if d.get("user_id")]
    users = {u["_id"]: u for u in await db[repo.USERS].find({"_id": {"$in": user_ids}}).to_list(length=None)} if user_ids else {}
    return {
        "items": [
            {
                "id": d["_id"], "domain": d["domain"], "topic": d["topic"], "title": d.get("title", ""),
                "reason": d["reason"], "note": d.get("note", ""), "status": d.get("status", "untriaged"),
                "admin_note": d.get("admin_note", ""), "created_at": conv_svc.as_utc(d["created_at"]),
                "who": users[d["user_id"]]["email"] if d.get("user_id") in users else ("guest" if d.get("guest_id") else "unknown"),
            }
            for d in page
        ],
        "next_cursor": next_cursor,
    }


@router.patch("/kb-reports/{report_id}")
async def triage_kb_report(report_id: str, body: TriagePatch, request: Request, admin: Identity = Depends(require_admin)):
    if body.status is None and body.admin_note is None:
        raise HTTPException(422, detail="send status and/or admin_note")
    update: dict = {}
    if body.status is not None:
        update["status"] = body.status
        update["triaged_at"] = _now() if body.status == "triaged" else None
        update["triaged_by"] = admin.user_id if body.status == "triaged" else None
    if body.admin_note is not None:
        update["admin_note"] = body.admin_note.strip()
    result = await request.app.state.mongodb[KB_REPORTS].update_one({"_id": report_id}, {"$set": update})
    if not result or result.matched_count != 1:
        raise HTTPException(404, detail="report not found")
    return {"id": report_id, **{k: v for k, v in update.items() if k in ("status", "admin_note")}}


# --------------------------------------------------------------------------- rate limits


@router.get("/ratelimits")
async def rate_limit_counts(request: Request, days: int = Query(7, ge=1, le=8)):
    redis = request.app.state.redis
    clock = getattr(request.app.state, "clock", None)
    try:
        return await read_stats(redis, days, clock() if clock else datetime.now(timezone.utc).timestamp())
    except Exception:
        raise HTTPException(503, detail="rate-limit counts are temporarily unavailable")


# --------------------------------------------------------------------------- users


class UserPatch(BaseModel):
    status: Literal["active", "disabled"] | None = None
    plan: str | None = Field(None, max_length=40)


def _admin_user(user: dict, question_count: int) -> dict:
    return {
        "id": user["_id"], "email": user["email"], "display_name": user.get("display_name", ""),
        "created_at": conv_svc.as_utc(user.get("created_at")), "last_login_at": conv_svc.as_utc(user.get("last_login_at")),
        "plan": user.get("plan", "free"), "role": user.get("role", "user"), "status": user.get("status", "active"),
        "email_verified": bool(user.get("email_verified")), "question_count": question_count,
    }


@router.get("/users")
async def list_users(
    request: Request,
    query: str | None = Query(None, max_length=100),
    limit: int = Query(25, ge=1, le=100),
    cursor: str | None = Query(None),
):
    db = request.app.state.mongodb
    flt: dict = {}
    if query and query.strip():
        pattern = re.escape(query.strip())
        flt["$or"] = [{"email": {"$regex": pattern, "$options": "i"}}, {"display_name": {"$regex": pattern, "$options": "i"}}]
    if cursor:
        try:
            ts, last_id = conv_svc.decode_cursor(cursor)
        except ValueError:
            raise HTTPException(422, detail="invalid cursor")
        cursor_clause = {"$or": [{"created_at": {"$lt": ts}}, {"created_at": ts, "_id": {"$lt": last_id}}]}
        flt = {"$and": [flt, cursor_clause]} if flt else cursor_clause
    docs = await db[repo.USERS].find(flt).sort([("created_at", -1), ("_id", -1)]).limit(limit + 1).to_list(length=limit + 1)
    page, next_cursor = _page(docs, limit, "_id")
    counts = [await db["query_log"].count_documents({"user_id": u["_id"]}) for u in page]
    return {"users": [_admin_user(u, n) for u, n in zip(page, counts)], "next_cursor": next_cursor}


@router.patch("/users/{user_id}")
async def update_user(user_id: str, body: UserPatch, request: Request, admin: Identity = Depends(require_admin)):
    state = request.app.state
    db = state.mongodb
    if body.status is None and body.plan is None:
        raise HTTPException(422, detail="send status and/or plan")
    user = await repo.find_user_by_id(db, user_id)
    if user is None:
        raise HTTPException(404, detail="user not found")

    update: dict = {}
    if body.status is not None:
        if user_id == admin.user_id and body.status != "active":
            raise HTTPException(400, detail="you cannot disable your own account")
        update["status"] = body.status
    if body.plan is not None:
        allowed = [name for name in state.plans.plans if name != "guest"]
        if body.plan not in allowed:
            raise HTTPException(422, detail=f"plan must be one of: {', '.join(allowed)}")
        if user_id == admin.user_id and body.plan != user.get("plan", "free"):
            raise HTTPException(400, detail="you cannot change your own plan")
        update["plan"] = body.plan

    await db[repo.USERS].update_one({"_id": user_id}, {"$set": update})
    if update.get("status") == "disabled":
        # Nothing new can be minted, and the live-session check stops the current tokens too.
        await sessions.revoke_all_for_user(db, user_id, "disabled_by_admin", state.clock())
    fresh = await repo.find_user_by_id(db, user_id)
    return _admin_user(fresh, await db["query_log"].count_documents({"user_id": user_id}))


# --------------------------------------------------------------------------- knowledge base card


@router.get("/kb")
async def kb_card(request: Request):
    from app.adapters.chaos import get_chaos_config

    library = get_library(request)
    docs = await asyncio.to_thread(library.docs)
    enabled = {d for d, cfg in load_domains_config().items() if cfg.get("enabled", False)}
    visible = [d for d in docs if d.domain in enabled]
    reviewed = sum(1 for d in visible if d.reviewed)
    return {
        "kb_version": getattr(request.app.state, "kb_version", ""),
        "documents": len(visible), "reviewed": reviewed, "unreviewed": len(visible) - reviewed,
        "env": get_settings().ENV,
        "review_enabled": get_settings().ENV == "dev",
        "chaos": get_chaos_config().to_dict(),
        "llm_mode": get_settings().LLM_MODE,
    }


@router.get("/voice")
async def voice_status(request: Request):
    """Engines, their circuit state, model load times and the TTS cache."""
    voice = getattr(request.app.state, "voice", None)
    if voice is None:
        return {"enabled": False}
    return {"enabled": True, **voice.status()}
