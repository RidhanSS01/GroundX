"""Conversations: CRUD, ownership, cursor pagination, the stream's meta event, stored messages."""
import asyncio
import json
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace

import pytest

from app.api import chat as chat_module
from app.api.chat import ChatContext, _stream_impl
from app.api.conversations import router as conversations_router
from app.auth.deps import Identity
from app.services import conversations as svc

from .test_query_log import _intent_result, _l3_result, client, drain, harness  # noqa: F401

pytestmark = pytest.mark.asyncio


def no_hyde(state):
    result = _l3_result()
    result.hyde_triggered = False
    state["result"] = result


async def sse_events(client, params):
    events = []
    async with client.stream("GET", "/api/chat/stream", params=params) as resp:
        assert resp.status_code == 200, await resp.aread()
        async for line in resp.aiter_lines():
            if line.startswith("data: "):
                events.append(json.loads(line[6:]))
    await drain()
    return events


class TestTitles:
    async def test_short_question_is_kept(self):
        assert svc.make_title("How does Bellman-Ford work?") == "How does Bellman-Ford work?"

    async def test_long_question_is_cut_at_a_word_boundary_within_60(self):
        title = svc.make_title("How does the Bellman-Ford algorithm handle graphs that contain negative edge weights and cycles")
        assert len(title) <= 60 and title == "How does the Bellman-Ford algorithm handle graphs that"
        assert not title.endswith(" ")

    async def test_cut_inside_a_long_word_still_respects_the_limit(self):
        assert len(svc.make_title("x" * 200)) == 60

    async def test_exactly_60_and_whitespace(self):
        text = "a" * 60
        assert svc.make_title(text) == text
        assert svc.make_title("  two\n\nlines   here ") == "two lines here"
        assert svc.make_title("   ") == "New chat"

    async def test_a_boundary_exactly_at_the_limit_keeps_the_whole_word(self):
        q = "a" * 55 + " bcde fgh"  # the word 'bcde' ends at index 60: it fits, 'fgh' does not
        assert svc.make_title(q) == "a" * 55 + " bcde"


class TestStreamCreatesConversations:
    async def test_first_event_is_meta_and_the_conversation_is_created(self, client, harness):
        _, db, state, world = harness
        no_hyde(state)
        events = await sse_events(client, {"query": "how does binary search work"})

        meta = events[0]
        assert meta["type"] == "meta" and meta["rewritten_query"] is None
        assert db.conversations.docs[0]["_id"] == meta["conversation_id"]
        assert events[-1]["done"] is True and events[-1]["query_id"] == meta["query_id"]
        assert all("type" not in e for e in events[1:])

        conversation = db.conversations.docs[0]
        assert conversation["title"] == "how does binary search work"
        assert conversation["guest_id"] and conversation["user_id"] is None
        assert (conversation["message_count"], conversation["archived"]) == (2, False)

        user_msg, assistant_msg = sorted(db.messages.docs, key=lambda m: m["seq"])
        assert (user_msg["role"], user_msg["content"], user_msg["query_id"]) == ("user", "how does binary search work", meta["query_id"])
        assert user_msg["rewritten_query"] is None
        assert assistant_msg["role"] == "assistant" and assistant_msg["partial"] is False
        assert assistant_msg["content"] == "Binary search halves the range. [1]"
        assert assistant_msg["query_id"] == meta["query_id"]
        assert [s["source_file"] for s in assistant_msg["sources"]] == ["dsa/algorithms/binary-search.md", "databases/indexing.md"]
        route = assistant_msg["route"]
        assert route["layer"] == "full_search" and route["model"] == "groq-small" and route["ttft_ms"] == 210
        assert route["cache_hit"] is False and route["refused"] is False and route["hyde_triggered"] is False
        assert "candidates" in route["retrieval"] and route["gateway"]["final_model"] == "groq-small"

    async def test_user_message_is_stored_before_generation_and_assistant_after_it_ends(self, client, harness, monkeypatch):
        _, db, state, world = harness
        no_hyde(state)
        snapshots = []

        async def snapshotting_pacer(gen):
            async for token in gen:
                snapshots.append([m["role"] for m in db.messages.docs])
                yield token

        monkeypatch.setattr(chat_module, "pace_tokens", snapshotting_pacer)
        await sse_events(client, {"query": "q"})
        assert snapshots and all(roles == ["user"] for roles in snapshots)  # nothing but the user message while tokens flow
        assert [m["role"] for m in sorted(db.messages.docs, key=lambda m: m["seq"])] == ["user", "assistant"]

    async def test_follow_up_appends_to_the_same_conversation(self, client, harness):
        _, db, state, world = harness
        no_hyde(state)
        first = await sse_events(client, {"query": "what is binary search"})
        cid = first[0]["conversation_id"]
        await drain()
        second = await sse_events(client, {"query": "and its complexity", "conversation_id": cid})
        assert second[0]["conversation_id"] == cid and len(db.conversations.docs) == 1
        assert db.conversations.docs[0]["message_count"] == 4
        assert [m["role"] for m in sorted(db.messages.docs, key=lambda m: m["seq"])] == ["user", "assistant", "user", "assistant"]
        assert db.conversations.docs[0]["title"] == "what is binary search"  # title is the first question

    async def test_intent_and_refusal_answers_are_stored_too(self, client, harness):
        _, db, state, world = harness
        state["result"] = _intent_result()
        await sse_events(client, {"query": "time complexity of binary search"})
        assistant = [m for m in db.messages.docs if m["role"] == "assistant"][0]
        assert assistant["content"] == "O(log n)." and assistant["sources"] == []
        assert assistant["route"]["layer"] == "intent"

    async def test_log_rows_link_to_the_conversation(self, client, harness):
        _, db, state, world = harness
        no_hyde(state)
        events = await sse_events(client, {"query": "q"})
        row = db.query_log.docs[0]
        assert row["conversation_id"] == events[0]["conversation_id"] and row["original_query"] == "q"

    async def test_unknown_or_foreign_conversation_is_404_and_costs_nothing(self, client, harness):
        _, db, state, world = harness
        no_hyde(state)
        other = await sse_events(client, {"query": "mine"})
        async with world.client() as stranger:
            await stranger.get("/api/auth/csrf")
            r = await stranger.get("/api/chat/stream", params={"query": "x", "conversation_id": other[0]["conversation_id"]})
            assert r.status_code == 404
            r = await stranger.get("/api/chat/stream", params={"query": "x", "conversation_id": "nope"})
            assert r.status_code == 404
            assert await world.redis.keys(f"rl:bucket:g:{stranger.cookies.get('gx_guest')}") == []


