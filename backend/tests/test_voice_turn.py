"""The shared chat turn used by both SSE and the voice WebSocket: voice style, timings, interruption, charging."""
import asyncio
from types import SimpleNamespace

import pytest

from app.api import chat as chat_module
from app.api.chat import ChatContext, prepare_turn
from app.auth.deps import Identity

from .test_query_log import _intent_result, _l3_result, drain, harness  # noqa: F401

pytestmark = pytest.mark.asyncio

GUEST = Identity(kind="guest", plan="guest", guest_id="g" * 32)


def make_ctx(app, question="what is binary search"):
    request = SimpleNamespace(app=app, client=SimpleNamespace(host="203.0.113.9"), headers={})
    ctx = ChatContext(request, GUEST, "qid-1")
    ctx.original_query = question
    return request, ctx


async def collect(turn):
    return [event async for event in turn.events]


class TestStyles:
    async def test_voice_prompt_asks_for_short_spoken_text_and_text_prompt_does_not(self, harness):
        app, db, state, world = harness
        request, ctx = make_ctx(app)
        await collect(await prepare_turn(request, None, ctx, style="voice", max_words=90))
        voice_system = state["stream_messages"][-1][0]["content"]
        assert "read aloud" in voice_system and "at most 90 words" in voice_system and "no lists, headings" in voice_system
        assert "about 3 sentences" in voice_system and "then stop" in voice_system
        assert "say once, in a sentence, that the code is on screen" in voice_system
        request, ctx = make_ctx(app)
        await collect(await prepare_turn(request, None, ctx))
        assert "read aloud" not in state["stream_messages"][-1][0]["content"]
        assert state["stream_messages"][-1][0]["content"].startswith(chat_module.SYSTEM_PROMPT)

    async def test_the_spoken_answer_is_not_slowed_down_by_the_typing_smoother(self, harness, monkeypatch):
        app, db, state, world = harness
        paced = []

        async def spy(gen):
            paced.append(1)
            async for t in gen:
                yield t

        monkeypatch.setattr(chat_module, "pace_tokens", spy)
        request, ctx = make_ctx(app)
        await collect(await prepare_turn(request, None, ctx, style="voice"))
        assert paced == []
        request, ctx = make_ctx(app)
        await collect(await prepare_turn(request, None, ctx))
        assert paced == [1]

    async def test_the_cache_is_looked_up_and_written_per_style(self, harness, monkeypatch):
        app, db, state, world = harness
        lookups = []

        async def spy(*a, **k):
            lookups.append(k)
            return None

        monkeypatch.setattr(chat_module, "find_cached_response", spy)
        request, ctx = make_ctx(app)
        await collect(await prepare_turn(request, None, ctx, style="voice"))
        await drain()
        assert lookups[-1]["style"] == "voice" and state["stored"][-1]["style"] == "voice"
        request, ctx = make_ctx(app)
        await collect(await prepare_turn(request, None, ctx))
        await drain()
        assert "style" not in lookups[-1] and "style" not in state["stored"][-1]

    async def test_a_voice_cache_hit_is_one_chunk_for_the_speech_pipeline(self, harness, monkeypatch):
        app, db, state, world = harness

        async def hit(*a, **k):
            return {"response_text": "A cached spoken answer. With two sentences.", "sources": [], "model_used": "m", "tokens_used": {}}

        monkeypatch.setattr(chat_module, "find_cached_response", hit)
        request, ctx = make_ctx(app)
        events = await collect(await prepare_turn(request, None, ctx, style="voice"))
        tokens = [e["token"] for e in events if not e["done"]]
        assert tokens == ["A cached spoken answer. With two sentences."] and events[-1]["cached"] is True


