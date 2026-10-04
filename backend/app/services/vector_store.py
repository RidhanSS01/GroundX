from qdrant_client import AsyncQdrantClient
from qdrant_client.models import Distance, PointStruct, VectorParams


async def ensure_collection(
    client: AsyncQdrantClient,
    collection_name: str,
    vector_size: int,
) -> None:
    collections = await client.get_collections()
    existing = [c.name for c in collections.collections]
    if collection_name not in existing:
        await client.create_collection(
            collection_name=collection_name,
            vectors_config=VectorParams(
                size=vector_size,
                distance=Distance.COSINE,
            ),
        )


async def upsert_chunks(
    client: AsyncQdrantClient,
    collection_name: str,
    chunks: list[dict],
    start_id: int = 0,
) -> int:
    points = []
    for i, chunk in enumerate(chunks):
        points.append(PointStruct(
            id=start_id + i,
            vector=chunk["vector"],
            payload={
                "text": chunk["text"],
                **chunk["metadata"],
            },
        ))
    await client.upsert(collection_name=collection_name, points=points)
    return len(points)