class TestPartialAnswers:
    async def test_provider_failure_mid_answer_stores_a_partial_message_and_caches_nothing(self, client, harness):
        _, db, state, world = harness
        no_hyde(state)
        state["stream_error"] = True
        events = await sse_events(client, {"query": "q"})
        assert events[-1]["partial"] is True
        assistant = [m for m in db.messages.docs if m["role"] == "assistant"][0]
        assert assistant["partial"] is True and assistant["content"] == "Binary search "
        assert state["stored"] == []

    async def test_a_dropped_client_stores_a_partial_message_releases_the_slot_and_caches_nothing(self, harness):
        _, db, state, world = harness
        no_hyde(state)
        user = Identity(kind="user", plan="free", user={"_id": "u-stop", "role": "user", "plan": "free"})
        request = SimpleNamespace(app=world.app, client=SimpleNamespace(host="203.0.113.9"))
        ctx = ChatContext(request, user, "stop-1")
        ctx.original_query = "stop me"
        await ctx.admit()

        response = await _stream_impl(request, "stop me", None, ctx)
        iterator = response.body_iterator
        assert json.loads((await iterator.__anext__())[6:])["type"] == "meta"
        assert json.loads((await iterator.__anext__())[6:])["token"] == "Binary search "
        await iterator.aclose()  # the Stop button / closed tab
        await drain()

        assistant = [m for m in db.messages.docs if m["role"] == "assistant"][0]
        assert assistant["partial"] is True and assistant["content"] == "Binary search "
        assert state["stored"] == []  # nothing cached
        assert (await world.limiter.usage(user))["active_streams"] == 0
        row = db.query_log.docs[0]
        assert row["partial"] is True and row["answer"] == "Binary search "

    async def test_interrupted_answers_are_left_out_of_the_history_given_to_follow_ups(self, harness):
        _, db, state, world = harness
        ident = Identity(kind="user", plan="free", user={"_id": "u1", "role": "user", "plan": "free"})
        c = await svc.create_conversation(db, ident, "q1", None, 1000.0)
        await svc.add_message(db, c, "user", "q1", 1001.0)
        await svc.add_message(db, c, "assistant", "a1", 1002.0)
        await svc.add_message(db, c, "user", "q2", 1003.0)
        await svc.add_message(db, c, "assistant", "half an ans", 1004.0, partial=True)
        assert await svc.recent_exchanges(db, c["_id"], 3) == [("q1", "a1")]


@pytest.fixture
def world(harness):
    *_, w = harness
    w.app.include_router(conversations_router)
    return w


async def seed(world, owner_user_id=None, guest_id=None, n=1, start=1_000.0, step=60.0, title="t"):
    ident = SimpleNamespace(kind="user" if owner_user_id else "guest", user_id=owner_user_id, guest_id=guest_id)
    out = []
    for i in range(n):
        c = await svc.create_conversation(world.db, ident, f"{title} {i}", ["dsa"], start + i * step)
        out.append(c)
    return out


