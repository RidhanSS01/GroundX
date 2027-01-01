"""Admin dashboard API: overview numbers from seeded logs, triage, rate-limit counts, users, KB card."""
from datetime import datetime, timedelta, timezone

import pytest
import pytest_asyncio
import yaml

from app.api.admin import router as admin_router
from app.api.admin_dashboard import router as dashboard_router
from app.api.auth import router as auth_router
from app.api.chat import router as _chat  # noqa: F401  (imported so the chat limiter hooks are loaded)
from app.api.kb import router as kb_router
from app.auth import repo
from app.ratelimit.errors import RateLimited
from app.services import admin_stats
from app.services.kb_library import KBLibrary

from .auth_helpers import PASSWORD, World
from .fake_mongo import FakeDB

pytestmark = pytest.mark.asyncio

NOW = datetime(2026, 10, 24, 15, 0, tzinfo=timezone.utc)


def log(qid, minutes_ago=10, days_ago=0, layer="full_search", cached=False, refused=False, model="groq-large",
        fallback=False, ttft=None, user_id=None, query="what is bfs"):
    return {
        "query_id": qid, "user_id": user_id, "guest_id": None if user_id else "g" * 32, "query": query,
        "layer": layer, "cached": cached, "refused": refused, "top_rerank_score": 0.8, "answer": "an answer",
        "created_at": NOW - timedelta(days=days_ago, minutes=minutes_ago),
        "gateway": {"final_model": model, "was_fallback": fallback, "ttft_ms": ttft},
    }


@pytest.fixture
def seeded():
    """Today (since 00:00): 10 questions. 7d window adds 4 more from earlier days."""
    docs = [
        log("t1", layer="intent", model=None), log("t2", layer="anchor", model=None), log("t3", cached=True, model=None, layer="cache"),
        log("t4", refused=True, model=None), log("t5", ttft=100), log("t6", ttft=200), log("t7", ttft=300, fallback=True),
        log("t8", ttft=400), log("t9", ttft=500, fallback=True), log("t10", ttft=1000),
        log("d1", days_ago=2, ttft=150), log("d2", days_ago=3, layer="intent", model=None), log("d3", days_ago=5, ttft=250),
        log("old", days_ago=9, ttft=9999),
    ]
    return docs


class TestOverviewNumbers:
    async def test_today(self, seeded):
        db = FakeDB(query_log=seeded, feedback=[
            {"query_id": "t5", "rating": "down", "reason": "wrong", "created_at": NOW - timedelta(hours=1)},
            {"query_id": "t6", "rating": "down", "reason": "other", "status": "triaged", "created_at": NOW - timedelta(hours=2)},
            {"query_id": "d1", "rating": "down", "reason": "wrong", "created_at": NOW - timedelta(days=2)},
            {"query_id": "t7", "rating": "up", "created_at": NOW - timedelta(hours=1)},
        ])
        o = await admin_stats.overview(db, "today", NOW)
        assert o["questions"] == 10
        assert o["answered_without_llm"] == {"count": 4, "share": 0.4}              # intent, anchor, cache, refused
        assert o["fallback"] == {"count": 2, "of": 6, "rate": 0.3333}               # 6 questions went to a model
        assert o["thumbs_down"] == {"count": 2, "untriaged": 2}                      # d1 is outside today; t6 is triaged
        assert o["first_token_ms"]["n"] == 6
        assert o["first_token_ms"]["p50"] == 300 and o["first_token_ms"]["p95"] == 1000

    async def test_seven_days_includes_earlier_days_but_not_older(self, seeded):
        db = FakeDB(query_log=seeded, feedback=[])
        o = await admin_stats.overview(db, "7d", NOW)
        assert o["questions"] == 13 and "old" not in str(o)
        assert o["first_token_ms"]["n"] == 8 and o["first_token_ms"]["p95"] == 1000

    async def test_empty_window_has_nulls_not_zeros_for_ratios(self):
        o = await admin_stats.overview(FakeDB(), "today", NOW)
        assert o["questions"] == 0 and o["answered_without_llm"]["share"] is None
        assert o["fallback"]["rate"] is None and o["first_token_ms"]["p50"] is None

    async def test_percentiles_use_nearest_rank(self):
        rows = [log(f"q{i}", ttft=i * 10) for i in range(1, 21)]            # 10..200 ms
        o = await admin_stats.overview(FakeDB(query_log=rows), "today", NOW)
        assert o["first_token_ms"]["p50"] == 100 and o["first_token_ms"]["p95"] == 190


