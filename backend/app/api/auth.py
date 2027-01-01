"""Account endpoints: signup, login, refresh rotation, logout, email verification, password reset."""
import asyncio
import logging
import re
from urllib.parse import quote

from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import JSONResponse
from pydantic import BaseModel
from pymongo.errors import DuplicateKeyError

from app.auth import passwords, repo, sessions
from app.auth.cookies import clear_session_cookies, new_csrf_token, set_csrf_cookie, set_session_cookies
from app.auth.deps import Identity, require_user
from app.auth.tokens import new_opaque_token, sha256_hex
from app.ratelimit.edge import configured, edge_guard, request_ip

router = APIRouter(prefix="/api/auth")
logger = logging.getLogger(__name__)

EMAIL_RE = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")
GENERIC_SIGNUP = "If this email can be registered, you are all set. Check your inbox for next steps."
INVALID_LOGIN = "invalid email or password"


class SignupRequest(BaseModel):
    email: str
    password: str
    display_name: str


class LoginRequest(BaseModel):
    email: str
    password: str


class TokenRequest(BaseModel):
    token: str


class ResetRequest(BaseModel):
    email: str


class ResetConfirm(BaseModel):
    token: str
    new_password: str


def clean_email(raw: str) -> str:
    email = repo.normalize_email(raw)
    if len(email) > 254 or not EMAIL_RE.match(email):
        raise HTTPException(422, detail="enter a valid email address")
    return email


def check_password_policy(password: str) -> None:
    try:
        passwords.validate_password(password)
    except passwords.PasswordPolicyError as exc:
        raise HTTPException(422, detail=str(exc)) from exc


async def session_response(request: Request, user: dict, status_code: int = 200) -> JSONResponse:
    state = request.app.state
    settings = state.settings
    session = await sessions.start_session(
        state.mongodb, settings, state.jwt_secret, user, now=state.clock(),
        user_agent=request.headers.get("user-agent"), ip=request_ip(request),
    )
    response = JSONResponse(status_code=status_code, content={"user": repo.public_user(user)})
    set_session_cookies(response, settings, session.access_token, session.refresh_token, session.refresh_max_age)
    # Rotate the CSRF token on every privilege change (sign-in).
    set_csrf_cookie(response, settings)
    return response


async def issue_email_token(request: Request, user_id: str, purpose: str) -> str:
    state = request.app.state
    now = state.clock()
    db = state.mongodb
    # Only the newest link works.
    await db[repo.AUTH_TOKENS].update_many(
        {"user_id": user_id, "purpose": purpose, "used_at": None},
        {"$set": {"used_at": repo.to_dt(now)}},
    )
    plain = new_opaque_token()
    await db[repo.AUTH_TOKENS].insert_one({
        "_id": repo.new_id(), "user_id": user_id, "purpose": purpose,
        "token_hash": sha256_hex(plain), "created_at": repo.to_dt(now),
        "expires_at": repo.to_dt(now + state.settings.EMAIL_TOKEN_TTL_S), "used_at": None,
    })
    return plain


async def consume_email_token(request: Request, plain: str, purpose: str) -> dict | None:
    state = request.app.state
    now = state.clock()
    doc = await state.mongodb[repo.AUTH_TOKENS].find_one({"token_hash": sha256_hex(plain), "purpose": purpose})
    if not doc or doc.get("used_at") is not None or repo.as_ts(doc["expires_at"]) <= now:
        return None
    # Single use: only the caller whose update modifies the row wins a concurrent race.
    claim = await state.mongodb[repo.AUTH_TOKENS].update_one(
        {"_id": doc["_id"], "used_at": None}, {"$set": {"used_at": repo.to_dt(now)}},
    )
    if not claim or claim.modified_count != 1:
        return None
    return doc


@router.get("/csrf")
async def get_csrf(request: Request):
    settings = request.app.state.settings
    existing = request.cookies.get(settings.COOKIE_CSRF)
    token = existing or new_csrf_token()
    response = JSONResponse({"csrf_token": token})
    if not existing:
        set_csrf_cookie(response, settings, token)
    return response


@router.post("/signup")
async def signup(request: Request, body: SignupRequest):
    state = request.app.state
    await edge_guard(request, "signup_ip", request_ip(request), *configured(request, "signup_per_ip", 5, 3600))
    email = clean_email(body.email)
    check_password_policy(body.password)
    display_name = body.display_name.strip()
    if not 1 <= len(display_name) <= 60:
        raise HTTPException(422, detail="display name must be 1-60 characters")

    # A known email gets the same generic message and a notice to the real owner. Status code
    # still differs from a fresh signup (202 vs 201); see ISSUES.md for the residual leak.
    if await repo.find_user_by_email(state.mongodb, email):
        await state.email_sender.send_signup_notice(email)
        return JSONResponse(status_code=202, content={"message": GENERIC_SIGNUP})

    password_hash = await asyncio.to_thread(passwords.hash_password, body.password)
    try:
        user = await repo.create_user(
            state.mongodb, email=email, password_hash=password_hash,
            display_name=display_name, now=state.clock(),
        )
    except DuplicateKeyError:
        await state.email_sender.send_signup_notice(email)
        return JSONResponse(status_code=202, content={"message": GENERIC_SIGNUP})

    token = await issue_email_token(request, user["_id"], "verify_email")
    link = f"{state.settings.FRONTEND_URL}/verify-email?token={quote(token)}"
    await state.email_sender.send_verification(email, link)
    return await session_response(request, user, status_code=201)


