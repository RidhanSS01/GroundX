"""Users, refresh/auth tokens and indexes (MongoDB)."""
import logging
import uuid
from datetime import datetime, timezone

logger = logging.getLogger(__name__)

USERS = "users"
REFRESH_TOKENS = "refresh_tokens"
AUTH_TOKENS = "auth_tokens"

PUBLIC_FIELDS = ("id", "email", "display_name", "avatar_url", "role", "plan", "email_verified", "identities")


def to_dt(ts: float) -> datetime:
    return datetime.fromtimestamp(ts, tz=timezone.utc)


def as_ts(value) -> float | None:
    if value is None:
        return None
    if isinstance(value, datetime):
        if value.tzinfo is None:
            value = value.replace(tzinfo=timezone.utc)
        return value.timestamp()
    return float(value)


def normalize_email(email: str) -> str:
    return email.strip().lower()


def new_id() -> str:
    return uuid.uuid4().hex


def public_user(user: dict) -> dict:
    """The only shape of a user that leaves the server: never includes password_hash."""
    identities = [
        {"provider": i["provider"], "login": i.get("login"), "linked_at": i.get("linked_at")}
        for i in user.get("identities", [])
    ]
    return {
        "id": user["_id"],
        "email": user["email"],
        "display_name": user.get("display_name", ""),
        "avatar_url": user.get("avatar_url"),
        "role": user.get("role", "user"),
        "plan": user.get("plan", "free"),
        "email_verified": bool(user.get("email_verified")),
        "has_password": bool(user.get("password_hash")),
        "identities": identities,
    }


async def ensure_indexes(db) -> None:
    await db[USERS].create_index("email", unique=True)
    # Partial: users without identities must not collide on (null, null).
    await db[USERS].create_index(
        [("identities.provider", 1), ("identities.provider_user_id", 1)],
        unique=True,
        partialFilterExpression={"identities.provider": {"$exists": True}},
    )
    await db[REFRESH_TOKENS].create_index("token_hash", unique=True)
    await db[REFRESH_TOKENS].create_index("expires_at", expireAfterSeconds=0)
    await db[REFRESH_TOKENS].create_index("user_id")
    await db[REFRESH_TOKENS].create_index("family_id")
    await db[AUTH_TOKENS].create_index("token_hash", unique=True)
    await db[AUTH_TOKENS].create_index("expires_at", expireAfterSeconds=0)
    await db[AUTH_TOKENS].create_index("user_id")
    await db["query_log"].create_index("user_id")
    await db["query_log"].create_index("guest_id")
    await db["feedback"].create_index("user_id")
    await db["feedback"].create_index("guest_id")


async def find_user_by_email(db, email: str) -> dict | None:
    return await db[USERS].find_one({"email": normalize_email(email)})


async def find_user_by_id(db, user_id: str) -> dict | None:
    return await db[USERS].find_one({"_id": user_id})


async def find_user_by_identity(db, provider: str, provider_user_id: str) -> dict | None:
    return await db[USERS].find_one({
        "identities": {"$elemMatch": {"provider": provider, "provider_user_id": provider_user_id}},
    })


async def create_user(
    db, *, email: str, password_hash: str | None, display_name: str, now: float,
    avatar_url: str | None = None, email_verified: bool = False,
    identities: list[dict] | None = None,
) -> dict:
    user = {
        "_id": new_id(),
        "email": normalize_email(email),
        "password_hash": password_hash,
        "display_name": display_name,
        "avatar_url": avatar_url,
        "role": "user",
        "plan": "free",
        "status": "active",
        "email_verified": email_verified,
        "identities": identities or [],
        "created_at": to_dt(now),
        "last_login_at": None,
    }
    await db[USERS].insert_one(user)
    return user


async def promote_to_admin(db, email: str) -> bool:
    """Make an existing user an admin (role and unlimited plan). Returns False if no such user."""
    result = await db[USERS].update_one(
        {"email": normalize_email(email)}, {"$set": {"role": "admin", "plan": "admin"}},
    )
    return bool(result and result.matched_count)
