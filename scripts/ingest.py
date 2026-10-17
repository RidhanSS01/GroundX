#!/usr/bin/env python3
"""Ingest documents into Qdrant with idempotent incremental support.

Default mode is incremental: only changed/new files are re-embedded.
Use --rebuild to drop the collection and re-ingest everything.

Usage:
    python scripts/ingest.py                # incremental
    python scripts/ingest.py --rebuild      # full rebuild
"""
import argparse
import asyncio
import hashlib
import os
import sys
import time
import uuid

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "backend"))

from app.core.config import get_settings
from app.services.chunker import chunk_document
from app.services.embeddings import EmbeddingService
from app.services.loader import load_documents
from app.services.vector_store import ensure_collection

from qdrant_client import AsyncQdrantClient
from qdrant_client.models import (
    FieldCondition,
    Filter,
    MatchValue,
    PointStruct,
)

NAMESPACE = uuid.UUID("b7e23ec2-9a0f-4b5d-8c1a-3f6d7e8a9b0c")


def _content_hash(content: str) -> str:
    return hashlib.sha256(content.encode("utf-8")).hexdigest()


def _chunk_id(relative_path: str, chunk_index: int) -> str:
    return str(uuid.uuid5(NAMESPACE, f"{relative_path}:{chunk_index}"))


async def _get_existing_file_hashes(qdrant, collection_name):
    """Scroll all points and return {filename: content_hash}."""
    file_hashes: dict[str, str] = {}
    offset = None
    while True:
        results, next_offset = await qdrant.scroll(
            collection_name=collection_name,
            limit=256,
            offset=offset,
            with_payload=["filename", "content_hash"],
            with_vectors=False,
        )
        for point in results:
            filename = point.payload.get("filename", "")
            content_hash = point.payload.get("content_hash", "")
            if filename:
                file_hashes[filename] = content_hash
        if next_offset is None:
            break
        offset = next_offset
    return file_hashes


async def _delete_file_chunks(qdrant, collection_name, filename):
    """Delete all chunks belonging to a specific source file."""
    await qdrant.delete(
        collection_name=collection_name,
        points_selector=Filter(
            must=[FieldCondition(key="filename", match=MatchValue(value=filename))]
        ),
    )


async def main():
    parser = argparse.ArgumentParser(description="Ingest documents into Qdrant")
    parser.add_argument(
        "--rebuild", action="store_true",
        help="Drop and recreate the collection (full re-ingest)",
    )
    args = parser.parse_args()

    settings = get_settings()
    data_dir = os.path.abspath(
        os.path.join(os.path.dirname(__file__), "..", "data", "dsa")
    )

    print(f"Loading documents from {data_dir}")
    documents = load_documents(data_dir)
    if not documents:
        print("No documents found.")
        return

    print(f"Found {len(documents)} documents")
    print(f"Embedding model: {settings.EMBEDDING_MODEL}")
    embedding_service = EmbeddingService(
        settings.EMBEDDING_MODEL, query_prefix=settings.EMBEDDING_QUERY_PREFIX,
    )

    qdrant = AsyncQdrantClient(host=settings.QDRANT_HOST, port=settings.QDRANT_PORT)

    if args.rebuild:
        print(f"--rebuild: dropping collection '{settings.QDRANT_COLLECTION}'...")
        existing = await qdrant.get_collections()
        if settings.QDRANT_COLLECTION in [c.name for c in existing.collections]:
            await qdrant.delete_collection(settings.QDRANT_COLLECTION)

    await ensure_collection(
        qdrant, settings.QDRANT_COLLECTION, embedding_service.dimension,
    )

    disk_files: dict[str, str] = {}
    doc_by_path: dict[str, object] = {}
    for doc in documents:
        rel = doc.metadata["filename"]
        disk_files[rel] = _content_hash(doc.content)
        doc_by_path[rel] = doc

    existing_hashes: dict[str, str] = {}
    if not args.rebuild:
        existing_hashes = await _get_existing_file_hashes(
            qdrant, settings.QDRANT_COLLECTION,
        )

    added = []
    updated = []
    unchanged = []
    removed = []

    for rel, new_hash in disk_files.items():
        old_hash = existing_hashes.get(rel)
        if old_hash is None:
            added.append(rel)
        elif old_hash != new_hash:
            updated.append(rel)
        else:
            unchanged.append(rel)

    disk_set = set(disk_files.keys())
    for filename in existing_hashes:
        if filename not in disk_set:
            removed.append(filename)

    print(f"\n  Added:     {len(added)} files")
    print(f"  Updated:   {len(updated)} files")
    print(f"  Unchanged: {len(unchanged)} files")
    print(f"  Removed:   {len(removed)} files\n")

    if not added and not updated and not removed:
        print("Nothing to do — all files up to date.")
        await qdrant.close()
        return

    start_time = time.time()
    total_chunks = 0

    for filename in removed:
        print(f"  Removing: {filename}")
        await _delete_file_chunks(qdrant, settings.QDRANT_COLLECTION, filename)

    for filename in updated:
        await _delete_file_chunks(qdrant, settings.QDRANT_COLLECTION, filename)

    to_ingest = added + updated
    for i, rel in enumerate(to_ingest, 1):
        doc = doc_by_path[rel]
        file_hash = disk_files[rel]

        chunks = chunk_document(
            doc.content,
            doc.metadata,
            chunk_size=settings.CHUNK_SIZE,
            chunk_overlap=settings.CHUNK_OVERLAP,
        )

        texts = [c.text for c in chunks]
        vectors = embedding_service.embed(texts)

        points = []
        for j, (chunk, vector) in enumerate(zip(chunks, vectors)):
            points.append(PointStruct(
                id=_chunk_id(rel, j),
                vector=vector,
                payload={
                    "text": chunk.text,
                    **chunk.metadata,
                    "content_hash": file_hash,
                    "embedding_model": settings.EMBEDDING_MODEL,
                },
            ))

        await qdrant.upsert(
            collection_name=settings.QDRANT_COLLECTION, points=points,
        )
        total_chunks += len(points)
        print(f"  [{i}/{len(to_ingest)}] {rel} — {len(chunks)} chunks")

    elapsed = time.time() - start_time
    print(
        f"\nDone: {len(added)} added, {len(updated)} updated, "
        f"{len(removed)} removed, {len(unchanged)} unchanged "
        f"({total_chunks} chunks ingested in {elapsed:.1f}s)"
    )
    await qdrant.close()


if __name__ == "__main__":
    asyncio.run(main())
