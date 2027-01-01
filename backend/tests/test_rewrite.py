"""Follow-up query rewriting."""
import asyncio
import logging
from pathlib import Path

import pytest

from app.api import chat as chat_module
from app.ratelimit.limiter import RateLimiter
from app.ratelimit.plans import PlanLimits
from app.services import rewrite as rw
from app.services.gateway import GatewayError

from .test_query_log import _intent_result, _l3_result, client, drain, harness  # noqa: F401

pytestmark = pytest.mark.asyncio

CFG = rw.load_rewrite_config(Path(__file__).resolve().parents[2] / "config" / "rewrite.yaml")


def decide(q, has_history=True):
    return rw.decide(q, has_history, CFG)


class TestTriggerHeuristic:
    @pytest.mark.parametrize("q", [
        "And its space complexity?", "How does it handle negative cycles?", "What about Dijkstra?",
        "Why is that faster than the other approach we discussed in detail?", "Compare them for sparse graphs please",
        "Is this thread safe in practice for most workloads?", "How about Prim?", "also show an example of kafka usage",
        "vs RabbitMQ", "Explain those trade-offs in more depth please", "Which one is better for lookups in practice?",
        "And the former?", "Tell me more", "Why?",
    ])
    async def test_dependent_questions_are_rewritten(self, q):
        should, reason = decide(q)
        assert should, (q, reason)

    @pytest.mark.parametrize("q", [
        "How does Bellman-Ford handle negative edge weights?",
        "What is the space complexity of Dijkstra's algorithm with a binary heap?",
        "Explain how consistent hashing distributes keys across cache nodes",
        "When should I use a message queue instead of direct service calls?",
        "Describe the difference between optimistic and pessimistic locking in databases",
    ])
    async def test_standalone_questions_are_skipped(self, q):
        assert decide(q) == (False, "standalone")

    async def test_the_first_question_of_a_conversation_is_never_rewritten(self):
        assert decide("And its space complexity?", has_history=False) == (False, "no_history")

    async def test_reference_words_match_whole_words_only(self):
        assert decide("How does a skip list pick levels at random for nodes here?") == (False, "standalone")
        assert decide("Explain monitor-based locking approaches used by databases today") == (False, "standalone")
        assert decide("Explain what it does when the queue is full in kafka")[0] is True

    async def test_openers_need_a_word_boundary(self):
        assert decide("Android memory management compared with the JVM approach in detail")[0] is False
        assert decide("Andrew's algorithm for convex hulls explained in detail please")[0] is False
        assert decide("And how would that change with duplicates in the input array")[0] is True

    async def test_four_words_or_fewer_counts_as_short(self):
        assert decide("Binary search complexity?") == (True, "short")
        assert decide("Red-black tree rotation cases")[0] is True       # 4 words
        assert decide("Explain red-black tree rotation cases")[0] is False  # 5 words

    async def test_word_lists_come_from_the_yaml(self):
        assert {"it", "its", "this", "that", "these", "those", "they", "them", "their", "one", "ones", "former", "latter"} == set(CFG.reference_words)
        assert set(CFG.openers) == {"what about", "how about", "and", "also", "why", "compare", "vs"}
        assert CFG.short_question_max_words == 4


class TestValidation:
    def ok(self, raw, answers=("An answer.",)):
        return rw.clean_and_validate(raw, "orig", list(answers), CFG)

    async def test_accepts_a_clean_single_line(self):
        assert self.ok("What is the space complexity of Bellman-Ford?") == ("What is the space complexity of Bellman-Ford?", None)

    async def test_strips_quotes_and_label_prefixes(self):
        assert self.ok('"What is X?"')[0] == "What is X?"
        assert self.ok("Standalone question: What is X?")[0] == "What is X?"
        assert self.ok("  `What is X?`  ")[0] == "What is X?"

    async def test_rejects_bad_outputs(self):
        assert self.ok(None) == (None, "empty")
        assert self.ok("   ") == (None, "empty")
        assert self.ok('""') == (None, "empty")
        assert self.ok("Line one?\nLine two") == (None, "multiline")
        assert self.ok("x" * 301) == (None, "too_long")
        assert self.ok("x" * 300)[1] is None

    async def test_rejects_an_echo_of_an_earlier_answer(self):
        answer = "Bellman-Ford relaxes every edge V-1 times. " * 20
        assert self.ok(answer[:200], answers=[answer])[1] is None  # a prefix is not identical
        assert self.ok(answer[:300].strip(), answers=[answer]) == (None, "echoes_answer")
        assert self.ok("  an   ANSWER. ", answers=["An answer."]) == (None, "echoes_answer")


