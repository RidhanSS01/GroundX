#!/usr/bin/env python3
import asyncio
import os
import sys
import time

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "backend"))

from app.core.config import get_settings
from app.services.chunker import chunk_document
from app.services.embeddings import EmbeddingService
from app.services.loader import load_documents
from app.services.vector_store import ensure_collection, upsert_chunks

from qdrant_client import AsyncQdrantClient


async def main():
    settings = get_settings()
    data_dir = os.path.join(os.path.dirname(__file__), "..", "data", "dsa")
    data_dir = os.path.abspath(data_dir)

    print(f"Loading documents from {data_dir}")
    documents = load_documents(data_dir)
    if not documents:
        print("No documents found.")
        return

    print(f"Found {len(documents)} documents")
    print("Loading embedding model...")
    embedding_service = EmbeddingService(settings.EMBEDDING_MODEL)

    qdrant = AsyncQdrantClient(host=settings.QDRANT_HOST, port=settings.QDRANT_PORT)
    await ensure_collection(
        qdrant, settings.QDRANT_COLLECTION, embedding_service.dimension
    )

    start_time = time.time()
    total_chunks = 0
    point_id = 0

    for i, doc in enumerate(documents, 1):
        chunks = chunk_document(
            doc.content,
            doc.metadata,
            chunk_size=settings.CHUNK_SIZE,
            chunk_overlap=settings.CHUNK_OVERLAP,
        )
        print(
            f"Processing file {i}/{len(documents)}: "
            f"{doc.metadata['filename']} — {len(chunks)} chunks"
        )

        texts = [c.text for c in chunks]
        vectors = embedding_service.embed(texts)

        chunk_dicts = [
            {"text": c.text, "metadata": c.metadata, "vector": v}
            for c, v in zip(chunks, vectors)
        ]

        count = await upsert_chunks(
            qdrant, settings.QDRANT_COLLECTION, chunk_dicts, start_id=point_id
        )
        point_id += count
        total_chunks += count

    elapsed = time.time() - start_time
    print(
        f"\nIngested {len(documents)} files, {total_chunks} chunks, "
        f"in {elapsed:.1f} seconds"
    )
    await qdrant.close()


if __name__ == "__main__":
    asyncio.run(main())
