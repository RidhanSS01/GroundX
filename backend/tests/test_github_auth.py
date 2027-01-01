"""GitHub OAuth (respx for every GitHub call), account linking rules, unlink, account deletion."""
import json
from urllib.parse import parse_qs, urlparse

import httpx
import pytest
import respx

from app.api.auth import router as auth_router
from app.api.github_auth import (
    AUTHORIZE_URL, EMAILS_URL, TOKEN_URL, USER_URL, pkce_challenge, safe_next,
)
from app.api.github_auth import router as github_router
from app.api.me import router as me_router
from app.auth import passwords, repo

from .auth_helpers import PASSWORD, World

pytestmark = pytest.mark.asyncio


@pytest.fixture
def w():
    return World([auth_router, github_router, me_router])


def mock_github(*, gh_id=4242, login="octo", email="Octo@Example.com", verified=True, primary=True,
                token_response=None, token_status=200, user_status=200, emails=None):
    route_token = respx.post(TOKEN_URL).mock(return_value=httpx.Response(
        token_status, json=token_response if token_response is not None else {"access_token": "gho_secret_token", "token_type": "bearer"},
    ))
    respx.get(USER_URL).mock(return_value=httpx.Response(user_status, json={
        "id": gh_id, "login": login, "name": "Octo Cat", "avatar_url": "https://avatars.example/octo.png",
    }))
    respx.get(EMAILS_URL).mock(return_value=httpx.Response(200, json=emails if emails is not None else [
        {"email": "other@example.com", "primary": False, "verified": True},
        {"email": email, "primary": primary, "verified": verified},
    ]))
    return route_token


async def start(w, c, next_path="/history"):
    r = await c.get("/api/auth/github/start", params={"next": next_path}, follow_redirects=False)
    assert r.status_code == 302
    qs = parse_qs(urlparse(r.headers["location"]).query)
    return r, {k: v[0] for k, v in qs.items()}


async def callback(c, state, code="the-code", **extra):
    return await c.get("/api/auth/github/callback", params={"code": code, "state": state, **extra}, follow_redirects=False)


class TestStart:
    async def test_redirects_to_github_with_state_and_pkce(self, w):
        async with w.client() as c:
            r, q = await start(w, c)
        assert r.headers["location"].startswith(AUTHORIZE_URL)
        assert q["client_id"] == "gh-client" and q["scope"] == "read:user user:email"
        assert q["redirect_uri"] == "http://localhost:8000/api/auth/github/callback"
        assert q["code_challenge_method"] == "S256" and len(q["state"]) >= 32
        stored = json.loads(await w.redis.get(f"oauth:{q['state']}"))
        assert pkce_challenge(stored["code_verifier"]) == q["code_challenge"]
        assert stored["next"] == "/history"
        assert 0 < await w.redis.ttl(f"oauth:{q['state']}") <= 600
        cookie = r.headers["set-cookie"].lower()
        assert f"gx_oauth_state={q['state']}".lower() in cookie and "httponly" in cookie and "max-age=600" in cookie

    async def test_not_configured_is_503(self):
        w = World([github_router], GITHUB_CLIENT_ID="", GITHUB_CLIENT_SECRET="")
        async with w.client() as c:
            assert (await c.get("/api/auth/github/start")).status_code == 503

    async def test_pkce_can_be_switched_off(self):
        w = World([github_router], GITHUB_USE_PKCE=False)
        async with w.client() as c:
            _, q = await start(w, c)
        assert "code_challenge" not in q


class TestOpenRedirectGuard:
    @pytest.mark.parametrize("value,expected", [
        ("/history", "/history"), ("/a/b?x=1", "/a/b?x=1"), (None, "/"), ("", "/"),
        ("https://evil.example", "/"), ("//evil.example", "/"), ("/\\evil.example", "/"),
        ("http://evil.example/x", "/"), ("evil.example", "/"), ("/ok\r\nSet-Cookie: x=1", "/"),
        ("/redirect?to=http://evil.example", "/redirect?to=http://evil.example"),
    ])
    async def test_safe_next(self, value, expected):
        assert safe_next(value) == expected

    async def test_start_stores_a_safe_next_only(self, w):
        async with w.client() as c:
            _, q = await start(w, c, next_path="https://evil.example")
        assert json.loads(await w.redis.get(f"oauth:{q['state']}"))["next"] == "/"


