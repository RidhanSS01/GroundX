"""Refresh-token sessions: issue, rotate with reuse detection, revoke.

A refresh token is an opaque random string stored only as its SHA-256 hash. Tokens form a
*family* (one per login). Rotation hands out a new token in the same family and marks the old
one rotated; presenting a rotated token again means it was copied, so the whole family dies.
The family's lifetime is absolute: a rotated token inherits the old token's expires_at, so
rotation never extends a login past REFRESH_TOKEN_TTL_S from the original sign-in.
"""
import logging
from dataclasses import dataclass

from app.auth import repo
from app.auth.tokens import create_access_token, new_opaque_token, sha256_hex

logger = logging.getLogger(__name__)


@dataclass
class Session:
    access_token: str
    refresh_token: str
    refresh_max_age: int
    family_id: str
    user_id: str


@dataclass
class RotationResult:
    status: str  # "ok" | "grace" | "reuse" | "expired" | "invalid" | "disabled"
    session: Session | None = None
    user: dict | None = None
    family_id: str | None = None


def _access_for(settings, secret: str, user: dict, now: float, family_id: str | None = None) -> str:
    return create_access_token(
        secret, user_id=user["_id"], role=user.get("role", "user"), plan=user.get("plan", "free"),
        now=now, ttl_s=settings.ACCESS_TOKEN_TTL_S, issuer=settings.JWT_ISSUER, audience=settings.JWT_AUDIENCE,
        session_id=family_id,
    )


async def _insert_refresh(
    db, user_id, family_id, expires_at: float, now: float, user_agent, ip, family_created_at: float | None = None,
) -> tuple[str, str]:
    plain = new_opaque_token()
    doc_id = repo.new_id()
    await db[repo.REFRESH_TOKENS].insert_one({
        "_id": doc_id, "user_id": user_id, "family_id": family_id,
        "token_hash": sha256_hex(plain), "created_at": repo.to_dt(now),
        "expires_at": repo.to_dt(expires_at), "rotated_at": None, "revoked_at": None,
        "revoke_reason": None, "replaced_by": None, "user_agent": (user_agent or "")[:200], "ip": ip,
        # Shown on the account page: when this sign-in began and when it was last used (each refresh
        # is a use, so "last used" is accurate to the access-token lifetime, 15 minutes).
        "family_created_at": repo.to_dt(family_created_at if family_created_at is not None else now),
        "last_used_at": repo.to_dt(now),
    })
    return plain, doc_id


async def start_session(db, settings, secret: str, user: dict, *, now: float, user_agent=None, ip=None) -> Session:
    family_id = repo.new_id()
    expires_at = now + settings.REFRESH_TOKEN_TTL_S
    refresh, _ = await _insert_refresh(db, user["_id"], family_id, expires_at, now, user_agent, ip)
    return Session(
        access_token=_access_for(settings, secret, user, now, family_id), refresh_token=refresh,
        refresh_max_age=settings.REFRESH_TOKEN_TTL_S, family_id=family_id, user_id=user["_id"],
    )


async def is_family_live(db, family_id: str) -> bool:
    """A sign-in is live until one of its tokens is revoked (revoking a family revokes them all)."""
    return await db[repo.REFRESH_TOKENS].find_one({"family_id": family_id, "revoked_at": None}) is not None


async def revoke_family(db, family_id: str, reason: str, now: float) -> None:
    await db[repo.REFRESH_TOKENS].update_many(
        {"family_id": family_id, "revoked_at": None},
        {"$set": {"revoked_at": repo.to_dt(now), "revoke_reason": reason}},
    )


async def revoke_all_for_user(db, user_id: str, reason: str, now: float) -> None:
    await db[repo.REFRESH_TOKENS].update_many(
        {"user_id": user_id, "revoked_at": None},
        {"$set": {"revoked_at": repo.to_dt(now), "revoke_reason": reason}},
    )


