"""Signup, login, refresh rotation and reuse detection, logout, verification, password reset."""
import asyncio
import logging
import re
from contextlib import asynccontextmanager

import pytest
from argon2 import PasswordHasher
from pymongo.errors import DuplicateKeyError

from app.api.auth import router as auth_router
from app.auth import passwords, repo
from app.auth.tokens import sha256_hex

from .auth_helpers import PASSWORD, World

pytestmark = pytest.mark.asyncio


@pytest.fixture
def w():
    return World([auth_router])


@asynccontextmanager
async def signed_in(world):
    async with world.client() as c:
        await world.signup(c)
        yield c


class TestSignup:
    async def test_creates_user_signs_in_and_never_leaks_the_hash(self, w):
        async with w.client() as c:
            r = await w.signup(c, email="  Ada@Example.COM ", name=" Ada ")
            assert r.status_code == 201
            body = r.json()["user"]
            assert body["email"] == "ada@example.com" and body["display_name"] == "Ada"
            assert body["email_verified"] is False and body["role"] == "user" and body["plan"] == "free"
            assert "password_hash" not in r.text and "argon2" not in r.text
            me = await c.get("/api/auth/me")
            assert me.status_code == 200 and "password_hash" not in me.text
        user = w.db.users.docs[0]
        assert user["password_hash"].startswith("$argon2id$")
        assert user["email_verified"] is False and user["identities"] == [] and user["status"] == "active"
        assert [m["kind"] for m in w.emails.sent] == ["verification"]

    async def test_password_policy_and_email_format(self, w):
        async with w.client() as c:
            assert (await w.signup(c, password="short")).status_code == 422
            assert (await w.signup(c, password="x" * 129)).status_code == 422
            assert (await w.signup(c, email="not-an-email")).status_code == 422
            assert (await w.signup(c, name="   ")).status_code == 422
        assert w.db.users.docs == []

    async def test_existing_email_gets_generic_message_and_no_new_user(self, w):
        async with w.client() as c:
            await w.signup(c)
        async with w.client() as c2:
            r = await w.signup(c2, email="A@example.com", password="another long password")
            assert r.status_code == 202
            assert "set-cookie" not in r.headers or "gx_access" not in r.headers.get("set-cookie", "")
            assert "already" not in r.text.lower() and "exists" not in r.text.lower()
        assert len(w.db.users.docs) == 1
        assert w.emails.sent[-1]["kind"] == "signup_notice"

    async def test_duplicate_key_race_is_treated_like_an_existing_account(self, w, monkeypatch):
        async def boom(*a, **k):
            raise DuplicateKeyError("dup")
        monkeypatch.setattr(repo, "create_user", boom)
        async with w.client() as c:
            assert (await w.signup(c)).status_code == 202