class TestCallback:
    @respx.mock
    async def test_new_user_is_created_verified_without_password(self, w):
        token_route = mock_github()
        async with w.client() as c:
            _, q = await start(w, c)
            r = await callback(c, q["state"])
            assert r.status_code == 302 and r.headers["location"] == "http://localhost:3000/history"
            assert c.cookies.get("gx_access") and c.cookies.get("gx_refresh")
            me = (await c.get("/api/auth/me")).json()
        assert me["email"] == "octo@example.com" and me["email_verified"] is True
        assert me["has_password"] is False and me["identities"][0]["login"] == "octo"
        user = w.db.users.docs[0]
        assert user["password_hash"] is None and user["identities"][0]["provider_user_id"] == "4242"
        sent = parse_qs(token_route.calls[0].request.content.decode())
        assert sent["code_verifier"][0] and sent["client_secret"] == ["gh-secret"] and sent["code"] == ["the-code"]
        assert token_route.calls[0].request.headers["accept"] == "application/json"

    @respx.mock
    async def test_github_token_is_never_stored_or_returned(self, w):
        mock_github()
        async with w.client() as c:
            _, q = await start(w, c)
            r = await callback(c, q["state"])
        everything = json.dumps(w.db.users.docs, default=str) + json.dumps(w.db.refresh_tokens.docs, default=str) + str(r.headers)
        assert "gho_secret_token" not in everything

    @respx.mock
    async def test_returning_user_matched_by_numeric_id_even_if_login_and_email_changed(self, w):
        mock_github()
        async with w.client() as c:
            _, q = await start(w, c)
            await callback(c, q["state"])
        mock_github(login="renamed-octo", email="new@example.com")
        async with w.client() as c:
            _, q = await start(w, c)
            r = await callback(c, q["state"])
            assert r.status_code == 302 and "error" not in r.headers["location"]
        assert len(w.db.users.docs) == 1 and w.db.users.docs[0]["email"] == "octo@example.com"

    @respx.mock
    async def test_links_to_a_verified_local_account_with_the_same_email(self, w):
        async with w.client() as c:
            await w.signup(c, email="octo@example.com")
            await w.post(c, "/api/auth/verify-email/confirm", {"token": w.emails.sent[0]["link"].split("token=")[1]})
        mock_github()
        async with w.client() as c:
            _, q = await start(w, c)
            r = await callback(c, q["state"])
            assert r.headers["location"] == "http://localhost:3000/history"
            me = (await c.get("/api/auth/me")).json()
        assert len(w.db.users.docs) == 1
        assert me["has_password"] is True and [i["provider"] for i in me["identities"]] == ["github"]

    @respx.mock
    async def test_refuses_to_link_an_unverified_local_account(self, w):
        async with w.client() as c:
            await w.signup(c, email="octo@example.com")  # never verified
        mock_github()
        async with w.client() as c:
            _, q = await start(w, c)
            r = await callback(c, q["state"])
            assert "error=link_requires_password_login" in r.headers["location"]
            assert "gx_access" not in c.cookies
        assert w.db.users.docs[0]["identities"] == [] and len(w.db.users.docs) == 1

    @respx.mock
    async def test_requires_a_primary_verified_email(self, w):
        mock_github(verified=False)
        async with w.client() as c:
            _, q = await start(w, c)
            r = await callback(c, q["state"])
        assert "error=github_no_verified_email" in r.headers["location"] and w.db.users.docs == []

    @respx.mock
    async def test_bad_state_is_400(self, w):
        mock_github()
        async with w.client() as c:
            _, q = await start(w, c)
            assert (await callback(c, "forged-state")).status_code == 400
            c.cookies.clear()
            assert (await callback(c, q["state"])).status_code == 400  # no state cookie
        assert w.db.users.docs == []

    @respx.mock
    async def test_state_is_single_use(self, w):
        mock_github()
        async with w.client() as c:
            _, q = await start(w, c)
            assert (await callback(c, q["state"])).status_code == 302
            c.cookies.set("gx_oauth_state", q["state"], path="/api/auth/github")
            assert (await callback(c, q["state"])).status_code == 400

    @respx.mock
    async def test_state_expires_after_ten_minutes(self, w):
        mock_github()
        async with w.client() as c:
            _, q = await start(w, c)
            await w.redis.delete(f"oauth:{q['state']}")  # what the TTL does at 600 s
            assert (await callback(c, q["state"])).status_code == 400

    @respx.mock
    async def test_token_exchange_error_redirects_with_error_and_creates_nothing(self, w):
        mock_github(token_response={"error": "bad_verification_code", "error_description": "expired"})
        async with w.client() as c:
            _, q = await start(w, c)
            r = await callback(c, q["state"])
        assert r.status_code == 302 and "error=github_failed" in r.headers["location"] and w.db.users.docs == []

    @respx.mock
    async def test_github_http_failure_redirects_with_error(self, w):
        mock_github(token_status=500, token_response={})
        async with w.client() as c:
            _, q = await start(w, c)
            r = await callback(c, q["state"])
        assert "error=github_failed" in r.headers["location"]

    @respx.mock
    async def test_user_denies_access(self, w):
        async with w.client() as c:
            _, q = await start(w, c)
            r = await c.get("/api/auth/github/callback", params={"state": q["state"], "error": "access_denied"}, follow_redirects=False)
        assert "error=github_denied" in r.headers["location"]

    @respx.mock
    async def test_next_open_redirect_attempt_lands_on_root(self, w):
        mock_github()
        async with w.client() as c:
            _, q = await start(w, c, next_path="//evil.example/steal")
            r = await callback(c, q["state"])
        assert r.headers["location"] == "http://localhost:3000/"

    @respx.mock
    async def test_disabled_account_is_refused(self, w):
        mock_github()
        async with w.client() as c:
            _, q = await start(w, c)
            await callback(c, q["state"])
        w.db.users.docs[0]["status"] = "disabled"
        async with w.client() as c:
            _, q = await start(w, c)
            r = await callback(c, q["state"])
        assert "error=account_disabled" in r.headers["location"]