class TestTurnFacts:
    async def test_events_end_with_the_final_payload_and_timings_are_recorded(self, harness):
        app, db, state, world = harness
        request, ctx = make_ctx(app)
        turn = await prepare_turn(request, None, ctx, style="voice")
        events = await collect(turn)
        assert [e["token"] for e in events[:-1]] == ["Binary search ", "halves the range. [1]"]
        final = events[-1]
        assert final["done"] is True and final["partial"] is False and final["sources"] and final["retrieval"]["layer"] == "full_search"
        assert turn.kind == "full_search" and turn.hyde is True and turn.layer == "full_search"
        assert {"rewrite_ms", "retrieval_ms", "cache_ms", "llm_first_token_ms"} <= set(turn.timings)
        assert all(isinstance(v, int) and v >= 0 for v in turn.timings.values())

    async def test_the_channel_and_the_log_event_ride_on_the_context(self, harness):
        app, db, state, world = harness
        request, ctx = make_ctx(app)
        ctx.extra_log = {"channel": "voice"}
        await collect(await prepare_turn(request, None, ctx, style="voice"))
        await asyncio.wait_for(ctx.logged.wait(), 2)
        row = db.query_log.docs[0]
        assert row["channel"] == "voice" and row["query_id"] == "qid-1" and row["conversation_id"]

    async def test_a_text_turn_is_logged_without_a_channel_field(self, harness):
        app, db, state, world = harness
        request, ctx = make_ctx(app)
        await collect(await prepare_turn(request, None, ctx))
        await asyncio.wait_for(ctx.logged.wait(), 2)
        assert "channel" not in db.query_log.docs[0]

    async def test_fast_paths_use_the_same_turn(self, harness):
        app, db, state, world = harness
        state["result"] = _intent_result()
        request, ctx = make_ctx(app)
        turn = await prepare_turn(request, None, ctx, style="voice")
        events = await collect(turn)
        assert turn.kind == "intent" and "".join(e["token"] for e in events[:-1]) == "O(log n)."


class TestInterruption:
    async def test_closing_the_events_stores_a_partial_answer_and_caches_nothing(self, harness):
        app, db, state, world = harness
        request, ctx = make_ctx(app)
        turn = await prepare_turn(request, None, ctx, style="voice")
        first = await turn.events.__anext__()
        assert first["token"] == "Binary search "
        turn.tokens_seen = True
        await turn.events.aclose()
        await drain()
        message = [m for m in db.messages.docs if m["role"] == "assistant"]
        assert len(message) == 1 and message[0]["partial"] is True and message[0]["content"] == "Binary search "
        assert state["stored"] == []                                   # nothing cached
        assert db.query_log.docs[0]["partial"] is True

    async def test_aborting_before_any_token_leaves_an_empty_partial_message_once(self, harness):
        app, db, state, world = harness
        request, ctx = make_ctx(app)
        turn = await prepare_turn(request, None, ctx, style="voice")
        await turn.events.aclose()                       # never iterated: the generator body never ran
        await turn.abort()
        await turn.abort()                               # idempotent
        messages = [m for m in db.messages.docs if m["role"] == "assistant"]
        assert len(messages) == 1 and messages[0]["partial"] is True and messages[0]["content"] == ""

    async def test_abort_after_the_partial_was_already_stored_adds_nothing(self, harness):
        app, db, state, world = harness
        request, ctx = make_ctx(app)
        turn = await prepare_turn(request, None, ctx, style="voice")
        await turn.events.__anext__()
        await turn.events.aclose()
        await drain()
        await turn.abort()
        assert len([m for m in db.messages.docs if m["role"] == "assistant"]) == 1


class TestCharging:
    async def test_the_cost_kind_depends_on_what_was_used(self, harness):
        app, db, state, world = harness
        request, ctx = make_ctx(app)
        turn = await prepare_turn(request, None, ctx, style="voice")
        assert turn.cost_kind(interrupted=False) == "full_search"
        assert turn.cost_kind(interrupted=True) == "refusal"            # no token written yet: only the small cost
        turn.tokens_seen = True
        assert turn.cost_kind(interrupted=True) == "full_search"

    async def test_an_interrupted_turn_with_no_tokens_is_charged_like_a_refusal(self, harness):
        app, db, state, world = harness

        async def used_units(interrupted, tokens):
            request, ctx = make_ctx(app)
            ctx.limiter = world.limiter
            await ctx.admit()
            turn = await prepare_turn(request, None, ctx, style="voice")
            turn.tokens_seen = tokens
            await turn.events.aclose()
            await turn.finish(interrupted=interrupted)
            return (await world.limiter.usage(GUEST))["daily"]["used"]

        world.limiter.plans.plans["guest"] = world.limiter.plans.plans["free"]
        base = (await world.limiter.usage(GUEST))["daily"]["used"]
        assert await used_units(True, False) - base == 1 + 2            # admission 1 + HyDE extra 2 ran during retrieval
