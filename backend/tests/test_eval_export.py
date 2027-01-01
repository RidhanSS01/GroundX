"""Eval-candidate export: thumbs-down, refused and low-confidence queries, each tagged with why."""
from datetime import datetime, timedelta, timezone

import pytest

from app.services.eval_export import LOW_CONFIDENCE_SCORE, build_eval_candidates, export_filter

from .fake_mongo import FakeDB

NOW = datetime(2026, 10, 21, tzinfo=timezone.utc)


def _log(query, minutes=0, **kw):
    doc = {
        "query_id": f"id-{query}-{minutes}",
        "query": query,
        "layer": "full_search",
        "refused": False,
        "top_rerank_score": 0.9,
        "domains": None,
        "feedback": None,
        "retrieval": {"chunks": [
            {"source_file": "dsa/a.md"}, {"source_file": "databases/b.md"}, {"source_file": "dsa/a.md"},
        ]},
        "created_at": NOW + timedelta(minutes=minutes),
    }
    doc.update(kw)
    return doc


def test_threshold_is_035():
    assert LOW_CONFIDENCE_SCORE == 0.35


def test_thumbs_down_is_exported_with_reason():
    docs = [_log("q", feedback={"rating": "down", "reason": "wrong_sources", "note": "bad files"})]
    [c] = build_eval_candidates(docs)
    assert c["candidate"]["reasons"] == ["thumbs_down:wrong_sources"]
    assert c["candidate"]["feedback_note"] == "bad files"


def test_thumbs_up_good_query_is_not_exported():
    assert build_eval_candidates([_log("q", feedback={"rating": "up", "reason": None})]) == []
    assert build_eval_candidates([_log("q")]) == []


def test_refused_is_exported():
    [c] = build_eval_candidates([_log("weather", refused=True, top_rerank_score=0.5)])
    assert c["candidate"]["reasons"] == ["refused"]


def test_low_confidence_is_exported_below_threshold_only():
    [c] = build_eval_candidates([_log("vague", top_rerank_score=0.34)])
    assert c["candidate"]["reasons"] == ["low_confidence"]
    assert build_eval_candidates([_log("fine", top_rerank_score=0.35)]) == []
    assert build_eval_candidates([_log("no score", top_rerank_score=None, layer="intent")]) == []


def test_multiple_reasons_are_all_tagged():
    doc = _log("w", refused=True, top_rerank_score=0.01,
               feedback={"rating": "down", "reason": "should_refuse"})
    [c] = build_eval_candidates([doc])
    assert c["candidate"]["reasons"] == ["thumbs_down:should_refuse", "refused", "low_confidence"]


def test_entries_use_eval_format_with_empty_expected_sources():
    [c] = build_eval_candidates([_log("q", top_rerank_score=0.1)])
    assert c["query"] == "q"
    assert c["expected_sources"] == []
    assert c["expected_layer"] == "full_search"
    assert c["candidate"]["observed_sources"] == ["databases/b.md", "dsa/a.md"]
    assert c["candidate"]["top_rerank_score"] == 0.1


def test_cache_layer_maps_to_full_search_expectation():
    [c] = build_eval_candidates([_log("q", layer="cache", top_rerank_score=0.1)])
    assert c["expected_layer"] == "full_search"
    assert c["candidate"]["observed_layer"] == "cache"


def test_duplicate_queries_are_merged_newest_first():
    docs = [
        _log("Same Query", minutes=1, top_rerank_score=0.1),
        _log("same query", minutes=5, refused=True, top_rerank_score=0.9),
    ]
    [c] = build_eval_candidates(docs)
    assert c["query"] == "same query"
    assert c["candidate"]["reasons"] == ["refused", "low_confidence"]


@pytest.mark.asyncio
async def test_export_filter_selects_each_category_from_the_log():
    db = FakeDB(query_log=[
        _log("down", minutes=1, feedback={"rating": "down", "reason": "wrong"}),
        _log("refused", minutes=2, refused=True),
        _log("low", minutes=3, top_rerank_score=0.2),
        _log("good", minutes=4),
        _log("intent", minutes=5, layer="intent", top_rerank_score=None),
        _log("up", minutes=6, feedback={"rating": "up", "reason": None}),
    ])
    docs = await db.query_log.find(export_filter()).to_list()
    assert sorted(d["query"] for d in docs) == ["down", "low", "refused"]
    assert sorted(c["query"] for c in build_eval_candidates(docs)) == ["down", "low", "refused"]
