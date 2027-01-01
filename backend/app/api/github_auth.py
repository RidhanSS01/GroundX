"""GitHub sign-in: OAuth 2.0 authorization code flow with state and PKCE (S256).

GitHub documents PKCE on the authorize request (code_challenge, code_challenge_method=S256) and
code_verifier on the token exchange, so it is used here.
"""
import base64
import hashlib
import hmac
import json
import logging
import secrets
from urllib.parse import urlencode

import httpx
from fastapi import APIRouter, HTTPException, Request
from fastapi.responses import JSONResponse, RedirectResponse
from pymongo.errors import DuplicateKeyError

from app.auth import repo, sessions
from app.auth.cookies import REFRESH_COOKIE_PATH, set_csrf_cookie, set_session_cookies
from app.auth.deps import get_identity
from app.ratelimit.edge import request_ip

router = APIRouter(prefix="/api/auth/github")
logger = logging.getLogger(__name__)

AUTHORIZE_URL = "https://github.com/login/oauth/authorize"
TOKEN_URL = "https://github.com/login/oauth/access_token"
USER_URL = "https://api.github.com/user"
EMAILS_URL = "https://api.github.com/user/emails"
STATE_TTL_S = 600
STATE_COOKIE_PATH = "/api/auth/github"


def safe_next(value: str | None) -> str:
    """Only a same-site relative path is allowed as a post-login destination (no open redirect).

    '//host' is protocol-relative, and browsers treat a backslash like a slash ('/\\host'),
    so both are refused along with anything containing control characters.
    """
    if not value or not value.startswith("/") or value.startswith("//"):
        return "/"
    if "\\" in value or any(ord(ch) < 32 for ch in value) or "://" in value.split("?")[0]:
        return "/"
    return value


def pkce_challenge(verifier: str) -> str:
    return base64.urlsafe_b64encode(hashlib.sha256(verifier.encode()).digest()).rstrip(b"=").decode()


def _frontend(settings, path: str, **query) -> str:
    base = settings.FRONTEND_URL.rstrip("/")
    return f"{base}{path}" + (f"?{urlencode(query)}" if query else "")


def _error_redirect(request: Request, code: str, link: bool = False) -> RedirectResponse:
    # Linking is done from the account page, so its errors go back there instead of the sign-in page.
    target = _frontend(request.app.state.settings, "/account", error=code) if link else _frontend(
        request.app.state.settings, "/login", error=code)
    response = RedirectResponse(target, status_code=302)
    response.delete_cookie(request.app.state.settings.COOKIE_OAUTH_STATE, path=STATE_COOKIE_PATH)
    return response


@router.get("/start")
async def github_start(request: Request, next: str = "/", link: int = 0):
    """Start sign-in, or (link=1) link GitHub to the account that is already signed in."""
    state = request.app.state
    settings = state.settings
    if not settings.GITHUB_CLIENT_ID or not settings.GITHUB_CLIENT_SECRET:
        raise HTTPException(503, detail="GitHub sign-in is not configured")

    link_user_id = None
    if link:
        identity = await get_identity(request)
        if identity.kind != "user":
            return RedirectResponse(_frontend(settings, "/login", next="/account"), status_code=302)
        link_user_id = identity.user_id

    oauth_state = secrets.token_urlsafe(32)
    verifier = secrets.token_urlsafe(64)
    try:
        await state.redis.set(
            f"oauth:{oauth_state}",
            json.dumps({"code_verifier": verifier, "next": safe_next(next), "link_user_id": link_user_id}),
            ex=STATE_TTL_S,
        )
    except Exception as exc:
        logger.error("GitHub sign-in unavailable: redis error %s", type(exc).__name__)
        raise HTTPException(503, detail="sign-in temporarily unavailable") from exc

    params = {
        "client_id": settings.GITHUB_CLIENT_ID,
        "redirect_uri": f"{settings.API_PUBLIC_URL.rstrip('/')}/api/auth/github/callback",
        "scope": "read:user user:email",
        "state": oauth_state,
    }
    if settings.GITHUB_USE_PKCE:
        params["code_challenge"] = pkce_challenge(verifier)
        params["code_challenge_method"] = "S256"

    response = RedirectResponse(f"{AUTHORIZE_URL}?{urlencode(params)}", status_code=302)
    response.set_cookie(
        settings.COOKIE_OAUTH_STATE, oauth_state, max_age=STATE_TTL_S, path=STATE_COOKIE_PATH,
        httponly=True, secure=settings.COOKIE_SECURE, samesite="lax",
    )
    return response


