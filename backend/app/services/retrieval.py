from dataclasses import dataclass

from qdrant_client import AsyncQdrantClient

from app.services.embeddings import EmbeddingService


@dataclass
class RetrievalResult:
    text: str
    source_file: str
    chunk_index: int
    similarity_score: float


async def retrieve(
    query: str,
    embedding_service: EmbeddingService,
    qdrant_client: AsyncQdrantClient,
    collection_name: str,
    top_k: int = 5,
    relevance_threshold: float = 0.4,
) -> tuple[list[RetrievalResult], bool]:
    query_vector = embedding_service.embed_single(query)

    hits = await qdrant_client.query_points(
        collection_name=collection_name,
        query=query_vector,
        limit=top_k,
        with_payload=True,
    )

    results = []
    for point in hits.points:
        if point.score < relevance_threshold:
            continue
        results.append(RetrievalResult(
            text=point.payload.get("text", ""),
            source_file=point.payload.get("filename", ""),
            chunk_index=point.payload.get("chunk_index", 0),
            similarity_score=round(point.score, 4),
        ))

    no_relevant_docs = len(results) == 0
    return results, no_relevant_docs