class TestCrud:
    async def test_list_detail_patch_delete(self, world):
        c, uid = await world.user_client("a@example.com")
        try:
            [conv_doc] = await seed(world, uid)
            ident = SimpleNamespace(kind="user", user_id=uid, guest_id=None)
            await svc.add_message(world.db, conv_doc, "user", "hello", 2_000.0)
            await svc.add_message(world.db, conv_doc, "assistant", "hi [1]", 2_001.0, sources=[{"source_file": "x.md"}], route={"layer": "anchor"})

            listing = (await c.get("/api/conversations")).json()
            assert [x["id"] for x in listing["conversations"]] == [conv_doc["_id"]] and listing["next_cursor"] is None
            assert listing["conversations"][0]["message_count"] == 2 and listing["conversations"][0]["domains"] == ["dsa"]

            detail = (await c.get(f"/api/conversations/{conv_doc['_id']}")).json()
            assert detail["conversation"]["title"] == "t 0"
            assert [(m["role"], m["content"]) for m in detail["messages"]] == [("user", "hello"), ("assistant", "hi [1]")]
            assert detail["messages"][1]["sources"] == [{"source_file": "x.md"}] and detail["messages"][1]["route"] == {"layer": "anchor"}
            assert "_id" not in detail["messages"][0] and "conversation_id" not in detail["messages"][0]

            token = c.cookies.get("gx_csrf")
            r = await c.patch(f"/api/conversations/{conv_doc['_id']}", json={"title": "  Renamed  "}, headers={"X-CSRF-Token": token})
            assert r.status_code == 200 and r.json()["title"] == "Renamed"
            r = await c.patch(f"/api/conversations/{conv_doc['_id']}", json={"archived": True}, headers={"X-CSRF-Token": token})
            assert r.json()["archived"] is True
            assert (await c.get("/api/conversations")).json()["conversations"] == []
            assert len((await c.get("/api/conversations", params={"archived": "true"})).json()["conversations"]) == 1
            for bad in ({}, {"title": ""}, {"title": "   "}, {"title": "x" * 121}):
                assert (await c.patch(f"/api/conversations/{conv_doc['_id']}", json=bad, headers={"X-CSRF-Token": token})).status_code == 422

            await world.db.query_log.insert_one({"query_id": "q1", "conversation_id": conv_doc["_id"]})
            r = await c.delete(f"/api/conversations/{conv_doc['_id']}", headers={"X-CSRF-Token": token})
            assert r.status_code == 200
            assert world.db.conversations.docs == [] and world.db.messages.docs == []
            assert [d["query_id"] for d in world.db.query_log.docs] == ["q1"]  # logs stay, for evaluation
            assert (await c.get(f"/api/conversations/{conv_doc['_id']}")).status_code == 404
        finally:
            await c.aclose()

    async def test_mutations_need_csrf(self, world):
        c, uid = await world.user_client("a@example.com")
        try:
            [conv_doc] = await seed(world, uid)
            assert (await c.patch(f"/api/conversations/{conv_doc['_id']}", json={"title": "x"})).status_code == 403
            assert (await c.delete(f"/api/conversations/{conv_doc['_id']}")).status_code == 403
        finally:
            await c.aclose()


class TestOwnership:
    async def test_another_users_conversation_is_a_404_everywhere(self, world):
        alice, a_id = await world.user_client("alice@example.com")
        bob, b_id = await world.user_client("bob@example.com")
        try:
            [conv_doc] = await seed(world, a_id)
            url = f"/api/conversations/{conv_doc['_id']}"
            token = bob.cookies.get("gx_csrf")
            assert (await bob.get(url)).status_code == 404
            assert (await bob.patch(url, json={"title": "mine now"}, headers={"X-CSRF-Token": token})).status_code == 404
            assert (await bob.delete(url, headers={"X-CSRF-Token": token})).status_code == 404
            assert (await bob.get("/api/conversations")).json()["conversations"] == []
            assert (await bob.get(url)).json() == (await bob.get("/api/conversations/missing")).json()
            assert world.db.conversations.docs[0]["title"] == "t 0"  # untouched
            assert (await alice.get(url)).status_code == 200
        finally:
            await alice.aclose()
            await bob.aclose()

    async def test_guests_own_theirs_by_guest_id_and_cannot_see_users_or_other_guests(self, world):
        await seed(world, guest_id="a" * 32, title="guest-a")
        await seed(world, owner_user_id="some-user", title="user")
        async with world.client() as g1, world.client() as g2:
            g1.cookies.set("gx_guest", "a" * 32)
            g2.cookies.set("gx_guest", "b" * 32)
            mine = (await g1.get("/api/conversations")).json()["conversations"]
            assert [x["title"] for x in mine] == ["guest-a 0"]
            assert (await g2.get("/api/conversations")).json()["conversations"] == []
            cid = world.db.conversations.docs[0]["_id"]
            assert (await g2.get(f"/api/conversations/{cid}")).status_code == 404

    async def test_account_deletion_removes_conversations_and_messages(self, world):
        from app.api.me import router as me_router
        world.app.include_router(me_router)
        c, uid = await world.user_client("a@example.com")
        try:
            [conv_doc] = await seed(world, uid)
            await svc.add_message(world.db, conv_doc, "user", "x", 5.0)
            await seed(world, "other-user")
            token = c.cookies.get("gx_csrf")
            r = await c.request("DELETE", "/api/me", json={"password": "correct horse battery"}, headers={"X-CSRF-Token": token})
            assert r.status_code == 200
            assert [d["user_id"] for d in world.db.conversations.docs] == ["other-user"]
            assert world.db.messages.docs == []
        finally:
            await c.aclose()