class TestLogin:
    async def _user(self, w):
        async with w.client() as c:
            await w.signup(c)

    async def test_success_sets_cookies_and_last_login(self, w):
        await self._user(w)
        w.clock.advance(60)
        async with w.client() as c:
            r = await w.post(c, "/api/auth/login", {"email": "A@example.com", "password": PASSWORD})
            assert r.status_code == 200
            assert c.cookies.get("gx_access") and c.cookies.get("gx_refresh")
        assert repo.as_ts(w.db.users.docs[0]["last_login_at"]) == w.clock()

    async def test_wrong_password_and_unknown_email_are_indistinguishable(self, w, monkeypatch):
        await self._user(w)
        calls = {"verify": 0, "dummy": 0}
        real_verify, real_dummy = passwords.verify_password, passwords.verify_dummy

        def spy_verify(*a, **k):
            calls["verify"] += 1
            return real_verify(*a, **k)

        def spy_dummy(*a, **k):
            calls["dummy"] += 1
            return real_dummy(*a, **k)

        monkeypatch.setattr(passwords, "verify_password", spy_verify)
        monkeypatch.setattr(passwords, "verify_dummy", spy_dummy)
        async with w.client() as c:
            wrong = await w.post(c, "/api/auth/login", {"email": "a@example.com", "password": "wrong password!!"})
            before = dict(calls)
            unknown = await w.post(c, "/api/auth/login", {"email": "nobody@example.com", "password": "wrong password!!"})
        assert wrong.status_code == unknown.status_code == 401
        assert wrong.json() == unknown.json() == {"detail": "invalid email or password"}
        assert before == {"verify": 1, "dummy": 0}
        # unknown email: the dummy path runs one argon2 verification, like a real check does
        assert calls == {"verify": 2, "dummy": 1} or calls == {"verify": 1 + 1, "dummy": 1}

    async def test_github_only_account_cannot_password_login_and_looks_unknown(self, w):
        await repo.create_user(w.db, email="gh@example.com", password_hash=None, display_name="G", now=w.clock())
        async with w.client() as c:
            r = await w.post(c, "/api/auth/login", {"email": "gh@example.com", "password": PASSWORD})
        assert r.status_code == 401 and r.json() == {"detail": "invalid email or password"}

    async def test_disabled_account_is_refused_after_the_password_checks_out(self, w):
        await self._user(w)
        w.db.users.docs[0]["status"] = "disabled"
        async with w.client() as c:
            assert (await w.post(c, "/api/auth/login", {"email": "a@example.com", "password": PASSWORD})).status_code == 403
            assert (await w.post(c, "/api/auth/login", {"email": "a@example.com", "password": "wrong password!!"})).status_code == 401

    async def test_login_upgrades_a_weak_hash(self, w):
        weak = PasswordHasher(time_cost=1, memory_cost=8, parallelism=1)
        await repo.create_user(w.db, email="old@example.com", password_hash=passwords.hash_password(PASSWORD, weak),
                               display_name="Old", now=w.clock())
        old_hash = w.db.users.docs[0]["password_hash"]
        async with w.client() as c:
            assert (await w.post(c, "/api/auth/login", {"email": "old@example.com", "password": PASSWORD})).status_code == 200
        new_hash = w.db.users.docs[0]["password_hash"]
        assert new_hash != old_hash and not passwords.needs_rehash(new_hash)
        assert passwords.verify_password(new_hash, PASSWORD)

    async def test_me_requires_a_session_and_access_tokens_expire(self, w):
        async with w.client() as c:
            assert (await c.get("/api/auth/me")).status_code == 401
            await w.signup(c)
            assert (await c.get("/api/auth/me")).status_code == 200
            w.clock.advance(15 * 60)
            assert (await c.get("/api/auth/me")).status_code == 401


