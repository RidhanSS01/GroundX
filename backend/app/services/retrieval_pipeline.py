import asyncio
import logging
import time
from collections import Counter
from dataclasses import dataclass, field

from motor.motor_asyncio import AsyncIOMotorDatabase
from qdrant_client import AsyncQdrantClient

from app.adapters import get_adapter
from app.services.anchor_matcher import AnchorMatcher, AnchorResult
from app.services.embeddings import EmbeddingService
from app.services.hybrid_search import (
    ScoredChunk,
    keyword_search,
    maximal_marginal_relevance,
    reciprocal_rank_fusion,
    semantic_search,
)
from app.services.intent_matcher import IntentMatcher, IntentResult

logger = logging.getLogger(__name__)

HYDE_SYSTEM_PROMPT = (
    "Write a short, detailed paragraph answering the following question. "
    "Include specific technical terms, data structure names, algorithm names, "
    "and complexity details. Do not include disclaimers."
)


@dataclass
class RetrievalPipelineResult:
    layer: str
    answer: str | None = None
    chunks: list[ScoredChunk] = field(default_factory=list)
    retrieval_time_ms: int = 0
    hyde_triggered: bool = False
    intent_result: IntentResult | None = None
    anchor_result: AnchorResult | None = None
    chunks_used: int = 0
    reranked: bool = False
    rerank_top_score: float | None = None
    anchor_best_similarity: float | None = None
    candidates: int = 0


async def _generate_hyde(
    query: str,
    registry,
    db: AsyncIOMotorDatabase,
) -> str | None:
    try:
        cheapest_model, fallback = registry.get_model_for_query("simple_factual")
        model_cfg = cheapest_model if cheapest_model and cheapest_model.available else fallback
        if not model_cfg or not model_cfg.available:
            return None

        adapter = get_adapter(model_cfg.provider)
        model_id = model_cfg.model_id if hasattr(model_cfg, "model_id") else model_cfg.name
        messages = [
            {"role": "system", "content": HYDE_SYSTEM_PROMPT},
            {"role": "user", "content": query},
        ]
        response = await adapter.complete(messages, model_id, temperature=0.5)
        return response.text
    except Exception as exc:
        logger.warning(
            "HyDE generation failed — falling back to plain query embedding: %s: %s",
            type(exc).__name__, exc,
        )
        return None


def _swap_in_new_files(
    chunks: list[ScoredChunk],
    scored: list[tuple[ScoredChunk, float]],
    top_k: int,
    score_threshold: float,
    max_added: int,
) -> tuple[list[ScoredChunk], list[ScoredChunk]]:
    """Add the best chunk of each file in `scored` (best first) that `chunks` does not have yet.

    Returns (result, added). The result never exceeds top_k: when it is full, an added chunk replaces the
    lowest-scored chunk whose file still has another chunk in the result, so no retrieved file is ever
    lost. If every file has only one chunk left, nothing more is added."""
    files = {c.source_file for c in chunks}
    best_per_file: dict[str, ScoredChunk] = {}
    for chunk, score in scored:
        if score >= score_threshold and chunk.source_file not in files and chunk.source_file not in best_per_file:
            chunk.similarity_score = score
            best_per_file[chunk.source_file] = chunk

    result, added = list(chunks), []
    for chunk in list(best_per_file.values())[:max_added]:
        if len(result) >= top_k:
            per_file = Counter(c.source_file for c in result)
            redundant = [c for c in result if per_file[c.source_file] > 1]
            if not redundant:
                break
            result.remove(min(redundant, key=lambda c: c.similarity_score))
        result.append(chunk)
        added.append(chunk)
    return result, added