class TestPrompts:
    HISTORY = [("What is Bellman-Ford?", "It relaxes every edge. " * 40), ("How about Dijkstra?", "Dijkstra uses a heap.")]

    async def test_rewrite_prompt_uses_the_last_three_exchanges_with_300_char_answers(self):
        history = [(w, f"answer-to-{w} " + "x" * 500) for w in ("alpha", "bravo", "charlie", "delta", "echo")]
        user = rw.build_rewrite_messages("and it?", history, CFG)[1]["content"]
        for kept in ("charlie", "delta", "echo"):
            assert f": {kept}\n" in user and f"answer-to-{kept}" in user
        for dropped in ("alpha", "bravo"):
            assert dropped not in user
        assert "x" * 301 not in user and "x" * 280 in user
        assert user.rstrip().endswith("Standalone question:") and "Follow-up question: and it?" in user

    async def test_rewrite_system_prompt_forbids_answers(self):
        system = rw.build_rewrite_messages("q", self.HISTORY, CFG)[0]["content"]
        assert "standalone" in system.lower() and "no answer" in system.lower() and "one line" in system.lower()

    async def test_rewrite_system_prompt_forbids_adding_content_and_has_two_examples(self):
        system = rw.build_rewrite_messages("q", self.HISTORY, CFG)[0]["content"]
        assert "do not add" in system.lower() and "did not say" in system.lower()
        assert system.count("Standalone question:") == 2          # two worked examples
        assert "How about merge sort?" in system and "Can it give false negatives?" in system
        # the examples use the same labels as the real user message, so the model sees one format
        user = rw.build_rewrite_messages("q", self.HISTORY, CFG)[1]["content"]
        for label in ("Conversation so far:", "Follow-up question:", "Standalone question:"):
            assert label in system and label in user

    async def test_answer_history_is_the_last_two_exchanges_truncated(self):
        history = [(f"Q{i}", "y" * 1000) for i in range(4)]
        text = rw.format_history_for_answer(history, CFG)
        assert "Q0" not in text and "Q1" not in text and "User: Q2" in text and "User: Q3" in text
        assert "y" * 401 not in text and "y" * 400 in text


class TestRewriteQuestion:
    async def run(self, question, history, complete):
        return await rw.rewrite_question(question, history, CFG, complete=complete)

    async def test_skips_without_calling_the_model_when_standalone(self):
        calls = []

        async def complete(messages):
            calls.append(messages)
            return "x", "m"

        out = await self.run("How does Bellman-Ford handle negative edge weights?", [("a", "b")], complete)
        assert calls == [] and out.query == out.original and not out.llm_called and out.skipped_reason == "standalone"

    async def test_rewrites_and_marks_the_call(self):
        async def complete(messages):
            return "What is the space complexity of Bellman-Ford?", "groq-qwen"

        out = await self.run("And its space complexity?", [("How does Bellman-Ford work?", "It relaxes edges.")], complete)
        assert out.query == "What is the space complexity of Bellman-Ford?" and out.rewritten and out.llm_called
        assert out.original == "And its space complexity?" and out.model == "groq-qwen" and out.skipped_reason is None

    async def test_falls_back_on_gateway_error_with_a_warning_and_no_charge(self, caplog):
        async def complete(messages):
            raise GatewayError("all models failed")

        with caplog.at_level(logging.WARNING):
            out = await self.run("And its space complexity?", [("q", "a")], complete)
        assert out.query == "And its space complexity?" and not out.rewritten and not out.llm_called
        assert out.skipped_reason == "failed:error" and "Query rewrite failed" in caplog.text and "GatewayError" in caplog.text

    async def test_falls_back_on_timeout(self, monkeypatch, caplog):
        monkeypatch.setattr(rw, "REWRITE_TIMEOUT_S", 0.05)

        async def complete(messages):
            await asyncio.sleep(1)
            return "late", "m"

        with caplog.at_level(logging.WARNING):
            out = await self.run("And its space complexity?", [("q", "a")], complete)
        assert out.skipped_reason == "failed:timeout" and out.query == "And its space complexity?" and not out.llm_called
        assert "timed out" in caplog.text

    @pytest.mark.parametrize("bad,reason", [("", "empty"), ("two\nlines", "multiline"), ("x" * 400, "too_long")])
    async def test_falls_back_on_an_invalid_rewrite_but_the_call_still_counts(self, bad, reason, caplog):
        async def complete(messages):
            return bad, "groq-qwen"

        with caplog.at_level(logging.WARNING):
            out = await self.run("And its space complexity?", [("q", "a")], complete)
        assert out.query == "And its space complexity?" and not out.rewritten
        assert out.llm_called and out.skipped_reason == f"failed:{reason}" and reason in caplog.text

    async def test_a_rewrite_identical_to_the_question_is_not_flagged_as_rewritten(self):
        async def complete(messages):
            return "and its space complexity?", "m"

        out = await self.run("And its space complexity?", [("q", "a")], complete)
        assert not out.rewritten and out.llm_called