class TestRefreshRotation:
    async def test_rotation_issues_a_new_token_in_the_same_family(self, w):
        async with signed_in(w) as c:
            first = c.cookies.get("gx_refresh")
            w.clock.advance(60)
            r = await w.post(c, "/api/auth/refresh")
            assert r.status_code == 200
            second = c.cookies.get("gx_refresh")
            assert second and second != first
        old, new = w.db.refresh_tokens.docs
        assert old["token_hash"] == sha256_hex(first) and new["token_hash"] == sha256_hex(second)
        assert old["family_id"] == new["family_id"] and old["replaced_by"] == new["_id"]
        assert old["rotated_at"] is not None and new["rotated_at"] is None

    async def test_only_the_hash_is_stored(self, w):
        async with signed_in(w) as c:
            plain = c.cookies.get("gx_refresh")
        assert all(plain not in str(v) for d in w.db.refresh_tokens.docs for v in d.values())

    async def test_family_lifetime_is_absolute(self, w):
        async with signed_in(w) as c:
            start = repo.as_ts(w.db.refresh_tokens.docs[0]["expires_at"])
            for _ in range(3):
                w.clock.advance(9 * 24 * 3600)
                assert (await w.post(c, "/api/auth/refresh")).status_code == 200
            assert {repo.as_ts(d["expires_at"]) for d in w.db.refresh_tokens.docs} == {start}
            w.clock.advance(4 * 24 * 3600)  # 31 days after sign-in: past the 30-day family limit
            assert (await w.post(c, "/api/auth/refresh")).status_code == 401

    async def test_reuse_after_the_grace_window_revokes_the_whole_family(self, w, caplog):
        async with signed_in(w) as c:
            stolen = c.cookies.get("gx_refresh")
            w.clock.advance(60)
            assert (await w.post(c, "/api/auth/refresh")).status_code == 200
            current = c.cookies.get("gx_refresh")
            w.clock.advance(30)
            with caplog.at_level(logging.WARNING):
                thief = w.client()
                thief.cookies.set("gx_refresh", stolen, path="/api/auth")
                async with thief:
                    r = await w.post(thief, "/api/auth/refresh")
            assert r.status_code == 401 and r.json()["reason"] == "reuse"
            # the legitimate holder of the newest token is logged out as well
            legit = await w.post(c, "/api/auth/refresh")
            assert legit.status_code == 401
        assert all(d["revoked_at"] is not None for d in w.db.refresh_tokens.docs)
        assert {d["revoke_reason"] for d in w.db.refresh_tokens.docs} == {"reuse_detected"}
        text = caplog.text
        user_id, family = w.db.users.docs[0]["_id"], w.db.refresh_tokens.docs[0]["family_id"]
        assert "reuse detected" in text and user_id in text and family in text
        assert stolen not in text and current not in text

    async def test_reuse_clears_cookies(self, w):
        async with signed_in(w) as c:
            stolen = c.cookies.get("gx_refresh")
            w.clock.advance(60)
            await w.post(c, "/api/auth/refresh")
            w.clock.advance(60)
            r = await w.post(c, "/api/auth/refresh")  # c holds the new cookie: ok
            assert r.status_code == 200
            thief = w.client()
            thief.cookies.set("gx_refresh", stolen, path="/api/auth")
            async with thief:
                r = await w.post(thief, "/api/auth/refresh")
        deleted = " ".join(r.headers.get_list("set-cookie")).lower()
        assert "gx_access=" in deleted and "gx_refresh=" in deleted and "max-age=0" in deleted

    async def test_grace_window_returns_409_without_revoking(self, w):
        async with signed_in(w) as c:
            old = c.cookies.get("gx_refresh")
            w.clock.advance(60)
            assert (await w.post(c, "/api/auth/refresh")).status_code == 200
            w.clock.advance(5)
            other_tab = w.client()
            other_tab.cookies.set("gx_refresh", old, path="/api/auth")
            async with other_tab:
                r = await w.post(other_tab, "/api/auth/refresh")
            assert r.status_code == 409 and r.json() == {"error": "retry"}
            assert all(d["revoked_at"] is None for d in w.db.refresh_tokens.docs)
            # the retry carries the cookie the first response set, and works
            assert (await w.post(c, "/api/auth/refresh")).status_code == 200

    async def test_grace_boundary_is_ten_seconds(self, w):
        async with signed_in(w) as c:
            old = c.cookies.get("gx_refresh")
            w.clock.advance(60)
            await w.post(c, "/api/auth/refresh")
            t = w.client()
            t.cookies.set("gx_refresh", old, path="/api/auth")
            async with t:
                w.clock.advance(9.9)
                assert (await w.post(t, "/api/auth/refresh")).status_code == 409
                w.clock.advance(0.2)
                assert (await w.post(t, "/api/auth/refresh")).status_code == 401

    async def test_two_simultaneous_refreshes_one_wins(self, w):
        async with signed_in(w) as c:
            token = c.cookies.get("gx_refresh")
            csrf = c.cookies.get("gx_csrf")

            async def attempt():
                cl = w.client()
                cl.cookies.set("gx_refresh", token, path="/api/auth")
                cl.cookies.set("gx_csrf", csrf)
                async with cl:
                    return await cl.post("/api/auth/refresh", headers={"X-CSRF-Token": csrf})

            results = await asyncio.gather(attempt(), attempt())
        assert sorted(r.status_code for r in results) == [200, 409]
        assert len(w.db.refresh_tokens.docs) == 2

    async def test_expired_unknown_or_missing_token_is_401(self, w):
        async with w.client() as c:
            assert (await w.post(c, "/api/auth/refresh")).status_code == 401
            c.cookies.set("gx_refresh", "nope", path="/api/auth")
            assert (await w.post(c, "/api/auth/refresh")).status_code == 401

    async def test_disabled_user_cannot_refresh(self, w):
        async with signed_in(w) as c:
            w.db.users.docs[0]["status"] = "disabled"
            w.clock.advance(60)
            assert (await w.post(c, "/api/auth/refresh")).status_code == 401
        assert all(d["revoked_at"] is not None for d in w.db.refresh_tokens.docs)


class TestLogout:
    async def test_logout_revokes_the_family_and_clears_cookies(self, w):
        async with w.client() as c:
            await w.signup(c)
            refresh = c.cookies.get("gx_refresh")
            r = await w.post(c, "/api/auth/logout")
            assert r.status_code == 200
        assert all(d["revoke_reason"] == "logout" for d in w.db.refresh_tokens.docs)
        replay = w.client()
        replay.cookies.set("gx_refresh", refresh, path="/api/auth")
        async with replay:
            assert (await w.post(replay, "/api/auth/refresh")).status_code == 401

    async def test_logout_all_revokes_every_family(self, w):
        async with w.client() as phone, w.client() as laptop:
            await w.signup(phone)
            w.clock.advance(1)
            await w.post(laptop, "/api/auth/login", {"email": "a@example.com", "password": PASSWORD})
            assert len({d["family_id"] for d in w.db.refresh_tokens.docs}) == 2
            assert (await w.post(phone, "/api/auth/logout-all")).status_code == 200
        assert all(d["revoked_at"] is not None for d in w.db.refresh_tokens.docs)

    async def test_logout_all_needs_a_session(self, w):
        async with w.client() as c:
            assert (await w.post(c, "/api/auth/logout-all")).status_code == 401


