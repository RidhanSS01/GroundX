"""Passwords, access tokens, cookies, CSRF and CORS."""
import jwt
import pytest
from argon2 import PasswordHasher

from app.api.auth import router as auth_router
from app.auth import passwords
from app.auth.tokens import InvalidTokenError, create_access_token, decode_access_token, resolve_jwt_secret

from .auth_helpers import PASSWORD, SECRET, World

KW = dict(issuer="groundx", audience="groundx-api")


class TestPasswords:
    def test_hash_is_argon2id_and_verifies(self):
        h = passwords.hash_password(PASSWORD)
        assert h.startswith("$argon2id$")
        assert passwords.verify_password(h, PASSWORD)
        assert not passwords.verify_password(h, PASSWORD + "x")

    def test_garbage_hash_does_not_raise(self):
        assert passwords.verify_password("not-a-hash", PASSWORD) is False

    def test_policy_is_length_only(self):
        for bad in ("short", "x" * 9, "x" * 129):
            with pytest.raises(passwords.PasswordPolicyError):
                passwords.validate_password(bad)
        for good in ("x" * 10, "x" * 128, "alllowercaseletters", "12345678901"):
            passwords.validate_password(good)

    def test_rehash_detects_weaker_parameters(self):
        weak = PasswordHasher(time_cost=1, memory_cost=8, parallelism=1)
        old = passwords.hash_password(PASSWORD, weak)
        assert passwords.needs_rehash(old)
        assert not passwords.needs_rehash(passwords.hash_password(PASSWORD))


class TestAccessTokens:
    def _token(self, now=1000.0, **kw):
        return create_access_token(
            SECRET, user_id="u1", role="user", plan="free", now=now, ttl_s=900, **{**KW, **kw},
        )

    def test_roundtrip_claims(self):
        claims = decode_access_token(SECRET, self._token(), now=1100.0, **KW)
        assert (claims.sub, claims.role, claims.plan) == ("u1", "user", "free")
        assert claims.exp - claims.iat == 900

    def test_expires_on_the_injected_clock(self):
        token = self._token()
        decode_access_token(SECRET, token, now=1899.0, **KW)
        with pytest.raises(InvalidTokenError):
            decode_access_token(SECRET, token, now=1900.0, **KW)

    def test_wrong_secret_issuer_audience_rejected(self):
        token = self._token()
        with pytest.raises(InvalidTokenError):
            decode_access_token("other-secret-" + "y" * 40, token, now=1100.0, **KW)
        with pytest.raises(InvalidTokenError):
            decode_access_token(SECRET, token, now=1100.0, issuer="evil", audience="groundx-api")
        with pytest.raises(InvalidTokenError):
            decode_access_token(SECRET, token, now=1100.0, issuer="groundx", audience="other")

    def test_alg_none_is_rejected(self):
        forged = jwt.encode(
            {"sub": "u1", "exp": 9999999999, "iat": 1, "jti": "x", "iss": "groundx", "aud": "groundx-api", "typ": "access"},
            None, algorithm="none",
        )
        with pytest.raises(InvalidTokenError):
            decode_access_token(SECRET, forged, now=1100.0, **KW)

    def test_other_hmac_algorithm_is_rejected(self):
        forged = jwt.encode(
            {"sub": "u1", "exp": 9999999999, "iat": 1, "jti": "x", "iss": "groundx", "aud": "groundx-api", "typ": "access"},
            SECRET, algorithm="HS512",
        )
        with pytest.raises(InvalidTokenError):
            decode_access_token(SECRET, forged, now=1100.0, **KW)

    def test_wrong_type_and_missing_claims_rejected(self):
        refresh_like = jwt.encode(
            {"sub": "u1", "exp": 9999999999, "iat": 1, "jti": "x", "iss": "groundx", "aud": "groundx-api", "typ": "refresh"},
            SECRET, algorithm="HS256",
        )
        with pytest.raises(InvalidTokenError):
            decode_access_token(SECRET, refresh_like, now=1100.0, **KW)
        no_jti = jwt.encode(
            {"sub": "u1", "exp": 9999999999, "iat": 1, "iss": "groundx", "aud": "groundx-api", "typ": "access"},
            SECRET, algorithm="HS256",
        )
        with pytest.raises(InvalidTokenError):
            decode_access_token(SECRET, no_jti, now=1100.0, **KW)

    def test_secret_rules(self):
        assert resolve_jwt_secret(SECRET, "production") == SECRET
        with pytest.raises(RuntimeError):
            resolve_jwt_secret("", "production")
        with pytest.raises(RuntimeError):
            resolve_jwt_secret("short", "staging")
        warnings = []
        generated = resolve_jwt_secret("", "dev", warnings.append)
        assert len(generated) >= 32 and warnings
        assert resolve_jwt_secret("", "dev") != resolve_jwt_secret("", "dev")


