"""Account API: profile, password, sessions, export, usage history, GitHub linking."""
import json
from urllib.parse import parse_qs, urlparse

import httpx
import pytest
import respx

from app.api.auth import router as auth_router
from app.api.github_auth import EMAILS_URL, TOKEN_URL, USER_URL
from app.api.github_auth import router as github_router
from app.api.me import router as me_router
from app.auth import passwords, repo
from app.auth.devices import mask_ip, short_user_agent

from .auth_helpers import PASSWORD, World

pytestmark = pytest.mark.asyncio

CHROME_MAC = "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/130.0.0.0 Safari/537.36"
FIREFOX_WIN = "Mozilla/5.0 (Windows NT 10.0; Win64; x64; rv:131.0) Gecko/20100101 Firefox/131.0"
SAFARI_IOS = "Mozilla/5.0 (iPhone; CPU iPhone OS 18_0 like Mac OS X) AppleWebKit/605.1.15 (KHTML, like Gecko) Version/18.0 Mobile/15E148 Safari/604.1"
EDGE_WIN = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/130.0.0.0 Safari/537.36 Edg/130.0.0.0"


@pytest.fixture
def w():
    return World([auth_router, github_router, me_router])


class TestDevices:
    @pytest.mark.parametrize("ua,expected", [
        (CHROME_MAC, "Chrome on macOS"), (FIREFOX_WIN, "Firefox on Windows"), (SAFARI_IOS, "Safari on iOS"),
        (EDGE_WIN, "Edge on Windows"), (None, "Unknown device"), ("", "Unknown device"), ("curl/8.4.0", "curl"),
    ])
    async def test_short_user_agent(self, ua, expected):
        assert short_user_agent(ua) == expected

    @pytest.mark.parametrize("ip,expected", [
        ("203.0.113.77", "203.0.113.0/24"), ("2001:db8:abcd:12:1:2:3:4", "2001:db8:abcd::/48"),
        (None, None), ("not-an-ip", None),
    ])
    async def test_mask_ip(self, ip, expected):
        assert mask_ip(ip) == expected


class TestProfile:
    async def test_display_name_is_trimmed_and_saved(self, w):
        c, uid = await w.user_client()
        r = await w.post_method(c, "PATCH", "/api/me", {"display_name": "  Grace   Hopper "})
        assert r.status_code == 200 and r.json()["display_name"] == "Grace Hopper"
        assert "password_hash" not in json.dumps(r.json())
        assert (await repo.find_user_by_id(w.db, uid))["display_name"] == "Grace Hopper"

    @pytest.mark.parametrize("name", ["", "   ", "x" * 81, "bad\x07name"])
    async def test_invalid_names_are_422(self, w, name):
        c, _ = await w.user_client()
        assert (await w.post_method(c, "PATCH", "/api/me", {"display_name": name})).status_code == 422

    async def test_guests_cannot_edit(self, w):
        async with w.client() as c:
            assert (await w.post_method(c, "PATCH", "/api/me", {"display_name": "x"})).status_code == 401