def link_token(link: str) -> str:
    return re.search(r"token=([^&]+)", link).group(1)


class TestEmailFlows:
    async def test_verify_email(self, w):
        async with w.client() as c:
            await w.signup(c)
            token = link_token(w.emails.sent[0]["link"])
            assert (await w.post(c, "/api/auth/verify-email/confirm", {"token": "wrong"})).status_code == 400
            assert (await w.post(c, "/api/auth/verify-email/confirm", {"token": token})).status_code == 200
            assert (await c.get("/api/auth/me")).json()["email_verified"] is True
            assert (await w.post(c, "/api/auth/verify-email/confirm", {"token": token})).status_code == 400  # single use
            assert (await w.post(c, "/api/auth/verify-email/request")).json() == {"status": "already_verified"}

    async def test_verification_token_expires_after_60_minutes_and_is_stored_hashed(self, w):
        async with w.client() as c:
            await w.signup(c)
            token = link_token(w.emails.sent[0]["link"])
            assert w.db.auth_tokens.docs[0]["token_hash"] == sha256_hex(token) and token not in str(w.db.auth_tokens.docs)
            w.clock.advance(60 * 60)
            assert (await w.post(c, "/api/auth/verify-email/confirm", {"token": token})).status_code == 400

    async def test_a_new_link_invalidates_the_old_one(self, w):
        async with w.client() as c:
            await w.signup(c)
            old = link_token(w.emails.sent[0]["link"])
            assert (await w.post(c, "/api/auth/verify-email/request")).status_code == 202
            new = link_token(w.emails.sent[1]["link"])
            assert (await w.post(c, "/api/auth/verify-email/confirm", {"token": old})).status_code == 400
            assert (await w.post(c, "/api/auth/verify-email/confirm", {"token": new})).status_code == 200

    async def test_password_reset_changes_password_revokes_sessions_and_is_single_use(self, w):
        async with w.client() as phone:
            await w.signup(phone)
            r = await w.post(phone, "/api/auth/password-reset/request", {"email": "A@example.com"})
            assert r.status_code == 202
            token = link_token(w.emails.sent[-1]["link"])
            assert w.emails.sent[-1]["kind"] == "password_reset"

            weak = await w.post(phone, "/api/auth/password-reset/confirm", {"token": token, "new_password": "short"})
            assert weak.status_code == 422
            ok = await w.post(phone, "/api/auth/password-reset/confirm", {"token": token, "new_password": "a brand new password"})
            assert ok.status_code == 200
            assert (await w.post(phone, "/api/auth/password-reset/confirm", {"token": token, "new_password": "yet another long one"})).status_code == 400
            assert all(d["revoke_reason"] == "password_reset" for d in w.db.refresh_tokens.docs)
            assert w.db.users.docs[0]["email_verified"] is True
        async with w.client() as c:
            old = await w.post(c, "/api/auth/login", {"email": "a@example.com", "password": PASSWORD})
            new = await w.post(c, "/api/auth/login", {"email": "a@example.com", "password": "a brand new password"})
        assert (old.status_code, new.status_code) == (401, 200)

    async def test_reset_request_never_reveals_whether_the_account_exists(self, w):
        async with w.client() as c:
            await w.signup(c)
            known = await w.post(c, "/api/auth/password-reset/request", {"email": "a@example.com"})
            unknown = await w.post(c, "/api/auth/password-reset/request", {"email": "ghost@example.com"})
            garbage = await w.post(c, "/api/auth/password-reset/request", {"email": "###"})
        assert known.status_code == unknown.status_code == garbage.status_code == 202
        assert known.json() == unknown.json() == garbage.json()
        assert [m["to"] for m in w.emails.sent if m["kind"] == "password_reset"] == ["a@example.com"]

    async def test_reset_token_expires(self, w):
        async with w.client() as c:
            await w.signup(c)
            await w.post(c, "/api/auth/password-reset/request", {"email": "a@example.com"})
            token = link_token(w.emails.sent[-1]["link"])
            w.clock.advance(3601)
            r = await w.post(c, "/api/auth/password-reset/confirm", {"token": token, "new_password": "a brand new password"})
        assert r.status_code == 400
