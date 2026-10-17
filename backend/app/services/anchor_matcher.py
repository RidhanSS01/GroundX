from dataclasses import dataclass

from qdrant_client import AsyncQdrantClient


@dataclass
class AnchorResult:
    answer: str
    topic: str
    matched_question: str
    similarity: float
    related: list[str]


class AnchorMatcher:
    def __init__(self, collection_name: str, threshold: float = 0.90):
        self.collection_name = collection_name
        self.threshold = threshold

    async def match(
        self,
        query_embedding: list[float],
        qdrant_client: AsyncQdrantClient,
    ) -> AnchorResult | None:
        hits = await qdrant_client.query_points(
            collection_name=self.collection_name,
            query=query_embedding,
            limit=1,
            with_payload=True,
        )

        if not hits.points:
            return None

        best = hits.points[0]
        if best.score < self.threshold:
            return None

        return AnchorResult(
            answer=best.payload.get("answer", ""),
            topic=best.payload.get("topic", ""),
            matched_question=best.payload.get("question", ""),
            similarity=round(best.score, 4),
            related=best.payload.get("related", []),
        )