class TestPassword:
    async def test_change_needs_the_current_password(self, w):
        c, uid = await w.user_client()
        bad = await w.post(c, "/api/me/password", {"current_password": "wrong wrong wrong", "new_password": "a brand new long password"})
        assert bad.status_code == 403
        none = await w.post(c, "/api/me/password", {"new_password": "a brand new long password"})
        assert none.status_code == 403
        ok = await w.post(c, "/api/me/password", {"current_password": PASSWORD, "new_password": "a brand new long password"})
        assert ok.status_code == 200 and ok.json()["user"]["has_password"] is True
        user = await repo.find_user_by_id(w.db, uid)
        assert passwords.verify_password(user["password_hash"], "a brand new long password")

    async def test_policy_is_enforced(self, w):
        c, _ = await w.user_client()
        r = await w.post(c, "/api/me/password", {"current_password": PASSWORD, "new_password": "short"})
        assert r.status_code == 422

    async def test_other_devices_are_signed_out_but_this_one_stays(self, w):
        c1, uid = await w.user_client()
        c2 = w.client()
        await c2.__aenter__()
        assert (await w.post(c2, "/api/auth/login", {"email": "a@example.com", "password": PASSWORD})).status_code == 200
        r = await w.post(c1, "/api/me/password", {"current_password": PASSWORD, "new_password": "a brand new long password"})
        assert r.status_code == 200
        w.clock.advance(1)
        assert (await w.post(c1, "/api/auth/refresh")).status_code == 200           # this device continues
        assert (await w.post(c2, "/api/auth/refresh")).status_code == 401           # the other one is signed out
        await c2.aclose()

    async def test_a_github_only_account_can_set_a_password_after_a_recent_sign_in(self, w):
        c, uid = await w.user_client()
        await w.db.users.update_one({"_id": uid}, {"$set": {"password_hash": None, "last_login_at": repo.to_dt(w.clock())}})
        ok = await w.post(c, "/api/me/password", {"new_password": "a brand new long password"})
        assert ok.status_code == 200 and ok.json()["user"]["has_password"] is True

    async def test_a_github_only_account_with_an_old_sign_in_must_sign_in_again(self, w):
        c, uid = await w.user_client()
        await w.db.users.update_one({"_id": uid}, {"$set": {"password_hash": None, "last_login_at": repo.to_dt(w.clock() - 3600)}})
        r = await w.post(c, "/api/me/password", {"new_password": "a brand new long password"})
        assert r.status_code == 403

    async def test_guessing_the_current_password_is_rate_limited(self, w):
        c, _ = await w.user_client()
        codes = [(await w.post(c, "/api/me/password", {"current_password": f"wrong guess {i}", "new_password": "a brand new long password"})).status_code for i in range(6)]
        assert codes == [403] * 5 + [429]


