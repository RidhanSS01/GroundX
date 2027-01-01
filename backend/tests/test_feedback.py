"""Feedback, log listing/detail (per-user), and the legacy feedback migration."""
from datetime import datetime, timedelta, timezone

import pytest
import pytest_asyncio

from app.api.auth import router as auth_router
from app.api.feedback import migrate_legacy_feedback, router as feedback_router

from .auth_helpers import World
from .fake_mongo import FakeDB

pytestmark = pytest.mark.asyncio

NOW = datetime(2026, 10, 21, 12, 0, tzinfo=timezone.utc)


def _log(query_id, owner=None, guest=None, query="What is BFS?", layer="full_search", refused=False,
         score=0.8, rating=None, reason=None, minutes=0, **extra):
    doc = {
        "query_id": query_id, "user_id": owner, "guest_id": guest, "query": query, "domains": None,
        "layer": layer, "refused": refused, "partial": False, "cached": False, "top_rerank_score": score,
        "answer": "BFS explores level by level. " * 30,
        "gateway": {"final_model": "m", "query_type": "factoid"},
        "created_at": NOW + timedelta(minutes=minutes),
        "feedback": {"rating": rating, "reason": reason, "note": ""} if rating else None,
    }
    doc.update(extra)
    return doc


@pytest.fixture
def world():
    return World([auth_router, feedback_router])


@pytest_asyncio.fixture
async def alice(world):
    client, uid = await world.user_client("alice@example.com", "Alice")
    world.db.query_log.docs.extend([
        _log("q1", uid, minutes=1),
        _log("q2", uid, query="weather", refused=True, score=0.01, minutes=2, rating="down", reason="should_refuse"),
        _log("q3", uid, query="time complexity of bfs", layer="intent", score=None, minutes=3, rating="up"),
        _log("q4", uid, query="explain lru", score=0.31, minutes=4, rating="down", reason="wrong_sources"),
    ])
    yield client, uid
    await client.aclose()


class TestSubmitFeedback:
    async def test_thumbs_up(self, world, alice):
        c, uid = alice
        r = await world.post(c, "/api/feedback/q1", {"rating": "up"})
        assert r.status_code == 200
        log = await world.db.query_log.find_one({"query_id": "q1"})
        assert log["feedback"]["rating"] == "up" and log["feedback"]["reason"] is None
        assert world.db.feedback.docs[0]["user_id"] == uid

    @pytest.mark.parametrize("reason", ["wrong", "incomplete", "wrong_sources", "should_refuse", "other"])
    async def test_thumbs_down_each_reason(self, world, alice, reason):
        c, _ = alice
        r = await world.post(c, "/api/feedback/q1", {"rating": "down", "reason": reason, "note": "bad"})
        assert r.status_code == 200
        log = await world.db.query_log.find_one({"query_id": "q1"})
        assert (log["feedback"]["rating"], log["feedback"]["reason"], log["feedback"]["note"]) == ("down", reason, "bad")

    async def test_validation(self, world, alice):
        c, _ = alice
        assert (await world.post(c, "/api/feedback/q1", {"rating": "down"})).status_code == 422
        assert (await world.post(c, "/api/feedback/q1", {"rating": "down", "reason": "meh"})).status_code == 422
        assert (await world.post(c, "/api/feedback/q1", {"rating": "up", "reason": "wrong"})).status_code == 422
        assert (await world.post(c, "/api/feedback/q1", {"rating": 1})).status_code == 422
        assert (await world.post(c, "/api/feedback/q1", {"rating": -1})).status_code == 422

    async def test_unknown_query_404(self, world, alice):
        c, _ = alice
        assert (await world.post(c, "/api/feedback/nope", {"rating": "up"})).status_code == 404

    async def test_resubmit_replaces(self, world, alice):
        c, _ = alice
        await world.post(c, "/api/feedback/q1", {"rating": "down", "reason": "wrong"})
        await world.post(c, "/api/feedback/q1", {"rating": "up"})
        assert len(world.db.feedback.docs) == 1 and world.db.feedback.docs[0]["rating"] == "up"