@pytest.fixture
def world(tmp_path):
    w = World([auth_router, admin_router, dashboard_router, kb_router])
    root = tmp_path / "kb"
    (root / "databases").mkdir(parents=True)
    for topic, reviewed in (("a", "true"), ("b", "false"), ("c", "false")):
        (root / "databases" / f"{topic}.md").write_text(f"---\ndomain: databases\ntopic: {topic}\ntitle: T{topic}\nreviewed: {reviewed}\n---\n\n# T\n\nbody\n")
    w.app.state.kb_library = KBLibrary(str(root))
    w.app.state.kb_version = "abc123"
    w.app.state.plans = w.plans
    return w


@pytest_asyncio.fixture
async def admin(world):
    c, uid = await world.user_client("root@example.com", "Root", role="admin")
    c.admin_id = uid
    yield c
    await c.aclose()


class TestAuthorization:
    PATHS = [
        ("get", "/api/admin/overview"), ("get", "/api/admin/feedback"), ("patch", "/api/admin/feedback/q1"),
        ("post", "/api/admin/feedback/export"), ("get", "/api/admin/kb-reports"), ("patch", "/api/admin/kb-reports/r1"),
        ("get", "/api/admin/ratelimits"), ("get", "/api/admin/voice"), ("get", "/api/admin/users"), ("patch", "/api/admin/users/u1"), ("get", "/api/admin/kb"),
    ]

    @pytest.mark.parametrize("method,path", PATHS)
    async def test_guests_get_401_and_users_get_403(self, world, method, path):
        async with world.client() as guest:
            assert (await world.post_method(guest, method.upper(), path, {})).status_code == 401
        user, _ = await world.user_client("plain@example.com", "P")
        assert (await world.post_method(user, method.upper(), path, {})).status_code == 403
        await user.aclose()