async def _add_cross_references(
    query: str,
    query_embedding: list[float],
    chunks: list[ScoredChunk],
    related_map: dict[str, list[str]],
    qdrant_client: AsyncQdrantClient,
    collection_name: str,
    reranker,
    domains: list[str] | None,
    top_k: int,
    score_threshold: float,
    max_added: int,
) -> list[ScoredChunk]:
    """Admit the best chunk of documents linked (`related:`) from the retrieved ones, if the reranker agrees."""
    retrieved_files = {c.source_file for c in chunks}
    candidate_files = {r for f in retrieved_files for r in related_map.get(f, [])} - retrieved_files
    if not candidate_files:
        return chunks

    candidates = await semantic_search(
        query_embedding, qdrant_client, collection_name,
        top_k=2 * len(candidate_files), domains=domains, filenames=candidate_files,
    )
    result, added = _swap_in_new_files(
        chunks, await reranker.rerank(query, candidates), top_k, score_threshold, max_added,
    )
    for chunk in added:
        chunk.via_xref = True
    return result


async def retrieval_pipeline(
    query: str,
    embedding_service: EmbeddingService,
    qdrant_client: AsyncQdrantClient,
    intent_matcher: IntentMatcher,
    anchor_matcher: AnchorMatcher,
    collection_name: str,
    registry,
    db: AsyncIOMotorDatabase,
    top_k: int = 5,
    relevance_threshold: float = 0.4,
    hyde_threshold: float = 0.60,
    mmr_lambda: float = 0.7,
    rrf_k: int = 60,
    reranker=None,
    rerank_candidates: int = 20,
    bm25_index=None,
    domains: list[str] | None = None,
    ambiguous_terms: set[str] | None = None,
    query_embedding: list[float] | None = None,
    related_map: dict[str, list[str]] | None = None,
    xref_enabled: bool = False,
    xref_score_threshold: float = 0.35,
    xref_max_added: int = 2,
    file_diversity_enabled: bool = False,
    file_diversity_score_threshold: float = 0.35,
    file_diversity_max_added: int = 2,
) -> RetrievalPipelineResult:
    """`query_embedding` may be passed in when the caller already computed it (the cache lookup does)."""
    t0 = time.perf_counter()

    intent_result = intent_matcher.match(
        query, domains=domains, ambiguous_terms=ambiguous_terms,
    )
    if intent_result:
        elapsed = round((time.perf_counter() - t0) * 1000)
        return RetrievalPipelineResult(
            layer="intent",
            answer=intent_result.answer,
            retrieval_time_ms=elapsed,
            intent_result=intent_result,
        )

    if query_embedding is None:
        query_embedding = await asyncio.to_thread(embedding_service.embed_query, query)    # CPU-bound: off the event loop

    anchor_result, anchor_best = await anchor_matcher.match_with_best(
        query_embedding, qdrant_client,
        query_text=query, domains=domains, ambiguous_terms=ambiguous_terms,
    )
    if anchor_result:
        elapsed = round((time.perf_counter() - t0) * 1000)
        return RetrievalPipelineResult(
            layer="anchor",
            answer=anchor_result.answer,
            retrieval_time_ms=elapsed,
            anchor_result=anchor_result,
            anchor_best_similarity=anchor_best,
        )

    # Layer 3: full search
    def _kw_search(q: str, k: int) -> list[ScoredChunk]:
        if bm25_index:
            return bm25_index.search(q, top_k=k, domains=domains)
        return []

    recall_k = rerank_candidates if reranker else 10
    semantic_results = await semantic_search(
        query_embedding, qdrant_client, collection_name,
        top_k=recall_k, domains=domains,
    )
    kw_results = _kw_search(query, recall_k) if bm25_index else await keyword_search(query, qdrant_client, collection_name, top_k=recall_k)
    fused = reciprocal_rank_fusion(semantic_results, kw_results, k=rrf_k, top_n=recall_k)
    candidate_count = len(fused)

    if not fused:
        elapsed = round((time.perf_counter() - t0) * 1000)
        return RetrievalPipelineResult(
            layer="full_search",
            chunks=[],
            retrieval_time_ms=elapsed,
            chunks_used=0,
            anchor_best_similarity=anchor_best,
            candidates=candidate_count,
        )

    reranked = False
    rerank_top_score = None
    hyde_triggered = False

    if reranker:
        scored_pairs = await reranker.rerank(query, fused)
        reranked = True
        rerank_top_score = scored_pairs[0][1] if scored_pairs else 0.0

        # HyDE trigger: if top rerank score is below threshold
        if rerank_top_score < hyde_threshold:
            hyde_text = await _generate_hyde(query, registry, db)
            if hyde_text:
                hyde_embedding = await asyncio.to_thread(embedding_service.embed_query, hyde_text)
                hyde_semantic = await semantic_search(
                    hyde_embedding, qdrant_client, collection_name,
                    top_k=recall_k, domains=domains,
                )
                hyde_kw = _kw_search(query, recall_k) if bm25_index else await keyword_search(query, qdrant_client, collection_name, top_k=recall_k)
                hyde_fused = reciprocal_rank_fusion(hyde_semantic, hyde_kw, k=rrf_k, top_n=recall_k)
                if hyde_fused:
                    hyde_scored = await reranker.rerank(query, hyde_fused)
                    hyde_top = hyde_scored[0][1] if hyde_scored else 0.0
                    if hyde_top > rerank_top_score:
                        scored_pairs = hyde_scored
                        rerank_top_score = hyde_top
                hyde_triggered = True

        # Refusal: if top rerank score is still below relevance threshold
        if rerank_top_score < relevance_threshold:
            elapsed = round((time.perf_counter() - t0) * 1000)
            return RetrievalPipelineResult(
                layer="full_search",
                chunks=[],
                retrieval_time_ms=elapsed,
                hyde_triggered=hyde_triggered,
                chunks_used=0,
                reranked=True,
                rerank_top_score=rerank_top_score,
                anchor_best_similarity=anchor_best,
                candidates=candidate_count,
            )

        # Update chunks with rerank scores for MMR
        reranked_chunks = []
        for chunk, score in scored_pairs:
            chunk.similarity_score = score
            reranked_chunks.append(chunk)
        fused = reranked_chunks

    else:
        # No reranker: use raw cosine scores for HyDE decision
        best_score = fused[0].similarity_score if fused else 0.0
        if best_score < hyde_threshold:
            hyde_text = await _generate_hyde(query, registry, db)
            if hyde_text:
                hyde_embedding = await asyncio.to_thread(embedding_service.embed_query, hyde_text)
                semantic_results = await semantic_search(
                    hyde_embedding, qdrant_client, collection_name,
                    top_k=10, domains=domains,
                )
                kw_results = _kw_search(query, 10) if bm25_index else await keyword_search(query, qdrant_client, collection_name, top_k=10)
                fused = reciprocal_rank_fusion(semantic_results, kw_results, k=rrf_k, top_n=8)
                hyde_triggered = True

    diverse_chunks = maximal_marginal_relevance(
        fused, query_embedding, embedding_service, lam=mmr_lambda, top_k=top_k,
    )

    if file_diversity_enabled and reranker:
        diverse_chunks, added = _swap_in_new_files(
            diverse_chunks, [(c, c.similarity_score) for c in fused],     # reranked, best first
            top_k, file_diversity_score_threshold, file_diversity_max_added,
        )
        for chunk in added:
            chunk.via_diversity = True

    if xref_enabled and related_map and reranker:
        diverse_chunks = await _add_cross_references(
            query, query_embedding, diverse_chunks, related_map, qdrant_client, collection_name,
            reranker, domains, top_k, xref_score_threshold, xref_max_added,
        )

    elapsed = round((time.perf_counter() - t0) * 1000)
    return RetrievalPipelineResult(
        layer="full_search",
        chunks=diverse_chunks,
        retrieval_time_ms=elapsed,
        hyde_triggered=hyde_triggered,
        chunks_used=len(diverse_chunks),
        reranked=reranked,
        rerank_top_score=rerank_top_score,
        anchor_best_similarity=anchor_best,
        candidates=candidate_count,
    )