class TestOwnership:
    async def test_user_cannot_rate_or_read_another_users_query(self, world, alice):
        a, a_id = alice
        b, _ = await world.user_client("bob@example.com", "Bob")
        assert (await world.post(b, "/api/feedback/q1", {"rating": "up"})).status_code == 404
        assert (await b.get("/api/logs/q1")).status_code == 404
        assert (await b.get("/api/logs")).json()["logs"] == []
        assert world.db.feedback.docs == []
        # 404, not 403: another user's query is indistinguishable from a missing one
        assert (await b.get("/api/logs/q1")).json() == (await b.get("/api/logs/missing")).json() | {
            "detail": "Query q1 not found"}

    async def test_each_user_sees_only_their_own_rows(self, world, alice):
        a, _ = alice
        b, b_id = await world.user_client("bob@example.com", "Bob")
        world.db.query_log.docs.append(_log("bq", b_id, query="bob question", minutes=9))
        assert [l["query_id"] for l in (await b.get("/api/logs")).json()["logs"]] == ["bq"]
        assert "bq" not in [l["query_id"] for l in (await a.get("/api/logs")).json()["logs"]]
        assert (await a.get("/api/logs/bq")).status_code == 404

    async def test_all_true_is_admin_only(self, world, alice):
        a, _ = alice
        assert (await a.get("/api/logs", params={"all": "true"})).status_code == 403
        admin, _ = await world.user_client("root@example.com", "Root", role="admin", plan="admin")
        world.db.query_log.docs.append(_log("legacy", None, minutes=0))
        ids = [l["query_id"] for l in (await admin.get("/api/logs", params={"all": "true", "limit": 100})).json()["logs"]]
        assert {"q1", "legacy"} <= set(ids)
        assert (await admin.get("/api/logs")).json()["logs"] == []  # without all=true, only their own
        assert (await admin.get("/api/logs/q1")).status_code == 200  # admins can open any row

    async def test_pre_phase8_rows_have_no_owner_and_are_hidden_from_users(self, world, alice):
        a, _ = alice
        world.db.query_log.docs.append(_log("old", None, minutes=0))
        assert "old" not in [l["query_id"] for l in (await a.get("/api/logs")).json()["logs"]]
        assert (await world.post(a, "/api/feedback/old", {"rating": "up"})).status_code == 404

    async def test_history_requires_an_account(self, world):
        async with world.client() as guest:
            assert (await guest.get("/api/logs")).status_code == 401
            assert (await guest.get("/api/logs/q1")).status_code == 401

    async def test_guests_can_rate_only_their_own_answers(self, world):
        async with world.client() as g1, world.client() as g2:
            await world.csrf(g1)
            g1.cookies.set("gx_guest", "a" * 32)
            g2.cookies.set("gx_guest", "b" * 32)
            world.db.query_log.docs.append(_log("gq", None, guest="a" * 32))
            assert (await world.post(g2, "/api/feedback/gq", {"rating": "up"})).status_code == 404
            assert (await world.post(g1, "/api/feedback/gq", {"rating": "down", "reason": "wrong"})).status_code == 200
        assert world.db.feedback.docs[0]["guest_id"] == "a" * 32 and world.db.feedback.docs[0]["user_id"] is None


class TestListLogs:
    async def ids(self, client, qs=""):
        data = (await client.get(f"/api/logs{qs}")).json()
        return [log["query_id"] for log in data["logs"]], data

    async def test_newest_first_and_total(self, alice):
        ids, data = await self.ids(alice[0])
        assert ids == ["q4", "q3", "q2", "q1"] and data["total"] == 4

    async def test_filters(self, alice):
        c = alice[0]
        assert (await self.ids(c, "?rating=down"))[0] == ["q4", "q2"]
        assert (await self.ids(c, "?rating=up"))[0] == ["q3"]
        assert (await self.ids(c, "?layer=intent"))[0] == ["q3"]
        assert (await self.ids(c, "?refused=true"))[0] == ["q2"]
        assert (await self.ids(c, "?refused=false"))[0] == ["q4", "q3", "q1"]
        assert (await self.ids(c, "?max_top_score=0.35"))[0] == ["q4", "q2"]
        assert (await self.ids(c, "?min_top_score=0.5"))[0] == ["q1"]
        assert (await self.ids(c, "?min_top_score=0.2&max_top_score=0.5"))[0] == ["q4"]

    async def test_invalid_filter_values_rejected(self, alice):
        c = alice[0]
        assert (await c.get("/api/logs?rating=-1")).status_code == 422
        assert (await c.get("/api/logs?layer=bogus")).status_code == 422

    async def test_preview_not_full_answer_and_pagination(self, alice):
        c = alice[0]
        row = (await c.get("/api/logs")).json()["logs"][-1]
        assert len(row["answer_preview"]) <= 240 and "answer" not in row
        ids, data = await self.ids(c, "?limit=2&skip=1")
        assert ids == ["q3", "q2"] and data["total"] == 4

    async def test_detail_has_full_answer(self, alice):
        doc = (await alice[0].get("/api/logs/q1")).json()
        assert len(doc["answer"]) > 240 and "_id" not in doc

    async def test_legacy_row_falls_back_to_preview(self, world, alice):
        _, uid = alice
        world.db.query_log.docs.append({"query_id": "old2", "user_id": uid, "query": "x", "answer_preview": "short", "created_at": NOW})
        assert (await alice[0].get("/api/logs/old2")).json()["answer"] == "short"


class TestLegacyMigration:
    async def test_converts_and_is_idempotent(self):
        db = FakeDB(
            query_log=[
                {"query_id": "a", "feedback_rating": 1},
                {"query_id": "b", "feedback_rating": -1},
                {"query_id": "c"},
            ],
            feedback=[
                {"query_id": "a", "rating": 1, "comment": "", "created_at": NOW},
                {"query_id": "b", "rating": -1, "comment": "", "created_at": NOW},
                {"query_id": "b", "rating": -1, "comment": "", "created_at": NOW + timedelta(minutes=5)},
            ],
        )
        assert await migrate_legacy_feedback(db) > 0
        a = await db.query_log.find_one({"query_id": "a"})
        b = await db.query_log.find_one({"query_id": "b"})
        c = await db.query_log.find_one({"query_id": "c"})
        assert a["feedback"]["rating"] == "up" and a["feedback"]["reason"] is None
        assert b["feedback"]["rating"] == "down" and b["feedback"]["reason"] == "other"
        assert "feedback_rating" not in a and "feedback_rating" not in b and "feedback" not in c
        assert sorted(d["rating"] for d in db.feedback.docs) == ["down", "up"]
        assert await migrate_legacy_feedback(db) == 0
