"""retrieval_pipeline with fakes: layer results, best anchor similarity, candidate count."""
import pytest

from app.services import retrieval_pipeline as rp
from app.services.anchor_matcher import AnchorResult
from app.services.hybrid_search import ScoredChunk
from app.services.intent_matcher import IntentResult

pytestmark = pytest.mark.asyncio


class Intent:
    def __init__(self, result=None):
        self.result = result

    def match(self, query, domains=None, ambiguous_terms=None):
        return self.result


class Anchor:
    def __init__(self, result=None, best=None):
        self.result, self.best = result, best

    async def match_with_best(self, *a, **k):
        return self.result, self.best


class Embedding:
    def embed_query(self, q):
        return [0.1, 0.2]

    def embed(self, texts):
        return [[0.1, 0.2] for _ in texts]


class BM25:
    def __init__(self, chunks):
        self.chunks = chunks

    def search(self, q, top_k=10, domains=None):
        return self.chunks


def chunk(i, score=0.5, source="dsa/a.md"):
    return ScoredChunk(text=f"t{i}", source_file=source, chunk_index=i, similarity_score=score,
                       chunk_id=f"{source}:{i}", domain="dsa")


async def run(monkeypatch, *, intent=None, anchor=None, semantic=(), keyword=()):
    async def fake_semantic(*a, **k):
        return list(semantic)

    monkeypatch.setattr(rp, "semantic_search", fake_semantic)
    return await rp.retrieval_pipeline(
        query="q", embedding_service=Embedding(), qdrant_client=None,
        intent_matcher=intent or Intent(), anchor_matcher=anchor or Anchor(),
        collection_name="c", registry=None, db=None, top_k=5, relevance_threshold=0.2,
        hyde_threshold=0.0, mmr_lambda=0.85, rrf_k=60, reranker=None, bm25_index=BM25(list(keyword)),
    )


async def test_intent_hit(monkeypatch):
    r = await run(monkeypatch, intent=Intent(IntentResult(answer="a", topic="t", matched_pattern="p", confidence=1.0)))
    assert r.layer == "intent" and r.answer == "a" and r.candidates == 0


async def test_anchor_hit_reports_similarity(monkeypatch):
    hit = AnchorResult(answer="a", topic="t", matched_question="mq", similarity=0.95, related=[])
    r = await run(monkeypatch, anchor=Anchor(hit, 0.95))
    assert r.layer == "anchor" and r.anchor_best_similarity == 0.95 and r.anchor_result.matched_question == "mq"


async def test_layer_three_counts_fused_candidates_and_keeps_the_best_anchor_similarity(monkeypatch):
    r = await run(monkeypatch, anchor=Anchor(None, 0.87), semantic=[chunk(i) for i in range(4)], keyword=[chunk(3), chunk(9)])
    assert r.layer == "full_search" and r.anchor_best_similarity == 0.87
    assert r.candidates == 5  # 4 semantic + 1 keyword-only after fusion
    assert r.chunks_used == 5 and len(r.chunks) == 5


async def test_nothing_found_returns_an_empty_layer_three(monkeypatch):
    r = await run(monkeypatch, anchor=Anchor(None, 0.4))
    assert r.layer == "full_search" and r.chunks == [] and r.candidates == 0 and r.anchor_best_similarity == 0.4