async def revoke_others(db, user_id: str, keep_family: str | None, reason: str, now: float) -> None:
    """Revoke every session of the user except one (the device making the request)."""
    flt = {"user_id": user_id, "revoked_at": None}
    if keep_family:
        flt["family_id"] = {"$ne": keep_family}
    await db[repo.REFRESH_TOKENS].update_many(flt, {"$set": {"revoked_at": repo.to_dt(now), "revoke_reason": reason}})


async def family_of_token(db, plain: str | None) -> str | None:
    if not plain:
        return None
    doc = await db[repo.REFRESH_TOKENS].find_one({"token_hash": sha256_hex(plain)})
    return doc["family_id"] if doc else None


async def active_sessions(db, user_id: str, now: float) -> list[dict]:
    """One row per live sign-in: the family's current (unrotated, unrevoked, unexpired) token."""
    docs = await db[repo.REFRESH_TOKENS].find({
        "user_id": user_id, "rotated_at": None, "revoked_at": None, "expires_at": {"$gt": repo.to_dt(now)},
    }).to_list(length=None)
    return sorted(docs, key=lambda d: repo.as_ts(d.get("last_used_at") or d["created_at"]) or 0, reverse=True)


async def revoke_by_token(db, plain: str | None, reason: str, now: float) -> None:
    if not plain:
        return
    doc = await db[repo.REFRESH_TOKENS].find_one({"token_hash": sha256_hex(plain)})
    if doc:
        await revoke_family(db, doc["family_id"], reason, now)


async def rotate(db, settings, secret: str, plain: str | None, *, now: float, user_agent=None, ip=None) -> RotationResult:
    if not plain:
        return RotationResult("invalid")
    token_hash = sha256_hex(plain)
    now_dt = repo.to_dt(now)

    # Atomic claim: of two simultaneous refreshes exactly one modifies the document.
    claim = await db[repo.REFRESH_TOKENS].update_one(
        {"token_hash": token_hash, "rotated_at": None, "revoked_at": None, "expires_at": {"$gt": now_dt}},
        {"$set": {"rotated_at": now_dt}},
    )
    doc = await db[repo.REFRESH_TOKENS].find_one({"token_hash": token_hash})
    if doc is None:
        return RotationResult("invalid")

    if not claim or claim.modified_count != 1:
        if doc.get("revoked_at") is not None:
            return await _reuse(db, doc, now)
        rotated_at = repo.as_ts(doc.get("rotated_at"))
        if rotated_at is not None:
            if now - rotated_at < settings.REFRESH_GRACE_S:
                return RotationResult("grace", family_id=doc["family_id"])
            return await _reuse(db, doc, now)
        return RotationResult("expired", family_id=doc["family_id"])

    user = await repo.find_user_by_id(db, doc["user_id"])
    if user is None or user.get("status") != "active":
        await revoke_family(db, doc["family_id"], "user_unavailable", now)
        return RotationResult("disabled", family_id=doc["family_id"])

    expires_at = repo.as_ts(doc["expires_at"])
    family_started = repo.as_ts(doc.get("family_created_at")) or repo.as_ts(doc["created_at"])
    new_plain, new_id = await _insert_refresh(
        db, user["_id"], doc["family_id"], expires_at, now, user_agent, ip, family_created_at=family_started,
    )
    await db[repo.REFRESH_TOKENS].update_one({"_id": doc["_id"]}, {"$set": {"replaced_by": new_id}})
    session = Session(
        access_token=_access_for(settings, secret, user, now, doc["family_id"]), refresh_token=new_plain,
        refresh_max_age=int(expires_at - now), family_id=doc["family_id"], user_id=user["_id"],
    )
    return RotationResult("ok", session=session, user=user, family_id=doc["family_id"])


async def _reuse(db, doc: dict, now: float) -> RotationResult:
    await revoke_family(db, doc["family_id"], "reuse_detected", now)
    # Identifiers only: never the token value.
    logger.warning(
        "SECURITY refresh token reuse detected: user_id=%s family_id=%s; family revoked",
        doc["user_id"], doc["family_id"],
    )
    return RotationResult("reuse", family_id=doc["family_id"])
