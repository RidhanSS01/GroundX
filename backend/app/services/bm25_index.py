import re

from rank_bm25 import BM25Okapi
from qdrant_client import AsyncQdrantClient

from app.services.hybrid_search import ScoredChunk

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

_TOKEN_RE = re.compile(r"[a-z0-9]+(?:\([a-z0-9^/*+\- ]*\))?")


def _tokenize(text: str) -> list[str]:
    tokens = _TOKEN_RE.findall(text.lower())
    return [t for t in tokens if t not in STOP_WORDS and len(t) > 1]


class BM25Index:
    def __init__(self):
        self._bm25: BM25Okapi | None = None
        self._points: list[dict] = []

    async def build(
        self, qdrant_client: AsyncQdrantClient, collection_name: str,
    ) -> int:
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

        self._points = [
            {
                "text": p.payload.get("text", ""),
                "filename": p.payload.get("filename", ""),
                "chunk_index": p.payload.get("chunk_index", 0),
                "domain": p.payload.get("domain", ""),
                "reviewed": bool(p.payload.get("reviewed", False)),
                "heading_path": p.payload.get("heading_path", ""),
                "id": p.id,
            }
            for p in all_points
        ]

        corpus = [_tokenize(p["text"]) for p in self._points]
        if corpus:
            self._bm25 = BM25Okapi(corpus)
        else:
            self._bm25 = None

        return len(self._points)

    def search(
        self, query: str, top_k: int = 10, domains: list[str] | None = None,
    ) -> list[ScoredChunk]:
        if not self._bm25 or not self._points:
            return []

        keywords = _tokenize(query)
        if not keywords:
            return []

        domain_set = set(domains) if domains else None
        scores = self._bm25.get_scores(keywords)
        scored_pairs = sorted(
            enumerate(scores), key=lambda x: x[1], reverse=True,
        )

        results = []
        for idx, score in scored_pairs:
            if score <= 0:
                break
            p = self._points[idx]
            if domain_set and p["domain"] not in domain_set:
                continue
            results.append(ScoredChunk(
                text=p["text"],
                source_file=p["filename"],
                chunk_index=p["chunk_index"],
                similarity_score=round(float(score), 4),
                chunk_id=f"{p['filename']}:{p['chunk_index']}",
                domain=p.get("domain", ""),
                reviewed=p.get("reviewed", False),
                heading_path=p.get("heading_path", ""),
            ))
            if len(results) >= top_k:
                break
        return results

    @property
    def doc_count(self) -> int:
        return len(self._points)
