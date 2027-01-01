"""Query log completeness: the stored record must hold what answer grading and gap analysis need."""
import asyncio
import json

import pytest
import pytest_asyncio
from fastapi import FastAPI
from httpx import ASGITransport, AsyncClient

from app.adapters.base import LLMResponse
from app.api import chat as chat_module
from app.services.classifier import Classification
from app.services.hybrid_search import ScoredChunk
from app.services.intent_matcher import IntentResult
from app.services.anchor_matcher import AnchorResult
from app.services.query_log import build_log_record
from app.services.retrieval_pipeline import RetrievalPipelineResult

from app.api.auth import router as auth_router

from .auth_helpers import World

pytestmark = pytest.mark.asyncio

LONG_ANSWER = "Binary search halves the range each step. [1] " * 40


def _chunks():
    return [
        ScoredChunk(
            text="[Binary Search > What It Is]\n\nBinary search ...", source_file="dsa/algorithms/binary-search.md",
            chunk_index=0, similarity_score=0.91, chunk_id="dsa/algorithms/binary-search.md:0",
            domain="dsa", reviewed=False, heading_path="Binary Search > What It Is",
        ),
        ScoredChunk(
            text="An index ...", source_file="databases/indexing.md", chunk_index=2,
            similarity_score=0.42, chunk_id="databases/indexing.md:2",
            domain="databases", reviewed=True, heading_path="Indexing > B-Tree Indexes",
        ),
    ]


def _l3_result():
    return RetrievalPipelineResult(
        layer="full_search", chunks=_chunks(), retrieval_time_ms=17, hyde_triggered=True,
        chunks_used=2, reranked=True, rerank_top_score=0.91, anchor_best_similarity=0.87,
    )


def _intent_result():
    return RetrievalPipelineResult(
        layer="intent", answer="O(log n).", retrieval_time_ms=0,
        intent_result=IntentResult(answer="O(log n).", topic="binary-search",
                                   matched_pattern="time complexity of binary search", confidence=1.0),
    )


def _anchor_result():
    return RetrievalPipelineResult(
        layer="anchor", answer="Sliding window ...", retrieval_time_ms=9, anchor_best_similarity=0.95,
        anchor_result=AnchorResult(answer="Sliding window ...", topic="sliding-window",
                                   matched_question="What is the sliding window technique?",
                                   similarity=0.95, related=[]),
    )


def _refused_result():
    return RetrievalPipelineResult(
        layer="full_search", chunks=[], retrieval_time_ms=11, chunks_used=0,
        reranked=True, rerank_top_score=0.01, anchor_best_similarity=0.4,
    )


class FakeEmbedding:
    def __init__(self):
        self.queries = []

    def embed_query(self, q):
        self.queries.append(q)
        return [0.1, 0.2]


@pytest.fixture
def harness(monkeypatch):
    world = World([auth_router, chat_module.router])
    db = world.db
    state = {
        "result": _l3_result(), "stream_error": False,
        "pipeline_queries": [], "stored": [], "rewrite_calls": [], "rewrite_text": "What is binary search?",
        "rewrite_error": None, "stream_messages": [],
    }

    async def fake_pipeline(**kwargs):
        state["pipeline_queries"].append(kwargs["query"])
        return state["result"]

    async def no_cache(*a, **k):
        return None

    async def noop(*a, **k):
        return None

    async def record_store(*a, **k):
        state["stored"].append(k)

    trace_attempts = [
        {"model": "groq-large", "provider": "groq", "outcome": "RateLimitedError"},
        {"model": "gemini-flash", "provider": "gemini", "outcome": "success", "ttft_ms": 320,
         "input_tokens": 900, "output_tokens": 210, "reasoning_tokens": 12, "tokens_estimated": False},
    ]

    async def fake_complete(**kwargs):
        if kwargs.get("query_type") == "rewrite":
            state["rewrite_calls"].append(kwargs["messages"])
            if state["rewrite_error"]:
                raise state["rewrite_error"]
            return (
                LLMResponse(text=state["rewrite_text"], model="groq-qwen", provider="groq",
                            input_tokens=50, output_tokens=12, cost=0.0, latency_ms=120.0),
                Classification("rewrite", "explicit", "high"),
            )
        kwargs["trace"].update(
            attempts=list(trace_attempts),
            skipped=[{"model": "cerebras-large", "reason": "provider_disabled"}],
            was_fallback=True,
        )
        return (
            LLMResponse(text=LONG_ANSWER, model="gemini-flash", provider="gemini",
                        input_tokens=900, output_tokens=210, cost=0.0, latency_ms=1400.0,
                        ttft_ms=320.0, reasoning_tokens=12),
            Classification("simple_factual", "rule", "high"),
        )

    async def fake_stream(**kwargs):
        state["stream_messages"].append(kwargs["messages"])
        trace = kwargs["trace"]
        trace.update(attempts=[], skipped=[{"model": "cerebras-large", "reason": "provider_disabled"}],
                     was_fallback=False)

        async def gen():
            yield "Binary search "
            if state["stream_error"]:
                raise RuntimeError("provider died")
            yield "halves the range. [1]"
            trace["attempts"].append({
                "model": "groq-small", "provider": "groq", "outcome": "success", "ttft_ms": 210,
                "latency_ms": 640, "input_tokens": 0, "output_tokens": 9, "tokens_estimated": True,
            })

        return gen(), Classification("simple_factual", "rule", "high"), "groq-small", "groq"

    async def passthrough(gen):
        async for token in gen:
            yield token

    monkeypatch.setattr(chat_module, "retrieval_pipeline", fake_pipeline)
    monkeypatch.setattr(chat_module, "find_cached_response", no_cache)
    monkeypatch.setattr(chat_module, "store_response", record_store)
    monkeypatch.setattr(chat_module, "gateway_complete", fake_complete)
    monkeypatch.setattr(chat_module, "gateway_stream", fake_stream)
    monkeypatch.setattr(chat_module, "pace_tokens", passthrough)

    app = world.app
    app.state.embedding_service = FakeEmbedding()
    state["embedding"] = app.state.embedding_service
    app.state.qdrant = app.state.intent_matcher = app.state.anchor_matcher = object()
    app.state.registry = object()
    app.state.kb_version = "kb123"
    return app, db, state, world