class TestSessions:
    async def _second_device(self, w, ua):
        c2 = w.client(headers={"user-agent": ua})
        await c2.__aenter__()
        assert (await w.post(c2, "/api/auth/login", {"email": "a@example.com", "password": PASSWORD})).status_code == 200
        return c2

    async def test_lists_active_sessions_marks_this_device_and_masks_ip(self, w):
        c1, _ = await w.user_client(headers={"user-agent": CHROME_MAC})
        c2 = await self._second_device(w, FIREFOX_WIN)
        listing = (await c1.get("/api/me/sessions")).json()["sessions"]
        assert len(listing) == 2
        mine = next(s for s in listing if s["current"])
        other = next(s for s in listing if not s["current"])
        assert mine["device"] == "Chrome on macOS" and other["device"] == "Firefox on Windows"
        assert mine["ip"] == "203.0.113.0/24"
        assert set(mine) == {"id", "created_at", "last_used_at", "device", "ip", "current"}
        blob = json.dumps(listing)
        assert "203.0.113.9" not in blob and "token" not in blob
        await c2.aclose()

    async def test_last_used_moves_forward_on_refresh_and_created_stays(self, w):
        c, _ = await w.user_client(headers={"user-agent": CHROME_MAC})
        first = (await c.get("/api/me/sessions")).json()["sessions"][0]
        w.clock.advance(900)
        assert (await w.post(c, "/api/auth/refresh")).status_code == 200
        after = (await c.get("/api/me/sessions")).json()["sessions"]
        assert len(after) == 1 and after[0]["id"] == first["id"]
        assert after[0]["created_at"] == first["created_at"] and after[0]["last_used_at"] > first["last_used_at"]

    async def test_revoking_another_session_signs_that_device_out_on_its_next_request(self, w):
        c1, _ = await w.user_client()
        c2 = await self._second_device(w, FIREFOX_WIN)
        other = next(s for s in (await c1.get("/api/me/sessions")).json()["sessions"] if not s["current"])
        r = await c1.delete(f"/api/me/sessions/{other['id']}", headers={"X-CSRF-Token": c1.cookies.get("gx_csrf")})
        assert r.status_code == 200 and r.json() == {"ok": True, "current": False}
        w.clock.advance(1)
        assert (await w.post(c2, "/api/auth/refresh")).status_code == 401
        assert (await w.post(c1, "/api/auth/refresh")).status_code == 200
        assert len((await c1.get("/api/me/sessions")).json()["sessions"]) == 1
        await c2.aclose()

    async def test_revoking_this_device_signs_it_out(self, w):
        c, _ = await w.user_client()
        mine = (await c.get("/api/me/sessions")).json()["sessions"][0]
        r = await c.delete(f"/api/me/sessions/{mine['id']}", headers={"X-CSRF-Token": c.cookies.get("gx_csrf")})
        assert r.json()["current"] is True
        assert "gx_refresh" not in c.cookies or not c.cookies.get("gx_refresh")

    async def test_someone_elses_session_is_a_404(self, w):
        alice, _ = await w.user_client("alice@example.com", "Alice")
        bob, _ = await w.user_client("bob@example.com", "Bob")
        theirs = (await alice.get("/api/me/sessions")).json()["sessions"][0]["id"]
        r = await bob.delete(f"/api/me/sessions/{theirs}", headers={"X-CSRF-Token": bob.cookies.get("gx_csrf")})
        assert r.status_code == 404
        assert len((await alice.get("/api/me/sessions")).json()["sessions"]) == 1       # untouched

    async def test_sign_out_everywhere_kills_all(self, w):
        c1, _ = await w.user_client()
        c2 = await self._second_device(w, FIREFOX_WIN)
        assert (await w.post(c1, "/api/auth/logout-all")).status_code == 200
        assert (await w.post(c2, "/api/auth/refresh")).status_code == 401
        await c2.aclose()

    async def test_revoked_sessions_stop_working_on_the_very_next_request_not_after_15_minutes(self, w):
        c1, _ = await w.user_client()
        c2 = await self._second_device(w, FIREFOX_WIN)
        assert (await c2.get("/api/auth/me")).status_code == 200
        other = next(s for s in (await c1.get("/api/me/sessions")).json()["sessions"] if not s["current"])
        await c1.delete(f"/api/me/sessions/{other['id']}", headers={"X-CSRF-Token": c1.cookies.get("gx_csrf")})
        # no clock advance: c2's access token is still within its 15 minutes
        assert (await c2.get("/api/auth/me")).status_code == 401
        assert (await c1.get("/api/auth/me")).status_code == 200
        await c2.aclose()

    async def test_a_copied_access_cookie_dies_with_logout(self, w):
        c, _ = await w.user_client()
        stolen = c.cookies.get("gx_access")
        await w.post(c, "/api/auth/logout")
        async with w.client(cookies={"gx_access": stolen}) as thief:
            assert (await thief.get("/api/auth/me")).status_code == 401

    async def test_expired_sessions_are_not_listed(self, w):
        _c, uid = await w.user_client()
        from app.auth import sessions
        assert len(await sessions.active_sessions(w.db, uid, w.clock())) == 1
        assert await sessions.active_sessions(w.db, uid, w.clock() + 31 * 24 * 3600) == []


