import re
from dataclasses import dataclass

from qdrant_client import AsyncQdrantClient

CLOSE_SCORE_GAP = 0.03


@dataclass
class AnchorResult:
    answer: str
    topic: str
    matched_question: str
    similarity: float
    related: list[str]


def _query_is_ambiguous(query: str, ambiguous_terms) -> bool:
    from app.api.kb import AmbiguityConfig
    if isinstance(ambiguous_terms, AmbiguityConfig):
        from app.api.kb import query_has_ambiguous_term
        return query_has_ambiguous_term(query, ambiguous_terms)
    q_lower = query.lower()
    for term in ambiguous_terms:
        if re.search(rf"\b{re.escape(term)}\b", q_lower):
            return True
    return False


class AnchorMatcher:
    def __init__(self, collection_name: str, threshold: float = 0.90):
        self.collection_name = collection_name
        self.threshold = threshold

    async def match(
        self,
        query_embedding: list[float],
        qdrant_client: AsyncQdrantClient,
        query_text: str = "",
        domains: list[str] | None = None,
        ambiguous_terms: set[str] | None = None,
    ) -> AnchorResult | None:
        result, _ = await self.match_with_best(
            query_embedding, qdrant_client, query_text, domains, ambiguous_terms,
        )
        return result

    async def match_with_best(
        self,
        query_embedding: list[float],
        qdrant_client: AsyncQdrantClient,
        query_text: str = "",
        domains: list[str] | None = None,
        ambiguous_terms: set[str] | None = None,
    ) -> tuple[AnchorResult | None, float | None]:
        hits = await qdrant_client.query_points(
            collection_name=self.collection_name,
            query=query_embedding,
            limit=2,
            with_payload=True,
        )

        if not hits.points:
            return None, None

        best = hits.points[0]
        best_score = round(best.score, 4)
        if best.score < self.threshold:
            return None, best_score

        if not domains and ambiguous_terms and query_text:
            if _query_is_ambiguous(query_text, ambiguous_terms):
                return None, best_score

        if len(hits.points) >= 2:
            second = hits.points[1]
            best_domain = best.payload.get("domain", "")
            second_domain = second.payload.get("domain", "")
            if (
                best_domain
                and second_domain
                and best_domain != second_domain
                and (best.score - second.score) < CLOSE_SCORE_GAP
            ):
                return None, best_score

        return AnchorResult(
            answer=best.payload.get("answer", ""),
            topic=best.payload.get("topic", ""),
            matched_question=best.payload.get("question", ""),
            similarity=best_score,
            related=best.payload.get("related", []),
        ), best_score
