#!/usr/bin/env python3
"""Ingest anchor questions into Qdrant with idempotent incremental support.

Default mode is incremental: skips if the anchors.yaml file hasn't changed.
Use --rebuild to drop the collection and re-ingest everything.

Usage:
    python scripts/ingest_anchors.py              # incremental
    python scripts/ingest_anchors.py --rebuild     # full rebuild
"""
import argparse
import asyncio
import hashlib
import os
import sys
import time
import uuid

import yaml

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "backend"))

from app.core.config import get_settings
from app.services.embeddings import EmbeddingService
from app.services.vector_store import ensure_collection

from qdrant_client import AsyncQdrantClient
from qdrant_client.models import PointStruct

NAMESPACE = uuid.UUID("c8f34ad3-ba1e-4c6f-9d2b-4a5e6f7c8d9e")


def _content_hash(content: str) -> str:
    return hashlib.sha256(content.encode("utf-8")).hexdigest()


def _anchor_id(question: str) -> str:
    return str(uuid.uuid5(NAMESPACE, f"anchor:{question}"))


async def _get_existing_hash(qdrant, collection_name):
    """Get the content_hash from the first existing anchor, if any."""
    results, _ = await qdrant.scroll(
        collection_name=collection_name,
        limit=1,
        with_payload=["content_hash"],
        with_vectors=False,
    )
    if results:
        return results[0].payload.get("content_hash", "")
    return None


async def main():
    parser = argparse.ArgumentParser(description="Ingest anchors into Qdrant")
    parser.add_argument(
        "--rebuild", action="store_true",
        help="Drop and recreate the anchor collection",
    )
    args = parser.parse_args()

    settings = get_settings()
    anchors_path = os.path.abspath(
        os.path.join(os.path.dirname(__file__), "..", settings.ANCHORS_DATA_PATH)
    )

    print(f"Loading anchors from {anchors_path}")
    with open(anchors_path, "r") as f:
        raw_content = f.read()

    data = yaml.safe_load(raw_content)
    anchors = data.get("anchors", [])
    if not anchors:
        print("No anchors found.")
        return

    file_hash = _content_hash(raw_content)
    print(f"Found {len(anchors)} anchors (hash: {file_hash[:12]}...)")
    print(f"Embedding model: {settings.EMBEDDING_MODEL}")

    embedding_service = EmbeddingService(
        settings.EMBEDDING_MODEL, query_prefix=settings.EMBEDDING_QUERY_PREFIX,
    )
    qdrant = AsyncQdrantClient(host=settings.QDRANT_HOST, port=settings.QDRANT_PORT)

    if args.rebuild:
        print(f"--rebuild: dropping collection '{settings.ANCHOR_COLLECTION}'...")
        existing = await qdrant.get_collections()
        if settings.ANCHOR_COLLECTION in [c.name for c in existing.collections]:
            await qdrant.delete_collection(settings.ANCHOR_COLLECTION)

    await ensure_collection(
        qdrant, settings.ANCHOR_COLLECTION, embedding_service.dimension,
    )

    if not args.rebuild:
        existing_hash = await _get_existing_hash(qdrant, settings.ANCHOR_COLLECTION)
        if existing_hash == file_hash:
            print("Anchors unchanged — nothing to do.")
            await qdrant.close()
            return
        if existing_hash is not None:
            print("Anchors changed — clearing old data...")
            await qdrant.delete_collection(settings.ANCHOR_COLLECTION)
            await ensure_collection(
                qdrant, settings.ANCHOR_COLLECTION, embedding_service.dimension,
            )

    start_time = time.time()

    questions = [a["question"] for a in anchors]
    print("Embedding anchor questions...")
    vectors = embedding_service.embed(questions)

    points = []
    for anchor, vector in zip(anchors, vectors):
        points.append(PointStruct(
            id=_anchor_id(anchor["question"]),
            vector=vector,
            payload={
                "question": anchor["question"],
                "answer": anchor["answer"],
                "topic": anchor.get("topic", ""),
                "related": anchor.get("related", []),
                "content_hash": file_hash,
                "embedding_model": settings.EMBEDDING_MODEL,
            },
        ))

    batch_size = 100
    for start in range(0, len(points), batch_size):
        batch = points[start:start + batch_size]
        await qdrant.upsert(
            collection_name=settings.ANCHOR_COLLECTION, points=batch,
        )
        print(f"  Upserted {start + len(batch)}/{len(points)} anchors")

    elapsed = time.time() - start_time
    print(f"\nIngested {len(anchors)} anchors in {elapsed:.1f}s")
    await qdrant.close()


if __name__ == "__main__":
    asyncio.run(main())