class TestExport:
    async def test_export_has_the_users_data_only_and_no_secrets(self, w):
        alice, aid = await w.user_client("alice@example.com", "Alice")
        bob, bid = await w.user_client("bob@example.com", "Bob")
        now = repo.to_dt(w.clock())
        for uid, cid, text in ((aid, "c-alice", "alice question"), (bid, "c-bob", "bob question")):
            await w.db.conversations.insert_one({"_id": cid, "user_id": uid, "title": text, "domains": None, "created_at": now, "updated_at": now, "archived": False, "message_count": 2})
            await w.db.messages.insert_one({"_id": f"m-{cid}-1", "conversation_id": cid, "role": "user", "content": text, "created_at": now, "seq": 1})
            await w.db.messages.insert_one({"_id": f"m-{cid}-2", "conversation_id": cid, "role": "assistant", "content": "answer " + text, "created_at": now, "seq": 2})
            await w.db.query_log.insert_one({"query_id": f"q-{cid}", "user_id": uid, "query": text})
            await w.db.feedback.insert_one({"query_id": f"q-{cid}", "user_id": uid, "rating": "down", "reason": "wrong", "note": "n", "created_at": now})
        r = await alice.get("/api/me/export")
        assert r.status_code == 200
        assert "attachment" in r.headers["content-disposition"] and ".json" in r.headers["content-disposition"]
        data = r.json()
        assert data["profile"]["email"] == "alice@example.com"
        assert [c["id"] for c in data["conversations"]] == ["c-alice"]
        assert [m["role"] for m in data["conversations"][0]["messages"]] == ["user", "assistant"]
        assert data["feedback"] == [{"query_id": "q-c-alice", "question": "alice question", "rating": "down", "reason": "wrong", "note": "n", "created_at": data["feedback"][0]["created_at"]}]
        blob = r.text.lower()
        assert "bob question" not in blob and "password_hash" not in blob and "argon2" not in blob and "token_hash" not in blob

    async def test_guests_cannot_export(self, w):
        async with w.client() as c:
            assert (await c.get("/api/me/export")).status_code == 401


class TestUsageHistory:
    async def test_seven_days_of_history_oldest_first_with_today_last(self, w):
        import datetime as dt
        c, uid = await w.user_client()
        today = dt.datetime.fromtimestamp(w.clock(), tz=dt.timezone.utc).date()
        for back, used in ((1, 12), (3, 40), (6, 7), (8, 99)):
            await w.redis.set(f"rl:day:u:{uid}:{(today - dt.timedelta(days=back)).isoformat()}", used)
        await w.redis.set(f"rl:day:u:{uid}:{today.isoformat()}", 5)
        data = (await c.get("/api/me/usage")).json()
        hist = data["history"]
        assert len(hist) == 7                                   # the last 7 days, today included
        assert hist[0]["date"] == (today - dt.timedelta(days=6)).isoformat() and hist[-1] == {"date": today.isoformat(), "used": 5}
        by_date = {h["date"]: h["used"] for h in hist}
        assert by_date[(today - dt.timedelta(days=1)).isoformat()] == 12
        assert by_date[(today - dt.timedelta(days=3)).isoformat()] == 40
        assert by_date[(today - dt.timedelta(days=6)).isoformat()] == 7
        assert (today - dt.timedelta(days=8)).isoformat() not in by_date       # outside the window
        assert (today - dt.timedelta(days=7)).isoformat() not in by_date
        assert [h["date"] for h in hist] == sorted(h["date"] for h in hist)
        assert data["daily"] == {"used": 5, "limit": 300}

    async def test_counters_are_kept_for_eight_days(self, w):
        from app.ratelimit.plans import load_plans
        from .auth_helpers import PLANS_PATH
        assert load_plans(str(PLANS_PATH)).counter_retention_s == 8 * 86400


def mock_github(gh_id=4242, login="octo"):
    respx.post(TOKEN_URL).mock(return_value=httpx.Response(200, json={"access_token": "gho_x", "token_type": "bearer"}))
    respx.get(USER_URL).mock(return_value=httpx.Response(200, json={"id": gh_id, "login": login, "name": "Octo", "avatar_url": "https://a.example/o.png"}))
    respx.get(EMAILS_URL).mock(return_value=httpx.Response(200, json=[{"email": "octo@example.com", "primary": True, "verified": True}]))


async def link_start(c):
    r = await c.get("/api/auth/github/start", params={"link": 1}, follow_redirects=False)
    return r