# ---------------------------------------------------------------- integration through the endpoint


@pytest.fixture
def rewriting(harness):
    _, db, state, world = harness
    world.app.state.rewrite_config = CFG
    result = _l3_result()
    result.hyde_triggered = False
    state["result"] = result
    # these tests run several full answers as one guest: give the guest plan room
    world.plans.plans["guest"] = PlanLimits(bucket_capacity=1000, refill_per_minute=1000, daily_units=100000, max_concurrent_streams=5)
    return harness


async def stream(world, client, **params):
    import json

    events = []
    async with client.stream("GET", "/api/chat/stream", params=params) as resp:
        assert resp.status_code == 200
        async for line in resp.aiter_lines():
            if line.startswith("data: "):
                events.append(json.loads(line[6:]))
    await drain()
    return events


async def first_turn(world, client, state, question="How does Bellman-Ford handle negative edge weights?"):
    events = await stream(world, client, query=question)
    return events[0]["conversation_id"]


class TestEndpointIntegration:
    async def test_the_rewritten_question_drives_retrieval_the_cache_and_the_log(self, rewriting, client):
        _, db, state, world = rewriting
        cid = await first_turn(world, client, state)
        state["pipeline_queries"].clear()
        state["embedding"].queries.clear()

        events = await stream(world, client, query="And its space complexity?", conversation_id=cid)

        assert events[0]["rewritten_query"] == "What is binary search?"          # surfaced as soon as the stream opens
        assert state["pipeline_queries"] == ["What is binary search?"]
        assert state["embedding"].queries == ["What is binary search?"]          # cache lookup embeds the rewrite
        assert state["stored"][-1]["query_text"] == "What is binary search?"      # and the answer is cached under it
        row = db.query_log.docs[-1]
        assert (row["query"], row["original_query"], row["rewritten_query"]) == ("What is binary search?", "And its space complexity?", "What is binary search?")
        assert row["rewrite_skipped_reason"] is None
        user_msg = [m for m in db.messages.docs if m["role"] == "user"][-1]
        assert (user_msg["content"], user_msg["rewritten_query"]) == ("And its space complexity?", "What is binary search?")

    async def test_the_rewrite_runs_on_the_gateway_rewrite_route(self, rewriting, client, monkeypatch):
        _, db, state, world = rewriting
        cid = await first_turn(world, client, state)
        seen = {}
        original = chat_module.gateway_complete

        async def spy(**kwargs):
            seen.update(query_type=kwargs.get("query_type"), deadline=kwargs.get("deadline_s"))
            return await original(**kwargs)

        monkeypatch.setattr(chat_module, "gateway_complete", spy)
        await stream(world, client, query="And its space complexity?", conversation_id=cid)
        assert seen["query_type"] == "rewrite" and seen["deadline"] < 10

    async def test_a_standalone_follow_up_makes_no_llm_call_and_is_not_charged_for_one(self, rewriting, client):
        _, db, state, world = rewriting
        cid = await first_turn(world, client, state)
        state["rewrite_calls"].clear()
        events = await stream(world, client, query="Explain how consistent hashing distributes keys across cache nodes", conversation_id=cid)
        assert state["rewrite_calls"] == [] and events[0]["rewritten_query"] is None
        row = db.query_log.docs[-1]
        assert row["rewrite_skipped_reason"] == "standalone" and row["rewritten_query"] is None
        assert row["query"] == row["original_query"]

    async def test_the_first_turn_is_never_rewritten(self, rewriting, client):
        _, db, state, world = rewriting
        events = await stream(world, client, query="and its space complexity?")
        assert state["rewrite_calls"] == [] and events[0]["rewritten_query"] is None
        assert db.query_log.docs[-1]["rewrite_skipped_reason"] == "no_history"

    async def test_a_failed_rewrite_never_blocks_the_answer(self, rewriting, client, caplog):
        _, db, state, world = rewriting
        cid = await first_turn(world, client, state)
        state["rewrite_error"] = GatewayError("all models failed")
        state["pipeline_queries"].clear()
        with caplog.at_level(logging.WARNING):
            events = await stream(world, client, query="And its space complexity?", conversation_id=cid)
        assert events[-1]["done"] is True and events[-1]["partial"] is False
        assert state["pipeline_queries"] == ["And its space complexity?"]
        assert db.query_log.docs[-1]["rewrite_skipped_reason"] == "failed:error" and "Query rewrite failed" in caplog.text

    async def test_the_answer_prompt_carries_the_last_two_exchanges_as_history(self, rewriting, client):
        _, db, state, world = rewriting
        cid = await first_turn(world, client, state, "What is Bellman-Ford?")
        await stream(world, client, query="Explain how Dijkstra differs from it", conversation_id=cid)
        await stream(world, client, query="Explain how Prim differs from that algorithm", conversation_id=cid)
        state["stream_messages"].clear()
        await stream(world, client, query="Explain how Kruskal differs from those algorithms", conversation_id=cid)
        user_msg = state["stream_messages"][-1][1]["content"]
        assert user_msg.startswith("Conversation so far")
        assert "ONLY to resolve references" in user_msg and "never from this history" in user_msg
        assert "Dijkstra" in user_msg and "Prim" in user_msg and "What is Bellman-Ford?" not in user_msg  # last 2 exchanges
        assert user_msg.index("Context:") > user_msg.index("Prim")
        assert "Question: Explain how Kruskal differs from those algorithms" in user_msg

    async def test_the_prompt_shows_the_original_and_the_standalone_form(self, rewriting, client):
        _, db, state, world = rewriting
        cid = await first_turn(world, client, state)
        state["stream_messages"].clear()
        await stream(world, client, query="And its space complexity?", conversation_id=cid)
        user_msg = state["stream_messages"][-1][1]["content"]
        assert "Question: And its space complexity?" in user_msg
        assert "The same question made standalone: What is binary search?" in user_msg

    async def test_the_first_turn_prompt_has_no_history_block(self, rewriting, client):
        _, db, state, world = rewriting
        await stream(world, client, query="What is a heap?")
        assert "Conversation so far" not in state["stream_messages"][-1][1]["content"]

    async def test_rewriting_can_be_switched_off_by_not_loading_the_config(self, harness, client):
        _, db, state, world = harness  # no rewrite_config on the app
        result = _l3_result()
        result.hyde_triggered = False
        state["result"] = result
        cid = await first_turn(world, client, state)
        await stream(world, client, query="And its space complexity?", conversation_id=cid)
        assert state["rewrite_calls"] == []
        assert db.query_log.docs[-1]["rewrite_skipped_reason"] == "disabled"