@pytest.mark.asyncio
class TestCsrfAndCookies:
    async def test_post_without_token_is_forbidden(self):
        w = World([auth_router])
        async with w.client() as c:
            r = await c.post("/api/auth/login", json={"email": "a@example.com", "password": PASSWORD})
        assert r.status_code == 403 and r.json()["error"] == "csrf"

    async def test_header_must_match_cookie(self):
        w = World([auth_router])
        async with w.client() as c:
            await w.csrf(c)
            r = await c.post("/api/auth/login", json={"email": "a@example.com", "password": PASSWORD},
                             headers={"X-CSRF-Token": "forged"})
            assert r.status_code == 403
            r = await c.post("/api/auth/login", json={"email": "a@example.com", "password": PASSWORD},
                             headers={"X-CSRF-Token": c.cookies.get("gx_csrf")})
            assert r.status_code == 401  # passed CSRF, failed credentials

    async def test_signup_and_login_are_csrf_protected(self):
        w = World([auth_router])
        async with w.client() as c:
            r = await c.post("/api/auth/signup", json={"email": "a@example.com", "password": PASSWORD, "display_name": "A"})
            assert r.status_code == 403

    async def test_get_never_needs_a_token(self):
        w = World([auth_router])
        async with w.client() as c:
            assert (await c.get("/api/auth/csrf")).status_code == 200

    async def test_csrf_cookie_is_readable_by_js_and_stable(self):
        w = World([auth_router])
        async with w.client() as c:
            r = await c.get("/api/auth/csrf")
            header = next(h for h in r.headers.get_list("set-cookie") if h.startswith("gx_csrf=")).lower()
            assert "httponly" not in header and "samesite=lax" in header
            first = r.json()["csrf_token"]
            assert (await c.get("/api/auth/csrf")).json()["csrf_token"] == first

    async def test_session_cookie_flags(self):
        w = World([auth_router], COOKIE_SECURE=True)
        async with w.client() as c:
            r = await w.signup(c)
        cookies = {h.split("=")[0]: h for h in r.headers.get_list("set-cookie")}
        access, refresh = cookies["gx_access"].lower(), cookies["gx_refresh"].lower()
        assert "httponly" in access and "secure" in access and "samesite=lax" in access and "path=/;" in access + ";"
        assert "max-age=900" in access
        assert "httponly" in refresh and "secure" in refresh and "path=/api/auth" in refresh
        assert "max-age=2592000" in refresh
        assert "httponly" not in cookies["gx_csrf"].lower()

    async def test_cors_is_explicit_and_credentialed(self):
        w = World([auth_router])
        async with w.client() as c:
            ok = await c.options("/api/auth/login", headers={
                "Origin": "http://localhost:3000", "Access-Control-Request-Method": "POST",
                "Access-Control-Request-Headers": "content-type,x-csrf-token"})
            assert ok.headers["access-control-allow-origin"] == "http://localhost:3000"
            assert ok.headers["access-control-allow-credentials"] == "true"
            bad = await c.options("/api/auth/login", headers={
                "Origin": "http://evil.example", "Access-Control-Request-Method": "POST"})
            assert "access-control-allow-origin" not in bad.headers

    async def test_a_403_still_carries_cors_headers(self):
        w = World([auth_router])
        async with w.client() as c:
            r = await c.post("/api/auth/login", json={}, headers={"Origin": "http://localhost:3000"})
        assert r.status_code == 403
        assert r.headers["access-control-allow-origin"] == "http://localhost:3000"

    async def test_wildcard_cors_is_refused(self):
        with pytest.raises(RuntimeError):
            World([auth_router], CORS_ORIGINS="*")


@pytest.mark.asyncio
class TestStartupSecretCheck:
    async def test_startup_fails_outside_dev_without_a_strong_secret(self):
        import fakeredis.aioredis
        from fastapi import FastAPI

        from app.auth.setup import init_auth_state

        from .auth_helpers import make_settings
        from .fake_mongo import FakeDB

        for bad in ("", "short", "x" * 31):
            with pytest.raises(RuntimeError, match="JWT_SECRET"):
                init_auth_state(
                    FastAPI(), settings=make_settings(ENV="production", JWT_SECRET=bad),
                    db=FakeDB(), redis=fakeredis.aioredis.FakeRedis(),
                )
        app = FastAPI()
        init_auth_state(app, settings=make_settings(ENV="production", JWT_SECRET="y" * 32), db=FakeDB(),
                        redis=fakeredis.aioredis.FakeRedis())
        assert app.state.jwt_secret == "y" * 32

    async def test_dev_gets_an_ephemeral_secret(self):
        import fakeredis.aioredis
        from fastapi import FastAPI

        from app.auth.setup import init_auth_state

        from .auth_helpers import make_settings
        from .fake_mongo import FakeDB

        app = FastAPI()
        init_auth_state(app, settings=make_settings(ENV="dev", JWT_SECRET=""), db=FakeDB(), redis=fakeredis.aioredis.FakeRedis())
        assert len(app.state.jwt_secret) >= 32