async def link_callback(c, r, code="c"):
    state = parse_qs(urlparse(r.headers["location"]).query)["state"][0]
    return await c.get("/api/auth/github/callback", params={"code": code, "state": state}, follow_redirects=False)


class TestGithubLinking:
    @respx.mock
    async def test_a_signed_in_user_links_github_to_their_account(self, w):
        c, uid = await w.user_client()
        mock_github()
        r = await link_start(c)
        assert r.status_code == 302 and "github.com" in r.headers["location"]
        done = await link_callback(c, r)
        assert done.status_code == 302 and done.headers["location"] == "http://localhost:3000/account?linked=github"
        user = await repo.find_user_by_id(w.db, uid)
        assert [(i["provider"], i["provider_user_id"], i["login"]) for i in user["identities"]] == [("github", "4242", "octo")]
        assert (await c.get("/api/auth/me")).json()["identities"][0]["login"] == "octo"
        assert "gho_x" not in json.dumps(user, default=str)

    @respx.mock
    async def test_a_github_identity_owned_by_someone_else_is_refused(self, w):
        other, oid = await w.user_client("other@example.com", "Other")
        await w.db.users.update_one({"_id": oid}, {"$push": {"identities": {"provider": "github", "provider_user_id": "4242", "login": "octo"}}})
        c, uid = await w.user_client("me@example.com", "Me")
        mock_github()
        done = await link_callback(c, await link_start(c))
        assert done.headers["location"] == "http://localhost:3000/account?error=github_already_linked"
        assert "identities" not in (await repo.find_user_by_id(w.db, uid)) or (await repo.find_user_by_id(w.db, uid))["identities"] == []

    @respx.mock
    async def test_linking_a_second_github_account_is_refused(self, w):
        c, uid = await w.user_client()
        await w.db.users.update_one({"_id": uid}, {"$push": {"identities": {"provider": "github", "provider_user_id": "1", "login": "first"}}})
        mock_github(gh_id=2, login="second")
        done = await link_callback(c, await link_start(c))
        assert done.headers["location"].endswith("/account?error=github_already_linked")
        assert len((await repo.find_user_by_id(w.db, uid))["identities"]) == 1

    @respx.mock
    async def test_the_browser_must_still_be_signed_in_as_the_same_user(self, w):
        c, uid = await w.user_client("a@example.com", "A")
        mock_github()
        r = await link_start(c)
        await w.post(c, "/api/auth/logout")
        d, _ = await w.user_client("b@example.com", "B")
        state = parse_qs(urlparse(r.headers["location"]).query)["state"][0]
        d.cookies.set("gx_oauth_state", state, path="/api/auth/github")
        done = await d.get("/api/auth/github/callback", params={"code": "c", "state": state}, follow_redirects=False)
        assert done.headers["location"].endswith("/account?error=session_changed")
        assert not (await repo.find_user_by_id(w.db, uid)).get("identities")

    async def test_link_requires_being_signed_in(self, w):
        async with w.client() as c:
            r = await link_start(c)
        assert r.status_code == 302 and urlparse(r.headers["location"]).path == "/login"
        assert "next=%2Faccount" in r.headers["location"]

    @respx.mock
    async def test_denied_or_failed_linking_returns_to_the_account_page(self, w):
        c, _ = await w.user_client()
        r = await link_start(c)
        state = parse_qs(urlparse(r.headers["location"]).query)["state"][0]
        done = await c.get("/api/auth/github/callback", params={"error": "access_denied", "state": state}, follow_redirects=False)
        assert done.headers["location"] == "http://localhost:3000/account?error=github_denied"

    @respx.mock
    async def test_unlink_still_needs_a_password(self, w):
        c, uid = await w.user_client()
        mock_github()
        await link_callback(c, await link_start(c))
        r = await w.post(c, "/api/me/identities/github/unlink")
        assert r.status_code == 200 and r.json()["identities"] == []
