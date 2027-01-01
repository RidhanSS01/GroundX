"""Who is calling: a signed-in user (from gx_access) or a guest (gx_guest)."""
import re
import uuid
from dataclasses import dataclass

from fastapi import Depends, HTTPException, Request, Response

from app.auth import repo, sessions
from app.auth.cookies import set_guest_cookie
from app.auth.tokens import InvalidTokenError, decode_access_token

_GUEST_RE = re.compile(r"^[0-9a-f]{32}$")


@dataclass
class Identity:
    kind: str  # "user" | "guest"
    plan: str
    user: dict | None = None
    session_id: str | None = None   # the sign-in this request belongs to (users only)
    guest_id: str | None = None
    issue_guest_cookie: bool = False

    @property
    def user_id(self) -> str | None:
        return self.user["_id"] if self.user else None

    @property
    def subject(self) -> str:
        return f"u:{self.user_id}" if self.user else f"g:{self.guest_id}"

    @property
    def is_admin(self) -> bool:
        return bool(self.user) and self.user.get("role") == "admin"


async def get_identity(request: Request) -> Identity:
    state = request.app.state
    settings = state.settings
    token = request.cookies.get(settings.COOKIE_ACCESS)
    if token:
        try:
            claims = decode_access_token(
                state.jwt_secret, token, now=state.clock(),
                issuer=settings.JWT_ISSUER, audience=settings.JWT_AUDIENCE,
            )
        except InvalidTokenError:
            claims = None
        if claims:
            # Authoritative role/plan/status come from the database, not the token, so a disabled
            # account or a demoted admin loses access immediately instead of when the JWT expires.
            user = await repo.find_user_by_id(state.mongodb, claims.sub)
            if user and user.get("status") == "active":
                # A revoked sign-in (account page, sign out everywhere, password change, disabled
                # user) stops working on the next request, not when its 15-minute token expires.
                # Tokens issued before the sid claim existed have none and are left to expire.
                if claims.sid and not await sessions.is_family_live(state.mongodb, claims.sid):
                    claims = None
                else:
                    return Identity(kind="user", plan=user.get("plan", "free"), user=user, session_id=claims.sid)

    guest = request.cookies.get(settings.COOKIE_GUEST, "")
    if _GUEST_RE.match(guest):
        return Identity(kind="guest", plan="guest", guest_id=guest)
    middleware_id = request.scope.get("gx_guest_id")  # issued by GuestCookieMiddleware for this request
    if middleware_id:
        return Identity(kind="guest", plan="guest", guest_id=middleware_id)
    return Identity(kind="guest", plan="guest", guest_id=uuid.uuid4().hex, issue_guest_cookie=True)


def attach_guest_cookie(response: Response, request: Request, identity: Identity) -> None:
    """Dependencies cannot add headers to a Response the endpoint builds itself (e.g. a
    StreamingResponse), so endpoints call this on the response they return."""
    if identity.issue_guest_cookie and identity.guest_id:
        set_guest_cookie(response, request.app.state.settings, identity.guest_id)


async def require_user(identity: Identity = Depends(get_identity)) -> Identity:
    if identity.kind != "user":
        raise HTTPException(401, detail="not signed in")
    return identity


async def require_admin(identity: Identity = Depends(get_identity)) -> Identity:
    if identity.kind != "user":
        raise HTTPException(401, detail="not signed in")
    if not identity.is_admin:
        raise HTTPException(403, detail="admin only")
    return identity