class TestUnlinkAndDelete:
    @respx.mock
    async def test_github_only_account_cannot_unlink(self, w):
        mock_github()
        async with w.client() as c:
            _, q = await start(w, c)
            await callback(c, q["state"])
            r = await w.post(c, "/api/me/identities/github/unlink")
        assert r.status_code == 400 and len(w.db.users.docs[0]["identities"]) == 1

    async def test_account_with_password_can_unlink(self, w):
        async with w.client() as c:
            await w.signup(c)
            await w.db.users.update_one({"email": "a@example.com"}, {"$push": {"identities": {
                "provider": "github", "provider_user_id": "1", "login": "x", "linked_at": repo.to_dt(w.clock())}}})
            r = await w.post(c, "/api/me/identities/github/unlink")
            assert r.status_code == 200 and r.json()["identities"] == []
            assert (await w.post(c, "/api/me/identities/github/unlink")).status_code == 404

    async def test_delete_account_removes_everything_of_the_user(self, w):
        async with w.client() as a, w.client() as b:
            await w.signup(a, email="a@example.com")
            await w.signup(b, email="b@example.com")
            uid = w.db.users.docs[0]["_id"]
            await w.db.query_log.insert_one({"query_id": "q1", "user_id": uid})
            await w.db.query_log.insert_one({"query_id": "q2", "user_id": w.db.users.docs[1]["_id"]})
            await w.db.feedback.insert_one({"query_id": "q1", "user_id": uid})
            wrong = await a.request("DELETE", "/api/me", json={"password": "wrong password!!"}, headers={"X-CSRF-Token": a.cookies.get("gx_csrf")})
            assert wrong.status_code == 403
            no_pw = await a.request("DELETE", "/api/me", json={}, headers={"X-CSRF-Token": a.cookies.get("gx_csrf")})
            assert no_pw.status_code == 403
            ok = await a.request("DELETE", "/api/me", json={"password": PASSWORD}, headers={"X-CSRF-Token": a.cookies.get("gx_csrf")})
            assert ok.status_code == 200
        assert [u["email"] for u in w.db.users.docs] == ["b@example.com"]
        assert all(d["user_id"] != uid for d in w.db.refresh_tokens.docs + w.db.auth_tokens.docs)
        assert [d["query_id"] for d in w.db.query_log.docs] == ["q2"] and w.db.feedback.docs == []

    @respx.mock
    async def test_github_only_delete_needs_a_recent_login(self, w):
        mock_github()
        async with w.client() as c:
            _, q = await start(w, c)
            await callback(c, q["state"])
            w.clock.advance(11 * 60)
            h = {"X-CSRF-Token": c.cookies.get("gx_csrf")}
            # access token (15 min) is still valid; the login is not recent any more
            assert (await c.request("DELETE", "/api/me", json={}, headers=h)).status_code == 403
        assert len(w.db.users.docs) == 1
