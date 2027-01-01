"""The signed-in user's own account: identities and deletion (usage is added with the rate limiter)."""
import asyncio
from datetime import datetime, timezone

from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.encoders import jsonable_encoder
from fastapi.responses import JSONResponse
from pydantic import BaseModel, field_validator

from app.auth import passwords, repo, sessions
from app.auth.cookies import clear_session_cookies
from app.auth.deps import Identity, get_identity, require_user
from app.auth.devices import mask_ip, short_user_agent
from app.ratelimit.edge import configured, edge_guard
from app.services import conversations as conversations_service

router = APIRouter(prefix="/api/me")


class DeleteRequest(BaseModel):
    password: str | None = None


class ProfilePatch(BaseModel):
    display_name: str

    @field_validator("display_name")
    @classmethod
    def _clean(cls, value: str) -> str:
        value = " ".join(value.split())            # trims and collapses whitespace
        if not 1 <= len(value) <= 80:
            raise ValueError("display name must be 1 to 80 characters")
        if any(ord(ch) < 32 for ch in value):
            raise ValueError("display name has invalid characters")
        return value


class PasswordChange(BaseModel):
    current_password: str | None = None
    new_password: str


def _require_recent_login(request: Request, user: dict, message: str) -> None:
    state = request.app.state
    last = repo.as_ts(user.get("last_login_at"))
    if last is None or state.clock() - last > state.settings.RECENT_LOGIN_S:
        raise HTTPException(403, detail=message)


@router.patch("")
async def update_profile(body: ProfilePatch, request: Request, identity: Identity = Depends(require_user)):
    db = request.app.state.mongodb
    await db[repo.USERS].update_one({"_id": identity.user_id}, {"$set": {"display_name": body.display_name}})
    return repo.public_user(await repo.find_user_by_id(db, identity.user_id))


@router.post("/password")
async def set_or_change_password(body: PasswordChange, request: Request, identity: Identity = Depends(require_user)):
    """Change the password (needs the current one) or set the first one on a GitHub-only account
    (needs a recent sign-in). Every other device is signed out; this one stays."""
    from app.api.auth import check_password_policy

    state = request.app.state
    db = state.mongodb
    user = identity.user
    await edge_guard(request, "password_change", user["_id"], *configured(request, "password_change_per_user", 5, 900))
    check_password_policy(body.new_password)

    if user.get("password_hash"):
        ok = body.current_password and await asyncio.to_thread(
            passwords.verify_password, user["password_hash"], body.current_password,
        )
        if not ok:
            raise HTTPException(403, detail="current password is incorrect")
    else:
        _require_recent_login(request, user, "sign in again to set a password")

    new_hash = await asyncio.to_thread(passwords.hash_password, body.new_password)
    await db[repo.USERS].update_one({"_id": user["_id"]}, {"$set": {"password_hash": new_hash}})
    await sessions.revoke_others(db, user["_id"], identity.session_id, "password_changed", state.clock())
    return {"ok": True, "user": repo.public_user(await repo.find_user_by_id(db, user["_id"]))}


def _public_session(doc: dict, current_family: str | None) -> dict:
    return {
        "id": doc["family_id"],
        "created_at": repo.to_dt(repo.as_ts(doc.get("family_created_at") or doc["created_at"])),
        "last_used_at": repo.to_dt(repo.as_ts(doc.get("last_used_at") or doc["created_at"])),
        "device": short_user_agent(doc.get("user_agent")),
        "ip": mask_ip(doc.get("ip")),
        "current": doc["family_id"] == current_family,
    }


@router.get("/sessions")
async def list_sessions(request: Request, identity: Identity = Depends(require_user)):
    state = request.app.state
    docs = await sessions.active_sessions(state.mongodb, identity.user_id, state.clock())
    return {"sessions": [_public_session(d, identity.session_id) for d in docs]}