class TestRewriteCharge:
    async def used(self, world, user):
        return (await world.limiter.usage(user))["daily"]["used"]

    async def test_a_rewrite_costs_one_unit_and_only_when_it_happened(self, rewriting):
        _, db, state, world = rewriting
        state["result"] = _intent_result()  # cheap answers: 1 unit each, so any extra is the rewrite
        c, uid = await world.user_client("u@example.com")
        try:
            ident = type("I", (), {"plan": "free", "kind": "user", "subject": f"u:{uid}"})()

            async def ask(q, cid=None):
                import json
                token = c.cookies.get("gx_csrf")
                params = {"query": q, **({"conversation_id": cid} if cid else {})}
                async with c.stream("GET", "/api/chat/stream", params=params, headers={"X-CSRF-Token": token}) as r:
                    events = [json.loads(line[6:]) async for line in r.aiter_lines() if line.startswith("data: ")]
                await drain()
                return events[0]["conversation_id"]

            cid = await ask("How does Bellman-Ford handle negative edge weights?")
            assert await self.used(world, ident) == 1                       # first turn: no rewrite, no extra
            await ask("Explain how consistent hashing distributes keys across nodes", cid)
            assert await self.used(world, ident) == 2                       # standalone follow-up: skipped, no extra
            await ask("And its space complexity?", cid)
            assert await self.used(world, ident) == 2 + 2                   # rewritten: 1 + 1 for the rewrite call
            state["rewrite_error"] = GatewayError("down")
            await ask("What about Prim?", cid)
            assert await self.used(world, ident) == 4 + 1                   # rewrite failed: not charged
        finally:
            await c.aclose()