class TestCursorPagination:
    async def test_pages_newest_first_without_gaps_or_duplicates(self, world):
        c, uid = await world.user_client("a@example.com")
        try:
            await seed(world, uid, n=7, start=1_000.0, step=60.0)
            seen, cursor, pages = [], None, 0
            while True:
                params = {"limit": 3, **({"cursor": cursor} if cursor else {})}
                page = (await c.get("/api/conversations", params=params)).json()
                seen += [x["title"] for x in page["conversations"]]
                pages += 1
                cursor = page["next_cursor"]
                if not cursor:
                    break
            assert pages == 3
            assert seen == [f"t {i}" for i in range(6, -1, -1)]
        finally:
            await c.aclose()

    async def test_equal_timestamps_are_ordered_by_id_and_still_paginate_cleanly(self, world):
        c, uid = await world.user_client("a@example.com")
        try:
            await seed(world, uid, n=5, start=5_000.0, step=0.0)  # all share one updated_at
            seen, cursor = [], None
            for _ in range(10):
                page = (await c.get("/api/conversations", params={"limit": 2, **({"cursor": cursor} if cursor else {})})).json()
                seen += [x["id"] for x in page["conversations"]]
                cursor = page["next_cursor"]
                if not cursor:
                    break
            assert len(seen) == 5 and len(set(seen)) == 5 and seen == sorted(seen, reverse=True)
        finally:
            await c.aclose()

    async def test_new_activity_moves_a_conversation_to_the_top(self, world):
        c, uid = await world.user_client("a@example.com")
        try:
            docs = await seed(world, uid, n=3)
            await svc.add_message(world.db, docs[0], "user", "bump", 9_999.0)
            titles = [x["title"] for x in (await c.get("/api/conversations")).json()["conversations"]]
            assert titles == ["t 0", "t 2", "t 1"]
        finally:
            await c.aclose()

    async def test_bad_cursor_and_limits_are_rejected(self, world):
        c, _ = await world.user_client("a@example.com")
        try:
            assert (await c.get("/api/conversations", params={"cursor": "garbage!!"})).status_code == 422
            assert (await c.get("/api/conversations", params={"limit": 0})).status_code == 422
            assert (await c.get("/api/conversations", params={"limit": 101})).status_code == 422
        finally:
            await c.aclose()

    async def test_cursor_roundtrip(self):
        ts = datetime(2026, 10, 23, 12, 30, 45, 123456, tzinfo=timezone.utc)
        decoded_ts, decoded_id = svc.decode_cursor(svc.encode_cursor(ts, "abc-123"))
        assert decoded_ts == ts and decoded_id == "abc-123"
        naive = ts.replace(tzinfo=None)  # Mongo returns naive UTC datetimes
        assert svc.decode_cursor(svc.encode_cursor(naive, "x"))[0] == ts


class TestTimestamps:
    async def test_api_timestamps_carry_a_utc_offset_even_when_mongo_returns_naive_datetimes(self, world):
        c, uid = await world.user_client("a@example.com")
        try:
            [doc] = await seed(world, uid)
            doc_in_db = world.db.conversations.docs[0]
            doc_in_db["created_at"] = doc_in_db["created_at"].replace(tzinfo=None)   # what Motor returns
            doc_in_db["updated_at"] = doc_in_db["updated_at"].replace(tzinfo=None)
            await svc.add_message(world.db, doc, "user", "hi", 2_000.0)
            for message in world.db.messages.docs:
                message["created_at"] = message["created_at"].replace(tzinfo=None)

            listing = (await c.get("/api/conversations")).json()["conversations"][0]
            detail = (await c.get(f"/api/conversations/{doc['_id']}")).json()
            assert listing["updated_at"].endswith("+00:00") and listing["created_at"].endswith("+00:00")
            assert detail["messages"][0]["created_at"].endswith("+00:00")
        finally:
            await c.aclose()