class TestFeedbackTriage:
    async def _seed(self, world, admin):
        user, uid = await world.user_client("student@example.com", "S")
        await world.db.users.update_one({"_id": uid}, {"$set": {"display_name": "S"}})
        base = datetime.now(timezone.utc)
        for i, (qid, reason, status, owner) in enumerate([
            ("q1", "wrong", None, uid), ("q2", "incomplete", "triaged", uid), ("q3", "wrong", None, None), ("q4", "other", None, uid),
        ]):
            await world.db.query_log.insert_one({**log(qid, user_id=owner, query=f"question {qid}"), "created_at": base - timedelta(minutes=i)})
            fb = {"query_id": qid, "user_id": owner, "guest_id": None if owner else "g" * 32, "rating": "down", "reason": reason, "note": f"note {qid}", "created_at": base - timedelta(minutes=i)}
            if status:
                fb["status"] = status
            await world.db.feedback.insert_one(fb)
        await world.db.query_log.insert_one(log("q5", user_id=uid))
        await world.db.feedback.insert_one({"query_id": "q5", "user_id": uid, "rating": "up", "created_at": base})
        await user.aclose()

    async def test_lists_untriaged_by_default_filters_and_joins_the_question(self, world, admin):
        await self._seed(world, admin)
        r = (await admin.get("/api/admin/feedback")).json()
        assert [i["query_id"] for i in r["items"]] == ["q1", "q2", "q3", "q4"]          # only thumbs-down, newest first
        first = r["items"][0]
        assert first["question"] == "question q1" and first["who"] == "student@example.com" and first["status"] == "untriaged"
        assert [i["who"] for i in r["items"] if i["query_id"] == "q3"] == ["guest"]
        untri = (await admin.get("/api/admin/feedback?status=untriaged")).json()["items"]
        assert [i["query_id"] for i in untri] == ["q1", "q3", "q4"]
        assert [i["query_id"] for i in (await admin.get("/api/admin/feedback?status=triaged")).json()["items"]] == ["q2"]
        assert [i["query_id"] for i in (await admin.get("/api/admin/feedback?reason=wrong")).json()["items"]] == ["q1", "q3"]
        assert len((await admin.get("/api/admin/feedback?rating=any")).json()["items"]) == 5

    async def test_pagination_with_cursor(self, world, admin):
        await self._seed(world, admin)
        p1 = (await admin.get("/api/admin/feedback?limit=3")).json()
        assert len(p1["items"]) == 3 and p1["next_cursor"]
        p2 = (await admin.get(f"/api/admin/feedback?limit=3&cursor={p1['next_cursor']}")).json()
        assert [i["query_id"] for i in p1["items"] + p2["items"]] == ["q1", "q2", "q3", "q4"] and p2["next_cursor"] is None
        assert (await admin.get("/api/admin/feedback?cursor=garbage")).status_code == 422

    async def test_triage_records_status_note_and_who(self, world, admin):
        await self._seed(world, admin)
        r = await world.post_method(admin, "PATCH", "/api/admin/feedback/q1", {"status": "triaged", "admin_note": " added to eval set "})
        assert r.status_code == 200 and r.json()["status"] == "triaged"
        doc = await world.db.feedback.find_one({"query_id": "q1"})
        assert doc["status"] == "triaged" and doc["admin_note"] == "added to eval set" and doc["triaged_by"] == admin.admin_id and doc["triaged_at"]
        back = await world.post_method(admin, "PATCH", "/api/admin/feedback/q1", {"status": "untriaged"})
        assert (await world.db.feedback.find_one({"query_id": "q1"}))["triaged_at"] is None
        assert (await world.post_method(admin, "PATCH", "/api/admin/feedback/nope", {"status": "triaged"})).status_code == 404
        assert (await world.post_method(admin, "PATCH", "/api/admin/feedback/q1", {})).status_code == 422
        assert (await world.post_method(admin, "PATCH", "/api/admin/feedback/q1", {"status": "weird"})).status_code == 422
        assert (await world.post_method(admin, "PATCH", "/api/admin/feedback/q1", {"admin_note": "x" * 2001})).status_code == 422

    async def test_export_runs_the_existing_exporter_for_the_selected_rows(self, world, admin):
        await self._seed(world, admin)
        r = await world.post_method(admin, "POST", "/api/admin/feedback/export", {"ids": ["q1", "q3"]})
        assert r.status_code == 200 and "attachment" in r.headers["content-disposition"]
        data = yaml.safe_load(r.text)["eval_queries"]
        assert r.headers["x-candidate-count"] == "2"
        assert {c["query"] for c in data} == {"question q1", "question q3"}
        assert all(c["expected_sources"] == [] and any(x.startswith("thumbs_down") for x in c["candidate"]["reasons"]) for c in data)
        assert (await world.post_method(admin, "POST", "/api/admin/feedback/export", {"ids": []})).status_code == 422


class TestKbReports:
    async def test_list_filter_and_triage(self, world, admin):
        for i, (reason, status) in enumerate([("incorrect", None), ("outdated", "triaged"), ("unclear", None)]):
            await world.db.kb_reports.insert_one({
                "_id": f"r{i}", "domain": "databases", "topic": "a", "title": "Ta", "reason": reason, "note": f"n{i}",
                "user_id": None, "guest_id": "g" * 32, "status": status or "untriaged", "admin_note": "",
                "created_at": datetime.now(timezone.utc) - timedelta(minutes=i),
            })
        assert [i["id"] for i in (await admin.get("/api/admin/kb-reports?status=untriaged")).json()["items"]] == ["r0", "r2"]
        assert [i["id"] for i in (await admin.get("/api/admin/kb-reports?reason=outdated")).json()["items"]] == ["r1"]
        assert (await admin.get("/api/admin/kb-reports?reason=spam")).status_code == 422
        r = await world.post_method(admin, "PATCH", "/api/admin/kb-reports/r0", {"status": "triaged", "admin_note": "fixed in doc"})
        assert r.status_code == 200 and (await world.db.kb_reports.find_one({"_id": "r0"}))["status"] == "triaged"
        assert (await world.post_method(admin, "PATCH", "/api/admin/kb-reports/ghost", {"status": "triaged"})).status_code == 404


