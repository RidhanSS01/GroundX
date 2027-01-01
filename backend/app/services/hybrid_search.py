import numpy as np
from dataclasses import dataclass, field
from rank_bm25 import BM25Okapi

from qdrant_client import AsyncQdrantClient
from qdrant_client.models import FieldCondition, Filter, MatchAny

from app.services.embeddings import EmbeddingService


@dataclass
class ScoredChunk:
    text: str
    source_file: str
    chunk_index: int
    similarity_score: float
    chunk_id: str = ""
    embedding: list[float] = field(default_factory=list, repr=False)
    domain: str = ""
    reviewed: bool = False
    heading_path: str = ""
    via_xref: bool = False                    # admitted through a `related:` link, not the main search
    via_diversity: bool = False               # swapped in because its file was missing from the top results


STOP_WORDS = frozenset({
    "a", "an", "the", "is", "are", "was", "were", "be", "been", "being",
    "have", "has", "had", "do", "does", "did", "will", "would", "could",
    "should", "may", "might", "can", "shall", "to", "of", "in", "for",
    "on", "with", "at", "by", "from", "as", "into", "through", "during",
    "before", "after", "above", "below", "between", "and", "but", "or",
    "not", "no", "nor", "so", "yet", "both", "either", "neither", "each",
    "every", "all", "any", "few", "more", "most", "other", "some", "such",
    "than", "too", "very", "just", "about", "up", "out", "if", "then",
    "it", "its", "this", "that", "these", "those", "i", "me", "my", "we",
    "our", "you", "your", "he", "him", "his", "she", "her", "they", "them",
    "their", "what", "which", "who", "whom", "how", "when", "where", "why",
    "tell", "explain", "describe", "give", "show",
})


def _extract_keywords(text: str) -> list[str]:
    tokens = text.lower().split()
    return [t for t in tokens if t not in STOP_WORDS and len(t) > 1]


def _search_filter(domains: list[str] | None, filenames: set[str] | None = None) -> Filter | None:
    must = []
    if domains:
        must.append(FieldCondition(key="domain", match=MatchAny(any=domains)))
    if filenames is not None:
        must.append(FieldCondition(key="filename", match=MatchAny(any=sorted(filenames))))
    return Filter(must=must) if must else None


async def semantic_search(
    query_embedding: list[float],
    qdrant_client: AsyncQdrantClient,
    collection_name: str,
    top_k: int = 10,
    domains: list[str] | None = None,
    filenames: set[str] | None = None,
) -> list[ScoredChunk]:
    hits = await qdrant_client.query_points(
        collection_name=collection_name,
        query=query_embedding,
        limit=top_k,
        with_payload=True,
        query_filter=_search_filter(domains, filenames),
    )

    results = []
    for point in hits.points:
        results.append(ScoredChunk(
            text=point.payload.get("text", ""),
            source_file=point.payload.get("filename", ""),
            chunk_index=point.payload.get("chunk_index", 0),
            similarity_score=round(point.score, 4),
            chunk_id=f"{point.payload.get('filename', '')}:{point.payload.get('chunk_index', 0)}",
            domain=point.payload.get("domain", ""),
            reviewed=bool(point.payload.get("reviewed", False)),
            heading_path=point.payload.get("heading_path", ""),
        ))
    return results


async def keyword_search(
    query: str,
    qdrant_client: AsyncQdrantClient,
    collection_name: str,
    top_k: int = 10,
) -> list[ScoredChunk]:
    keywords = _extract_keywords(query)
    if not keywords:
        return []

    all_points = []
    offset = None
    while True:
        result = await qdrant_client.scroll(
            collection_name=collection_name,
            limit=100,
            offset=offset,
            with_payload=True,
        )
        points, next_offset = result
        all_points.extend(points)
        if next_offset is None:
            break
        offset = next_offset

    corpus = [p.payload.get("text", "").lower().split() for p in all_points]
    if not corpus:
        return []

    bm25 = BM25Okapi(corpus)
    scores = bm25.get_scores(keywords)

    scored_pairs = list(zip(all_points, scores))
    scored_pairs.sort(key=lambda x: x[1], reverse=True)

    results = []
    for point, score in scored_pairs[:top_k]:
        if score <= 0:
            break
        results.append(ScoredChunk(
            text=point.payload.get("text", ""),
            source_file=point.payload.get("filename", ""),
            chunk_index=point.payload.get("chunk_index", 0),
            similarity_score=round(float(score), 4),
            chunk_id=f"{point.payload.get('filename', '')}:{point.payload.get('chunk_index', 0)}",
            heading_path=point.payload.get("heading_path", ""),
        ))
    return results


def reciprocal_rank_fusion(
    *ranked_lists: list[ScoredChunk],
    k: int = 60,
    top_n: int = 8,
) -> list[ScoredChunk]:
    rrf_scores: dict[str, float] = {}
    chunk_map: dict[str, ScoredChunk] = {}

    for ranked_list in ranked_lists:
        for rank, chunk in enumerate(ranked_list):
            rrf_scores[chunk.chunk_id] = rrf_scores.get(chunk.chunk_id, 0.0) + 1.0 / (k + rank + 1)
            if chunk.chunk_id not in chunk_map:
                chunk_map[chunk.chunk_id] = chunk

    sorted_ids = sorted(rrf_scores, key=rrf_scores.get, reverse=True)

    results = []
    for chunk_id in sorted_ids[:top_n]:
        chunk = chunk_map[chunk_id]
        chunk.similarity_score = round(rrf_scores[chunk_id], 6)
        results.append(chunk)
    return results


def maximal_marginal_relevance(
    candidates: list[ScoredChunk],
    query_embedding: list[float],
    embedding_service: EmbeddingService,
    lam: float = 0.7,
    top_k: int = 5,
) -> list[ScoredChunk]:
    if len(candidates) <= top_k:
        return candidates

    candidate_texts = [c.text for c in candidates]
    candidate_embeddings = embedding_service.embed(candidate_texts)
    candidate_vecs = [np.array(e) for e in candidate_embeddings]

    relevance_scores = [c.similarity_score for c in candidates]

    selected_indices: list[int] = []
    remaining = list(range(len(candidates)))

    best_idx = max(remaining, key=lambda i: relevance_scores[i])
    selected_indices.append(best_idx)
    remaining.remove(best_idx)

    while len(selected_indices) < top_k and remaining:
        best_mmr = -float("inf")
        best_candidate = remaining[0]

        for idx in remaining:
            relevance = relevance_scores[idx]
            max_sim_to_selected = max(
                float(np.dot(candidate_vecs[idx], candidate_vecs[s])
                      / (np.linalg.norm(candidate_vecs[idx]) * np.linalg.norm(candidate_vecs[s]) + 1e-10))
                for s in selected_indices
            )
            mmr_score = lam * relevance - (1 - lam) * max_sim_to_selected
            if mmr_score > best_mmr:
                best_mmr = mmr_score
                best_candidate = idx

        selected_indices.append(best_candidate)
        remaining.remove(best_candidate)

    return [candidates[i] for i in selected_indices]