async def _fetch_github_profile(settings, code: str, verifier: str) -> dict | None:
    """Exchange the code and read the profile. The GitHub access token lives only in this
    function: GroundX never needs to call GitHub again, so it is not stored or logged."""
    data = {
        "client_id": settings.GITHUB_CLIENT_ID,
        "client_secret": settings.GITHUB_CLIENT_SECRET,
        "code": code,
        "redirect_uri": f"{settings.API_PUBLIC_URL.rstrip('/')}/api/auth/github/callback",
    }
    if settings.GITHUB_USE_PKCE:
        data["code_verifier"] = verifier
    try:
        async with httpx.AsyncClient(timeout=10) as client:
            token_resp = await client.post(TOKEN_URL, data=data, headers={"Accept": "application/json"})
            body = token_resp.json() if token_resp.status_code == 200 else {}
            access = body.get("access_token")
            # GitHub reports a bad/expired code as HTTP 200 with an `error` field.
            if not access or body.get("error"):
                logger.warning("GitHub token exchange failed: %s", body.get("error", f"http {token_resp.status_code}"))
                return None
            headers = {
                "Authorization": f"Bearer {access}", "Accept": "application/vnd.github+json",
                "User-Agent": "GroundX",
            }
            user_resp = await client.get(USER_URL, headers=headers)
            emails_resp = await client.get(EMAILS_URL, headers=headers)
            if user_resp.status_code != 200 or emails_resp.status_code != 200:
                logger.warning("GitHub profile fetch failed: user=%s emails=%s", user_resp.status_code, emails_resp.status_code)
                return None
            return {"user": user_resp.json(), "emails": emails_resp.json()}
    except (httpx.HTTPError, ValueError) as exc:
        logger.warning("GitHub request failed: %s", type(exc).__name__)
        return None


def primary_verified_email(emails: list[dict]) -> str | None:
    for item in emails:
        if item.get("primary") and item.get("verified"):
            return repo.normalize_email(item["email"])
    return None


async def _complete_link(request: Request, link_user_id: str, profile: dict) -> RedirectResponse:
    """Attach the GitHub identity to the user who started the flow, and nobody else."""
    app_state = request.app.state
    db = app_state.mongodb
    settings = app_state.settings

    # The browser must still be signed in as the person who started this: otherwise whoever
    # holds the browser now would be attaching their GitHub account to someone else's.
    current = await get_identity(request)
    if current.kind != "user" or current.user_id != link_user_id:
        return _error_redirect(request, "session_changed", link=True)

    user = current.user
    gh_user = profile["user"]
    provider_user_id = str(gh_user["id"])
    owner = await repo.find_user_by_identity(db, "github", provider_user_id)
    if owner is not None and owner["_id"] != user["_id"]:
        return _error_redirect(request, "github_already_linked", link=True)
    if owner is None:
        if any(i.get("provider") == "github" for i in user.get("identities", [])):
            return _error_redirect(request, "github_already_linked", link=True)
        identity = {
            "provider": "github", "provider_user_id": provider_user_id, "login": gh_user.get("login", ""),
            "linked_at": repo.to_dt(app_state.clock()),
        }
        try:
            await db[repo.USERS].update_one({"_id": user["_id"]}, {"$push": {"identities": identity}})
        except DuplicateKeyError:
            return _error_redirect(request, "github_already_linked", link=True)
        if not user.get("avatar_url") and gh_user.get("avatar_url"):
            await db[repo.USERS].update_one({"_id": user["_id"]}, {"$set": {"avatar_url": gh_user["avatar_url"]}})

    response = RedirectResponse(_frontend(settings, "/account", linked="github"), status_code=302)
    response.delete_cookie(settings.COOKIE_OAUTH_STATE, path=STATE_COOKIE_PATH)
    return response


