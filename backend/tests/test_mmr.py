"""Tests for MMR using rerank scores as the relevance term."""
import pytest

from app.services.hybrid_search import ScoredChunk, maximal_marginal_relevance


class FakeEmbeddingService:
    """Returns pre-set embeddings so tests control the diversity term."""

    def __init__(self, embeddings: list[list[float]]):
        self._embeddings = embeddings

    def embed(self, texts: list[str]) -> list[list[float]]:
        return self._embeddings[: len(texts)]


def _chunk(name: str, score: float) -> ScoredChunk:
    return ScoredChunk(
        text=name, source_file=f"{name}.md", chunk_index=0,
        similarity_score=score, chunk_id=name,
    )


def _orthogonal_vecs(n: int, dim: int = 8) -> list[list[float]]:
    vecs = []
    for i in range(n):
        v = [0.0] * dim
        v[i % dim] = 1.0
        vecs.append(v)
    return vecs


def _near_duplicate_vecs(n: int, dim: int = 8) -> list[list[float]]:
    base = [1.0 / dim**0.5] * dim
    vecs = []
    for i in range(n):
        v = list(base)
        v[i % dim] += 0.01
        norm = sum(x * x for x in v) ** 0.5
        vecs.append([x / norm for x in v])
    return vecs


class TestMMRRerankerScores:
    def test_first_pick_equals_top_rerank_chunk(self):
        chunks = [
            _chunk("B", 0.6), _chunk("A", 0.95), _chunk("C", 0.3),
            _chunk("D", 0.2), _chunk("E", 0.1), _chunk("F", 0.05),
        ]
        vecs = _orthogonal_vecs(6)
        svc = FakeEmbeddingService(vecs)

        result = maximal_marginal_relevance(
            chunks, [0.0] * 8, svc, lam=0.7, top_k=3,
        )
        assert result[0].chunk_id == "A"

    def test_near_duplicate_demoted_at_low_lambda(self):
        chunks = [
            _chunk("best", 0.95),
            _chunk("dup_of_best", 0.90),
            _chunk("diverse", 0.50),
            _chunk("filler1", 0.10),
            _chunk("filler2", 0.05),
        ]
        vecs = _near_duplicate_vecs(5)
        vecs[2] = _orthogonal_vecs(5)[2]
        vecs[3] = _orthogonal_vecs(5)[3]
        vecs[4] = _orthogonal_vecs(5)[4]
        svc = FakeEmbeddingService(vecs)

        result = maximal_marginal_relevance(
            chunks, [0.0] * 8, svc, lam=0.5, top_k=3,
        )
        assert result[0].chunk_id == "best"
        assert result[1].chunk_id == "diverse"

    def test_lambda_one_reproduces_rerank_order(self):
        chunks = [
            _chunk("third", 0.30),
            _chunk("first", 0.95),
            _chunk("second", 0.70),
            _chunk("fourth", 0.10),
            _chunk("fifth", 0.05),
            _chunk("sixth", 0.02),
        ]
        vecs = _near_duplicate_vecs(6)
        svc = FakeEmbeddingService(vecs)

        result = maximal_marginal_relevance(
            chunks, [0.0] * 8, svc, lam=1.0, top_k=5,
        )
        scores = [r.similarity_score for r in result]
        assert scores == sorted(scores, reverse=True)

    def test_fewer_candidates_than_top_k_returns_all(self):
        chunks = [_chunk("only", 0.8)]
        svc = FakeEmbeddingService([[1.0] * 8])

        result = maximal_marginal_relevance(
            chunks, [0.0] * 8, svc, lam=0.7, top_k=5,
        )
        assert len(result) == 1
        assert result[0].chunk_id == "only"
