"""Access JWTs and opaque tokens."""
import hashlib
import secrets
import uuid
from dataclasses import dataclass

import jwt

ALGORITHM = "HS256"
LEEWAY_S = 0


class InvalidTokenError(Exception):
    pass


def sha256_hex(value: str) -> str:
    return hashlib.sha256(value.encode()).hexdigest()


def new_opaque_token() -> str:
    return secrets.token_urlsafe(32)


@dataclass
class AccessClaims:
    sub: str
    role: str
    plan: str
    iat: int
    exp: int
    jti: str
    sid: str | None = None      # the sign-in (refresh-token family) this token belongs to


# HS256 is fine while a single service signs and verifies tokens. Switch to RS256/EdDSA
# when other services need to verify without holding the signing secret.
def create_access_token(
    secret: str, *, user_id: str, role: str, plan: str, now: float,
    ttl_s: int, issuer: str, audience: str, session_id: str | None = None,
) -> str:
    iat = int(now)
    claims = {
        "sub": user_id, "role": role, "plan": plan,
        "iat": iat, "exp": iat + ttl_s, "jti": uuid.uuid4().hex,
        "iss": issuer, "aud": audience, "typ": "access",
    }
    if session_id:
        claims["sid"] = session_id
    return jwt.encode(claims, secret, algorithm=ALGORITHM)


def decode_access_token(
    secret: str, token: str, *, now: float, issuer: str, audience: str,
) -> AccessClaims:
    """Verify signature, algorithm, issuer, audience, type and expiry.

    `algorithms` is always explicit (blocks `alg: none` and algorithm confusion). Expiry is
    checked here against the injected clock instead of PyJWT's wall clock.
    """
    try:
        claims = jwt.decode(
            token,
            secret,
            algorithms=[ALGORITHM],
            audience=audience,
            issuer=issuer,
            options={
                "require": ["exp", "iat", "sub", "jti", "iss", "aud"],
                "verify_exp": False,
                "verify_iat": False,
            },
        )
    except jwt.PyJWTError as exc:
        raise InvalidTokenError(type(exc).__name__) from exc

    if claims.get("typ") != "access":
        raise InvalidTokenError("wrong token type")
    if now >= claims["exp"] + LEEWAY_S:
        raise InvalidTokenError("expired")
    if claims["iat"] > now + 5:
        raise InvalidTokenError("issued in the future")
    return AccessClaims(
        sub=claims["sub"], role=claims.get("role", "user"), plan=claims.get("plan", "free"),
        iat=claims["iat"], exp=claims["exp"], jti=claims["jti"], sid=claims.get("sid"),
    )


def resolve_jwt_secret(secret: str, env: str, warn=None) -> str:
    """Validate the signing secret. Outside dev it is mandatory and must be >= 32 bytes."""
    if len(secret.encode()) >= 32:
        return secret
    if env != "dev":
        raise RuntimeError(
            "JWT_SECRET is missing or shorter than 32 bytes. Generate one with: "
            'python -c "import secrets; print(secrets.token_urlsafe(48))"'
        )
    if warn:
        warn(
            "JWT_SECRET is not set (or under 32 bytes): using an ephemeral secret, "
            "so every restart signs everyone out. Set JWT_SECRET in .env."
        )
    return secrets.token_urlsafe(48)