@router.delete("/sessions/{family_id}")
async def revoke_session(family_id: str, request: Request, identity: Identity = Depends(require_user)):
    state = request.app.state
    db = state.mongodb
    # Someone else's session looks exactly like a missing one.
    owned = await db[repo.REFRESH_TOKENS].find_one({"family_id": family_id, "user_id": identity.user_id})
    if owned is None:
        raise HTTPException(404, detail="session not found")
    is_current = family_id == identity.session_id
    await sessions.revoke_family(db, family_id, "user_revoked", state.clock())
    response = JSONResponse({"ok": True, "current": is_current})
    if is_current:
        clear_session_cookies(response, state.settings)        # revoking this device is signing out
    return response


@router.get("/export")
async def export_my_data(request: Request, identity: Identity = Depends(require_user)):
    """Everything GroundX stores about the person, as a JSON download. Never includes the password
    hash or any token."""
    db = request.app.state.mongodb
    user = identity.user
    conversations = await db[conversations_service.CONVERSATIONS].find({"user_id": user["_id"]}).sort("created_at", 1).to_list(length=None)
    exported = []
    for conv in conversations:
        messages = await conversations_service.list_messages(db, conv["_id"])
        exported.append({
            **conversations_service.public_conversation(conv),
            "messages": [conversations_service.public_message(m) for m in messages],
        })
    feedback = await db["feedback"].find({"user_id": user["_id"]}).sort("created_at", 1).to_list(length=None)
    questions = {
        d["query_id"]: d.get("query")
        for d in await db["query_log"].find({"user_id": user["_id"]}, {"query_id": 1, "query": 1}).to_list(length=None)
    }
    payload = {
        "exported_at": datetime.now(timezone.utc),
        "profile": {
            **repo.public_user(user),
            "created_at": user.get("created_at"), "last_login_at": user.get("last_login_at"),
        },
        "conversations": exported,
        "feedback": [
            {
                "query_id": f.get("query_id"), "question": questions.get(f.get("query_id")),
                "rating": f.get("rating"), "reason": f.get("reason"), "note": f.get("note", ""),
                "created_at": f.get("created_at"),
            }
            for f in feedback
        ],
    }
    day = datetime.now(timezone.utc).strftime("%Y-%m-%d")
    return JSONResponse(
        jsonable_encoder(payload),
        headers={"Content-Disposition": f'attachment; filename="groundx-export-{day}.json"', "Cache-Control": "no-store"},
    )


@router.get("/usage")
async def usage(request: Request, identity: Identity = Depends(get_identity)):
    limiter = getattr(request.app.state, "limiter", None)
    if limiter is None:
        raise HTTPException(503, detail="rate limiting is not configured")
    try:
        data = await limiter.usage(identity)
    except Exception:
        raise HTTPException(503, detail="usage is temporarily unavailable")
    data["kind"] = identity.kind
    return data


@router.post("/identities/github/unlink")
async def unlink_github(request: Request, identity: Identity = Depends(require_user)):
    db = request.app.state.mongodb
    user = identity.user
    if not user.get("password_hash"):
        # Unlinking the only way to sign in would lock the person out of their account.
        raise HTTPException(400, detail="set a password before unlinking GitHub")
    if not any(i.get("provider") == "github" for i in user.get("identities", [])):
        raise HTTPException(404, detail="GitHub is not linked")
    await db[repo.USERS].update_one({"_id": user["_id"]}, {"$pull": {"identities": {"provider": "github"}}})
    fresh = await repo.find_user_by_id(db, user["_id"])
    return repo.public_user(fresh)


@router.delete("")
async def delete_account(request: Request, body: DeleteRequest, identity: Identity = Depends(require_user)):
    state = request.app.state
    db = state.mongodb
    user = identity.user

    if user.get("password_hash"):
        ok = body.password and await asyncio.to_thread(passwords.verify_password, user["password_hash"], body.password)
        if not ok:
            raise HTTPException(403, detail="password required to delete the account")
    else:
        # GitHub-only account: there is no password to confirm, so require a recent sign-in.
        _require_recent_login(request, user, "sign in again to delete the account")

    uid = user["_id"]
    await conversations_service.delete_all_for_user(db, uid)
    for collection in (repo.REFRESH_TOKENS, repo.AUTH_TOKENS, "query_log", "feedback"):
        await db[collection].delete_many({"user_id": uid})
    await db[repo.USERS].delete_one({"_id": uid})

    response = JSONResponse({"ok": True})
    clear_session_cookies(response, state.settings)
    return response