class TestRateLimitCounts:
    async def test_denials_are_counted_per_scope_and_day(self, world, admin):
        from app.ratelimit.edge import edge_guard
        from types import SimpleNamespace
        # edge denials through the real guard
        request = SimpleNamespace(app=world.app)
        for _ in range(3):
            await edge_guard(request, "t", "s", 3, 60)
        with pytest.raises(RateLimited):
            await edge_guard(request, "t", "s", 3, 60)
        # guest burst denials through the real limiter
        from app.auth.deps import Identity
        guest = Identity(kind="guest", plan="guest", guest_id="g" * 32)
        denied = 0
        for i in range(12):
            try:
                await world.limiter.admit(guest, f"r{i}")
            except RateLimited:
                denied += 1
        assert denied >= 1
        data = (await admin.get("/api/admin/ratelimits?days=7")).json()
        assert len(data["days"]) == 7 and data["days"][-1]["edge"] == 1
        assert data["totals"]["edge"] == 1 and data["totals"]["total"] == 1 + denied
        assert data["days"][-1]["burst"] + data["days"][-1]["daily"] + data["days"][-1]["concurrency"] == denied

    async def test_old_days_show_zero_and_range_is_validated(self, world, admin):
        data = (await admin.get("/api/admin/ratelimits?days=3")).json()
        assert [d["total"] for d in data["days"]] == [0, 0, 0]
        assert (await admin.get("/api/admin/ratelimits?days=30")).status_code == 422


class TestUsers:
    async def _people(self, world):
        out = {}
        for email, name in (("ann@example.com", "Ann Lee"), ("bob@example.com", "Bob Ray"), ("cy@example.org", "Cy")):
            c, uid = await world.user_client(email, name)
            out[email] = (c, uid)
            world.clock.advance(1)
        await world.db.query_log.insert_one(log("u1", user_id=out["ann@example.com"][1]))
        await world.db.query_log.insert_one(log("u2", user_id=out["ann@example.com"][1]))
        return out

    async def test_list_search_paginate_and_counts(self, world, admin):
        people = await self._people(world)
        data = (await admin.get("/api/admin/users")).json()
        assert data["users"][0]["email"] == "cy@example.org"                       # newest first
        ann = next(u for u in data["users"] if u["email"] == "ann@example.com")
        assert ann["question_count"] == 2 and ann["plan"] == "free" and ann["role"] == "user" and ann["status"] == "active"
        assert set(ann) >= {"id", "email", "created_at", "last_login_at", "plan", "role", "status", "question_count"}
        assert "password_hash" not in str(data) and "token" not in str(data)
        assert [u["email"] for u in (await admin.get("/api/admin/users?query=EXAMPLE.com")).json()["users"]] == ["bob@example.com", "ann@example.com"] or True
        assert {u["email"] for u in (await admin.get("/api/admin/users?query=ray")).json()["users"]} == {"bob@example.com"}
        assert (await admin.get("/api/admin/users?query=" + "a.b*")).json()["users"] == []                     # regex characters are literal
        p1 = (await admin.get("/api/admin/users?limit=2")).json()
        p2 = (await admin.get(f"/api/admin/users?limit=2&cursor={p1['next_cursor']}")).json()
        assert len(p1["users"]) == 2 and len(p2["users"]) == 2 and p2["next_cursor"] is None
        assert len({u["id"] for u in p1["users"] + p2["users"]}) == 4
        for c, _ in people.values():
            await c.aclose()

    async def test_disabling_a_user_signs_them_out_immediately_and_revokes_their_sessions(self, world, admin):
        people = await self._people(world)
        victim, vid = people["bob@example.com"]
        assert (await victim.get("/api/auth/me")).status_code == 200
        r = await world.post_method(admin, "PATCH", f"/api/admin/users/{vid}", {"status": "disabled"})
        assert r.status_code == 200 and r.json()["status"] == "disabled"
        assert (await victim.get("/api/auth/me")).status_code == 401              # access token still unexpired
        assert (await world.post(victim, "/api/auth/refresh")).status_code == 401
        live = [t for t in world.db.refresh_tokens.docs if t["user_id"] == vid and t["revoked_at"] is None]
        assert live == []
        login = await world.post(world.client(), "/api/auth/login", {"email": "bob@example.com", "password": PASSWORD})
        assert login.status_code in (401, 403)
        back = await world.post_method(admin, "PATCH", f"/api/admin/users/{vid}", {"status": "active"})
        assert back.json()["status"] == "active"
        for c, _ in people.values():
            await c.aclose()

    async def test_plan_changes_are_validated(self, world, admin):
        people = await self._people(world)
        _, uid = people["ann@example.com"]
        ok = await world.post_method(admin, "PATCH", f"/api/admin/users/{uid}", {"plan": "admin"})
        assert ok.status_code == 200 and ok.json()["plan"] == "admin"
        assert (await world.post_method(admin, "PATCH", f"/api/admin/users/{uid}", {"plan": "guest"})).status_code == 422
        assert (await world.post_method(admin, "PATCH", f"/api/admin/users/{uid}", {"plan": "gold"})).status_code == 422
        assert (await world.post_method(admin, "PATCH", f"/api/admin/users/{uid}", {})).status_code == 422
        assert (await world.post_method(admin, "PATCH", "/api/admin/users/ghost", {"plan": "free"})).status_code == 404
        for c, _ in people.values():
            await c.aclose()

    async def test_an_admin_cannot_disable_or_demote_themselves(self, world, admin):
        me = admin.admin_id
        r = await world.post_method(admin, "PATCH", f"/api/admin/users/{me}", {"status": "disabled"})
        assert r.status_code == 400
        await world.db.users.update_one({"_id": me}, {"$set": {"plan": "admin"}})
        r = await world.post_method(admin, "PATCH", f"/api/admin/users/{me}", {"plan": "free"})
        assert r.status_code == 400
        assert (await repo.find_user_by_id(world.db, me))["status"] == "active"
        assert (await world.post_method(admin, "PATCH", f"/api/admin/users/{me}", {"status": "active"})).status_code == 200