@router.post("/login")
async def login(request: Request, body: LoginRequest):
    state = request.app.state
    email = repo.normalize_email(body.email)
    await edge_guard(request, "login_ip", request_ip(request), *configured(request, "login_per_ip", 20, 900))
    await edge_guard(request, "login_email", email, *configured(request, "login_per_email", 5, 900))

    user = await repo.find_user_by_email(state.mongodb, email)
    stored_hash = user.get("password_hash") if user else None
    if not stored_hash:
        # Unknown email, or a GitHub-only account: spend the same argon2 time as a real check
        # and return the identical error, so neither the body nor the timing reveals which.
        await asyncio.to_thread(passwords.verify_dummy, body.password)
        raise HTTPException(401, detail=INVALID_LOGIN)

    if not await asyncio.to_thread(passwords.verify_password, stored_hash, body.password):
        raise HTTPException(401, detail=INVALID_LOGIN)
    if user.get("status") != "active":
        raise HTTPException(403, detail="this account is disabled")

    updates = {"last_login_at": repo.to_dt(state.clock())}
    if passwords.needs_rehash(stored_hash):
        updates["password_hash"] = await asyncio.to_thread(passwords.hash_password, body.password)
    await state.mongodb[repo.USERS].update_one({"_id": user["_id"]}, {"$set": updates})
    user = {**user, **updates}
    return await session_response(request, user)


@router.post("/refresh")
async def refresh(request: Request):
    state = request.app.state
    settings = state.settings
    result = await sessions.rotate(
        state.mongodb, settings, state.jwt_secret, request.cookies.get(settings.COOKIE_REFRESH),
        now=state.clock(), user_agent=request.headers.get("user-agent"), ip=request_ip(request),
    )
    if result.status == "ok":
        response = JSONResponse({"user": repo.public_user(result.user)})
        set_session_cookies(
            response, settings, result.session.access_token,
            result.session.refresh_token, result.session.refresh_max_age,
        )
        return response
    if result.status == "grace":
        # Another tab rotated this token a moment ago; its Set-Cookie already reached the browser,
        # so one retry will carry the new token. Revoking here would sign out a harmless race.
        return JSONResponse(status_code=409, content={"error": "retry"})
    response = JSONResponse(status_code=401, content={"detail": "session expired", "reason": result.status})
    clear_session_cookies(response, settings)
    return response


@router.post("/logout")
async def logout(request: Request):
    state = request.app.state
    settings = state.settings
    await sessions.revoke_by_token(
        state.mongodb, request.cookies.get(settings.COOKIE_REFRESH), "logout", state.clock(),
    )
    response = JSONResponse({"ok": True})
    clear_session_cookies(response, settings)
    return response


@router.post("/logout-all")
async def logout_all(request: Request, identity: Identity = Depends(require_user)):
    state = request.app.state
    await sessions.revoke_all_for_user(state.mongodb, identity.user_id, "logout_all", state.clock())
    response = JSONResponse({"ok": True})
    clear_session_cookies(response, state.settings)
    return response


@router.get("/me")
async def me(identity: Identity = Depends(require_user)):
    return repo.public_user(identity.user)


@router.post("/verify-email/request")
async def verify_email_request(request: Request, identity: Identity = Depends(require_user)):
    state = request.app.state
    user = identity.user
    if user.get("email_verified"):
        return {"status": "already_verified"}
    token = await issue_email_token(request, user["_id"], "verify_email")
    link = f"{state.settings.FRONTEND_URL}/verify-email?token={quote(token)}"
    await state.email_sender.send_verification(user["email"], link)
    return JSONResponse(status_code=202, content={"status": "sent"})


@router.post("/verify-email/confirm")
async def verify_email_confirm(request: Request, body: TokenRequest):
    doc = await consume_email_token(request, body.token, "verify_email")
    if not doc:
        raise HTTPException(400, detail="invalid or expired token")
    await request.app.state.mongodb[repo.USERS].update_one(
        {"_id": doc["user_id"]}, {"$set": {"email_verified": True}},
    )
    return {"ok": True}


@router.post("/password-reset/request")
async def password_reset_request(request: Request, body: ResetRequest):
    state = request.app.state
    email = repo.normalize_email(body.email)
    await edge_guard(request, "reset_email", email, *configured(request, "reset_per_email", 3, 3600))
    user = await repo.find_user_by_email(state.mongodb, email) if EMAIL_RE.match(email) else None
    if user and user.get("status") == "active":
        token = await issue_email_token(request, user["_id"], "password_reset")
        link = f"{state.settings.FRONTEND_URL}/reset-password?token={quote(token)}"
        await state.email_sender.send_password_reset(email, link)
    # Same response whether or not the account exists.
    return JSONResponse(status_code=202, content={"message": "If that account exists, a reset link is on its way."})


@router.post("/password-reset/confirm")
async def password_reset_confirm(request: Request, body: ResetConfirm):
    state = request.app.state
    check_password_policy(body.new_password)
    doc = await consume_email_token(request, body.token, "password_reset")
    if not doc:
        raise HTTPException(400, detail="invalid or expired token")
    new_hash = await asyncio.to_thread(passwords.hash_password, body.new_password)
    # Receiving the link proves control of the mailbox, so the email counts as verified too.
    await state.mongodb[repo.USERS].update_one(
        {"_id": doc["user_id"]}, {"$set": {"password_hash": new_hash, "email_verified": True}},
    )
    await sessions.revoke_all_for_user(state.mongodb, doc["user_id"], "password_reset", state.clock())
    response = JSONResponse({"ok": True})
    clear_session_cookies(response, state.settings)
    return response