@pytest_asyncio.fixture
async def client(harness):
    *_, world = harness
    async with world.client() as c:
        c.headers["X-CSRF-Token"] = await world.csrf(c)
        yield c


async def drain():
    await asyncio.gather(*list(chat_module._background_tasks))


async def stream_final(client, query="what is binary search"):
    final = None
    async with client.stream("GET", "/api/chat/stream", params={"query": query}) as resp:
        async for line in resp.aiter_lines():
            if line.startswith("data: "):
                event = json.loads(line[6:])
                if event.get("done"):
                    final = event
    await drain()
    return final


async def only_log(db):
    assert len(db.query_log.docs) == 1
    return db.query_log.docs[0]


class TestLayer3Record:
    async def test_post_record_has_every_field(self, client, harness):
        _, db, _, _ = harness
        resp = (await client.post("/api/chat", json={"query": "what is binary search", "domains": ["dsa", "databases"]})).json()
        await drain()
        log = await only_log(db)

        assert log["query_id"] == resp["query_id"]
        assert log["answer"] == LONG_ANSWER and len(log["answer"]) > 500
        assert log["partial"] is False and log["refused"] is False and log["cached"] is False
        assert log["domains"] == ["databases", "dsa"]
        assert log["kb_version"] == "kb123"
        assert log["layer"] == "full_search"
        assert log["top_rerank_score"] == 0.91

        route = log["route"]
        assert route == {
            "layer": "full_search", "matched_intent": None, "matched_anchor": None,
            "anchor_best_similarity": 0.87, "hyde_triggered": True,
            "refused": False, "cache_hit": False,
        }

        retrieval = log["retrieval"]
        assert retrieval["top_rerank_score"] == 0.91
        assert retrieval["chunks"] == [
            {"chunk_id": "dsa/algorithms/binary-search.md:0", "source_file": "dsa/algorithms/binary-search.md",
             "domain": "dsa", "heading_path": "Binary Search > What It Is", "rerank_score": 0.91},
            {"chunk_id": "databases/indexing.md:2", "source_file": "databases/indexing.md",
             "domain": "databases", "heading_path": "Indexing > B-Tree Indexes", "rerank_score": 0.42},
        ]
        assert retrieval["detected_domains"] == {"databases": 0.316, "dsa": 0.684}

        gw = log["gateway"]
        assert gw["query_type"] == "simple_factual"
        assert gw["final_model"] == "gemini-flash" and gw["provider"] == "gemini"
        assert gw["was_fallback"] is True
        assert gw["attempted"] == [
            {"model": "groq-large", "provider": "groq", "outcome": "RateLimitedError"},
            {"model": "gemini-flash", "provider": "gemini", "outcome": "success"},
        ]
        assert gw["skipped"] == [{"model": "cerebras-large", "reason": "provider_disabled"}]
        assert gw["ttft_ms"] == 320.0
        assert gw["latency_ms"] == 1400.0
        assert gw["total_ms"] >= 0
        assert gw["tokens"] == {"input": 900, "output": 210, "reasoning": 12, "estimated": False}

    async def test_stream_record_has_every_field(self, client, harness):
        _, db, _, _ = harness
        final = await stream_final(client)
        log = await only_log(db)

        assert final["query_id"] == log["query_id"]
        assert final["partial"] is False
        assert log["answer"] == "Binary search halves the range. [1]"
        assert log["partial"] is False
        assert log["route"]["hyde_triggered"] is True
        assert log["route"]["anchor_best_similarity"] == 0.87
        assert [c["heading_path"] for c in log["retrieval"]["chunks"]] == [
            "Binary Search > What It Is", "Indexing > B-Tree Indexes",
        ]
        gw = log["gateway"]
        assert gw["final_model"] == "groq-small"
        assert gw["ttft_ms"] == 210
        assert gw["latency_ms"] == 640 >= gw["ttft_ms"]
        assert gw["tokens"] == {"input": 0, "output": 9, "reasoning": 0, "estimated": True}
        assert gw["skipped"] == [{"model": "cerebras-large", "reason": "provider_disabled"}]
        assert gw["total_ms"] >= 0

    async def test_interrupted_stream_logs_partial_text(self, client, harness):
        _, db, state, _ = harness
        state["stream_error"] = True
        final = await stream_final(client)
        log = await only_log(db)

        assert final["partial"] is True and final["error"] == "generation interrupted"
        assert final["query_id"] == log["query_id"]
        assert log["partial"] is True
        assert log["answer"] == "Binary search "

    async def test_empty_domains_are_stored_as_none(self, client, harness):
        _, db, _, _ = harness
        await client.post("/api/chat", json={"query": "q", "domains": []})
        await drain()
        assert (await only_log(db))["domains"] is None