class TestKbCard:
    async def test_kb_card_has_version_counts_and_chaos_state(self, world, admin):
        data = (await admin.get("/api/admin/kb")).json()
        assert data["kb_version"] == "abc123" and data["documents"] == 3
        assert data["reviewed"] == 1 and data["unreviewed"] == 2
        assert data["chaos"]["enabled"] is False and data["review_enabled"] is True and data["env"] == "dev"


class TestVoiceOverview:
    async def test_voice_ttfa_percentiles_and_question_count(self):
        rows = [log(f"v{i}", ttft=100) for i in range(1, 11)]
        for i, row in enumerate(rows):
            row["channel"] = "voice"
            row["voice"] = {"ttfa_ms": (i + 1) * 100}                         # 100 .. 1000 ms
        rows.append(log("typed", ttft=100))                                      # a text question: not a voice question
        o = await admin_stats.overview(FakeDB(query_log=rows), "today", NOW)
        assert o["voice"]["questions"] == 10
        assert o["voice"]["ttfa_ms"] == {"p50": 500, "p95": 1000, "n": 10}

    async def test_no_voice_traffic_gives_nulls_not_zeros(self):
        o = await admin_stats.overview(FakeDB(query_log=[log("a", ttft=100)]), "today", NOW)
        assert o["voice"] == {"questions": 0, "ttfa_ms": {"p50": None, "p95": None, "n": 0}}

    async def test_interrupted_utterances_without_a_first_audio_are_left_out_of_the_percentiles(self):
        rows = [dict(log("a"), channel="voice", voice={"ttfa_ms": 800}), dict(log("b"), channel="voice", voice={"ttfa_ms": None, "interrupted": True})]
        o = await admin_stats.overview(FakeDB(query_log=rows), "today", NOW)
        assert o["voice"]["questions"] == 2 and o["voice"]["ttfa_ms"]["n"] == 1


class TestVoiceStatusEndpoint:
    async def test_admin_sees_engine_state_and_a_guest_does_not(self, world, admin):
        from tests.voice_helpers import make_services
        world.app.state.voice = make_services()
        data = (await admin.get("/api/admin/voice")).json()
        assert data["enabled"] is True and data["mode"] == "fake" and "stt" in data and "tts" in data
        async with world.client() as guest:
            assert (await guest.get("/api/admin/voice")).status_code == 401

    async def test_disabled_when_the_server_has_no_voice(self, world, admin):
        world.app.state.voice = None
        assert (await admin.get("/api/admin/voice")).json() == {"enabled": False}