@router.get("/callback")
async def github_callback(request: Request, code: str | None = None, state: str | None = None, error: str | None = None):
    app_state = request.app.state
    settings = app_state.settings
    db = app_state.mongodb

    cookie_state = request.cookies.get(settings.COOKIE_OAUTH_STATE, "")
    if not state or not cookie_state or not hmac.compare_digest(state.encode(), cookie_state.encode()):
        raise HTTPException(400, detail="invalid state")
    try:
        # GETDEL: the state is single use, even if everything after this fails.
        stored = await app_state.redis.getdel(f"oauth:{state}")
    except Exception as exc:
        raise HTTPException(503, detail="sign-in temporarily unavailable") from exc
    if not stored:
        raise HTTPException(400, detail="invalid or expired state")
    saved = json.loads(stored)
    linking = bool(saved.get("link_user_id"))

    if error or not code:
        return _error_redirect(request, "github_denied", linking)

    profile = await _fetch_github_profile(settings, code, saved["code_verifier"])
    if profile is None:
        return _error_redirect(request, "github_failed", linking)

    if linking:
        return await _complete_link(request, saved["link_user_id"], profile)

    gh_user, email = profile["user"], primary_verified_email(profile["emails"])
    if not email:
        return _error_redirect(request, "github_no_verified_email")

    # People are identified by GitHub's numeric id; logins can be renamed or reassigned.
    provider_user_id = str(gh_user["id"])
    login = gh_user.get("login", "")
    now = app_state.clock()
    identity = {
        "provider": "github", "provider_user_id": provider_user_id, "login": login,
        "linked_at": repo.to_dt(now),
    }

    user = await repo.find_user_by_identity(db, "github", provider_user_id)
    if user is None:
        local = await repo.find_user_by_email(db, email)
        if local is not None:
            if not local.get("email_verified"):
                # Linking here would let whoever pre-registered the victim's address inherit the
                # GitHub identity (or the reverse), so require a password login first.
                return _error_redirect(request, "link_requires_password_login")
            await db[repo.USERS].update_one({"_id": local["_id"]}, {"$push": {"identities": identity}})
            user = {**local, "identities": [*local.get("identities", []), identity]}
        else:
            try:
                user = await repo.create_user(
                    db, email=email, password_hash=None,
                    display_name=gh_user.get("name") or login or email.split("@")[0],
                    now=now, avatar_url=gh_user.get("avatar_url"), email_verified=True,
                    identities=[identity],
                )
            except DuplicateKeyError:
                user = await repo.find_user_by_identity(db, "github", provider_user_id)
                if user is None:
                    return _error_redirect(request, "github_failed")

    if user.get("status") != "active":
        return _error_redirect(request, "account_disabled")

    updates = {"last_login_at": repo.to_dt(now)}
    if not user.get("avatar_url") and gh_user.get("avatar_url"):
        updates["avatar_url"] = gh_user["avatar_url"]
    await db[repo.USERS].update_one({"_id": user["_id"]}, {"$set": updates})
    user = {**user, **updates}

    session = await sessions.start_session(
        db, settings, app_state.jwt_secret, user, now=now,
        user_agent=request.headers.get("user-agent"), ip=request_ip(request),
    )
    response = RedirectResponse(settings.FRONTEND_URL.rstrip("/") + saved["next"], status_code=302)
    set_session_cookies(response, settings, session.access_token, session.refresh_token, session.refresh_max_age)
    set_csrf_cookie(response, settings)
    response.delete_cookie(settings.COOKIE_OAUTH_STATE, path=STATE_COOKIE_PATH)
    return response