class TestIntentAndAnchorRecords:
    async def test_intent_hit_record(self, client, harness):
        _, db, state, _ = harness
        state["result"] = _intent_result()
        resp = (await client.post("/api/chat", json={"query": "time complexity of binary search"})).json()
        await drain()
        log = await only_log(db)

        assert resp["sources"] == []
        assert log["answer"] == "O(log n)." and log["layer"] == "intent"
        assert log["route"]["matched_intent"] == {
            "pattern": "time complexity of binary search", "topic": "binary-search", "confidence": 1.0,
        }
        assert log["route"]["matched_anchor"] is None
        assert log["route"]["hyde_triggered"] is False and log["route"]["cache_hit"] is False
        assert log["retrieval"]["chunks"] == [] and log["top_rerank_score"] is None
        gw = log["gateway"]
        assert gw["query_type"] == "intent" and gw["final_model"] is None
        assert gw["attempted"] == [] and gw["skipped"] == []
        assert gw["tokens"] == {"input": 0, "output": 0, "reasoning": 0, "estimated": False}
        assert "ttft_ms" in gw and "total_ms" in gw and "latency_ms" in gw

    async def test_anchor_hit_record(self, client, harness):
        _, db, state, _ = harness
        state["result"] = _anchor_result()
        await client.post("/api/chat", json={"query": "sliding window?"})
        await drain()
        log = await only_log(db)

        assert log["layer"] == "anchor"
        assert log["route"]["matched_anchor"] == {
            "question": "What is the sliding window technique?", "similarity": 0.95, "topic": "sliding-window",
        }
        assert log["route"]["matched_intent"] is None
        assert log["route"]["anchor_best_similarity"] == 0.95

    async def test_refusal_record(self, client, harness):
        _, db, state, _ = harness
        state["result"] = _refused_result()
        resp = (await client.post("/api/chat", json={"query": "weather in tokyo"})).json()
        await drain()
        log = await only_log(db)

        assert resp["retrieval"]["refused"] is True
        assert log["refused"] is True and log["route"]["refused"] is True
        assert log["answer"] == chat_module.NO_INFO_ANSWER
        assert log["top_rerank_score"] == 0.01
        assert log["route"]["anchor_best_similarity"] == 0.4

    async def test_cache_hit_record(self, client, harness, monkeypatch):
        _, db, _, _ = harness

        async def hit(*a, **k):
            return {"response_text": "cached answer", "sources": [
                {"source_file": "dsa/a.md", "chunk_index": 1, "domain": "dsa",
                 "heading_path": "A > B", "similarity_score": 0.8}], "model_used": "groq-small"}

        monkeypatch.setattr(chat_module, "find_cached_response", hit)
        resp = (await client.post("/api/chat", json={"query": "q"})).json()
        await drain()
        log = await only_log(db)

        assert resp["cached"] is True
        assert log["cached"] is True and log["layer"] == "cache"
        assert log["route"]["cache_hit"] is True
        assert log["retrieval"]["chunks"][0]["chunk_id"] == "dsa/a.md:1"
        assert log["retrieval"]["chunks"][0]["heading_path"] == "A > B"


class TestBuildLogRecord:
    async def test_missing_optional_fields_do_not_raise(self):
        rec = build_log_record(
            query_id="x", query="q", domains=None, retrieval={"layer": "full_search"},
            gateway={}, answer="a", sources=[],
        )
        assert rec["route"]["matched_intent"] is None
        assert rec["retrieval"]["chunks"] == []
        assert rec["refused"] is False and rec["top_rerank_score"] is None
